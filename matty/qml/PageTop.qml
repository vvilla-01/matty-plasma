import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// The top of a page that fills the television: what it is, whose, and the way out of it.
RowLayout {
    id: head
    property string title
    // Over the title. The server, unless the page is about something else.
    property string over: client.signedIn ? ui.serverName : ""
    property string about: ""
    property string glyph: ""
    property string leave: qsTr("Close")
    property string leaveGlyph: "dialog-close"
    property bool busy: false
    property alias closeButton: dismiss
    // More buttons, beside the way out.
    default property alias actions: more.data
    readonly property real u: ui.scale
    signal dismissed()
    spacing: 16*u

    component Words: C.Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        visible: !!text
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: ui.muted
        font.pixelSize: Math.round(15*head.u)
    }
    Rectangle {
        visible: !!head.glyph
        Layout.preferredWidth: Math.round(54*head.u)
        Layout.preferredHeight: Layout.preferredWidth
        radius: 15*head.u
        color: ui.tint
        MediaGlyph {
            anchors.centerIn: parent
            width: Math.round(28*head.u)
            height: width
            tv: true
            glyph: head.glyph
            ink: ui.accent
        }
    }
    ColumnLayout {
        spacing: 0
        Words { text: head.over }
        Words {
            objectName: "pageTitle"
            text: head.title
            color: ui.fg
            font.pixelSize: Math.round(28*head.u)
            font.weight: Font.DemiBold
        }
        Words { text: head.about }
    }
    SpinningMark {
        visible: head.busy
        Layout.preferredWidth: Math.round(34*head.u)
        Layout.preferredHeight: Layout.preferredWidth
    }
    RowLayout {
        id: more
        spacing: 10*head.u
        // Not by which of them are visible: inside a hidden row none of them is.
        visible: children.length > 0
    }
    AdaptiveButton {
        id: dismiss
        objectName: "pageClose"
        visible: !!head.leave
        title: head.leave
        glyph: head.leaveGlyph
        enabled: !head.busy
        onTriggered: head.dismissed()
    }
}
