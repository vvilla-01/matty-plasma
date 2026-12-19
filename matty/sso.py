"""One off-the-record browser profile per GitLab authentication."""

import re

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView


class SignIn(QWebEngineView):
    def __init__(self, base, accept, cancel):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Matty • GitLab")
        self.resize(800, 760)
        self.site = QUrl(base)
        self.accept = accept
        self.cancel = cancel
        self.callback = False
        self.tokens = set()
        self.session = QWebEngineProfile(self)
        self.session.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        self.setPage(QWebEnginePage(self.session, self))
        self.settings().setAttribute(QWebEngineSettings.WebAttribute.WebRTCPublicInterfacesOnly, True)
        self.session.cookieStore().cookieAdded.connect(self.capture)
        self.page().navigationRequested.connect(self.navigation)
        self.loadFinished.connect(self.loaded)
        self.load(QUrl(base + "/oauth/gitlab/login"))

    def same(self, url):
        return (
            url.scheme() == self.site.scheme()
            and url.host() == self.site.host()
            and url.port(443) == self.site.port(443)
        )

    def navigation(self, request):
        url = request.url()
        if url.scheme() != "https":
            request.reject()
        if (
            request.isMainFrame()
            and self.same(url)
            and re.fullmatch(
                re.escape(self.site.path()) + r"/(?:signup|login|oauth)/gitlab/complete", url.path()
            )
        ):
            self.callback = True

    def capture(self, cookie):
        if (
            self.callback
            and bytes(cookie.name()) == b"MMAUTHTOKEN"
            and cookie.domain().lstrip(".") == self.site.host()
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
        if cancel:
            cancel("Sign-in cancelled.")
        super().closeEvent(event)
