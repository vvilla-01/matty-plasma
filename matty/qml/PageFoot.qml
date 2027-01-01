import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// The foot of a page that fills the television: what the keys do where the remote is now.
RowLayout {
    id: foot
    property string select: qsTr("Select")
    property string leave: qsTr("Close")
    readonly property Item at: ui.activeFocusItem
    readonly property bool writing: at?.cursorPosition !== undefined && !at.readOnly
    // The number keys write letters here. In a password they are only digits.
    readonly property bool digits: writing && ui.padWrites
    spacing: 12*ui.scale
    function say(message) {
        news.text = message
        if (!message) return
        news.Accessible.announce(message)
        quiet.restart()
    }
    // The window's own notices are behind this page.
    Connections {
        target: ui
        enabled: foot.visible
        function onToasted(message) { foot.say(message) }
    }
    onVisibleChanged: if (!visible) news.text = ""
    Timer { id: quiet; interval: 6000; onTriggered: news.text = "" }

    TvHint { button: "← ↑ ↓ →"; action: qsTr("Move") }
    TvHint { visible: !foot.writing; button: qsTr("OK"); action: foot.select }
    TvHint { visible: foot.digits; button: "2–9"; action: qsTr("Type") }
    TvHint { visible: foot.writing; button: foot.digits ? ui.menuKey : qsTr("OK"); action: qsTr("Keyboard") }
    Item { Layout.fillWidth: true }
    Rectangle {
        visible: !!news.text
        Layout.minimumWidth: 0
        Layout.preferredWidth: news.implicitWidth + 28*ui.scale
        Layout.topMargin: -8*ui.scale
        Layout.bottomMargin: Layout.topMargin
        implicitHeight: news.implicitHeight + 16*ui.scale
        radius: 9*ui.scale
        color: ui.fg
        C.Label {
            id: news
            objectName: "pageNews"
            anchors { left: parent.left; right: parent.right; margins: 14*ui.scale; verticalCenter: parent.verticalCenter }
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: ui.bg
            font.pixelSize: Math.round(17*ui.scale)
        }
    }
    Item { Layout.fillWidth: true }
    TvHint { visible: !!foot.leave; button: qsTr("Back"); action: foot.leave }
}
