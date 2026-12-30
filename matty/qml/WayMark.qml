import QtQuick
import QtQuick.Shapes
import QtQuick.Controls as C

// The small mark in the corner of a picture in the chat or the GIF picker: a faint shield on what
// the server handed out, a warning, less faint, on what came straight from another site. Drawn over
// the picture and never in it. Browsers draw the same (pictureWay.ts in Matty Plugin).
Rectangle {
    id: mark
    // As media.way() says it.
    property string way
    // The shorter side of the picture.
    property real room: 200*ui.scale
    readonly property bool site: way==="site"
    readonly property string words: qsTr("Straight from another site, not through your server")
    objectName: "wayMark"
    visible: !!way
    width: Math.round(Math.max(14, Math.min(client.bigscreen ? 24 : 18, .17*room/ui.scale))*ui.scale)
    height: width
    radius: .27*width
    color: site ? "#9e000000" : "#6b000000"
    opacity: site ? .95 : .62
    Accessible.role: Accessible.Graphic
    Accessible.name: site ? words : qsTr("Through your server")
    Accessible.ignored: !site

    Shape {
        preferredRendererType: Shape.CurveRenderer
        antialiasing: true
        anchors.centerIn: parent
        width: 24
        height: 24
        scale: .72*mark.width/24
        ShapePath {
            strokeColor: mark.site ? "#ffc233" : "white"
            strokeWidth: 2
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            fillColor: "transparent"
            PathSvg {
                path: mark.site ? "M12 4 L2.8 19.6 H21.2 Z M12 10.2 V14.2 M12 16.9 H12.01" :
                    "M12 3.2 L5 5.9 V11.2 C5 15.6 7.9 19.4 12 20.8 C16.1 19.4 19 15.6 19 11.2 V5.9 Z"
            }
        }
    }
    HoverHandler { id: pointer; enabled: mark.site && !client.bigscreen }
    C.ToolTip.visible: pointer.hovered
    C.ToolTip.delay: 400
    C.ToolTip.text: words
}
