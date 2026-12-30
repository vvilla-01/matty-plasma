import QtQuick
import org.kde.kirigami as K

// A video that ended shows the picture it has in the chat or the list. Its own
// last picture is often black. Without the other one, that one stays.
Rectangle {
    id: cover
    property bool shown: false
    property alias source: picture.source
    readonly property bool up: shown && picture.status===Image.Ready
    color: "#07090c"
    opacity: 0
    visible: opacity>0
    onUpChanged: {
        fade.stop()
        // A replay already has its first picture, so nothing fades there.
        if (up) fade.start()
        else opacity=0
    }
    NumberAnimation {
        id: fade
        target: cover
        property: "opacity"
        to: 1
        duration: Math.min(200,K.Units.longDuration)
        easing.type: Easing.OutQuad
    }
    Image {
        id: picture
        anchors.fill: parent
        fillMode: Image.PreserveAspectFit
        cache: false
        mipmap: true
    }
}
