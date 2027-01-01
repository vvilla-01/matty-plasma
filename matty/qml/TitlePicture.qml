import QtQuick
import QtQuick.Effects
import org.kde.kirigami as K

// The picture of a movie, a show or a game that somebody plans. The icon of its kind is there
// before it is, and stays when the server has none to give.
Item {
    id: title
    required property string ref
    required property string category
    // backdrop or cover, as the server calls the wide one and the tall one.
    property string size: "backdrop"
    property bool wanted: visible
    property bool framed: true
    property real radius: 0
    property real topRight: radius
    property real bottomLeft: radius
    property real bottomRight: radius
    property real iconSize: 40*ui.scale
    readonly property bool loaded: art.status===Image.Ready
    property int arrivals: 0
    // The software renderer has no masks. There the corners stay square.
    layer.enabled: visible && framed && GraphicsInfo.api!==GraphicsInfo.Software
    layer.smooth: true
    layer.effect: MultiEffect {
        maskEnabled: true
        maskSource: shape
        maskThresholdMin: .5
        maskSpreadAtMin: 1
    }
    Connections {
        target: plugin
        enabled: title.wanted
        function onImagesChanged() { title.arrivals++ }
    }
    Rectangle {
        anchors.fill: parent
        visible: title.framed && !title.loaded
        color: Qt.tint(ui.panel,ui.tint)
        PlanIcon { anchors.centerIn: parent; width: title.iconSize; category: title.category; color: ui.accent }
    }
    Image {
        id: art
        objectName: title.size==="cover" ? "planCover" : "planArt"
        anchors.fill: parent
        fillMode: Image.PreserveAspectCrop
        clip: true
        cache: false
        mipmap: true
        source: {
            const told=title.arrivals
            return title.ref && title.wanted ? plugin.titlePicture(title.ref,title.size) : ""
        }
    }
    Item {
        id: shape
        anchors.fill: parent
        layer.enabled: title.layer.enabled
        visible: false
        Rectangle {
            anchors.fill: parent
            topLeftRadius: title.radius
            topRightRadius: title.topRight
            bottomLeftRadius: title.bottomLeft
            bottomRightRadius: title.bottomRight
        }
    }
}
