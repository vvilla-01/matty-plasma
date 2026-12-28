"""Private player UI loaded only in the RPM's confined Qt WebEngine helper."""

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWebEngineCore import (
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from shiboken6 import isValid

from .sso import PrivatePage
from .twitch import PLAYER
from .window_tie import upper

RESOURCE = QWebEngineUrlRequestInfo.ResourceType
TWITCH_HOSTS = ("twitch.tv", "twitchcdn.net", "ttvnw.net", "jtvnw.net")
BACK = (Qt.Key_Back, Qt.Key_Close, Qt.Key_Escape)


# Run only in the isolated application world of the Twitch subframe. No
# page data crosses into Python. Moving focus never confirms a warning.
_WATCH = r"""
action => {
    if (location.origin !== "https://player.twitch.tv") return false;
    const watch = el => {
        if (!el || !el.isConnected || el.matches(":disabled,[aria-disabled=true]")) return false;
        const id = (el.getAttribute("data-a-target") || "") + " " + (el.getAttribute("data-test-selector") || "");
        const text = (el.innerText || el.getAttribute("aria-label") || "").trim();
        if (!/start[-_]watching|(?:content|mature).*gate.*(?:confirm|accept|watch)/i.test(id)
                && !/^(?:start watching|watch now|continue watching|i understand|watch stream)$/i.test(text))
            return false;
        if (!el.checkVisibility({opacityProperty:true,visibilityProperty:true})) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0 &&
            el.contains(document.elementFromPoint(r.left + r.width/2, r.top + r.height/2));
    };
    const previous = globalThis.mattyWatch;
    if (previous) {
        const {el, outline, offset} = previous;
        globalThis.mattyWatch = undefined;
        el.style.outline = outline;
        el.style.outlineOffset = offset;
        if (action === "confirm" && document.activeElement === el && watch(el)) {
            el.click();
            return true;
        }
        el.blur();
    }
    if (action !== "focus") return false;
    const el = Array.from(document.querySelectorAll('button,[role="button"]')).find(watch);
    if (!el) return false;
    el.focus({preventScroll:true});
    if (document.activeElement !== el) return false;
    globalThis.mattyWatch = {el, outline:el.style.outline, offset:el.style.outlineOffset};
    el.style.setProperty("outline", "5px solid #88dbff", "important");
    el.style.setProperty("outline-offset", "3px", "important");
    return true;
}
"""


def allowed(url, page, kind):
    if kind == RESOURCE.ResourceTypeMainFrame:
        return url == page
    if kind == RESOURCE.ResourceTypeSubFrame:
        return (
            url.scheme() == "https"
            and url.host() == "player.twitch.tv"
            and not url.userInfo()
            and url.port(443) == 443
        )
    if url.scheme() == "data":
        return kind in (RESOURCE.ResourceTypeImage, RESOURCE.ResourceTypeFontResource)
    if url.scheme() == "blob":
        url = QUrl(url.path())
    return (
        url.scheme() in ("https", "wss")
        and url.port(443) == 443
        and not url.userInfo()
        and any(url.host() == domain or url.host().endswith("." + domain) for domain in TWITCH_HOSTS)
    )


class PlayerRequests(QWebEngineUrlRequestInterceptor):
    def __init__(self, page, parent):
        super().__init__(parent)
        self.page = page

    def interceptRequest(self, info):
        kind = info.resourceType()
        if kind == RESOURCE.ResourceTypeMainFrame and info.requestMethod() != b"GET":
            info.block(True)
        elif not allowed(info.requestUrl(), self.page, kind):
            info.block(True)


class PlayerPage(PrivatePage):
    def acceptNavigationRequest(self, url, kind, main):
        return allowed(
            url, self.target, RESOURCE.ResourceTypeMainFrame if main else RESOURCE.ResourceTypeSubFrame
        )


class TwitchWindow(QWidget):
    """Native controls stay outside Twitch's frame. Back puts the window away and the sound goes on.

    tell() reports to Matty, whose own window then shows the controls: "A" when
    this window was put away, "M" and "U" when its sound went off or on. Without
    it nothing leads back here, and Back ends the stream.

    below is the compositor's name for Matty's window. This one then floats over it, so
    that Matty can be used without covering the stream.
    """

    def __init__(self, url, tv, tell=None, below=""):
        super().__init__()
        self.tv, self.outside, self.tell = tv, False, tell
        self.below, self.tie = below, None
        self.setWindowTitle("Matty · Twitch")
        self.setMinimumSize(480, 370)
        self.resize(*((640, 410) if below else (1060, 670)))
        self.setStyleSheet(
            "QWidget {background: #090f1a; color: #eef4fa;}"
            "QPushButton {background: #22314a; border: 2px solid #22314a; border-radius: 9px; padding: 7px 12px;}"
            "QPushButton:focus, QPushButton:hover {background: #88dbff; border-color: white; color: #081522;}"
        )
        self.web = QWebEngineView(self)
        self.session = profile = QWebEngineProfile(self)
        self.guard = PlayerRequests(QUrl(url), profile)
        profile.setUrlRequestInterceptor(self.guard)
        page = PlayerPage(profile, self.web, autoplay=True)
        page.target = QUrl(url)
        self.web.setPage(page)
        page.setBackgroundColor(QColor("black"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.bar = QWidget()
        row = QHBoxLayout(self.bar)
        self.title = QLabel("Twitch · " + url.partition(PLAYER)[2].split(".", 1)[0])
        self.title.setMinimumWidth(0)
        row.addWidget(self.title, 1)
        self.buttons = []
        for label, slot in (
            ("Mute", self.mute),
            *([("Mini player", self.aside)] if tell else []),
            ("Open on Twitch", self.external),
            ("Close", self.close),
        ):
            button = QPushButton(label)
            button.clicked.connect(slot)
            row.addWidget(button)
            self.buttons.append(button)
        layout.addWidget(self.bar)
        layout.addWidget(self.web, 1)
        self.message = QLabel(
            "The player did not load. Reopen this stream for a new ticket or use Open on Twitch."
        )
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignCenter)
        self.message.hide()
        layout.addWidget(self.message, 1)
        self.index = 0
        self._selection = 0
        self.web.loadFinished.connect(self.loaded)
        self.web.setFocusPolicy(Qt.NoFocus if tv else Qt.StrongFocus)
        self.web.load(page.target)
        # Application-wide Python filters can encounter private Chromium
        # events. Limit remote decoding to the native controls and window.
        for control in (self, *self.buttons):
            control.installEventFilter(self)
        for key in BACK:
            QShortcut(QKeySequence(key), self, self.aside)
        QShortcut(QKeySequence(Qt.Key_MediaStop), self, self.close)
        if tv:
            self.setWindowState(Qt.WindowFullScreen)

    def page(self):
        return self.web.page()

    def loaded(self, ok):
        if not ok:
            self.web.hide()
            self.message.show()
            self.bar.show()
        if self.tv:
            for control in (self.web, self.web.focusProxy()):
                if control is not None:
                    control.installEventFilter(self)
            self.buttons[self.index].setFocus(Qt.TabFocusReason)

    def _watch(self, action):
        self._selection += 1
        selection = self._selection

        def finished(confirmed):
            if isValid(self) and self._selection == selection and action == "confirm" and not confirmed:
                self.bar.show()
                self.buttons[self.index].setFocus(Qt.TabFocusReason)

        for frame in self.page().mainFrame().children():
            if frame.isValid() and allowed(frame.url(), None, RESOURCE.ResourceTypeSubFrame):
                frame.runJavaScript(
                    f'({_WATCH})("{action}")',
                    QWebEngineScript.ScriptWorldId.ApplicationWorld.value,
                    finished,
                )
                return
        finished(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.tv:
            font = self.bar.font()
            font.setPixelSize(max(16, min(32, self.width() // 72)))
            # A window style sheet keeps children from inheriting a parent's font.
            for item in (self.title, *self.buttons):
                item.setFont(font)
            self.bar.layout().setContentsMargins(self.width() // 30, 12, self.width() // 30, 12)

    def _set_muted(self, muted):
        self.page().setAudioMuted(muted)
        self.buttons[0].setText("Unmute" if muted else "Mute")
        if self.tell:
            self.tell("M" if muted else "U")

    def mute(self):
        self._set_muted(not self.page().isAudioMuted())

    def unmute(self):
        self._set_muted(False)

    def aside(self):
        """Leave the stream without ending it."""
        if not self.tell:
            self.close()
        elif self.isVisible():
            self.hide()
            self.tell("A")

    def present(self):
        # Wayland lets a new window take the front, but not one that is already
        # open behind another. Hiding does not interrupt the page or its sound.
        # Above Matty it is in sight already, wherever the person has put it.
        if self.isVisible() and not self.isActiveWindow() and not self.floats():
            self.hide()
        self.show()
        self.raise_()
        self.activateWindow()

    def floats(self):
        return self.tie is not None and self.tie.holds()

    def showEvent(self, event):
        super().showEvent(event)
        if self.below:
            # Qt gives the window its surface after this event.
            QTimer.singleShot(0, self, self._float)

    def _float(self):
        if self.isVisible() and not self.floats():
            self._untie()
            self.tie = upper(self.windowHandle(), self.below)

    def hideEvent(self, event):
        # Hiding gives up the surface that was tied. The next one is tied again.
        self._untie()
        super().hideEvent(event)

    def _untie(self):
        tie, self.tie = self.tie, None
        if tie:
            tie.close()

    def protectOutput(self):
        self._set_muted(True)
        self.bar.show()
        if self.tv:
            self.index = 0
            self.buttons[0].setFocus(Qt.TabFocusReason)

    def external(self):
        self.outside = True
        self.close()

    def eventFilter(self, obj, event):
        if event.type() != QEvent.KeyPress:
            return False
        key = event.key()
        if key in BACK:
            self.aside()
        elif key == Qt.Key_MediaStop:
            self.close()
        elif key == Qt.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        elif not self.tv:
            return False
        elif key in (Qt.Key_Left, Qt.Key_Right):
            if not self.bar.isVisible():
                self._watch("clear")
            self.index = (self.index + (1 if key == Qt.Key_Right else -1)) % len(self.buttons)
            self.bar.show()
            self.buttons[self.index].setFocus(Qt.TabFocusReason)
        elif key in (Qt.Key_Select, Qt.Key_Enter, Qt.Key_Return) or event.nativeVirtualKey() == 0x10081160:
            if event.isAutoRepeat():
                return True
            if not self.bar.isVisible():
                self._watch("confirm")
            else:
                self.buttons[self.index].click()
        elif key in (Qt.Key_Up, Qt.Key_Menu):
            self._watch("clear")
            self.bar.show()
            self.buttons[self.index].setFocus(Qt.TabFocusReason)
        elif key == Qt.Key_Down and not self.message.isVisible():
            self.bar.hide()
            if not event.isAutoRepeat():
                self._watch("focus")
        else:
            return False
        return True

    def changeEvent(self, event):
        super().changeEvent(event)
        # Only X11 tells. On Wayland a minimized player stays in the task bar and
        # keeps playing, and the controls in Matty lead back to it as well.
        if event.type() == QEvent.WindowStateChange and self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
            self.aside()

    def finish(self):
        """End the stream. Closing a window that was put away would not end the program."""
        self._selection += 1
        self.hide()
        self.page().setAudioMuted(True)
        self.web.stop()
        self.session.cookieStore().deleteAllCookies()
        QCoreApplication.quit()

    def closeEvent(self, event):
        self.finish()
        super().closeEvent(event)
