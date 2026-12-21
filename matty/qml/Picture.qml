import QtQuick

// AnimatedImage uses QMovie and ignores EXIF orientation even with
// autoTransform enabled. Use the still reader for photos and lazy-load
// a looping player only for animated sources.
Item {
    id: picture
    property string path
    property int fillMode: Image.PreserveAspectFit
    property int horizontalAlignment: Image.AlignHCenter
    property bool playing: visible
    property bool paused: false
    property string source: ""
    property bool warm: false
    readonly property bool animated: source.startsWith("file:///proc/self/fd/") ||
        source.startsWith("data:image/gif;") || (source.startsWith("data:image/webp;") && media.animatedWebp(path))
    readonly property bool gifReady: status === Image.Ready && source.startsWith("file:///proc/self/fd/")
    readonly property var frame: animated ? animation.item : still
    readonly property int status: frame?.status ?? Image.Null
    readonly property size sourceSize: frame?.sourceSize ?? Qt.size(0,0)
    readonly property real paintedWidth: frame?.paintedWidth ?? 0
    readonly property real paintedHeight: frame?.paintedHeight ?? 0
    readonly property int frameCount: animation.item?.frameCount ?? 0
    readonly property int currentFrame: animation.item?.currentFrame ?? 0

    function show(src) {
        // The provider publishes only decoded images. Fetch those synchronously
        // so scrolling back to a known preview needs neither a fade nor a job.
        warm = src.startsWith("image://matty-preview/")
        source = src
    }
    onPathChanged: show(path ? media.image(path) : "")
    Connections {
        target: media
        function onReady(key,src) { if (key === picture.path) picture.show(src) }
    }
    Connections { target: client; function onSessionEnded() { picture.source = "" } }

    Image {
        id: still
        anchors.fill: parent
        source: picture.animated ? "" : picture.source
        cache: false
        autoTransform: true
        asynchronous: !picture.warm
        fillMode: picture.fillMode
        horizontalAlignment: picture.horizontalAlignment
    }
    Loader {
        id: animation
        anchors.fill: parent
        active: picture.animated
        sourceComponent: AnimatedImage {
            source: picture.animated ? picture.source : ""
            cache: false
            playing: picture.playing
            paused: picture.paused
            fillMode: picture.fillMode
            horizontalAlignment: picture.horizontalAlignment
        }
    }
}
