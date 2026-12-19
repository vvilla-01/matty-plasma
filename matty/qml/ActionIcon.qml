import QtQuick
import QtQuick.Controls as C
import org.kde.kirigami as K

C.ToolButton {
    id: control
    required property string glyph
    required property string tip
    property bool selected: false
    property color ink: selected ? ui.accent : ui.fg
    readonly property bool tvFocus: client.bigscreen && activeFocus
    implicitWidth: Math.round((client.bigscreen ? 38 : 34) * ui.scale)
    implicitHeight: implicitWidth
    C.ToolTip.visible: !!tip && (tvFocus || (hovered && !client.bigscreen))
    C.ToolTip.text: tip
    C.ToolTip.delay: client.bigscreen ? 200 : 450
    Accessible.name: tip
    contentItem: K.Icon {
        source: control.glyph
        implicitWidth: 19*ui.scale
        implicitHeight: implicitWidth
        color: control.tvFocus ? (ui.accent.hslLightness>.56 ? "#111723" : "white") : control.ink
        isMask: true
    }
    padding: 7 * ui.scale
    background: Rectangle {
        radius: 6
        color: control.tvFocus ? ui.accent : control.selected || control.down ? ui.tint : control.hovered ? Qt.alpha(ui.fg,.08) : "transparent"
        border.width: control.tvFocus ? 3 : control.visualFocus ? 2 : 0
        border.color: ui.accent
    }
}
