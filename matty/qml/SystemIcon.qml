import org.kde.kirigami as K

// One of KDE's icons in one ink. KDE draws most of them twice, in colors and in one ink, and here
// the first kind would be a blot. Where there is no second kind, the icon falls back to the first.
K.Icon {
    required property string glyph
    // Those of KDE's settings and devices have their second kind under another name.
    readonly property var kin: ({"preferences-desktop-theme": "preferences-desktop-theme-global",
                                 "video-display": "monitor", "input-gaming": "applications-games",
                                 "plugins": "extension"})
    source: client.bigscreen || !glyph || glyph.endsWith("-symbolic") ? glyph : (kin[glyph] || glyph)+"-symbolic"
    fallback: glyph
    isMask: true
}
