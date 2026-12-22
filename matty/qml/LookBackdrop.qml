import QtQuick
import QtQuick.Effects

// What somebody chose to show behind their name. The server checked the row's
// text colour against this scrim at exactly this strength. Don't lighten it.
Rectangle {
    id: backdrop
    required property var look
    required property string uid
    property bool shown: visible
    readonly property bool soft: GraphicsInfo.api !== GraphicsInfo.Software
    color: look.background || "black"
    clip: true
    Loader {
        anchors.fill: parent
        active: backdrop.shown && !!backdrop.look.picture
        sourceComponent: Item {
            BannerPicture {
                id: photo
                objectName: "lookPicture"
                anchors.fill: parent
                color: "black"
                // Hold the first frame of a GIF. A list of moving rows is hard to read.
                playing: false
                picture: {
                    const revision = plugin.revision + plugin.peopleRevision
                    return plugin.lookPicture(backdrop.uid)
                }
                crop: backdrop.look.crop || []
                layer.enabled: backdrop.soft && ready
                layer.effect: MultiEffect {
                    autoPaddingEnabled: false
                    blurEnabled: true
                    blurMax: Math.max(2, Math.round(12 * ui.scale))
                    blur: 1
                }
            }
            Rectangle { anchors.fill: parent; color: backdrop.look.background || "black"; opacity: .7 }
        }
    }
}
