import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

// Several lines to write in, with the looks of EntryField.qml.
C.TextArea {
    id: area
    property bool prose: false
    property real letters: Math.round(14*ui.scale)
    readonly property alias keyboardButton: face.keyboardButton
    font.pixelSize: client.bigscreen ? Math.round(18*ui.scale) : letters
    Kirigami.SpellCheck.enabled: false
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.minimumHeight: Math.round((client.bigscreen ? 120 : 80)*ui.scale)
    Binding { target: area; property: "topPadding"; value: Math.round(14*ui.scale); when: client.bigscreen }
    Binding { target: area; property: "bottomPadding"; value: Math.round(14*ui.scale); when: client.bigscreen }
    wrapMode: TextEdit.Wrap
    textFormat: TextEdit.PlainText
    Keys.onRightPressed: event => {
        if (!client.bigscreen || cursorPosition < length || selectedText) event.accepted = false
        else keyboardButton.forceActiveFocus(Qt.TabFocusReason)
    }
    EntryFace { id: face; field: area; tall: true }
}
