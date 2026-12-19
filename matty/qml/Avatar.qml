import QtQuick
import QtQuick.Controls as C
import QtQuick.Effects
import org.kde.kirigami as K
Item {
    id: face
    required property var user
    property int size: 36 * ui.scale
    property bool presence: true
    readonly property var extra: { let rev = plugin.revision; return user?.id ? plugin.person(user.id) : ({}) }
    implicitWidth: size
    implicitHeight: size
    width: size
    height: size
    Rectangle {
        anchors.fill: parent
        radius: width/2
        color: Qt.alpha(ui.personColor(face.user?.id),.18)
        C.Label {
            anchors.centerIn: parent
            color: ui.personColor(face.user?.id)
            font.pixelSize: face.size * .37
            font.weight: Font.DemiBold
            textFormat: Text.PlainText
            text: ui.fullname(face.user).split(" ").slice(0,2).map(s=>s.charAt(0)).join("").toUpperCase()
        }
        Picture {
            id: image
            path: face.user?.id && !client.isDemo ? "users/"+face.user.id+"/image?_="+(face.user.last_picture_update||0) : ""
            anchors.fill: parent
            fillMode: Image.PreserveAspectCrop
            layer.enabled: status===Image.Ready
            layer.effect: MultiEffect { maskEnabled: true; maskSource: mask }
        }
        Rectangle { id: mask; anchors.fill: parent; radius: width/2; layer.enabled: true; visible: false }
    }
    Rectangle {
        anchors.fill: parent; anchors.margins: -2
        radius: width/2; color: "transparent"; border.width: 2; border.color: "#ee4f63"; visible: !!face.extra.live
    }
    Rectangle {
        visible: face.presence && !!face.user?.status
        width: face.size * (face.extra.voice ? .5 : .34)
        height: width
        radius: width/2
        anchors { right: parent.right; bottom: parent.bottom; margins: -1 }
        color: ({online:"#22b681",away:"#e8ad41",dnd:"#eb5960"})[face.user?.status] || "#8c96a6"
        border.color: ui.panel
        border.width: 2
        K.Icon { anchors.fill: parent; anchors.margins: 3; visible: !!face.extra.voice; isMask: true; color: "white"; source: face.extra.deafened ? "audio-volume-muted" : face.extra.muted ? "microphone-sensitivity-muted" : "audio-input-microphone" }
    }
}
