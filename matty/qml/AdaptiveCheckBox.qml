import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as C

C.CheckBox {
    id: option
    readonly property color onAccent: ui.accent.hslLightness > .56 ? "#09172a" : "white"
    Layout.fillWidth: true
    Binding { target: option.contentItem; property: "visible"; value: false; when: client.bigscreen }
    Binding { target: option.indicator; property: "visible"; value: false; when: client.bigscreen }
    Layout.minimumHeight: client.bigscreen ? Math.max(50*ui.scale,optionText.implicitHeight+18*ui.scale) : 0
    Layout.minimumWidth: 0
    font.pixelSize: Math.round((client.bigscreen ? 17 : 14) * ui.scale)
    Rectangle {
        z: 10
        visible: client.bigscreen
        anchors.fill: parent
        color: option.activeFocus ? ui.accent : ui.panel
        radius: 11 * ui.scale
        border.color: option.activeFocus ? ui.fg : ui.line
        border.width: option.activeFocus ? Math.ceil(2 * ui.scale) : 1
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 16*ui.scale
            anchors.rightMargin: 16*ui.scale
            opacity: option.enabled ? 1 : .45
            spacing: 10 * ui.scale
            C.Label {
                textFormat: Text.PlainText
                id: optionText
                text: option.text
                color: option.activeFocus ? option.onAccent : ui.fg
                font.pixelSize: Math.round(18 * ui.scale)
                font.weight: option.activeFocus ? Font.DemiBold : Font.Normal
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                wrapMode: Text.Wrap
            }
            Rectangle {
                Layout.preferredHeight: 23*ui.scale
                Layout.preferredWidth: 44*ui.scale
                radius: height/2
                color: option.checked ? option.activeFocus ? option.onAccent : ui.accent : "transparent"
                border.color: option.activeFocus ? option.onAccent : option.checked ? ui.accent : ui.muted
                border.width: Math.ceil(1.5*ui.scale)
                Rectangle {
                    width: 15*ui.scale
                    height: width
                    radius: width/2
                    color: option.checked ? option.activeFocus ? ui.accent : option.onAccent
                                          : option.activeFocus ? option.onAccent : ui.muted
                    x: option.checked ? parent.width - width - 4*ui.scale : 4*ui.scale
                    anchors.verticalCenter: parent.verticalCenter
                    Behavior on x { NumberAnimation { duration: 100 } }
                }
            }
        }
    }
}
