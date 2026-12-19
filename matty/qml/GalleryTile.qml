import QtQuick
import QtQuick.Controls as C
import org.kde.kirigami as K

Item {
    id: tile
    required property var file
    readonly property bool gifReady: !!file.gif && still.gifReady
    signal openRequested()
    signal saveRequested()
    implicitHeight: preview.height + caption.height

    C.AbstractButton {
        id: preview
        width: parent.width
        height: Math.round(Math.max(80*ui.scale, Math.min(300*ui.scale, width/tile.file.aspect)))
        onClicked: tile.openRequested()
        Accessible.name: (tile.file.video ? qsTr("Play %1") : qsTr("View %1")).arg(tile.file.name)
        background: Rectangle {
            radius: 8*ui.scale
            color: ui.subtle
            border.width: preview.visualFocus || preview.hovered ? 2 : 0
            border.color: ui.accent
        }
        Image {
            anchors.fill: parent
            anchors.margins: 3
            source: still.opacity<1 ? tile.file.miniature : ""
            cache: false
        }
        K.Icon {
            visible: !tile.file.video && !tile.file.miniature && still.status!==Image.Ready
            anchors.centerIn: parent
            source: "image-x-generic"
            width: 34*ui.scale
            height: width
        }
        Picture {
            id: still
            anchors.fill: parent
            anchors.margins: 3
            path: tile.file.preview
            playing: visible && (!tile.file.gif || client.settings.autoplayGifs !== false)
            opacity: status===Image.Ready ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 170 } }
        }
        Rectangle {
            visible: !!tile.file.video
            anchors.centerIn: parent
            width: 46*ui.scale
            height: width
            radius: width/2
            color: "#b0000000"
            K.Icon {
                anchors.centerIn: parent
                width: 24*ui.scale
                height: width
                source: "media-playback-start"
                isMask: true
                color: "white"
            }
        }
    }
    Item {
        id: caption
        width: parent.width
        height: save.implicitHeight
        anchors.top: preview.bottom
        C.Label {
            anchors { left: parent.left; right: save.left; verticalCenter: parent.verticalCenter }
            text: tile.file.name
            textFormat: Text.PlainText
            color: ui.muted
            font.pixelSize: 13*ui.scale
            elide: Text.ElideMiddle
        }
        ActionIcon {
            id: save
            anchors.right: parent.right
            glyph: "document-save"
            tip: qsTr("Save file")
            onClicked: tile.saveRequested()
        }
    }
}
