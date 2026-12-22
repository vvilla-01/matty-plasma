import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as C

RowLayout {
    id: hint
    required property string button
    required property string action
    property color ink: ui.fg
    property color actionInk: ui.muted
    spacing: 6*ui.scale
    Rectangle {
        radius: 5*ui.scale
        color: Qt.alpha(hint.ink,.08)
        border.width: 1
        border.color: Qt.alpha(hint.ink,.5)
        implicitHeight: 24*ui.scale
        implicitWidth: key.implicitWidth+14*ui.scale
        C.Label {
            textFormat: Text.PlainText
            id: key; anchors.centerIn: parent
            color: hint.ink; font.pixelSize: 14*ui.scale; font.weight: Font.DemiBold
            text: hint.button
        }
    }
    C.Label { textFormat: Text.PlainText; color: hint.actionInk; font.pixelSize: 15*ui.scale; text: hint.action }
}
