import QtQuick

// The top of a column on the desktop, in the colour that goes on from the title bar. Each column
// has one of the same height, so that the line below them is a single one from edge to edge.
Rectangle {
    visible: !ui.tv
    width: parent.width
    height: ui.headHeight
    color: ui.head
    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: ui.headEdge
    }
}
