import QtQuick
import QtQuick.Templates as T

// How a field looks on a television: as tall as the rows around it, with a button for the keyboard
// on the screen. Right leads there from the end of the text, as in chat. In a window it draws nothing.
Item {
    id: face
    required property Item field
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property alias keyboardButton: keys
    // Lines of text start at the top, where a single one is in the middle.
    property bool tall: false
    anchors.fill: parent
    z: -1

    RemoteEntry { field: face.field }
    Binding { target: face.field.background; property: "visible"; value: false; when: face.tv }
    Binding { target: face.field; property: "leftPadding"; value: Math.round(16*face.u); when: face.tv }
    Binding { target: face.field; property: "rightPadding"; value: Math.round(60*face.u); when: face.tv }
    Binding { target: face.field; property: "color"; value: ui.fg; when: face.tv }
    Binding { target: face.field; property: "placeholderTextColor"; value: ui.muted; when: face.tv }
    Binding { target: face.field; property: "font.pixelSize"; value: Math.round(18*face.u); when: face.tv }
    Binding { target: face.field; property: "opacity"; value: face.field.enabled ? 1 : .55; when: face.tv }

    Rectangle {
        anchors.fill: parent
        visible: face.tv
        radius: 11*face.u
        color: ui.panel
        border.color: face.field.activeFocus ? ui.accent : ui.line
        border.width: face.field.activeFocus ? Math.ceil(2*face.u) : 1
    }
    T.AbstractButton {
        id: keys
        objectName: "entryKeyboard"
        // The arrows go on from the field, and not from a button inside it.
        readonly property Item host: face.field
        readonly property Item tvLeft: face.field
        readonly property Item tvUp: face.field.tvUp ?? null
        readonly property Item tvDown: face.field.tvDown ?? null
        parent: face.field
        visible: face.tv && face.field.enabled && !face.field.readOnly
        anchors { right: parent.right; rightMargin: 7*face.u }
        y: face.tall ? 7*face.u : Math.round((parent.height - height)/2)
        width: 40*face.u
        height: width
        activeFocusOnTab: false
        hoverEnabled: true
        Accessible.name: qsTr("On-screen keyboard")
        onClicked: client.tvKeyboard(face.field)
        // A number key writes, also from here.
        Keys.onPressed: event => {
            if (event.key < Qt.Key_0 || event.key > Qt.Key_9 || !ui.remoteDigits) return
            face.field.forceActiveFocus(Qt.TabFocusReason)
            ui.tvKey(String(event.key - Qt.Key_0), event.isAutoRepeat)
            event.accepted = true
        }
        background: Rectangle {
            radius: 9*face.u
            color: keys.activeFocus || keys.down ? ui.accent : keys.hovered ? ui.subtle : "transparent"
            border.color: keys.activeFocus ? ui.fg : "transparent"
            border.width: Math.ceil(2*face.u)
        }
        contentItem: Item {
            MediaGlyph {
                anchors.centerIn: parent
                width: Math.round(24*face.u)
                height: width
                tv: true
                glyph: "input-keyboard"
                ink: keys.activeFocus || keys.down ? (ui.onDark(ui.accent) ? "white" : "#111723") : ui.muted
            }
        }
    }
}
