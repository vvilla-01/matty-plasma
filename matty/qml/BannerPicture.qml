import QtQuick

// The same viewport draws a still or every frame of a GIF. A new crop needs no new image.
Rectangle {
    id: frame
    property string picture: ""
    property var crop: []
    property bool playing: true
    readonly property bool ready: photo.status === Image.Ready
    readonly property bool failed: photo.status === Image.Error
    readonly property var part: crop.length === 4 ? crop : [0, 0, 1, 1]
    readonly property real ratio: Math.max(1, photo.implicitWidth) / Math.max(1, photo.implicitHeight)
    color: ui.subtle
    clip: true

    AnimatedImage {
        id: photo
        source: frame.picture
        cache: false
        playing: frame.playing && visible
        width: Math.max(frame.width / frame.part[2], frame.height * frame.ratio / frame.part[3])
        height: width / frame.ratio
        x: Math.max(frame.width - width, Math.min(0, frame.width / 2 - (frame.part[0] + frame.part[2] / 2) * width))
        y: Math.max(frame.height - height, Math.min(0, frame.height / 2 - (frame.part[1] + frame.part[3] / 2) * height))
    }
}
