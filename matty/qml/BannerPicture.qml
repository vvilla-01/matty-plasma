import QtQuick

// The same viewport draws a still or every frame of a GIF. A new crop needs no new image.
Rectangle {
    id: frame
    property string picture: ""
    property var crop: []
    property bool playing: true
    property bool covered: false
    readonly property bool paused: photo.paused
    readonly property bool ready: photo.status === Image.Ready
    readonly property bool failed: photo.status === Image.Error
    readonly property var part: crop.length === 4 ? crop : [0, 0, 1, 1]
    readonly property real ratio: Math.max(1, photo.implicitWidth) / Math.max(1, photo.implicitHeight)
    color: ui.subtle
    clip: true

    // Let the transition complete before holding the current frame. The source,
    // authenticated crop and position survive a dialog opening over the sheet.
    Timer {
        id: linger
        interval: 1000
        running: frame.covered && frame.playing && frame.visible
        onTriggered: if (frame.covered) photo.paused = true
    }
    onCoveredChanged: if (!covered) photo.paused = false
    onPlayingChanged: if (!playing) photo.paused = false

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
