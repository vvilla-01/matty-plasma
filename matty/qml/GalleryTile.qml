import QtQuick
import QtQuick.Controls as C
import org.kde.kirigami as K

Item {
    id: tile
    required property var file
    readonly property bool gifReady: !!file.gif && still.gifReady
    signal openRequested()
    signal saveRequested()
    implicitHeight: preview.height
    objectName: "mediaTile-"+file.id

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
    // Reveal the shortcut over the preview without growing the message.
    // The full gallery always offers Save, including on touch and TV.
    HoverHandler { id: pointer }
    Rectangle {
        anchors { right: parent.right; top: parent.top; margins: 7*ui.scale }
        width: save.implicitWidth
        height: width
        radius: 7*ui.scale
        color: Qt.alpha(ui.panel,.96)
        visible: pointer.hovered || preview.activeFocus || save.activeFocus
        ActionIcon {
            id: save
            anchors.fill: parent
            glyph: "document-save"
            tip: qsTr("Save file")
            Accessible.name: qsTr("Save %1").arg(tile.file.name)
            onClicked: tile.saveRequested()
        }
    }
}
