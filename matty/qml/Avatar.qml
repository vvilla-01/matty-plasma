import QtQuick
import QtQuick.Controls as C
import QtQuick.Effects
import org.kde.kirigami as K
Item {
    id: face
    required property var user
    property int size: 36 * ui.scale
    // What the picture lies on. The dot of the presence is cut out of the picture with it.
    property color ground: ui.panel
    property bool presence: true
    property string status: user?.status || ""
    property var extra: { let rev = plugin.revision; return user?.id ? plugin.person(user.id) : ({}) }
    readonly property string voiceLabel: !extra.voice ? "" : extra.deafened ? qsTr("Voice deafened") :
                                         extra.muted ? qsTr("Voice muted") : qsTr("In voice")
    readonly property string presenceLabel: ({online:qsTr("Online"),away:qsTr("Away"),
                                              dnd:qsTr("Do not disturb"),offline:qsTr("Offline")})[status] || ""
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
            visible: image.status!==Image.Ready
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
            // The software renderer cannot draw the shader mask. Keep the photo visible.
            // It is several times as large as this. Without smaller copies its lines break up.
            mipmap: true
            layer.enabled: status===Image.Ready && GraphicsInfo.api!==GraphicsInfo.Software
            layer.smooth: true
            // As it comes, the mask counts every touched pixel as inside, and the circle gets steps.
            layer.effect: MultiEffect {
                maskEnabled: true
                maskSource: mask
                maskThresholdMin: .5
                maskSpreadAtMin: 1
            }
        }
        Rectangle { id: mask; anchors.fill: parent; radius: width/2; layer.enabled: true; layer.smooth: true; visible: false }
    }
    Rectangle {
        // One pixel of it lies on the picture. Two soft edges side by side let the ground through.
        anchors.fill: parent; anchors.margins: -2
        radius: width/2; color: "transparent"; border.width: 3; border.color: "#ee4f63"; visible: !!face.extra.live
    }
    Rectangle {
        visible: face.presence && (!!face.status || !!face.extra.voice)
        width: face.size * (face.extra.voice ? .5 : .34)
        height: width
        radius: width/2
        anchors { right: parent.right; bottom: parent.bottom; margins: -1 }
        color: ({online:"#169866",away:"#dc971f",dnd:"#d64550"})[face.status] || "#758198"
        border.color: face.ground
        border.width: 2
        K.Icon { anchors.fill: parent; anchors.margins: 3; visible: !!face.extra.voice; isMask: true; color: "white"; source: face.extra.deafened ? "audio-volume-muted" : face.extra.muted ? "microphone-sensitivity-muted" : "audio-input-microphone" }
    }
}
