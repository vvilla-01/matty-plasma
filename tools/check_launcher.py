#!/usr/bin/env python3
"""Check Matty's app-list and search decorations with Plasma 6's installed Kicker plugin.

Without arguments this uses a temporary install. Pass --prefix ~/.local or
--prefix /usr to test an existing launcher's metadata in an isolated KDE session.
"""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

APP = "ceo.villa.MattyPlasma"
ROOT = Path(__file__).resolve().parents[1]


def verify(folder, prefix):
    home = folder / "test home & icons"
    data = home / ".local/share"
    runtime = folder / "runtime"
    runtime.mkdir(mode=0o700)
    os.environ.update(
        HOME=str(home),
        XDG_DATA_HOME=str(data),
        XDG_DATA_DIRS="/usr/share",
        XDG_CONFIG_HOME=str(folder / "config"),
        XDG_CONFIG_DIRS="/etc/xdg",
        XDG_STATE_HOME=str(folder / "state"),
        XDG_CACHE_HOME=str(folder / "cache"),
        XDG_RUNTIME_DIR=str(runtime),
        XDG_CURRENT_DESKTOP="KDE",
        XDG_MENU_PREFIX="plasma-",
        DBUS_SESSION_BUS_ADDRESS="unix:path=" + str(runtime / "no-bus"),
        QT_QPA_PLATFORM="offscreen",
        QT_QUICK_BACKEND="software",
    )
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtNetwork import QNetworkAccessManager
    from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    QNetworkAccessManager(app)
    QIcon.setThemeName("breeze")
    QIcon.setThemeSearchPaths([str(data / "icons"), "/usr/share/icons", ":/icons"])
    # Simulate Plasma having looked for Matty before the launcher was installed.
    QIcon.fromTheme(APP).pixmap(32)
    desktop = data / "applications" / (APP + ".desktop")
    if prefix:
        desktop.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(prefix / "share/applications" / desktop.name, desktop)
    else:
        prefix = home / ".local"
        subprocess.run(
            [ROOT / "install.sh"], env=dict(os.environ, PREFIX=str(prefix), DESTDIR=""), check=True
        )
    subprocess.run(["desktop-file-validate", desktop], check=True)
    subprocess.run(["kbuildsycoca6", "--noincremental"], check=True)
    svg = prefix / "share/icons/hicolor/scalable/apps" / (APP + ".svg")
    assert svg.is_file(), svg
    engine = QQmlApplicationEngine()
    engine.loadData(
        b"""
        import QtQuick
        import org.kde.kirigami as Kirigami
        import org.kde.plasma.private.kicker as Kicker
        Window {
            id: root
            visible: true
            width: 64
            height: 64
            color: "transparent"
            property var picture: ""
            Kirigami.Icon { anchors.fill: parent; source: root.picture; isMask: false }
            property QtObject apps: Kicker.RootModel {
                autoPopulate: true
                showAllApps: true
                showRecentApps: false
                showRecentDocs: false
                showRecentFolders: false
                showPowerSession: false
                showFavoritesPlaceholder: false
                showRootSeparator: false
            }
            property QtObject search: Kicker.RunnerModel {
                runners: ["krunner_services"]
                mergeResults: true
            }
        }
        """
    )
    if not engine.rootObjects():
        raise RuntimeError("The Plasma 6 Kicker and Kirigami QML modules are required")
    window = engine.rootObjects()[0]
    assert isinstance(window, QQuickWindow)

    def evaluate(source):
        expression = QQmlExpression(QQmlEngine.contextForObject(window), window, source)
        value, _ = expression.evaluate()
        if expression.hasError():
            raise RuntimeError(expression.error().toString())
        return value

    evaluate("apps.refresh()")
    evaluate("search.query = 'Matty'")
    for _ in range(100):
        QTest.qWait(50)
        if evaluate("apps.count && search.resultsPresent && !search.querying"):
            break

    def decoration(role):
        # Plasma refreshes search groups asynchronously. Copy the path before
        # processing another Qt event, which can retire the entire group.
        for group in range(window.property(role).rowCount()):
            model = evaluate(f"{role}.modelForRow({group})")
            if model is not None:
                for row in range(model.rowCount()):
                    index = model.index(row, 0)
                    if model.data(index, Qt.DisplayRole) == "Matty":
                        return model.data(index, Qt.DecorationRole)
        return None

    for role in ("apps", "search"):
        icon = decoration(role)
        assert isinstance(icon, str) and Path(icon).is_absolute() and Path(icon).samefile(svg), (
            role,
            icon,
            svg,
        )
        window.setProperty("picture", "")
        window.setProperty("picture", icon)
        QTest.qWait(150)
        image = window.grabWindow()
        # White disc, black speech bubble and transparent surround.
        side = image.width()
        assert image.pixelColor(side // 2, side // 2).lightness() > 235, role
        assert image.pixelColor(side // 2, side * 18 // 64).lightness() < 25, role
        assert image.pixelColor(5, 5).alpha() == 0, role
        print(f"PASS — {role} renders {svg}")
    window.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp), args.prefix.absolute() if args.prefix else None)
