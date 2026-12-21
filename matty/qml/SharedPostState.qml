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
    readonly property var details: {
        const change = revision
        if (locked) return {}
        if (clip && !post.clipGone) return plugin.sharedClip(clip)
        if (plan) return plugin.plans.find(p => p.id === plan) || {}
        return {}
    }
    readonly property bool gone: clip ? !!post.clipGone || details.state === "gone" :
                                 !!plan && !locked && plugin.scheduleLoaded && !details.id
    readonly property bool retry: !!clip && details.state === "retry"
    readonly property bool ready: !gone && !locked && (clip ? details.state === "ready" : !!details.id)
    readonly property bool canOpen: (!!clip || !!plan) && !gone && (locked || retry || ready || !!plan)
    readonly property bool canChange: ready && (clip ? !!details.canVote && plugin.access === "linked" :
        details.userId !== client.myId && (!!details.attending || (plugin.access === "linked" && !details.full)))
    readonly property bool replay: !!clip && ready && plugin.player.replayId===clip
    readonly property string primary: locked ? qsTr("Open %1").arg(plugin.name) :
        retry ? qsTr("Retry clip") : replay ? qsTr("Replay clip") : clip ? qsTr("Watch clip") : qsTr("Open plan")
    readonly property string secondary: clip ? details.voted ? qsTr("Remove upvote") : qsTr("Upvote clip") :
        details.attending ? qsTr("Leave plan") : details.full ? qsTr("Full") : qsTr("Join plan")
    readonly property string symbol: locked ? "object-locked" : retry ? "view-refresh" :
        replay ? "view-refresh" : clip ? "media-playback-start" : "view-calendar"
    readonly property string actionIcon: clip ? details.voted ? "like-liked" : "like" :
        details.attending ? "checkmark" : "list-add"
    function open() {
        if (!canOpen) return
        if (locked || plan) ui.showPlugin(clip ? "clip" : "plan", clip || plan)
        else if (retry) plugin.retryClip(clip)
        else plugin.playSharedClip(clip)
    }
    function change() {
        if (!canChange) return
        if (clip) plugin.vote(clip, !details.voted)
        else plugin.join(plan, !details.attending)
    }
}
