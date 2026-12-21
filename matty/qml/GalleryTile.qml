import QtQuick
import QtQuick.Controls as C
import org.kde.kirigami as K

Item {
    id: tile
    required property var file
    property bool inView: true
    readonly property bool gifReady: !!file.gif && still.gifReady
    // Reserve the server's dimensions before decoding. A rotated photo or
    // video still can have a different shape than its file metadata.
    readonly property real aspect: {
        const frame = still.status === Image.Ready ? still : file.hasDimensions ? null : thumbnail
        if (frame && frame.sourceSize.width > 0 && frame.sourceSize.height > 0)
            return frame.sourceSize.width / frame.sourceSize.height
        return file.aspect
    }
    signal openRequested()
    signal saveRequested()
    objectName: "mediaTile-"+file.id

    C.AbstractButton {
        id: preview
        anchors.fill: parent
        onClicked: tile.openRequested()
        Accessible.name: (tile.file.video ? qsTr("Play %1") : qsTr("View %1")).arg(tile.file.name)
        background: Rectangle {
            radius: 8*ui.scale
            color: still.status === Image.Ready || thumbnail.status === Image.Ready ? "transparent" : ui.subtle
        }
        Image {
            id: thumbnail
            anchors.fill: parent
            source: still.opacity<1 ? tile.file.miniature : ""
            fillMode: Image.PreserveAspectFit
            autoTransform: true
            cache: false
        }
        K.Icon {
            visible: !tile.file.video && thumbnail.status!==Image.Ready && still.status!==Image.Ready
            anchors.centerIn: parent
            source: "image-x-generic"
            width: Math.min(34*ui.scale, tile.width, tile.height)
            height: width
        }
        Picture {
            id: still
            anchors.fill: parent
            property string missing: ""
            path: tile.file.video && missing===tile.file.preview ? "files/"+tile.file.id+"/still" : tile.file.preview
            onStatusChanged: if (status===Image.Error && tile.file.video && path===tile.file.preview) missing=path
            Connections {
                target: media
                enabled: !!tile.file.video
                function onPreviewMissing(key) { if (key===still.path) still.missing=key }
            }
            playing: !tile.file.gif || client.settings.autoplayGifs !== false
            paused: !!tile.file.gif && !tile.inView
            opacity: status===Image.Ready ? 1 : 0
            Behavior on opacity {
                enabled: !still.warm && tile.inView && still.status===Image.Ready
                NumberAnimation { duration: 150 }
            }
        }
        Rectangle {
            visible: !!tile.file.video
            anchors.centerIn: parent
            width: Math.min((client.bigscreen ? 54 : 46)*ui.scale, tile.width, tile.height)
            height: width
            radius: width/2
            color: "#b0000000"
            MediaGlyph {
                anchors.centerIn: parent
                active: !!tile.file.video
                width: parent.width * (client.bigscreen ? .56 : .52)
                height: width
                glyph: "media-playback-start"
                ink: "white"
            }
        }
        Rectangle {
            anchors.fill: parent
            visible: preview.visualFocus || preview.hovered
            color: "transparent"
            border.width: 2
            border.color: ui.accent
        }
    }
    // Reveal the shortcut over the preview without growing the message.
    // The full gallery always offers Save, including on touch and TV.
    HoverHandler { id: pointer }
    Rectangle {
        anchors { right: parent.right; top: parent.top; margins: 7*ui.scale }
        width: save.implicitWidth
        height: width
        radius: 7*ui.scale
        color: Qt.alpha(ui.panel,.96)
        visible: Math.min(tile.width, tile.height) >= width + 14*ui.scale &&
                 (pointer.hovered || preview.activeFocus || save.activeFocus)
        ActionIcon {
            id: save
            mediaAction: true
            anchors.fill: parent
            glyph: "document-save"
            tip: qsTr("Save file")
            Accessible.name: qsTr("Save %1").arg(tile.file.name)
            onClicked: tile.saveRequested()
        }
    }
}
