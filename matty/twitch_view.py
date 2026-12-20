"""Private player UI loaded only in the RPM's confined Qt WebEngine helper."""

from PySide6.QtCore import QEvent, Qt, QUrl
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .twitch import PLAYER

RESOURCE = QWebEngineUrlRequestInfo.ResourceType
TWITCH_HOSTS = ("twitch.tv", "twitchcdn.net", "ttvnw.net", "jtvnw.net")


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


class PlayerPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        return allowed(
            url, self.target, RESOURCE.ResourceTypeMainFrame if main else RESOURCE.ResourceTypeSubFrame
        )

    def chooseFiles(self, *args):
        return []

    def createWindow(self, *args):
        return None

    def javaScriptAlert(self, *args):
        pass

    def javaScriptConfirm(self, *args):
        return False

    def javaScriptPrompt(self, *args):
        return False, ""


class TwitchWindow(QWidget):
    """Native controls stay outside Twitch's frame. Back always stops the player."""

    def __init__(self, url, tv):
        super().__init__()
        self.tv, self.outside = tv, False
        self.setWindowTitle("Matty · Twitch")
        self.setMinimumSize(430, 370)
        self.resize(1060, 670)
        self.setStyleSheet(
            "QWidget {background: #090f1a; color: #eef4fa;}"
            "QPushButton {background: #22314a; border: 2px solid #22314a; border-radius: 9px; padding: 7px 12px;}"
            "QPushButton:focus, QPushButton:hover {background: #88dbff; border-color: white; color: #081522;}"
        )
        self.web = QWebEngineView(self)
        self.web.setAcceptDrops(False)
        self.web.setContextMenuPolicy(Qt.NoContextMenu)
        self.session = profile = QWebEngineProfile(self)
        profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
        self.guard = PlayerRequests(QUrl(url), profile)
        profile.setUrlRequestInterceptor(self.guard)
        profile.downloadRequested.connect(lambda download: download.cancel())
        page = PlayerPage(profile, self.web)
        page.target = QUrl(url)
        self.web.setPage(page)
        page.setBackgroundColor(QColor("black"))
        page.permissionRequested.connect(lambda permission: permission.deny())
        page.fileSystemAccessRequested.connect(lambda request: request.reject())
        page.selectClientCertificate.connect(lambda selection: selection.selectNone())
        page.certificateError.connect(lambda error: error.rejectCertificate())
        settings = page.settings()
        attr = QWebEngineSettings.WebAttribute
        for key in (
            attr.JavascriptCanOpenWindows,
            attr.JavascriptCanAccessClipboard,
            attr.JavascriptCanPaste,
            attr.LocalContentCanAccessRemoteUrls,
            attr.LocalContentCanAccessFileUrls,
            attr.AllowRunningInsecureContent,
            attr.ScreenCaptureEnabled,
            attr.PdfViewerEnabled,
            attr.PlaybackRequiresUserGesture,
            attr.NavigateOnDropEnabled,
            attr.DnsPrefetchEnabled,
            attr.AutoLoadIconsForPage,
            attr.HyperlinkAuditingEnabled,
        ):
            settings.setAttribute(key, False)
        settings.setAttribute(attr.WebRTCPublicInterfacesOnly, True)
        settings.setAttribute(attr.LocalStorageEnabled, True)
        settings.setUnknownUrlSchemePolicy(
            QWebEngineSettings.UnknownUrlSchemePolicy.DisallowUnknownUrlSchemes
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.bar = QWidget()
        row = QHBoxLayout(self.bar)
        self.title = QLabel("Twitch · " + url.partition(PLAYER)[2].split(".", 1)[0])
        self.title.setMinimumWidth(0)
        row.addWidget(self.title, 1)
        self.buttons = []
        for label, slot in (("Mute", self.mute), ("Open on Twitch", self.external), ("Close", self.close)):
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
        self.web.loadFinished.connect(self.loaded)
        self.web.setFocusPolicy(Qt.NoFocus if tv else Qt.StrongFocus)
        self.web.load(page.target)
        # Application-wide Python filters can encounter private Chromium
        # events. Limit remote decoding to the native controls and window.
        for control in (self, *self.buttons):
            control.installEventFilter(self)
        for key in (Qt.Key_Back, Qt.Key_Close, Qt.Key_Escape, Qt.Key_MediaStop):
            QShortcut(QKeySequence(key), self, self.close)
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
            self.buttons[self.index].setFocus(Qt.TabFocusReason)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.tv:
            font = self.bar.font()
            font.setPixelSize(max(16, min(32, self.width() // 72)))
            self.bar.setFont(font)
            self.bar.layout().setContentsMargins(self.width() // 30, 12, self.width() // 30, 12)

    def _set_muted(self, muted):
        self.page().setAudioMuted(muted)
        self.buttons[0].setText("Unmute" if muted else "Mute")

    def mute(self):
        self._set_muted(not self.page().isAudioMuted())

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
        if key in (Qt.Key_Back, Qt.Key_Close, Qt.Key_Escape, Qt.Key_MediaStop):
            self.close()
        elif key == Qt.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        elif not self.tv:
            return False
        elif key in (Qt.Key_Left, Qt.Key_Right):
            self.index = (self.index + (1 if key == Qt.Key_Right else -1)) % len(self.buttons)
            self.bar.show()
            self.buttons[self.index].setFocus(Qt.TabFocusReason)
        elif key in (Qt.Key_Select, Qt.Key_Enter, Qt.Key_Return) or event.nativeVirtualKey() == 0x10081160:
            if not self.bar.isVisible():
                self.bar.show()
                self.buttons[self.index].setFocus(Qt.TabFocusReason)
            elif not event.isAutoRepeat():
                self.buttons[self.index].click()
        elif key in (Qt.Key_Up, Qt.Key_Menu):
            self.bar.show()
            self.buttons[self.index].setFocus(Qt.TabFocusReason)
        elif key == Qt.Key_Down and not self.message.isVisible():
            self.bar.hide()
        else:
            return False
        return True

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and self.isMinimized():
            self.close()

    def closeEvent(self, event):
        self.page().setAudioMuted(True)
        self.web.stop()
        self.session.cookieStore().deleteAllCookies()
        super().closeEvent(event)
