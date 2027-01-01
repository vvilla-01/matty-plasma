import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// The page of a plan that was posted in a chat, on a television: the cover, what the movie or game
// is about, when it is and who is in, with the way to be there right under the remote. Back leads
// to the post again.
C.Dialog {
    id: page
    objectName: "tvPlan"
    property var post: ({})
    // A plan that is cancelled while this is open is still named. What was known of it stays.
    property var known: ({})
    readonly property var info: share.details
    readonly property bool tall: !!known.ref
    // Opened before anything was known of the plan. What comes first then is not there yet.
    property bool early: false
    readonly property string place: [client.site,client.channelId,client.signedIn].join("/")
    readonly property real u: ui.scale
    readonly property real edge: Math.min(ui.tvSafe,ui.height*.056)

    function inspect(somePost) {
        post=somePost
        if (!share.told) return false
        known={}
        keep()
        plugin.retryPictures()
        open()
        return true
    }
    function keep() { if (info.title) known=info }
    function change() {
        // Until it is known what became of it, and a moment longer: a second quick OK would
        // leave the plan that the first one joined, and so would a key that is held.
        if (calm.running) { calm.restart(); return }
        news.text=""
        calm.interval=8000
        calm.start()
        share.change()
    }
    function first() {
        return [watch,share.standing==="join" ? join : null,plans,dismiss].find(b => b?.visible).item
    }
    function settle() {
        if (!opened) return
        const waiting=!share.standing && !share.gone
        if (![watch,join,plans,dismiss].some(b => b.visible && b.item?.activeFocus) ||
            (early && !waiting && plans.item?.activeFocus)) first()?.forceActiveFocus(Qt.TabFocusReason)
        early=waiting
    }

    SharedPostState { id: share; post: page.post }
    onInfoChanged: keep()
    onPlaceChanged: close()
    Connections {
        target: share
        function onPlanChanged() { if (!share.plan) page.close() }
        // The card behind this says what to do about it.
        function onLockedChanged() { if (share.locked) page.close() }
        function onStandingChanged() {
            if (calm.running) { calm.interval=700; calm.restart() }
            Qt.callLater(page.settle)
        }
        function onCanWatchChanged() { Qt.callLater(page.settle) }
    }
    Connections {
        target: plugin
        enabled: page.visible
        // The window's own notices are behind this page.
        function onNotice(message) {
            // A key that is still held must not ask the same again at once.
            if (calm.running) { calm.interval=700; calm.restart() }
            news.text=message
            news.Accessible.announce(message)
        }
    }
    Timer { id: calm }
    Timer { interval: 15000; repeat: true; running: page.visible; onTriggered: share.ticks++ }

    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: ui.width
    height: ui.height
    padding: edge
    header: null
    footer: null
    modal: true
    focus: true
    closePolicy: C.Popup.CloseOnEscape
    // Not even a short one. Until it ends the button from the last time would still have the focus.
    enter: Transition {}
    exit: Transition {}
    // KDE's style keeps dialogs away from the edges of the window.
    Binding { target: page; property: "margins"; value: 0 }
    onOpened: {
        early=!share.standing
        first().forceActiveFocus(Qt.TabFocusReason)
    }
    onClosed: {
        calm.stop()
        news.text=""
    }

    component Words: C.Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        visible: !!text
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        elide: Text.ElideRight
        maximumLineCount: 1
        color: ui.fg
        font.pixelSize: Math.round(17*page.u)
    }
    background: Rectangle {
        color: ui.bg
        // The wide picture, clear only where nothing is written.
        TitlePicture {
            id: wide
            objectName: "tvPlanBackdrop"
            anchors.fill: parent
            framed: false
            visible: page.tall
            wanted: page.visible
            ref: page.known.ref || ""
            category: page.known.category || ""
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: Qt.alpha(ui.bg,.97) }
                    GradientStop { position: .6; color: Qt.alpha(ui.bg,.93) }
                    GradientStop { position: 1; color: Qt.alpha(ui.bg,.3) }
                }
            }
            Rectangle {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                height: parent.height*.3
                gradient: Gradient {
                    GradientStop { position: 0; color: Qt.alpha(ui.bg,0) }
                    GradientStop { position: 1; color: Qt.alpha(ui.bg,.95) }
                }
            }
        }
    }
    contentItem: Item {
        RowLayout {
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; verticalCenterOffset: -foot.height/2 }
            spacing: 34*page.u
            TitlePicture {
                objectName: "tvPlanCover"
                visible: page.tall
                size: "cover"
                wanted: page.visible
                ref: page.known.ref || ""
                category: page.known.category || ""
                radius: 14*page.u
                iconSize: 64*page.u
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: 236*page.u
                Layout.preferredHeight: 354*page.u
            }
            ColumnLayout {
                id: words
                spacing: 7*page.u
                Layout.fillWidth: true
                Layout.maximumWidth: 560*page.u
                RowLayout {
                    spacing: 12*page.u
                    LiveMark { objectName: "tvPlanLive"; visible: page.info.state==="live" }
                    Words {
                        objectName: "tvPlanKind"
                        text: [page.known.kind,page.known.facts].filter(Boolean).join(" · ") || qsTr("%1 plan").arg(plugin.name)
                        color: ui.muted
                        font.pixelSize: Math.round(16*page.u)
                        font.weight: Font.DemiBold
                    }
                }
                Words {
                    objectName: "tvPlanTitle"
                    text: page.known.title || page.info.say || ""
                    maximumLineCount: 2
                    font.pixelSize: Math.round(30*page.u)
                    font.weight: Font.Bold
                }
                Words {
                    objectName: "tvPlanAbout"
                    // Most name the movie in their own words already.
                    readonly property string name: page.known.about || ""
                    text: (page.known.title || "").toLowerCase().includes(name.toLowerCase()) ? "" : name
                    font.pixelSize: Math.round(19*page.u)
                }
                RowLayout {
                    Layout.topMargin: 5*page.u
                    spacing: 7*page.u
                    component Fact: Words {
                        Layout.fillWidth: false
                        wrapMode: Text.NoWrap
                        font.pixelSize: Math.round(20*page.u)
                        font.weight: Font.DemiBold
                    }
                    Fact {
                        objectName: "tvPlanWhen"
                        Layout.rightMargin: 11*page.u
                        text: (!share.gone ? page.info.line : page.known.title ? page.info.say : "") || ""
                        color: share.gone ? ui.muted : ui.accent
                    }
                    MediaGlyph {
                        tv: true
                        visible: share.standing==="in"
                        glyph: "checkmark"
                        ink: standing.color
                        Layout.preferredWidth: 20*page.u
                        Layout.preferredHeight: Layout.preferredWidth
                    }
                    Fact {
                        id: standing
                        objectName: "tvPlanStanding"
                        text: ({"in":qsTr("You’re in"),mine:qsTr("Your plan"),full:qsTr("Full")})[share.standing] || ""
                        color: share.standing==="full" ? ui.muted : ui.dark ? "#3fc48c" : "#127a52"
                    }
                }
                Words {
                    objectName: "tvPlanOverview"
                    Layout.topMargin: 5*page.u
                    text: page.known.overview || ""
                    // The server sends 320 characters at most.
                    maximumLineCount: 7
                    lineHeight: 1.1
                }
                RowLayout {
                    visible: !!page.known.people?.length
                    Layout.topMargin: 8*page.u
                    spacing: 12*page.u
                    PlanFaces {
                        people: page.known.people
                        most: 6
                        size: Math.round(34*page.u)
                        ground: ui.bg
                    }
                    Words {
                        objectName: "tvPlanPeople"
                        text: [page.known.host,page.known.everybody].filter(Boolean).join(" ")
                        maximumLineCount: 2
                        color: ui.muted
                        font.pixelSize: Math.round(16*page.u)
                    }
                }
                RowLayout {
                    Layout.topMargin: 12*page.u
                    spacing: 12*page.u
                    AdaptiveButton {
                        id: watch
                        objectName: "tvPlanWatch"
                        visible: share.canWatch
                        Layout.maximumWidth: 300*page.u
                        title: share.watching
                        glyph: "media-playback-start"
                        tvUp: dismiss.item
                        tvDown: item
                        tvLeft: item
                        tvRight: join.visible ? join.item : plans.item
                        onTriggered: {
                            const stream=share.stream
                            page.close()
                            ui.watchStream(stream)
                        }
                    }
                    AdaptiveButton {
                        id: join
                        objectName: "tvPlanJoin"
                        visible: share.canChange
                        title: share.standing==="in" ? qsTr("Leave") : qsTr("Join")
                        glyph: share.standing==="in" ? "" : "list-add"
                        about: share.secondary
                        tvUp: dismiss.item
                        tvDown: item
                        tvLeft: watch.visible ? watch.item : item
                        tvRight: plans.item
                        onTriggered: page.change()
                    }
                    AdaptiveButton {
                        id: plans
                        objectName: "tvPlanPlans"
                        title: qsTr("All plans")
                        glyph: "view-calendar"
                        tvUp: dismiss.item
                        tvDown: item
                        tvLeft: join.visible ? join.item : watch.visible ? watch.item : item
                        tvRight: item
                        onTriggered: {
                            const plan=share.plan
                            page.close()
                            ui.showPlugin("plan",plan)
                        }
                    }
                }
            }
            Item { Layout.fillWidth: true }
        }
        AdaptiveButton {
            id: dismiss
            objectName: "tvPlanClose"
            anchors { top: parent.top; right: parent.right }
            title: qsTr("Close")
            glyph: "dialog-close"
            tvUp: item
            tvLeft: item
            tvRight: item
            tvDown: page.opened ? page.first() : null
            onTriggered: page.close()
        }
        RowLayout {
            id: foot
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            TvHint { button: ui.controller==="Keyboard" ? "Esc" : qsTr("Back"); action: qsTr("Chat") }
            Words {
                id: news
                objectName: "tvPlanNews"
                visible: true
                horizontalAlignment: Text.AlignHCenter
                color: ui.dark ? "#ff96ac" : "#b82448"
            }
            Words {
                objectName: "tvPlanSource"
                Layout.fillWidth: false
                text: page.known.source ? qsTr("Data from %1").arg(page.known.source) : ""
                color: ui.muted
                font.pixelSize: Math.round(14*page.u)
            }
        }
    }
}
