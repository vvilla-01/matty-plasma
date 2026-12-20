import QtQuick
import QtQuick.Controls as C
import org.kde.kirigami as K

C.MenuItem {
    id: entry
    // On X11 the menu can appear under a parked cursor and steal D-pad focus.
    Binding { target: entry; property: "hoverEnabled"; value: false; when: client.bigscreen }
    readonly property bool lit: activeFocus || highlighted || down
    readonly property color ink: lit ? ui.dark ? "#07182a" : "white" : ui.fg
    Binding { target: entry.background; property: "visible"; value: false; when: client.bigscreen }
    Binding { target: entry.contentItem; property: "visible"; value: false; when: client.bigscreen }
    Binding { target: entry; property: "implicitHeight"; value: Math.round(43*ui.scale); when: client.bigscreen }
    Rectangle {
        anchors.fill: parent
        visible: client.bigscreen
        color: entry.lit ? ui.accent : entry.hovered ? ui.subtle : ui.panel
        radius: Math.round(9*ui.scale)
        opacity: entry.enabled ? 1 : .45
        K.Icon {
            id: icon
            x: Math.round(13*ui.scale)
            anchors.verticalCenter: parent.verticalCenter
            width: Math.round(22*ui.scale); height: width
            source: entry.icon.name || "go-next"
            isMask: true; color: entry.ink
        }
        C.Label {
            anchors { verticalCenter: parent.verticalCenter; left: icon.right; right: parent.right; margins: 12*ui.scale }
            text: entry.text
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.pixelSize: Math.round(18*ui.scale)
            font.weight: entry.lit ? Font.DemiBold : Font.Normal
            color: entry.ink
        }
    }
}
