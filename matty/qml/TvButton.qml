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
    text: parent.title
    icon.name: parent.glyph
    activeFocusOnTab: true
    implicitHeight: Math.round(45 * ui.scale)
    leftPadding: 14 * ui.scale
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
    contentItem: RowLayout {
        spacing: 9 * ui.scale
        opacity: control.enabled ? 1 : 0.5
        K.Icon {
            source: control.icon.name
            visible: !!control.icon.name
            Layout.preferredHeight: 21 * ui.scale
            Layout.preferredWidth: Layout.preferredHeight
        }
        C.Label {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: control.text
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.weight: control.parent.primary || control.activeFocus ? Font.DemiBold : Font.Normal
            font.pixelSize: Math.round(17 * ui.scale)
        }
    }
}
