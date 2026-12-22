import QtQuick
import QtQuick.Shapes
import org.kde.kirigami as K

Rectangle {
    id: cover
    objectName: "launchSplash"
    required property bool waiting
    signal skip()
    readonly property bool motion: K.Units.longDuration>0 && K.Units.shortDuration>0
    readonly property real diameter: Math.round(Math.min((ui.tv ? 112 : 92)*ui.scale, Math.min(width,height)*.23))
    color: ui.bg
    visible: opacity>0
    enabled: waiting
    opacity: waiting ? 1 : 0
    Behavior on opacity {
        enabled: cover.motion
        NumberAnimation { duration: Math.min(300,K.Units.longDuration*1.35); easing.type: Easing.InOutQuad }
    }
    Accessible.role: Accessible.Animation
    Accessible.name: qsTr("Opening Matty")
    // Bound the cover even if an account takes an unusually long time.
    // Retry, Cancel and the normal connection status remain available.
    Timer { running: cover.waiting; interval: 4000; onTriggered: cover.skip() }
    Item {
        anchors.centerIn: parent
        width: cover.diameter
        height: width
        scale: 1 + .1*(1-cover.opacity)
        Shape {
            id: aura
            anchors.centerIn: parent
            width: parent.width * 4
            height: width
            ShapePath {
                strokeColor: "transparent"
                fillGradient: RadialGradient {
                    centerX: aura.width/2
                    centerY: aura.height/2
                    focalX: centerX
                    focalY: centerY
                    centerRadius: aura.width/2
                    GradientStop { position: 0; color: Qt.alpha(ui.accent,.49) }
                    GradientStop { position: .27; color: Qt.alpha(ui.accent,.26) }
                    GradientStop { position: .58; color: Qt.alpha(ui.accent,.075) }
                    GradientStop { position: 1; color: "transparent" }
                }
                PathRectangle { width: aura.width; height: aura.height }
            }
            SequentialAnimation on opacity {
                running: mark.moving
                loops: Animation.Infinite
                OpacityAnimator { from: .62; to: 1; duration: 690; easing.type: Easing.InOutSine }
                OpacityAnimator { from: 1; to: .62; duration: 690; easing.type: Easing.InOutSine }
            }
        }
        SpinningMark {
            id: mark
            objectName: "startupMark"
            anchors.fill: parent
        }
    }
    MouseArea { anchors.fill: parent; onClicked: cover.skip() }
}
