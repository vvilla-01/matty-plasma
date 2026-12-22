"""Keep the interface off the network.

Python downloads and validates everything the interface shows. An address that
reaches QML anyway, for example as markup in a name, must stay unvisited.

Qt gives the interface and any connection without its own setting the
application's proxy. A proxy without an address fails before any lookup.
Qt never uses a proxy for a loopback address, so those stay reachable.
"""

from PySide6.QtNetwork import QNetworkProxy


def keep_interface_offline():
    kind = QNetworkProxy.ProxyType.Socks5Proxy
    QNetworkProxy.setApplicationProxy(QNetworkProxy(kind, "", 0))


def direct(connection):
    """Mark a connection that Matty itself makes. Without this it cannot leave."""
    connection.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
    return connection
