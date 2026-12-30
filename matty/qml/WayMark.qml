import QtQuick
import QtQuick.Controls as C

// The small mark in the corner of a picture in the chat or the GIF picker: a faint shield on what
// the server handed out, a warning, less faint, on what came straight from another site. Drawn over
// the picture and never in it. Browsers draw the same (pictureWay.ts in Matty Plugin).
Item {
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
    opacity: site ? .95 : .62
    Accessible.role: Accessible.Graphic
    Accessible.name: site ? words : qsTr("Through your server")
    Accessible.ignored: !site

    // No Shape: without a graphics card Qt draws one that is scrolled out of its list as if it
    // were in no list at all.
    Image {
        anchors.fill: parent
        source: mark.way ? mark.site ? "way-site.svg" : "way-server.svg" : ""
        sourceSize.width: Math.ceil(mark.width*Screen.devicePixelRatio)
    }
    HoverHandler { id: pointer; enabled: mark.site && !client.bigscreen }
    C.ToolTip.visible: pointer.hovered
    C.ToolTip.delay: 400
    C.ToolTip.text: words
}
