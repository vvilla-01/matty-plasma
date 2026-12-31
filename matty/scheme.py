"""A color scheme for Matty's own themes, so that KDE's part of the window goes with them.

Matty draws its surfaces itself. Buttons, fields, menus, icons and the title bar are KDE's, and take
their colors from a scheme. Light, Dim and OLED therefore lend KDE theirs. KDE's libraries and KWin
read a scheme from a file, and its path from a property of the application, as in KDE's own programs.
"""

import os
from zlib import crc32

from PySide6.QtCore import SLOT, Property, QObject, QTimer, Signal, Slot
from PySide6.QtDBus import QDBusConnection
from PySide6.QtGui import QColor, QPalette

from .appearance import folder
from .config import atomic

PATH = "KDE_COLOR_SCHEME_PATH"
NAMES = ("bg", "panel", "subtle", "fg", "muted", "accent")


def mix(one, other, share):
    pairs = zip(one.getRgb()[:3], other.getRgb()[:3], strict=True)
    return QColor(*(round(a + (b - a) * share) for a, b in pairs))


def ink(back):
    """What to write with on an accent."""
    return QColor("#111723" if back.lightnessF() > 0.56 else "#ffffff")


def scheme(c):
    dark = c["bg"].lightnessF() < 0.5
    accent, chosen = c["accent"], ink(c["accent"])
    link = mix(accent, c["fg"], 0.12)
    tinted = mix(c["bg"], accent, 0.3)
    button = c["subtle"] if dark else mix(c["bg"], c["panel"], 0.5)
    grounds = {
        "View": (c["bg"], mix(c["bg"], c["panel"], 0.5)),
        "Window": (c["panel"], c["subtle"]),
        "Header": (c["panel"], c["subtle"]),
        "Header][Inactive": (c["panel"], c["subtle"]),
        "Button": (button, tinted),
        "Tooltip": (c["subtle"], c["panel"]),
        "Complementary": (c["panel"], c["subtle"]),
        "Selection": (accent, tinted),
    }
    signs = ("#ff8588", "#f6a15b", "#5fd1a0") if dark else ("#bf3541", "#a55a00", "#1b7a4e")
    groups = {
        "General": dict(ColorScheme="Matty", Name="Matty"),
        "KDE": dict(contrast=4),
        "ColorEffects:Disabled": dict(
            Color=c["panel"], ColorAmount=0, ColorEffect=0, ContrastAmount=0.6, ContrastEffect=1,
            IntensityAmount=0, IntensityEffect=0,
        ),
        "ColorEffects:Inactive": dict(Enable="false", ChangeSelectionColor="false"),
        "WM": dict(
            activeBackground=c["panel"], activeForeground=c["fg"], activeBlend=c["fg"],
            inactiveBackground=c["panel"], inactiveForeground=c["muted"], inactiveBlend=c["muted"],
        ),
    }  # fmt: skip
    for name, (normal, other) in grounds.items():
        picked = name == "Selection"
        groups["Colors:" + name] = dict(
            BackgroundNormal=normal,
            BackgroundAlternate=other,
            DecorationFocus=accent,
            DecorationHover=accent,
            ForegroundNormal=chosen if picked else c["fg"],
            ForegroundInactive=mix(chosen, accent, 0.3) if picked else c["muted"],
            ForegroundActive=chosen if picked else accent,
            ForegroundLink=chosen if picked else link,
            ForegroundVisited=chosen if picked else mix(link, c["muted"], 0.5),
            ForegroundNegative=signs[0],
            ForegroundNeutral=signs[1],
            ForegroundPositive=signs[2],
        )

    def value(v):
        return ",".join(map(str, v.getRgb()[:3])) if isinstance(v, QColor) else str(v)

    return "\n".join(
        f"[{group}]\n" + "".join(f"{key}={value(v)}\n" for key, v in values.items())
        for group, values in groups.items()
    )


