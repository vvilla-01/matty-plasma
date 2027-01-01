import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

// The line under a person's name: their own words, with a controller or television after them
// while they play or stream. Otherwise what they are playing or streaming, or that they are live.
RowLayout {
    id: line
    required property var user
    required property var extra
    property color ink: ui.muted
    property color liveInk: ui.dark ? "#ff96ac" : "#b82448"
    property real size: 12 * ui.scale
    readonly property var custom: {
        const clock = extraUI.clock
        // The server lends a streamer's status to its own live badge. Their picture has that ring already.
        return extra.badge === "live" ? ({}) : extras.customStatus(user)
    }
    readonly property bool streaming: extra.kind === "streaming"
    readonly property bool own: !!custom.text || (!!custom.glyph && !extra.activity && !extra.live)
    readonly property bool busy: own && !!extra.activity
    readonly property string words: own ? custom.text : extra.activity || (extra.live ? qsTr("Live now") : "")
    readonly property string text: words || own ? [custom.glyph, words].filter(Boolean).join(" ") : ""
    readonly property color shade: !own && (streaming || !extra.activity) ? liveInk : ink
    // "Playing Hades II" has the game's name in bold. It is the last part of the activity.
    readonly property string title: own ? "" : extra.game || ""
    spacing: Math.round(size / 3)
    visible: !!text
    C.Label {
        objectName: "statusWords"
        Layout.fillWidth: !line.title
        Layout.maximumWidth: Math.ceil(implicitWidth)
        Layout.minimumWidth: 0
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: line.shade
        font.pixelSize: line.size
        text: line.title ? line.text.slice(0, -line.title.length).trim() : line.text
    }
    C.Label {
        objectName: "statusTitle"
        visible: !!line.title
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: line.shade
        font.pixelSize: line.size
        font.weight: Font.DemiBold
        text: line.title
    }
    SystemIcon {
        objectName: "statusActivity"
        visible: line.busy
        implicitWidth: client.bigscreen ? Math.round(line.size * 1.2) : ui.smallIcon
        implicitHeight: implicitWidth
        glyph: line.streaming ? "video-television" : "applications-games"
        color: line.ink
    }
    Item { visible: !line.title; Layout.fillWidth: true }
}
