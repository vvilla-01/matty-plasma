import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// A line to write in. In a window it is the one of Plasma's style.
C.TextField {
    id: field
    // Whether the number keys of a remote write whole words, as in chat. Names, addresses and
    // codes are not in any dictionary, so there each letter is its own press.
    property bool prose: false
    readonly property alias keyboardButton: face.keyboardButton
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.minimumHeight: client.bigscreen ? Math.round(54*ui.scale) : 0
    Keys.onRightPressed: event => {
        if (!client.bigscreen || cursorPosition < length || selectedText) event.accepted = false
        else keyboardButton.forceActiveFocus(Qt.TabFocusReason)
    }
    EntryFace { id: face; field: field }
}
