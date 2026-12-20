import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as C

RowLayout {
    id: hint
    required property string button
    required property string action
    spacing: 6*ui.scale
    Rectangle {
        radius: 5*ui.scale
        color: Qt.alpha(ui.fg,.08)
        border.width: 1
        border.color: Qt.alpha(ui.fg,.5)
        implicitHeight: 24*ui.scale
        implicitWidth: key.implicitWidth+14*ui.scale
        C.Label {
            id: key; anchors.centerIn: parent
            color: ui.fg; font.pixelSize: 14*ui.scale; font.weight: Font.DemiBold
            text: hint.button
        }
    }
    C.Label { color: ui.muted; font.pixelSize: 15*ui.scale; text: hint.action }
}
