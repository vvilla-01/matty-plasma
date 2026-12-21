"""Resume existing logins and calls after a local network change."""

from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QNetworkInformation as Info


def network_info():
    # Keep the metered feature used by Load ahead when selecting a backend.
    info = Info.instance()
    if not info:
        if not Info.loadBackendByFeatures(Info.Feature.Metered | Info.Feature.Reachability):
            Info.loadDefaultBackend()
        info = Info.instance()
    return info if info and info.supports(Info.Feature.Reachability) else None


class Connectivity(QObject):
    def __init__(self, client, routing, *, inactive=False):
        super().__init__(client)
        self.client, self.routing = client, routing
        self.settle = QTimer(self, singleShot=True, interval=350)
        self.settle.timeout.connect(self.check)
        self.info = None
        if inactive or client.template or client.api.offline:
            return
        self.info = network_info()
        if self.info is None:
            return
        self.medium = self.info.transportMedium()
        self.reach = self.info.reachability()
        self.info.reachabilityChanged.connect(self.schedule)
        self.info.transportMediumChanged.connect(self.schedule)

    def close(self):
        if self.info:
            self.info.reachabilityChanged.disconnect(self.schedule)
            self.info.transportMediumChanged.disconnect(self.schedule)
            self.info = None
        self.settle.stop()

    def schedule(self, *_):
        self.settle.start()

    def check(self):
        if not self.info:
            return
        reach = self.info.reachability()
        medium = self.info.transportMedium()
        if reach == Info.Reachability.Unknown:
            return
        previous = self.reach
        self.reach = reach
        # The initial report names the current route. A transient Unknown
        # medium is not evidence that a call needs to be torn down.
        known = Info.TransportMedium.Unknown
        moved = known not in (medium, self.medium) and self.medium != medium
        if medium != known:
            self.medium = medium
        down = Info.Reachability.Disconnected
        if previous == Info.Reachability.Unknown:
            return
        restored = previous == down and reach != down
        lost = previous != down and reach == down
        if not (restored or lost or (moved and reach != down)):
            return
        c = self.client
        if c.template or c.isDemo or c.api.offline:
            return
        call = self.routing.call
        if call.active:
            call.network_changed(reach != down, moved and previous != down)
        if reach == down:
            return
        # Socket health and HTTP authentication remain authoritative.
        # Never start a new login or change the visible workspace here.
        for account in list(c._accounts.values()):
            if account.closed or account.api.offline or account.api.demo:
                continue
            if account.user:
                account.api.check_connection()
            elif account.retry.isActive() and not account.rate_limited:
                account.authenticate()
        if c.restoreTimer.isActive():
            c.retryNow()
