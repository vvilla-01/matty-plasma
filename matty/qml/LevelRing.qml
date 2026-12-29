import QtQuick
import QtQuick.Controls as C
import QtQuick.Shapes

// Somebody's level in a ring that fills on the way to the next. The words beside it say the same.
Item {
    id: ring
    required property int level
    required property real progress
    required property color ink
    property color track: Qt.alpha(ui.fg, .14)
    readonly property real line: Math.round(4 * ui.scale)
    implicitWidth: Math.round((client.bigscreen ? 56 : 48) * ui.scale)
    implicitHeight: implicitWidth
    component Arc: ShapePath {
        id: arc
        required property real part
        strokeWidth: ring.line
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        PathAngleArc {
            centerX: ring.width / 2
            centerY: ring.height / 2
            radiusX: (ring.width - ring.line) / 2
            radiusY: radiusX
            startAngle: -90
            sweepAngle: 360 * arc.part
        }
    }
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        antialiasing: true
        Arc { part: 1; strokeColor: ring.track }
        Arc { part: Math.max(.001, Math.min(1, ring.progress)); strokeColor: ring.progress > 0 ? ring.ink : "transparent" }
    }
    C.Label {
        anchors.centerIn: parent
        text: ring.level
        textFormat: Text.PlainText
        color: ui.fg
        font.pixelSize: Math.round(ring.width * (ring.level > 99 ? .27 : .35))
        font.weight: Font.DemiBold
        Accessible.ignored: true
    }
}
