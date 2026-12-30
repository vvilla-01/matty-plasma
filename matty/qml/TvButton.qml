import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K
import org.kde.bigscreen as Bigscreen

Bigscreen.Button {
    id: control
    objectName: parent.objectName ? parent.objectName + "Button" : ""
    readonly property Item tvUp: parent.tvUp
    readonly property Item tvDown: parent.tvDown
    readonly property Item tvLeft: parent.tvLeft
    readonly property Item tvRight: parent.tvRight
    readonly property bool lit: activeFocus || down
    readonly property color ink: lit ? (ui.accent.hslLightness > .56 ? "#09172a" : "white") : ui.fg
    text: parent.title
    icon.name: parent.glyph
    Accessible.description: parent.about
    activeFocusOnTab: true
    implicitHeight: Math.round(50 * ui.scale)
    leftPadding: 16 * ui.scale
    rightPadding: leftPadding
    topPadding: 5 * ui.scale
    bottomPadding: topPadding
    onClicked: parent.triggered()
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Select || event.key === Qt.Key_Enter) {
            click()
            event.accepted = true
        }
    }
    opacity: enabled ? 1 : .55
    background: Rectangle {
        radius: 11 * ui.scale
        color: control.lit ? ui.accent : control.hovered ? ui.subtle : Qt.alpha(ui.subtle, .90)
        border.width: control.lit ? Math.ceil(2 * ui.scale) : 1
        border.color: control.lit ? ui.fg : ui.line
        Behavior on color { ColorAnimation { duration: 95 } }
    }
    contentItem: RowLayout {
        spacing: 12 * ui.scale
        K.Icon {
            source: control.icon.name
            visible: !!control.icon.name
            Layout.preferredHeight: 26 * ui.scale
            Layout.preferredWidth: Layout.preferredHeight
            isMask: true
            color: control.ink
        }
        C.Label {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: control.text
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: control.ink
            font.weight: control.parent.primary || control.activeFocus ? Font.DemiBold : Font.Medium
            font.pixelSize: Math.round(18 * ui.scale)
        }
        K.Icon {
            visible: control.parent.primary
            source: "go-next"
            Layout.preferredHeight: 20 * ui.scale
            Layout.preferredWidth: Layout.preferredHeight
            isMask: true
            color: control.ink
        }
    }
}
