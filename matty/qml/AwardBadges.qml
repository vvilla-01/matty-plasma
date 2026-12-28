import QtQuick
import QtQuick.Controls as C

// The awards somebody shows next to their name. Only those that fit whole are drawn, the
// first ones first. A screen reader hears all of them as part of the row's name.
Row {
    id: badges
    required property var awards
    required property real room
    property real size: Math.round(16 * ui.scale)
    readonly property int shown: Math.max(0, Math.min(awards.length, Math.floor((room + spacing) / (size + spacing))))
    spacing: Math.round(3 * ui.scale)
    visible: shown > 0
    Repeater {
        model: badges.awards.slice(0, badges.shown)
        AwardArt {
            required property var modelData
            required property int index
            objectName: "awardBadge-" + index
            width: badges.size
            art: modelData.art
            studs: modelData.studs
            HoverHandler { id: pointer; enabled: !client.bigscreen }
            C.ToolTip.visible: pointer.hovered && !!modelData.label
            C.ToolTip.delay: 450
            C.ToolTip.text: modelData.label
        }
    }
}
