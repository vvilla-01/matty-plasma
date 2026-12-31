"""One off-the-record browser profile per GitLab authentication."""

import re

from PySide6.QtCore import Qt, QUrl
from PySide6.QtNetwork import QNetworkProxy
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView

from . import AGENT_MARK
from .sso_process import site_line


class PrivatePage(QWebEnginePage):
    """The sign-in and player views share a restricted, ephemeral browser policy."""

    def __init__(self, profile, view, *, autoplay=False):
        view.setAcceptDrops(False)
        view.setContextMenuPolicy(Qt.NoContextMenu)
        profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
        profile.downloadRequested.connect(lambda download: download.cancel())
        super().__init__(profile, view)
        self.permissionRequested.connect(lambda permission: permission.deny())
        self.fileSystemAccessRequested.connect(lambda request: request.reject())
        self.selectClientCertificate.connect(lambda selection: selection.selectNone())
        self.certificateError.connect(lambda error: error.rejectCertificate())
        settings = self.settings()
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
            attr.NavigateOnDropEnabled,
            attr.DnsPrefetchEnabled,
            attr.AutoLoadIconsForPage,
            attr.HyperlinkAuditingEnabled,
        ):
            settings.setAttribute(key, False)
        settings.setAttribute(attr.WebRTCPublicInterfacesOnly, True)
        settings.setAttribute(attr.LocalStorageEnabled, True)
        settings.setAttribute(attr.PlaybackRequiresUserGesture, not autoplay)
        settings.setUnknownUrlSchemePolicy(
            QWebEngineSettings.UnknownUrlSchemePolicy.DisallowUnknownUrlSchemes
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


def secure_page(url):
    return url.isValid() and url.scheme() == "https" and bool(url.host()) and not url.userInfo()


class SignInRequests(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        url = info.requestUrl()
        kind = QWebEngineUrlRequestInfo.ResourceType
        if url.scheme() == "data" and info.resourceType() in (
            kind.ResourceTypeImage,
            kind.ResourceTypeFontResource,
        ):
            return
        if not secure_page(url):
            info.block(True)


class SignIn(QWebEngineView):
    def __init__(self, base, accept, cancel):
        site_line(base)
        # A checkout runs this browser in the app, where Qt has no way out by default.
        # That holds again once this window is closed.
        proxy = QNetworkProxy.applicationProxy()
        QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        super().__init__()
        self.proxy = proxy
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Matty • GitLab")
        self.resize(800, 760)
        self.site = QUrl(base)
        self.accept = accept
        self.cancel = cancel
        self.callback = False
        self.tokens = set()
        self.session = QWebEngineProfile(self)
        # This browser makes the session, not Matty's own requests.
        self.session.setHttpUserAgent(f"{self.session.httpUserAgent()} {AGENT_MARK}")
        self.guard = SignInRequests(self.session)
        self.session.setUrlRequestInterceptor(self.guard)
        self.setPage(PrivatePage(self.session, self))
        self.urlChanged.connect(self.show_origin)
        self.session.cookieStore().cookieAdded.connect(self.capture)
        self.page().navigationRequested.connect(self.navigation)
        self.loadFinished.connect(self.loaded)
        self.load(QUrl(base + "/oauth/gitlab/login"))

    def show_origin(self, url):
        if secure_page(url):
            # Do not expose OAuth codes, login hints or state in window titles.
            origin = QUrl()
            origin.setScheme("https")
            origin.setHost(url.host())
            origin.setPort(url.port())
            self.setWindowTitle("Matty • GitLab — " + bytes(origin.toEncoded()).decode("ascii"))

    def same(self, url):
        return (
            secure_page(url)
            and url.host() == self.site.host()
            and url.port(443) == self.site.port(443)
            and (url.path() == self.site.path() or url.path().startswith(self.site.path() + "/"))
        )

    def navigation(self, request):
        url = request.url()
        if not secure_page(url):
            request.reject()
            return
        if not request.isMainFrame():
            return
        if not self.same(url):
            self.callback = False
            self.tokens.clear()
        elif re.fullmatch(
            re.escape(self.site.path()) + r"/(?:signup|login|oauth)/gitlab/complete", url.path()
        ):
            self.callback = True

    def capture(self, cookie):
        if (
            self.callback
            and bytes(cookie.name()) == b"MMAUTHTOKEN"
            and cookie.domain().lstrip(".") == self.site.host()
            and (self.site.path() + "/api/v4/").startswith(cookie.path().rstrip("/") + "/")
            and cookie.isSecure()
        ):
            value = bytes(cookie.value())
            if re.fullmatch(rb"[!-~]{1,2048}", value):
                self.tokens.add(value.decode("ascii"))

    def loaded(self, ok):
        if self.accept and ok and self.callback and self.same(self.url()) and len(self.tokens) == 1:
            token = self.tokens.pop()
            accept = self.accept
            self.accept = self.cancel = None
            self.close()
            accept(token)

    def closeEvent(self, event):
        cancel = self.cancel
        self.accept = self.cancel = None
        self.tokens.clear()
        self.session.cookieStore().deleteAllCookies()
        QNetworkProxy.setApplicationProxy(self.proxy)
        if cancel:
            cancel("Sign-in cancelled.")
        super().closeEvent(event)
