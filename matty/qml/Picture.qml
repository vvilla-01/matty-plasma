import QtQuick

// Lazy-load a looping player only for moving pictures.
Item {
    id: root
    property string path
    property int fillMode: Image.PreserveAspectFit
    property int horizontalAlignment: Image.AlignHCenter
    property bool playing: visible
    property bool paused: false
    property bool mipmap: false
    property string source: ""
    property bool warm: false
    property bool failed: false
    // In the chat and the GIF picker, a mark in the corner says which way the picture came.
    property bool marked: false
    readonly property bool animated: source.startsWith("movie:")
    readonly property bool gifReady: status === Image.Ready && animated
    readonly property var frame: animated ? animation.item : still
    readonly property int status: failed || animation.item?.failed ? Image.Error : frame?.status ?? Image.Null
    readonly property size sourceSize: frame?.sourceSize ?? Qt.size(0,0)
    readonly property real paintedWidth: frame?.paintedWidth ?? 0
    readonly property real paintedHeight: frame?.paintedHeight ?? 0
    readonly property int frameCount: animation.item?.reelLength ?? 0
    readonly property int currentFrame: animation.item?.reelFrame ?? 0

    function show(src) {
        // The provider publishes only decoded images. Fetch those synchronously
        // so scrolling back to a known preview needs neither a fade nor a job.
        failed = false
        warm = src.startsWith("image://matty-preview/")
        source = src
    }
    onPathChanged: show(path ? media.image(path) : "")
    Connections {
        target: media
        function onReady(key,src) { if (key === root.path) root.show(src) }
        function onUnreadable(key) { if (key === root.path) root.failed = true }
    }
    Connections { target: client; function onSessionEnded() { root.source = "" } }

    Image {
        id: still
        anchors.fill: parent
        source: root.animated ? "" : root.source
        cache: false
        asynchronous: !root.warm
        fillMode: root.fillMode
        horizontalAlignment: root.horizontalAlignment
        mipmap: root.mipmap
    }
    // The picture can be smaller than its room, or cut off by it.
    Loader {
        id: seen
        width: Math.min(root.width, root.paintedWidth)
        height: Math.min(root.height, root.paintedHeight)
        x: root.horizontalAlignment===Image.AlignLeft ? 0 : (root.width-width)/2
        y: (root.height-height)/2
        z: 1
        active: root.marked && root.status===Image.Ready && Math.min(width, height)>=36*ui.scale
        sourceComponent: Item {
            WayMark {
                anchors { left: parent.left; bottom: parent.bottom; margins: Math.round((width<18*ui.scale ? 3 : 5)*ui.scale) }
                way: root.source ? media.way(root.path) : ""
                room: Math.min(seen.width, seen.height)
            }
        }
    }
    Loader {
        id: animation
        anchors.fill: parent
        active: root.animated
        sourceComponent: Movie {
            picture: root.animated ? root.source : ""
            playing: root.playing
            paused: root.paused
            fillMode: root.fillMode
            horizontalAlignment: root.horizontalAlignment
        }
    }
}
