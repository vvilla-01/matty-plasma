import argparse
import os
import sys
from pathlib import Path

# Avoid writing local media tags (title, author, etc.) into the journal.
# This needs to run before Qt creates its logging categories.
os.environ["QT_LOGGING_RULES"] = (
    os.environ.get("QT_LOGGING_RULES", "") + ";qt.multimedia.ffmpeg.mediadataholder.info=false"
)

from . import __version__
from .config import Config, read
from .desktop import APP_ID, application_icon
from .process_security import disable_dumping

_PORTAL_TIMEOUT_MS = 500


def arguments():
    parser = argparse.ArgumentParser(prog="matty-plasma", description="Native Mattermost client for Plasma")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--bigscreen", action="store_true", help="Full-screen remote control layout")
    group.add_argument("--desktop", action="store_true", help="Desktop layout")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--autostart", action="store_true", help="Restore opted-in sessions minimized at login"
    )
    mode.add_argument("--share-text", metavar="TEXT", help="Review shared text before adding to a draft")
    mode.add_argument("--push", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument(
        "--share", metavar="FILE", nargs="+", help="Review local files before uploading to a chat draft"
    )
    mode.add_argument(
        "--template",
        action="store_true",
        help="Offline editor, ignores personal settings and never accesses the wallet",
    )
    mode.add_argument("--demo", action="store_true", help="Open a local sample workspace")
    mode.add_argument(
        "--live-timing", action="store_true", help="Print local live playback counters every ten seconds"
    )
    mode.add_argument(
        "--check-encoding",
        type=Path,
        metavar="FILE",
        help="Verify confined GPU upload compression locally. Discard the result without sending it.",
    )
    mode.add_argument(
        "--self-test-selinux",
        action="store_true",
        help="Test the installed RPM in its enforcing SELinux domain with an isolated, offline profile",
    )
    parser.add_argument(
        "--defaults", metavar="PATH", help="Load a public configuration over system defaults"
    )
    parser.add_argument(
        "--validate-config", metavar="PATH", type=Path, help="Check a defaults file offline and exit"
    )
    parser.add_argument("--version", action="version", version=f"Matty Plasma {__version__}")
    args = parser.parse_args()
    if args.check_encoding and (args.desktop or args.bigscreen or args.defaults or args.validate_config):
        parser.error("Use --check-encoding FILE by itself.")
    if args.autostart and sys.argv[1:] != ["--autostart"]:
        parser.error("Use --autostart by itself.")
    if args.push and len(sys.argv) != 2:
        parser.error("Use --push only with the desktop notification service.")
    if (args.share or args.share_text is not None) and (args.validate_config or args.defaults):
        parser.error("Do not combine a share with a defaults file.")
    if args.self_test_selinux and (args.desktop or args.bigscreen or args.defaults or args.validate_config):
        parser.error("run --self-test-selinux by itself")
    return args


def main():
    args = arguments()
    if args.autostart:
        # Exit before initializing Qt, the wallet or a network stack unless
        # this user opted in and has previously authenticated sessions.
        config = Config()
        if not config.settings["startMinimized"] or not config.resume_sites:
            return 0
        return _window(_application(), config, "", minimized=True)
    if args.push:
        disable_dumping()
        from .push import receive

        return receive()
    if args.check_encoding:
        disable_dumping()
        from .encoding_check import check_encoding

        return check_encoding(args.check_encoding)
    if args.self_test_selinux:
        from .selinux_smoke import run

        return run(_application, _window)
    if args.validate_config:
        disable_dumping()
        try:
            cfg = read(args.validate_config)
            print(f"Valid configuration with {len(cfg['servers'])} server(s).")
            return 0
        except (OSError, ValueError) as e:
            print(e, file=sys.stderr)
            return 1
    if args.defaults and not Path(args.defaults).is_file():
        print("Defaults file not found.", file=sys.stderr)
        return 1

    app = _application()
    if args.live_timing:
        app.setProperty("mattyLiveTiming", True)
    mode = "Bigscreen" if args.bigscreen else "Desktop" if args.desktop else ""
    return _window(
        app,
        Config(args.defaults, args.template),
        mode,
        demo=args.demo,
        share_files=args.share,
        share_text=args.share_text,
    )


def _application():
    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication

    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    portal_deadline = _start_desktop_portal()
    # argv[0] supplies the X11 instance, which otherwise comes out as __main__.py.
    app = QApplication([APP_ID])
    if not QIcon.themeName():
        QIcon.setThemeName("breeze")
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName("Matty")
    app.setOrganizationDomain("villa.ceo")
    app.setDesktopFileName(APP_ID)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(application_icon())
    if "QT_QUICK_CONTROLS_STYLE" not in os.environ:
        QQuickStyle.setStyle(
            "org.kde.desktop" if Path("/usr/lib64/qt6/qml/org/kde/desktop/qmldir").exists() else "Fusion"
        )
    protect_session(app, portal_deadline)
    return app


def _start_desktop_portal():
    # Qt 6.12 registers both at startup and when the portal acquires its bus
    # name. Until the first reply arrives those two triggers can race. Ask
    # the bus to activate the service before Qt installs its name watcher.
    # Only Qt should ever call Registry.Register on this connection.
    env = os.environ
    if (
        not env.get("DBUS_SESSION_BUS_ADDRESS")
        or not (env.get("XDG_CURRENT_DESKTOP") or env.get("KDE_FULL_SESSION"))
        or not (env.get("WAYLAND_DISPLAY") or env.get("DISPLAY"))
        or env.get("QT_QPA_PLATFORM", "").split(":")[0] not in ("", "xcb", "wayland", "wayland-egl")
        or env.get("QT_NO_XDG_DESKTOP_PORTAL", "") not in ("", "0")
    ):
        return None

    from PySide6.QtCore import QDeadlineTimer, Qt
    from PySide6.QtDBus import QDBusConnection

    deadline = QDeadlineTimer(_PORTAL_TIMEOUT_MS, Qt.PreciseTimer)
    bus = QDBusConnection.sessionBus().interface()
    if bus is not None:
        previous = bus.timeout()
        try:
            # Reserve some of the original wait budget for Qt's own reply.
            bus.setTimeout(350)
            bus.startService("org.freedesktop.portal.Desktop")
        finally:
            bus.setTimeout(previous)
    return deadline


def protect_session(app, portal_deadline=None):
    # The portal checks /proc/<pid>/root. Finish startup registration before
    # PR_SET_DUMPABLE changes its ownership, always before loading user data.
    try:
        if app.platformName() in ("wayland", "xcb") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            _wait_for_portal(app, portal_deadline)
    finally:
        disable_dumping()


def _wait_for_portal(app, deadline):
    from PySide6.QtCore import QEvent, QEventLoop, Qt, QTimer
    from PySide6.QtDBus import QDBusPendingCallWatcher

    # Qt 6.12 QDesktopUnixServices queues Registry.Register on qGuiApp and
    # parents its watcher directly to that app. A separate Peer.Ping can
    # reply first, and a second Register on the same connection is invalid.
    app.sendPostedEvents(app, QEvent.Type.MetaCall)
    pending = [
        watcher
        for watcher in app.findChildren(QDBusPendingCallWatcher, options=Qt.FindDirectChildrenOnly)
        if not watcher.isFinished()
    ]
    timeout = _PORTAL_TIMEOUT_MS if deadline is None else deadline.remainingTime()
    if not pending or timeout <= 0:
        return

    # No Matty requests exist yet. Bound all startup watchers together, even
    # if a session bus or portal disappears without completing a pending call.
    loop = QEventLoop()
    remaining = len(pending)

    def finished():
        nonlocal remaining
        remaining -= 1
        if not remaining:
            loop.quit()

    for watcher in pending:
        watcher.finished.connect(finished)
    timer = QTimer(singleShot=True, interval=timeout, timerType=Qt.PreciseTimer)
    timer.timeout.connect(loop.quit)
    timer.start()
    loop.exec(QEventLoop.ExcludeUserInputEvents)


def _show_window(win, bigscreen, wayland, token=""):
    from PySide6.QtGui import QWindow

    if win.property("quitting"):
        return
    if win.property("startMinimized"):
        win.setProperty("startMinimized", False)
    if bigscreen:
        # Without a launcher token, Wayland may consider the background TV
        # surface already fullscreen. Remap it only if no media is playing in it.
        if (
            wayland
            and not token
            and win.isVisible()
            and win.isExposed()
            and not win.isActive()
            and not win.property("windowAudioActive")
        ):
            win.hide()
        if not win.isVisible() or win.visibility() != QWindow.Visibility.FullScreen or not win.isExposed():
            win.showFullScreen()
    elif win.visibility() == QWindow.Visibility.Minimized or not win.isVisible():
        win.showNormal()
    else:
        win.show()
    if not wayland:
        win.raise_()
    if wayland and token:
        # Qt's xdg-shell plugin consumes this single-use token in requestActivate.
        # Set it just for that call, never for a browser process.
        os.environ["XDG_ACTIVATION_TOKEN"] = token
        try:
            win.requestActivate()
        finally:
            os.environ.pop("XDG_ACTIVATION_TOKEN", None)
    else:
        win.requestActivate()


def _window(app, cfg, mode, *, demo=False, probe=None, share_files=None, share_text=None, minimized=False):
    from time import monotonic

    from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QThreadPool, QTimer, QUrl
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtWidgets import QMenu, QSystemTrayIcon

    from .audio_routes import AudioRoutes
    from .background import Background
    from .burn_in import BurnIn
    from .client import Client
    from .composer import EmojiEditor
    from .connectivity import Connectivity
    from .dictation import Dictation
    from .extras import Extras
    from .instance import bound_shutdown, claim, reclaim
    from .keypad import Keypad, translated
    from .lock_controls import CallControls
    from .media import Media
    from .microphones import Microphones
    from .mumble import Mumble
    from .network import Transport
    from .offline import keep_interface_offline
    from .plugin import Plugin
    from .push import Push
    from .routing import PanelVoice
    from .share import Share
    from .tv_pointer import TvPointer
    from .ui_sounds import UiSounds
    from .verification import BuildCheck
    from .voice import Voice

    share = Share()
    if probe is None:
        try:
            primary = claim(cfg.path.parent)
        except OSError:
            print("Cannot lock Matty's private settings directory.", file=sys.stderr)
            return 1
        if demo or cfg.template:
            # Offline modes never send activation or share data into a live session.
            if not primary:
                print("Quit Matty before opening an offline workspace.", file=sys.stderr)
                return 1
        else:
            started = monotonic()
            status = share.start(
                share_files,
                share_text,
                background=minimized,
                primary=primary,
                recover=lambda: reclaim(cfg.path.parent, started),
            )
            if status is not None:
                return status
        app.aboutToQuit.connect(bound_shutdown)
    root = Path(__file__).resolve().parent
    api = Transport(cfg.template or probe is not None)
    plugin = Plugin(api)
    extras = Extras(api)
    voice = Voice(api)
    plugin.voice = voice
    client = Client(cfg, api, plugin, voice, extras, mode)
    push = Push(cfg, client, inactive=demo or probe is not None)
    plugin.notice.connect(client.feedback)
    media = Media(client)
    editor = EmojiEditor(media)
    keypad = Keypad()
    dictation = Dictation(client)
    dictation.notice.connect(client.feedback)
    client.sessionEnded.connect(dictation.cancel)
    mumble = Mumble(api, voice)
    mumble.notice.connect(client.feedback)
    routing = PanelVoice(client, mumble)
    client.routing = routing
    microphones = Microphones(client, routing, dictation)
    routes = AudioRoutes(client, routing, inactive=demo or probe is not None)
    controls = CallControls(client, routing, inactive=demo or probe is not None)
    routing.changed.connect(client._schedule_trim)
    keep_interface_offline()
    engine = QQmlApplicationEngine()
    cues = UiSounds(engine)
    # The push-to-talk key has to reach a call from behind the rest screen.
    burn_in = BurnIn(engine, passes=lambda key: key == Qt.Key_F8 and mumble.holdMode)
    engine.addImageProvider("matty-preview", media.previewProvider())
    client.show_pictures(media.previews)
    for name, obj in dict(
        client=client,
        share=share,
        pushService=push,
        buildCheck=BuildCheck(engine),
        plugin=plugin,
        extras=extras,
        voice=voice,
        media=media,
        mumble=mumble,
        routing=routing,
        audioRoutes=routes,
        callControls=controls,
        emojiEditor=editor,
        remotePad=keypad,
        dictation=dictation,
        microphones=microphones,
        navigationCues=cues,
        burnIn=burn_in,
    ).items():
        engine.rootContext().setContextProperty(name, obj)

    def bind_panel():
        context = engine.rootContext()
        context.setContextProperty("plugin", client.plugin)
        context.setContextProperty("voice", client.voice)

    client.panelChanged.connect(bind_panel)
    # The first frame must already cover the workspace. Calling restore()
    # before presentation can block mapping the window on the desktop wallet.
    launching = not (minimized or cfg.template or share_files or share_text) and (
        probe is None or demo or bool(cfg.resume_sites)
    )
    engine.setInitialProperties({"startMinimized": minimized, "launching": launching})
    engine.load(QUrl.fromLocalFile(str(root / "qml/Main.qml")))
    if not engine.rootObjects():
        return 1
    win = client.window = engine.rootObjects()[0]
    if not isinstance(win, QQuickWindow):
        raise RuntimeError("Matty requires a Qt Quick window.")
    win.setIcon(app.windowIcon())
    win.activeChanged.connect(lambda: mumble.hold(False) if not win.isActive() else None)
    tray = QSystemTrayIcon(app.windowIcon(), app)
    tray.setToolTip("Matty")
    menu = QMenu()

    # Do not remap a Qt Quick scene in a D-Bus slot, player callback or
    # nested event loop during shutdown. Coalesce requests on the GUI thread.
    activation = QTimer(win, singleShot=True, interval=0)
    pending_token = ""

    def show(*_, token=""):
        nonlocal pending_token
        if not win.property("quitting"):
            pending_token = token or pending_token
            activation.start()

    def activate():
        nonlocal pending_token
        token, pending_token = pending_token, ""
        burn_in.wake()
        _show_window(win, client.bigscreen, app.platformName().startswith("wayland"), token)

    def first_frame():
        # Bigscreen dismisses its launcher overlay on focus loss. Wait for
        # presentation rather than hiding a surface that hasn't yet mapped.
        if (
            not win.property("quitting")
            and win.isVisible()
            and win.visibility() == QQuickWindow.Visibility.FullScreen
            and not win.isActive()
            and not activation.isActive()
        ):
            win.requestActivate()

    def closing():
        win.setProperty("quitting", True)

    def retire_window():
        # A Tasks close is final before Qt emits aboutToQuit. Refuse late
        # launch and delivery requests now, without synchronously calling
        # the bus from inside a window close or activation event.
        if win.property("quitting"):
            activation.stop()
            share.retire()
            push.retire()
            dictation.cancel()
            client.begin_shutdown()

    win.quittingChanged.connect(retire_window)
    activation.timeout.connect(activate)
    if probe is None:
        app.aboutToQuit.connect(closing)
        if client.bigscreen and not minimized:
            once = Qt.ConnectionType(Qt.QueuedConnection.value | Qt.SingleShotConnection.value)
            win.frameSwapped.connect(first_frame, once)
    client.twitch.returnRequested.connect(show)
    share.bind(client, show)
    menu.addAction("Show Matty", show)
    background = Background(client, routing, win, menu, inactive=demo or probe is not None)
    connectivity = Connectivity(client, routing, inactive=demo or probe is not None)

    def quit_matty():
        win.setProperty("quitting", True)
        app.quit()

    menu.addAction("Quit Matty", quit_matty)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: show() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
    )

    def sync():
        if win.property("quitting"):
            return
        count = len(client.unreadRows)
        tooltip = f"Matty · {count} unread chat{'s' if count != 1 else ''}" if count else "Matty"
        if client.unreadMentions:
            tooltip += f" · @ {client.unreadMentions}"
        tray.setToolTip(tooltip)
        tray.setVisible(
            bool(client.accounts) and not client.isDemo and QSystemTrayIcon.isSystemTrayAvailable()
        )
        win.setProperty(
            "canHide", not client.bigscreen and tray.isVisible() and client.settings["stayOpen"]
        )

    client.changed.connect(sync)
    client.prefs.connect(sync)
    client.accountChanged.connect(sync)
    client.unreadChanged.connect(sync)

    timeline = win.findChild(QObject, "timeline")

    class Remote(QObject):
        post_down = False
        right_down = False

        def __init__(self):
            super().__init__()
            self.right_hold = QTimer(self, singleShot=True, interval=520)
            self.right_hold.timeout.connect(self.tools)

        def tools(self):
            if self.right_down and timeline.hasActiveFocus() and win.isActive():
                win.tvKey("info", False)

        def timeline_right(self, pressed, event):
            # Only defer Right on the message list. T9 acceptance, cursor
            # movement, gallery seek and ordinary focus moves stay immediate.
            if event.isAutoRepeat():
                return self.right_down
            if pressed:
                self.right_down = bool(
                    timeline is not None
                    and timeline.hasActiveFocus()
                    and event.modifiers() == Qt.NoModifier
                    and win.property("controller") != "Keyboard"
                )
                if self.right_down:
                    self.right_hold.start()
                return self.right_down
            if not self.right_down:
                return False
            self.right_down = False
            if self.right_hold.isActive():
                self.right_hold.stop()
                if timeline.hasActiveFocus() and win.isActive():
                    win.tvKey("write", False)
            return True

        def eventFilter(self, target, event):
            if target is win and event.type() == QEvent.KeyPress and win.property("launching"):
                if translated(event) in (Qt.Key_Escape, Qt.Key_Back):
                    if not event.isAutoRepeat():
                        win.finishLaunch()
                    return True
                # Do not let the first OK select something behind the logo.
                if not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
                    return True
            if self.right_down and (
                event.type() == QEvent.WindowDeactivate
                or (event.type() == QEvent.KeyPress and event.key() != Qt.Key_Right)
            ):
                self.right_hold.stop()
                self.right_down = False
            if (
                target is win
                and mumble.holdMode
                and event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease)
                and event.key() == Qt.Key_F8
            ):
                if not event.isAutoRepeat():
                    mumble.hold(event.type() == QEvent.Type.KeyPress and win.isActive())
                return True
            if target is win and keypad.dictation(win, event):
                return True
            if (
                not client.bigscreen
                or target is not win
                or event.type() not in (QEvent.KeyPress, QEvent.KeyRelease)
            ):
                return False
            pressed = event.type() == QEvent.KeyPress
            if pressed and client.settings["navigationSounds"]:
                win.navigationKey(int(translated(event)), event.isAutoRepeat())
            if event.key() == Qt.Key_Right and self.timeline_right(pressed, event):
                return True
            # Keep both edges of XF86OK before the keypad maps it to a
            # press-only Return. A hold can move focus into a menu before
            # key-up. Never let those repeats activate the first action.
            if translated(event) in (Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter):
                if self.post_down and (event.isAutoRepeat() or not pressed):
                    if not event.isAutoRepeat():
                        self.post_down = False
                        timeline.postOk(False)
                    return True
                if pressed and not event.isAutoRepeat():
                    self.post_down = False
                if (
                    pressed
                    and timeline is not None
                    and timeline.property("okTarget")
                    and not (
                        event.modifiers()
                        & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier | Qt.ShiftModifier)
                    )
                ):
                    if not event.isAutoRepeat():
                        self.post_down = True
                        timeline.postOk(True)
                    return True
            if not pressed:
                return False
            if keypad.filter(win, event):
                return True
            key = event.key()
            # OK can arrive as either Select or Enter. In chat the keyboard
            # is an explicit action, separate from accepting a word or sending.
            item = win.activeFocusItem()
            enter = key in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() == Qt.NoModifier
            if item and item.objectName() == "composer":
                if key == Qt.Key_Select or (enter and not item.property("length")):
                    return True
            if (
                item
                and item.property("cursorPosition") is not None
                and (key in (Qt.Key_Select, Qt.Key_Menu) or (enter and not item.property("length")))
                and not (
                    item.property("nativeKeys") or item.property("handlesDpad") or item.property("readOnly")
                )
            ):
                if not event.isAutoRepeat():
                    client.tvKeyboard.emit(item)
                return True
            if key not in (
                Qt.Key_Up,
                Qt.Key_Down,
                Qt.Key_Left,
                Qt.Key_Right,
                Qt.Key_Select,
                Qt.Key_Enter,
                Qt.Key_Return,
            ):
                return False
            if not item or item.property("nativeKeys") or item.property("handlesDpad"):
                return False
            name = item.metaObject().className()
            if "MenuItem" in name or (
                any(k in name for k in ("ComboBox", "SpinBox", "Slider"))
                and key not in (Qt.Key_Up, Qt.Key_Down)
            ):
                return False
            text = item.property("cursorPosition") is not None
            if key in (Qt.Key_Select, Qt.Key_Enter, Qt.Key_Return):
                if text or "Bigscreen" in name:
                    return False
                if hasattr(item, "click"):
                    item.click()
                    return True
                return False
            if text and key in (Qt.Key_Left, Qt.Key_Right):
                return False
            # Explicit neighbours are useful at column boundaries. Otherwise walk
            # the tool kit's focus chain, which also respects modal popups.
            prop = {
                Qt.Key_Up: "tvUp",
                Qt.Key_Down: "tvDown",
                Qt.Key_Left: "tvLeft",
                Qt.Key_Right: "tvRight",
            }[key]
            dest = item.property(prop)
            if not dest:
                dest = item.nextItemInFocusChain(key in (Qt.Key_Down, Qt.Key_Right))
            if dest:
                dest.forceActiveFocus(Qt.FocusReason.TabFocusReason)
                return True
            return False

    remote = Remote()
    win.installEventFilter(remote)
    pointer = TvPointer(win)
    burn_in.watch(win)
    if demo or (not cfg.template and probe is None):
        start = QTimer(win, singleShot=True)
        start.timeout.connect(client.demo if demo else client.restore)
        if launching and probe is None:
            # One surface, including on Wayland. Fall back if the compositor
            # never presents a frame (e.g. launch on a hidden desktop).
            start.start(300)

            def presented():
                if start.isActive():
                    start.start(0)

            once = Qt.ConnectionType(Qt.QueuedConnection.value | Qt.SingleShotConnection.value)
            win.frameSwapped.connect(presented, once)
        else:
            start.start(0)
    try:
        if probe is not None:
            probe(win, client)
            return 0
        return app.exec()
    finally:
        # Stop accepting activations and prevent late state changes from
        # resurrecting the tray, device monitor or panel while Qt tears down.
        closing()
        win.quittingChanged.disconnect(retire_window)
        if probe is None:
            app.aboutToQuit.disconnect(closing)
        for signal in (client.changed, client.prefs, client.accountChanged, client.unreadChanged):
            signal.disconnect(sync)
        client.panelChanged.disconnect(bind_panel)
        burn_in.close()
        win.removeEventFilter(pointer)
        win.removeEventFilter(remote)
        client.twitch.returnRequested.disconnect(show)
        tray.hide()
        tray.setContextMenu(None)
        share.close()
        connectivity.close()
        background.close()
        routes.inactive = True
        routes.watch(False)
        controls.inactive = True
        dictation.close()
        microphones.close()
        controls.close()
        push.close()
        mumble.leave()
        client.twitch.stop()
        cues.stop()
        media.detachPlayback()
        # Stop players while QML still owns their sinks. Suppress the normal
        # account-switch UI refresh, which could start new thumbnail jobs.
        win.hide()
        client.shutdown()
        media.clear()
        media.writer.clear()
        media.writer.waitForDone(1500)
        QThreadPool.globalInstance().waitForDone(2000)
        win.releaseResources()
        tray.deleteLater()
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        if probe is None:
            # Qt 6.12 queues part of PipeWire stream disposal on a multimedia
            # object after device loss. Finish that work before QApplication
            # goes away, without running another input, timer or socket loop.
            QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


if __name__ == "__main__":
    sys.exit(main())
