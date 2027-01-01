import QtQuick
import QtQuick.Controls as C

C.ToolButton {
    id: control
    required property string glyph
    required property string tip
    property bool mediaAction: false
    readonly property bool mediaFace: mediaAction && client.bigscreen
    property bool selected: false
    // A round button that reads on any picture, a banner's above all.
    property bool overPicture: false
    // How big it is on a television, for one that stands alone in a tall row.
    property int tvSize: 38
    property color ink: selected ? ui.accent : ui.fg
    readonly property bool tvFocus: client.bigscreen && activeFocus
    implicitWidth: Math.round((mediaFace ? 52 : client.bigscreen ? tvSize : 34) * ui.scale)
    implicitHeight: implicitWidth
    C.ToolTip.visible: !!tip && (tvFocus || (hovered && !client.bigscreen))
    C.ToolTip.text: tip
    C.ToolTip.delay: client.bigscreen ? 200 : 450
    Accessible.name: tip
    contentItem: MediaGlyph {
        tv: client.bigscreen && (control.mediaFace || control.overPicture)
        glyph: control.glyph
        ink: control.tvFocus ? (ui.accent.hslLightness>.56 ? "#111723" : "white") : control.overPicture ? "white" : control.ink
    }
    // In a window the icon has the size of those in KDE's toolbars.
    padding: client.bigscreen ? (mediaFace ? 10 : Math.round(tvSize*.19))*ui.scale : Math.max(0,Math.floor((Math.min(width,height)-ui.barIcon)/2))
    background: Rectangle {
        radius: control.overPicture ? width/2 : control.mediaFace ? 11*ui.scale : 6
        color: control.tvFocus ? ui.accent : control.overPicture ? Qt.rgba(0,0,0,control.down ? .78 : control.hovered ? .66 : .46) : control.selected || control.down ? ui.tint :
               control.mediaFace ? ui.subtle : control.hovered ? Qt.alpha(ui.fg,.08) : "transparent"
        border.width: control.mediaFace ? (control.tvFocus ? Math.ceil(2*ui.scale) : 1)
                                     : control.tvFocus ? 3 : control.visualFocus ? 2 : 0
        border.color: control.mediaFace ? (control.tvFocus ? ui.fg : Qt.alpha(ui.fg,.16)) : ui.accent
    }
}
