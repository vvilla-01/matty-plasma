import QtQuick

// The face of something to press on and off: a part of the week, or a day. What is on is filled, also on a
// television, so the keys show as a ring round the outside, clear of it.
Item {
    id: choice
    required property bool on
    required property bool ringed
    property bool pointed: false
    property color rest: "transparent"
    // Stronger than other lines, so that what is still to press shows on black too.
    property color edge: Qt.alpha(ui.muted, .5)
    // What is drawn on it, under the words.
    default property alias marks: face.data
    readonly property bool tv: client.bigscreen
    readonly property real corner: Math.round((tv ? 9 : 7)*ui.scale)
    Rectangle {
        id: face
        anchors.fill: parent
        anchors.margins: choice.ringed ? Math.ceil((choice.tv ? 5 : 4)*ui.scale) : 0
        radius: choice.corner - anchors.margins/2
        color: choice.on ? ui.accent : choice.pointed && !choice.tv ? ui.subtle : choice.rest
        border.color: choice.on || (choice.pointed && !choice.tv) ? ui.accent : choice.edge
    }
    Rectangle {
        anchors.fill: parent
        visible: choice.ringed
        color: "transparent"
        radius: choice.corner + Math.round(ui.scale)
        border.color: ui.fg
        border.width: Math.ceil((choice.tv ? 3 : 2)*ui.scale)
    }
}
