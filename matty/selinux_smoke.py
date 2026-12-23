"""Offline smoke test run by the packaged Matty entry point, under its own domain."""

import os
import sys
import tempfile
from pathlib import Path

from .config import DEFAULTS, Config, validate
from .storage import History
from .wallet import check_helper


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _check_domain():
    _require(os.getuid() and os.geteuid(), "Run this test as an ordinary desktop user.")
    context = Path("/proc/self/attr/current").read_text().rstrip("\0\n").split(":")
    _require(
        len(context) >= 3 and context[2] == "matty_plasma_t",
        "Expected matty_plasma_t. Check the installed RPM, launcher label and domain transition.",
    )
    _require(Path("/sys/fs/selinux/enforce").read_text().strip() == "1", "SELinux must be enforcing.")
    print("SELinux enforcing, process type matty_plasma_t, PID", os.getpid(), flush=True)


def _isolate(home):
    # The GUI test is a dedicated process. Redirect user state before importing Qt.
    runtime = home / "run"
    runtime.mkdir(mode=0o700)
    platform = os.environ.get("QT_QPA_PLATFORM")
    if platform == "wayland":
        # Carry over only the compositor socket, not the desktop's other runtime services.
        socket = Path(os.environ.get("WAYLAND_DISPLAY", "wayland-0"))
        if not socket.is_absolute():
            base = os.environ.get("XDG_RUNTIME_DIR", "")
            _require(os.path.isabs(base), "Wayland needs an absolute XDG_RUNTIME_DIR.")
            socket = Path(base) / socket
        os.environ["WAYLAND_DISPLAY"] = str(socket)
    elif platform != "xcb":
        os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
    # The RPM launcher has already derived GST_REGISTRY from the real cache root.
    registry = str(home / ".cache/matty-plasma/registry.bin")
    os.environ.update(
        HOME=str(home),
        TMPDIR=str(home),
        XDG_RUNTIME_DIR=str(runtime),
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_CACHE_HOME=str(home / ".cache"),
        MESA_SHADER_CACHE_DIR=str(home / ".cache/matty-plasma"),
        XDG_DATA_HOME=str(home / ".local/share"),
        XDG_STATE_HOME=str(home / ".local/state"),
        GST_REGISTRY=registry,
        GST_REGISTRY_1_0=registry,
        DBUS_SESSION_BUS_ADDRESS=f"unix:path={runtime}/no-session-bus",
    )


def _template(win, client):
    from PySide6.QtCore import QObject, QUrl

    _require(client.template and client.api.offline, "Template editor is not offline.")
    for name, value in (
        ("address", "https://chat.example.invalid"),
        ("serverName", "Offline test"),
        ("voiceAddress", "voice.example.invalid:64738"),
    ):
        win.findChild(QObject, name).setProperty("text", value)
    win.findChild(QObject, "useDirectVoice").setProperty("checked", True)
    win.findChild(QObject, "mainActionButton").click()
    client.setting("allowWebRTC", False)
    client.setting("sendTyping", False)
    client.setting("normalizeMedia", False)
    client.setting("tvKeypad", "Predictive")
    client.setting("doubleTapReaction", "rocket")
    client.pinReaction(False, 1, "wave")
    client.setting("disposableLinks", True)
    client.setting("qubesYouTube", "@dispvm:test-video")
    client.setting("qubesDocuments", "test-viewer")
    client.setting("showThreadReplies", False)
    client.setting("remember", False)
    _require(not client.signedIn and not client.config.path.exists(), "Template changed personal state.")
    export = Path.home() / "defaults.json"
    client.configFile(QUrl.fromLocalFile(str(export)), True)
    cfg = Config(export)
    _require(
        cfg.default == "https://chat.example.invalid"
        and cfg.servers[0].get("mumble") == "voice.example.invalid:64738"
        and cfg.settings["disposableLinks"]
        and cfg.settings["qubesYouTube"] == "@dispvm:test-video"
        and cfg.settings["qubesDocuments"] == "test-viewer"
        and not cfg.settings["showThreadReplies"]
        and cfg.settings["doubleTapReaction"] == "rocket"
        and cfg.settings["quickReactions"] == ["", "wave"]
        and not any(
            cfg.settings[k]
            for k in ("allowWebRTC", "remember", "autoConnect", "sendTyping", "normalizeMedia")
        ),
        "Offline template export or import failed.",
    )
    cfg.save()
    _require(Config().default == cfg.default, "Could not reload isolated settings.")
    history = History(cfg.default, "test", os.urandom(32).hex())
    posts = [{"user_id": "test", "message": "offline", "create_at": 1, "file_ids": ["photo"]}]
    history.put("sample", posts, {})
    _require(history.get("sample").get("posts") == posts, "Encrypted cache round trip failed.")
    key = "files/photo/preview"
    history.put_media("sample", key, b"private picture")
    _require(history.get_media("sample", key) == b"private picture", "Encrypted media round trip failed.")
    History.wipe(cfg.default)
    _require(not history.get_media("sample", key), "Media remained after cache wipe.")


