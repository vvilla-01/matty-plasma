import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC
import org.kde.kirigami as Kirigami

// Keep the native button, focus chain and accessibility roles. On TV the
// action label and icon share a high-contrast face even with a light KDE theme.
QQC.Button {
    id: control
    readonly property bool nativeKeys: true
    readonly property bool lit: activeFocus || down
    readonly property color ink: lit ? ui.dark ? "#07182a" : "white" : highlighted ? ui.accent : ui.fg
    font.pixelSize: (client.bigscreen ? 16 : 14) * ui.scale
    implicitHeight: Math.max((client.bigscreen ? 43 : 34) * ui.scale, implicitContentHeight + 10)
    focusPolicy: Qt.StrongFocus
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()
    Binding { target: control.background; property: "visible"; value: false; when: client.bigscreen }
    Binding { target: control.contentItem; property: "visible"; value: false; when: client.bigscreen }
    Binding {
        target: control
        property: "implicitWidth"
        value: Math.max(control.implicitHeight, label.implicitWidth + 26 * ui.scale)
        when: client.bigscreen
    }
    Rectangle {
        anchors.fill: parent
        visible: client.bigscreen
        radius: height/2
        color: control.lit ? ui.accent : control.hovered ? ui.subtle : ui.panel
        border.color: control.lit ? ui.fg : control.highlighted ? ui.accent : ui.line
        border.width: control.lit ? Math.ceil(2*ui.scale) : 1
        opacity: control.enabled ? 1 : .55
        RowLayout {
            id: label
            anchors.centerIn: parent
            spacing: 8*ui.scale
            Kirigami.Icon {
                source: control.icon.name
                visible: !!control.icon.name
                implicitHeight: 20*ui.scale
                implicitWidth: implicitHeight
                isMask: true
                color: control.lit ? control.ink : ui.accent
            }
            QQC.Label {
                visible: !!control.text
                text: control.text
                textFormat: Text.PlainText
                font.pixelSize: control.font.pixelSize
                font.weight: Font.DemiBold
                color: control.ink
            }
        }
    }
}
