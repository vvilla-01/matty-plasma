import QtQuick
import org.kde.kirigami as K

// One attachment in the viewer. A page beside the current one only shows what
// is here already, so that looking at it asks the server for nothing.
Item {
    id: sheet
    required property var file
    // The full picture belongs to the current page and to the one that leaves.
    property bool full: false
    property bool current: false
    property real zoom: 1
    property real panX: 0
    property real panY: 0
    readonly property string key: file.inlineKey || (file.id ? "files/"+file.id : "")
    // Where its smaller copy may be, best first.
    readonly property var copies: [file.preview || file.inlineKey, file.video ? "files/"+file.id+"/still" : "", file.miniature]
    readonly property int status: photo.status
    readonly property real density: Window.window?.devicePixelRatio || 1
    // Pixels of the original. The small copies are at most 1080 wide or high.
    readonly property size natural: {
        const copy=photo.status===Image.Ready ? photo : under.exact ? under : null
        const known=Math.max(file.width || 0, file.height || 0)
        if (copy && copy.sourceSize.width>0 && copy.sourceSize.height>0) {
            const size=copy.sourceSize
            const grow=Math.max(1, known/Math.max(size.width,size.height))
            return Qt.size(size.width*grow, size.height*grow)
        }
        return known ? Qt.size(file.width,file.height) : Qt.size(0,0)
    }
    readonly property bool sized: natural.width>0 && natural.height>0
    readonly property real contain: sized ? Math.min(width/natural.width, height/natural.height) : 0
    // On a television a small picture fills the screen. On a desktop the
    // window only ever makes a picture smaller.
    readonly property real fit: client.bigscreen || file.video ? contain : Math.min(contain, 1/density)
    readonly property real fitWidth: natural.width*fit
    readonly property real fitHeight: natural.height*fit
    readonly property real maxZoom: fit>0 ? Math.max(6, 2*contain/fit, 3/(density*fit)) : 6
    clip: true

    Item {
        id: box
        // Whole pixels at rest, or a picture in its own size would blur.
        x: Math.round((sheet.width-width)/2*sheet.density)/sheet.density+sheet.panX
        y: Math.round((sheet.height-height)/2*sheet.density)/sheet.density+sheet.panY
        width: sheet.fitWidth*sheet.zoom
        height: sheet.fitHeight*sheet.zoom

        Picture {
            id: under
            anchors.fill: parent
            readonly property bool exact: status===Image.Ready && path!==sheet.file.miniature
            // The tiny copy inside a post is square, whatever the picture is.
            fillMode: Image.Stretch
            playing: false
            function pick() {
                const best=sheet.copies.find(key=>key && media.holds(key)) || ""
                // A GIF has no smaller copy. Do not open the same one twice.
                if (!sheet.full || best!==sheet.key) path=best
            }
            Component.onCompleted: pick()
            Connections {
                target: sheet
                function onCopiesChanged() { under.pick() }
            }
            Connections {
                target: media
                enabled: !under.exact
                function onReady(key) { if (sheet.copies.includes(key)) under.pick() }
            }
            visible: photo.status!==Image.Ready
        }
        Picture {
            id: photo
            objectName: sheet.current ? "galleryPhoto" : ""
            anchors.fill: parent
            path: sheet.full && !sheet.file.video ? sheet.key : ""
            playing: sheet.current
            mipmap: true
        }
    }
    Rectangle {
        // Nothing to show yet: a quiet sheet of the right shape.
        anchors.centerIn: parent
        visible: !sheet.current && photo.status!==Image.Ready && under.status!==Image.Ready
        width: sheet.fitWidth || Math.min(sheet.width,sheet.height)/2
        height: sheet.fitHeight || width
        color: "#14181f"
        K.Icon {
            anchors.centerIn: parent
            width: Math.min(64*ui.scale, parent.width, parent.height)
            height: width
            source: sheet.file.video ? "video-x-generic" : "image-x-generic"
            color: "#91a0b3"
            isMask: true
        }
    }
    Rectangle {
        anchors.centerIn: parent
        visible: !!sheet.file.video && !sheet.current
        width: 64*ui.scale
        height: width
        radius: width/2
        color: "#b0000000"
        MediaGlyph {
            anchors.centerIn: parent
            active: parent.visible
            width: parent.width*.56
            height: width
            glyph: "media-playback-start"
            ink: "white"
        }
    }
}
