import QtQuick

// A line of a card on a profile: what it is, a line about it, and what stands at its end.
Item {
    id: line
    required property string glyph
    required property string title
    property string detail: ""
    property color ink: ui.fg
    default property alias end: tail.data
    readonly property real edge: Math.round(14 * ui.scale)
    implicitHeight: Math.max(Math.round((client.bigscreen ? 66 : 56) * ui.scale), words.height + Math.round(16 * ui.scale))
    height: implicitHeight
    Rectangle {
        id: mark
        x: line.edge
        anchors.verticalCenter: parent.verticalCenter
        width: Math.round((client.bigscreen ? 44 : 38) * ui.scale)
        height: width
        radius: width / 2
        color: Qt.alpha(ui.fg, .08)
        MediaGlyph {
            anchors.centerIn: parent
            width: client.bigscreen ? Math.round(parent.width * .54) : ui.barIcon
            height: width
            glyph: line.glyph
            ink: line.ink
        }
    }
    Column {
        id: words
        x: mark.x + mark.width + Math.round(12 * ui.scale)
        width: Math.max(0, tail.x - x - (tail.width ? Math.round(8 * ui.scale) : 0))
        anchors.verticalCenter: parent.verticalCenter
        spacing: Math.round(1 * ui.scale)
        ExtraText { width: parent.width; text: line.title; font.weight: Font.DemiBold; maximumLineCount: 2; elide: Text.ElideRight }
        ExtraText {
            width: parent.width
            visible: !!text
            text: line.detail
            color: ui.muted
            font.pixelSize: Math.round((client.bigscreen ? 15 : 13) * ui.scale)
            maximumLineCount: 2
            elide: Text.ElideRight
        }
    }
    Row {
        id: tail
        anchors.right: parent.right
        anchors.rightMargin: line.edge
        anchors.verticalCenter: parent.verticalCenter
    }
}
