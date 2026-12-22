import QtQuick
import org.kde.kirigami as K

Image {
    id: mark
    source: "../matty.svg"
    sourceSize.width: 512
    fillMode: Image.PreserveAspectFit
    smooth: true
    mipmap: true
    readonly property bool moving: visible && Window.window && Window.window.visible &&
                                   Window.window.visibility !== Window.Minimized &&
                                   K.Units.shortDuration>0 && K.Units.longDuration>0
    // Keep motion on Qt's render thread during the wallet lookup.
    RotationAnimator on rotation {
        running: mark.moving
        from: 0
        to: 360
        loops: Animation.Infinite
        duration: 1170
        easing.type: Easing.BezierSpline
        easing.bezierCurve: [.26,.12, .48,1, 1,1]
    }
}
