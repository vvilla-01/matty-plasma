import QtQuick

// How far down a list on a television is. Nobody can take hold of it, and it takes no focus.
Rectangle {
    id: bar
    required property Flickable flick
    visible: flick.contentHeight > flick.height + 1
    width: Math.round(4*ui.scale)
    radius: width/2
    color: ui.line
    Rectangle {
        readonly property var area: bar.flick.visibleArea
        width: parent.width
        height: Math.max(12*ui.scale, parent.height*(area.heightRatio || 0))
        y: Math.min(parent.height - height, Math.max(0, parent.height*(area.yPosition || 0)))
        radius: width/2
        color: Qt.alpha(ui.accent, .75)
    }
}