def _remote(win):
    from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtQuick import QQuickItem
    from PySide6.QtTest import QTest

    _require(win.property("tvLanding"), "TV home did not load.")
    QTest.keyClick(win, Qt.Key_Select)
    QTest.qWait(170)
    _require(not win.property("tvLanding"), "OK did not open the conversation.")
    # A virtual Wayland output can stop issuing frame callbacks when the
    # test window becomes unexposed. Render the newly visible chat before
    # sending input to its delegates, even when running without a screen.
    _require(not win.grabWindow().isNull(), "The TV conversation did not render.")
    QTest.qWait(120)
    timeline = win.findChild(QObject, "timeline")
    _require(
        timeline
        and timeline.property("height") > 0
        and timeline.property("currentIndex") == timeline.property("count") - 1,
        "The TV timeline did not select the newest message.",
    )
    composer = win.findChild(QObject, "composer")
    for digit in "4663":
        QTest.keyClick(win, Qt.Key(ord(digit)))
    _require(composer.property("text") == "good", "TV predictive input failed.")
    QCoreApplication.sendEvent(
        win, QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, 530, 0x1008120A, 0)
    )
    _require(composer.property("text") == "home", "Remote star did not change the suggestion.")
    QTest.keyClick(win, Qt.Key_Right)
    QTest.keyClick(win, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClick(win, Qt.Key_Backspace)
    QTest.keyClick(win, Qt.Key_Return)
    QTest.keyClick(win, Qt.Key_Select)
    _require(
        composer.hasActiveFocus()
        and not composer.flags() & QQuickItem.Flag.ItemAcceptsInputMethod
        and not win.findChild(QObject, "tvKeyboard").property("visible"),
        "OK unexpectedly opened a keyboard in the TV composer.",
    )
    QTest.keyClick(win, Qt.Key_Escape)
    QTest.qWait(120)
    _require(not composer.property("text") and timeline.hasActiveFocus(), "TV keypad lost focus.")
    print("PASS HP MCE number pad, offline prediction, star and Back")
    # Single OK defers the action until a second tap can be ruled out.
    # Moving down before the menu opens cancels the gesture on purpose.
    actions = win.findChild(QObject, "messageActions")
    QTest.keyClick(win, Qt.Key_Select)
    for _ in range(60):
        if actions.property("opened"):
            break
        QTest.qWait(25)
    _require(actions.property("opened"), "OK did not open the TV post actions.")
    for key in (Qt.Key_Down, Qt.Key_Select):
        QTest.keyClick(win, key)
        QTest.qWait(250)
    _require(
        win.activeFocusItem() and win.activeFocusItem().objectName() == "quickReaction0",
        "The TV reaction bar did not receive focus.",
    )
    QTest.keyClick(win, Qt.Key_Back)
    QTest.qWait(250)
    QTest.keyClick(win, Qt.Key_Left)
    # The hidden guide defers delegate creation until its first layout.
    # As for chat, a headless Wayland output can withhold the next frame.
    _require(not win.grabWindow().isNull(), "The TV channel guide did not render.")
    QTest.qWait(120)
    _require(
        win.activeFocusItem() and win.activeFocusItem().objectName() == "channel-lounge",
        "The TV channel guide did not focus the active conversation.",
    )
    # Cross into the shortcuts column, then navigate it vertically.
    QTest.keyClick(win, Qt.Key_Left)
    QTest.qWait(120)
    _require(
        win.activeFocusItem() and win.activeFocusItem().objectName() == "sidebarSearch",
        "Left from the channel list did not select Search.",
    )
    for key in (Qt.Key_Down, Qt.Key_Down, Qt.Key_Down, Qt.Key_Down, Qt.Key_Select):
        QTest.keyClick(win, key)
        QTest.qWait(100)
    _require(win.property("showingPlugin"), "D-pad and Select did not open the Matty panel.")
    QTest.keyClick(win, Qt.Key_Back)
    QTest.qWait(300)
    _require(not win.property("showingPlugin"), "Back did not close the Matty panel.")
    QTest.keyClick(win, Qt.Key_Down)
    QCoreApplication.postEvent(
        win, QKeyEvent(QEvent.KeyPress, Qt.Key_unknown, Qt.NoModifier, 360, 0x10081160, 0)
    )
    QTest.qWait(200)


def _video():
    """Exercise the same YUV conversion used by posters and software playback."""
    from PySide6.QtCore import QSize
    from PySide6.QtMultimedia import QVideoFrame, QVideoFrameFormat

    size = QSize(320, 180)
    frame = QVideoFrame(QVideoFrameFormat(size, QVideoFrameFormat.PixelFormat.Format_YUV420P))
    _require(frame.map(QVideoFrame.MapMode.WriteOnly), "Could not map the test video frame.")
    try:
        for i in range(frame.planeCount()):
            frame.bits(i)[:] = bytes([128]) * frame.mappedBytes(i)
    finally:
        frame.unmap()
    image = frame.toImage()
    _require(image.size() == size and 90 < image.pixelColor(4, 4).green() < 165, "Video conversion failed.")


def _film():
    """Play two seconds of plain gray through the separate process, up to its end."""
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtMultimedia import QVideoSink

    from .decoder import sealed
    from .film import Film

    film, sink, loop = Film(), QVideoSink(), QEventLoop()
    film.videoSink = sink
    shown, problems = [], []
    sink.videoFrameChanged.connect(lambda frame: shown.append(frame.size().toTuple()))
    film.failed.connect(problems.append)
    film.failed.connect(loop.quit)
    film.finished.connect(loop.quit)
    QTimer.singleShot(60000, loop.quit)
    fd = sealed(b"YUV4MPEG2 W64 H48 F10:1 Ip A1:1 C420\n" + (b"FRAME\n" + bytes([128]) * 4608) * 20)
    try:
        film.open(fd)
        film.play()
        loop.exec()
        _require(film.ended and (64, 48) in shown and not problems, "The video helper did not play.")
    finally:
        os.close(fd)
        film.close()


def _helpers():
    """Pictures and live streams must work through their own domains, and the session bus must not."""
    import socket
    from threading import Event

    from . import decoder
    from .live import LivePeer

    icon = Path("/usr/share/icons/hicolor/64x64/apps/ceo.villa.MattyPlasma.png").read_bytes()
    image = decoder.pictures.picture(icon, (32, 32))
    _require((image.width(), image.height()) == (32, 32), "The picture helper did not answer.")
    answered = Event()
    heard = []

    def event(*message):
        heard.append(message)
        answered.set()

    peer = LivePeer(event, lambda _: None)
    try:
        answered.wait(30)
    finally:
        peer.close()
    _require(heard and heard[0][0] == "offer", "The live video helper did not prepare an offer.")
    _film()
    with socket.socket(socket.AF_UNIX) as bus:
        try:
            bus.connect(f"/run/user/{os.getuid()}/bus")
        except OSError:
            pass
        else:
            raise RuntimeError("Matty can still reach the whole session bus.")
    print("PASS picture, video and live video helpers, session bus refused", flush=True)


def _names(address):
    """A normal start claims these on the filtered bus. The test windows have no bus and cannot tell."""
    from gi.repository import Gio, GLib

    from .push_bus import SERVICE as PUSH
    from .share import SERVICE as SHARE

    flags = Gio.DBusConnectionFlags
    name = "org.freedesktop.DBus"
    try:
        bus = Gio.DBusConnection.new_for_address_sync(
            address, flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION, None, None
        )
        for service in (SHARE, PUSH):
            # Do not wait in line. A running Matty may keep its names.
            args = GLib.Variant("(su)", (service, 4))
            answer = bus.call_sync(
                name, "/org/freedesktop/DBus", name, "RequestName", args, None, Gio.DBusCallFlags.NONE, 5000
            ).unpack()[0]
            _require(answer in (1, 3), f"The session bus filter refuses {service}.")
    except GLib.Error as exc:
        raise RuntimeError(f"The session bus filter refuses a normal start: {exc.message}") from None
    try:
        # A call, because it would also start a wallet that is not running yet.
        bus.call_sync(
            "org.freedesktop.secrets",
            "/",
            "org.freedesktop.DBus.Peer",
            "Ping",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            5000,
        )
    except GLib.Error as exc:
        refused = (Gio.DBusError.get_remote_error(exc) or "").rpartition(".")[2]
        _require(refused in ("ServiceUnknown", "NameHasNoOwner"), "No clear answer about the wallet.")
    else:
        raise RuntimeError("Matty can still reach the whole wallet.")
    bus.close_sync(None)
    print("PASS names on the filtered session bus", flush=True)


def _wallet():
    """Its helper must get an answer from the wallet. This opens no wallet and reads no entry."""
    try:
        state = check_helper()
    except (OSError, RuntimeError) as exc:
        raise RuntimeError(f"The wallet helper cannot reach the wallet: {exc}") from None
    if state == "ready":
        print("PASS wallet through its helper", flush=True)
    else:
        print("SKIP the wallet, which is not running in this login", flush=True)


def _probe(win, client):
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtTest import QTest

    win.setVisibility(QQuickWindow.Visibility.Windowed)
    win.resize(1280, 720)
    win.requestActivate()
    _require(QTest.qWaitForWindowExposed(win, 10000), "Window was not exposed.")
    QTest.qWait(350)
    _require(not win.grabWindow().isNull(), "Window did not render.")
    if client.template:
        return _template(win, client)
    _require(client.isDemo and client.api.offline and client.posts, "Offline demo did not load.")
    _require(client.bigscreen == (client.mode == "Bigscreen"), "Layout selection failed.")
    _video()
    if not client.bigscreen:
        # The isolated registry forces a first-use scanner pass. No peer,
        # socket or microphone is created by the factory checks.
        import wave
        from threading import Event

        from PySide6.QtGui import QImage

        from .outgoing import sanitize
        from .paste import encode_png
        from .recording_compression import compress_recording, memory_file
        from .voice_peer import load_gst

        source = QImage(24, 24, QImage.Format_RGB32)
        source.fill(0xFFFF0000)
        image = sanitize("sample.png", encode_png(source))[2]
        _require(QImage.fromData(image).size() == source.size(), "Photo cleaning failed.")

        # Exercise the actual confined ffprobe/ffmpeg path without a capture device.
        with memory_file() as recording:
            with wave.open(recording, "wb") as track:
                track.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
                track.writeframes(bytes(6 * 48000 * 4))
            result = compress_recording("silent.wav", recording, Event())
            _require(result and result[2].startswith(b"OggS"), "Local upload compression failed.")
        print("PASS local recording compression", flush=True)
        load_gst()
        _helpers()
        print("PASS software video conversion and GStreamer discovery", flush=True)
    if client.bigscreen:
        _remote(win)
        _require(client.channelId == "announcements", "Remote OK did not switch channels.")


def run(application, window):
    try:
        _check_domain()
        bus = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="matty-test-") as directory:
            _isolate(Path(directory))
            from .selfcheck import check_local, generate_manifest

            state, detail = check_local()
            _require(state in ("verified", "unsigned"), detail)
            if state == "unsigned":
                # Exercise the same directory and file reads before a signed release exists.
                generate_manifest(Path("/"))
            print(f"PASS Plasma payload ({state})", flush=True)
            if bus:
                _names(bus)
                _wallet()
            else:
                print("SKIP names on the session bus, which this login does not have", flush=True)
            app = application()
            app.setQuitOnLastWindowClosed(False)
            try:
                print("Qt platform", app.platformName(), flush=True)
                for mode in ("Template", "Desktop", "Bigscreen"):
                    template = mode == "Template"
                    cfg = Config(template=template)
                    if template:
                        cfg.load(validate({"settings": DEFAULTS}))
                    layout = "Desktop" if template else mode
                    status = window(app, cfg, layout, demo=not template, probe=_probe)
                    _require(status == 0, f"{mode} window failed to load.")
                    print("PASS", mode, flush=True)
            finally:
                app.shutdown()
        return 0
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        print("FAIL", exc, file=sys.stderr)
        return 1
