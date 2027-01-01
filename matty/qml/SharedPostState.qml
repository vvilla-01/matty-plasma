import QtQuick

// The card and remote actions use the same permission checks and live state.
QtObject {
    id: shared
    required property var post
    readonly property bool current: !!post?.shareOwner && post.shareOwner === plugin.shareOwner
    readonly property string clip: current ? post.clip || "" : ""
    readonly property string plan: current ? post.plan || "" : ""
    readonly property bool locked: !plugin.enabled
    property int revision: 0
    readonly property Connections updates: Connections {
        target: plugin
        enabled: !!shared.clip
        function onShareChanged() { shared.revision++ }
    }
    // What a plan is read by: the card moves it on, and a menu opens with the time it is.
    property double now: Date.now()
    onPostChanged: now=Date.now()
    readonly property var details: {
        const change = revision
        if (plan) {
            // With each of them another answer is due.
            const told = [plugin.enabled,plugin.scheduleLoaded]
            return plugin.planning.posted(plan,post?.planStart || 0,now)
        }
        if (!locked && clip && !post.clipGone) return plugin.sharedClip(clip)
        return {}
    }
    readonly property bool gone: clip ? !!post.clipGone || details.state === "gone" :
                                 details.state === "ended" || details.state === "cancelled"
    // Whether there is anything for a page about it. Not once it is over, and not before Matty's plugin is open.
    readonly property bool told: !!plan && !locked && !gone
    readonly property bool retry: !!clip && details.state === "retry"
    readonly property bool ready: !gone && !locked && (clip ? details.state === "ready" : !!details.title)
    readonly property bool canOpen: (!!clip || !!plan) && !gone && (locked || retry || ready || !!plan)
    // How the reader stands to a plan. Whoever is in can always leave.
    readonly property string standing: !plan || !ready ? "" : details.mine ? "mine" : details.attending ? "in" :
        !plugin.canJoin ? "going" : details.full ? "full" : "join"
    readonly property bool canChange: clip ? ready && !!details.canVote && plugin.canVote :
        standing === "in" || standing === "join"
    readonly property bool replay: !!clip && ready && plugin.player.replayId===clip
    // The stream of a plan, once its host or somebody else in it is on the air.
    readonly property var stream: {
        const handle = plan && ready ? details.watch?.handle : ""
        return handle ? plugin.streams.find(s => s.handle === handle) || null : null
    }
    readonly property bool canWatch: !!stream && ui.canWatch(stream)
    readonly property string primary: locked ? qsTr("Open %1").arg(plugin.name) :
        retry ? qsTr("Retry clip") : replay ? qsTr("Replay clip") : clip ? qsTr("Watch clip") :
        client.bigscreen ? qsTr("Plan details") : qsTr("Open plan")
    readonly property string secondary: clip ? details.voted ? qsTr("Remove upvote") : qsTr("Upvote clip") :
        details.attending ? qsTr("Leave plan") : qsTr("Join plan")
    readonly property string watching: canWatch ? qsTr("Watch %1").arg(details.watch.name) : ""
    readonly property string symbol: locked ? "object-locked" : retry ? "view-refresh" :
        replay ? "view-refresh" : clip ? "media-playback-start" : "view-calendar"
    readonly property string actionIcon: clip ? details.voted ? "like-liked" : "like" :
        details.attending ? "checkmark" : "list-add"
    function open() {
        if (!canOpen || ui.planDetails(post)) return
        if (locked || plan) ui.showPlugin(clip ? "clip" : "plan", clip || plan)
        else if (retry) plugin.retryClip(clip)
        else plugin.playSharedClip(clip)
    }
    function change() {
        if (!canChange) return
        if (clip) plugin.vote(clip, !details.voted)
        else plugin.join(plan, !details.attending)
    }
    function watch() { if (canWatch) ui.watchStream(stream) }
}
