import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

Rectangle {
    id: card
    objectName: "sharedPostCard"
    required property var post
    required property bool inView
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property bool narrow: width < 325*u
    readonly property var info: share.details
    readonly property string watch: inView && visible && share.clip && !post.clipGone && !share.locked ?
        share.clip : ""
    property string registered: ""
    property var owner: null
    property int imageRev: 0
    property double now: Date.now()
    readonly property bool live: !!share.plan && share.ready && info.startsAt <= now &&
        !!plugin.person(info.userId || "").live
    SharedPostState { id: share; post: card.post }

    // The timeline recycles delegates. Release a previous subscription before
    // switching to a new ID, even if the old account is still playing a video.
    function subscribe(key) {
        if (owner && registered) owner.trackClip(registered, false)
        owner = key ? plugin : null
        registered = key
        if (owner) owner.trackClip(key, true)
    }
    onWatchChanged: subscribe(watch)
    Component.onDestruction: subscribe("")
    Connections {
        target: card.owner
        function onImagesChanged() { card.imageRev++ }
    }
    Timer {
        interval: 15000; repeat: true; triggeredOnStart: true
        running: !!share.plan && card.inView && share.ready
        onTriggered: card.now=Date.now()
    }
    function duration(ms) {
        const n = Math.round(ms/1000)
        return Math.floor(n/60) + ":" + String(n%60).padStart(2, "0")
    }

    implicitHeight: content.implicitHeight+24*u
    color: primary.hovered ? ui.subtle : ui.panel
    radius: 12*u
    border.color: primary.activeFocus ? ui.accent : ui.line
    border.width: primary.activeFocus ? Math.ceil(2*u) : 1
    C.AbstractButton {
        id: primary
        objectName: "sharedCardPrimary"
        anchors.fill: parent
        enabled: share.canOpen
        Accessible.name: share.primary + " · " + title.text
        focusPolicy: card.tv ? Qt.NoFocus : Qt.StrongFocus
        onClicked: share.open()
        Keys.onReturnPressed: click()
    }
    component Label: C.Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        textFormat: Text.PlainText
        elide: Text.ElideRight
        font.pixelSize: (card.tv ? 15 : 13)*card.u
        color: ui.muted
    }
    RowLayout {
        id: content
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 12*card.u }
        spacing: 14*card.u
        Rectangle {
            id: cover
            visible: !card.narrow
            Layout.preferredWidth: Math.round(card.width*(share.clip ? .38 : .24))
            Layout.preferredHeight: Math.round(Math.max(80*card.u,width*9/16))
            radius: 8*card.u
            color: share.clip ? "#101b31" : ui.tint
            Image {
                id: poster
                anchors.fill: parent
                fillMode: Image.PreserveAspectCrop
                clip: true
                source: {
                    const revision = card.imageRev
                    return card.watch && share.ready && card.info.thumb ? plugin.sharedPoster(card.watch) : ""
                }
            }
            WayMark {
                anchors { left: parent.left; bottom: parent.bottom; margins: 5*card.u }
                visible: poster.status===Image.Ready
                way: "server"
                room: cover.height
            }
            Rectangle {
                visible: !!share.clip || !share.ready
                anchors.centerIn: parent
                width: (card.tv ? 54 : 43)*card.u; height: width; radius: width/2
                color: "#b0071424"
                MediaGlyph {
                    anchors.centerIn: parent
                    width: (card.tv ? 30 : 23)*card.u; height: width
                    glyph: share.gone ? "edit-delete" : !share.canOpen ? "view-refresh" : share.symbol
                    ink: "white"
                }
            }
            C.Label {
                textFormat: Text.PlainText
                anchors.centerIn: parent
                visible: !!share.plan && share.ready
                color: ui.accent
                font.pixelSize: (card.tv ? 19 : 17)*card.u; font.weight: Font.Bold
                horizontalAlignment: Text.AlignHCenter
                text: visible ? Qt.formatDate(new Date(card.info.startsAt || 0),"MMM\nd") : ""
            }
        }
        ColumnLayout {
            spacing: 4*card.u
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Label {
                textFormat: Text.PlainText
                font.weight: Font.DemiBold
                color: ui.accent
                text: {
                    if (share.plan) return qsTr("%1 plan").arg(plugin.name) + (card.live ? "  ·  LIVE" : "")
                    const ms = card.info.durationMs || card.post.clipDuration
                    const rank = card.info.top
                    return [qsTr("%1 clip").arg(plugin.name), ms ? card.duration(ms) : "",
                            rank>=1 && rank<=3 ? qsTr("Top %1").arg(rank) : ""].filter(Boolean).join("  ·  ")
                }
            }
            Label {
                textFormat: Text.PlainText
                id: title
                objectName: "sharedCardTitle"
                color: share.gone ? ui.muted : ui.fg
                font.pixelSize: (card.tv ? 20 : 16)*card.u; font.weight: Font.DemiBold
                wrapMode: Text.Wrap
                maximumLineCount: 2
                text: {
                    if (share.gone) return share.clip ? qsTr("This clip is gone") : qsTr("Plan ended or cancelled")
                    if (share.clip) return card.info.title || card.post.clipTitle || qsTr("Untitled clip")
                    if (share.locked) return qsTr("Open %1 to view this plan").arg(plugin.name)
                    return card.info.title || qsTr("Loading plan…")
                }
            }
            Label {
                textFormat: Text.PlainText
                visible: !!text
                text: {
                    if (share.gone || !share.current) return ""
                    if (share.retry) return qsTr("Couldn’t load the clip")
                    if (share.clip) return card.info.streamer || card.post.clipStreamer || ""
                    if (share.ready) {
                        const start = new Date(card.info.startsAt)
                        const day = start.toDateString() === new Date(card.now).toDateString() ? qsTr("Today") :
                            Qt.formatDate(start, card.narrow ? "ddd, d MMM" : "dddd")
                        return [day, Qt.formatTime(start, Qt.DefaultLocaleShortDate), card.info.who].filter(Boolean).join("  ·  ")
                    }
                    return ""
                }
            }
            RowLayout {
                visible: !share.gone && (share.ready || share.locked || share.retry)
                Layout.fillWidth: true
                spacing: 6*card.u
                Label {
                    textFormat: Text.PlainText
                    text: share.plan && share.ready ? qsTr("%n going", "", card.info.joined?.length || 0) :
                          share.clip && share.ready ? (share.replay ? qsTr("Replay") : "") : share.primary
                    color: ui.accent
                }
                PanelButton {
                    objectName: "sharedCardSecondary"
                    mediaAction: true
                    visible: share.ready && (!!share.clip || card.info.userId !== client.myId)
                    enabled: share.canChange
                    highlighted: share.clip ? !!card.info.voted : !!card.info.attending
                    text: share.clip ? String(card.info.upvotes || 0) :
                        card.info.attending ? qsTr("Leave") : card.info.full ? qsTr("Full") : qsTr("Join")
                    icon.name: share.actionIcon
                    Accessible.name: share.secondary + (share.clip ? " · " + text : "")
                    focusPolicy: card.tv ? Qt.NoFocus : Qt.StrongFocus
                    onClicked: share.change()
                }
            }
        }
    }
}