def palette(c):
    """The same colors for what asks Qt rather than KDE, as KDE makes them from a scheme."""
    dark = c["bg"].lightnessF() < 0.5
    result = QPalette()
    roles = dict(
        Window=c["panel"],
        WindowText=c["fg"],
        Base=c["bg"],
        AlternateBase=mix(c["bg"], c["panel"], 0.5),
        Text=c["fg"],
        PlaceholderText=c["muted"],
        Button=c["subtle"] if dark else mix(c["bg"], c["panel"], 0.5),
        ButtonText=c["fg"],
        BrightText=c["fg"],
        Highlight=c["accent"],
        Accent=c["accent"],
        HighlightedText=ink(c["accent"]),
        Link=mix(c["accent"], c["fg"], 0.12),
        LinkVisited=mix(c["accent"], c["muted"], 0.5),
        ToolTipBase=c["subtle"],
        ToolTipText=c["fg"],
        Light=mix(c["panel"], QColor("white"), 0.12 if dark else 0.8),
        Midlight=mix(c["panel"], QColor("white"), 0.07 if dark else 0.5),
        Mid=mix(c["panel"], QColor("black"), 0.2),
        Dark=mix(c["panel"], QColor("black"), 0.4),
        Shadow=mix(c["panel"], QColor("black"), 0.7),
    )
    for name, color in roles.items():
        role = getattr(QPalette.ColorRole, name)
        result.setColor(role, color)
        if name.endswith("Text"):
            result.setColor(QPalette.ColorGroup.Disabled, role, mix(color, c["panel"], 0.6))
    return result


class Scheme(QObject):
    changed = Signal()

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self._app = app
        self._lent = None
        self._accent = QColor()
        if app.property(PATH):
            self._take_back()
        self._look()
        app.paletteChanged.connect(self._look)
        # KDE's libraries read the settings again on the same signal, before or after this object hears it.
        self._again = QTimer(self, singleShot=True, interval=100)
        self._again.timeout.connect(self._look_behind)
        if os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            QDBusConnection.sessionBus().connect(
                "",
                "/KGlobalSettings",
                "org.kde.KGlobalSettings",
                "notifyChange",
                self,
                SLOT("_desktop_changed(int,int)"),
            )

    def _look(self, *_):
        # KDE's own accent. While Matty's colors are lent, the palette has nothing of KDE's.
        if self._lent is None:
            accent = self._app.palette().color(QPalette.ColorRole.Highlight)
            if accent != self._accent:
                self._accent = accent
                self.changed.emit()

    @Slot(int, int)
    def _desktop_changed(self, kind, _):
        if not kind:  # Colors. The others are fonts, icons and the like.
            self._again.start()

    def _look_behind(self):
        """Read KDE's accent while Matty's colors are lent, by taking them back for a moment."""
        lent = self._lent
        if lent is not None:
            self._lent = None
            self._take_back()
            self._look()
            # With a new accent the window may lend other colors next.
            self.lend(lent)

    @Property(QColor, notify=changed)
    def accent(self):
        return self._accent

    def _take_back(self):
        self._app.setProperty(PATH, None)
        self._app.setPalette(QPalette())

    @Slot("QVariant")
    def lend(self, colors):
        """Matty's colors by name, or none to go back to those of the desktop."""
        if hasattr(colors, "toVariant"):
            colors = colors.toVariant()
        colors = {name: QColor(colors[name]) for name in NAMES} if colors else None
        if colors == self._lent:
            return
        if colors is None:
            self._lent = None
            self._take_back()
            self._look()
            return
        text = scheme(colors).encode()
        # KDE keeps what it has read under a name. Other colors therefore get another one.
        file = folder().parent / "theme" / f"{crc32(text):08x}.colors"
        try:
            if not file.is_file():
                atomic(file, text)
                for old in file.parent.glob("*.colors"):
                    if old != file:
                        old.unlink(missing_ok=True)
        except OSError:
            return
        self._lent = colors
        self._app.setProperty(PATH, str(file))
        self._app.setPalette(palette(colors))
