import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
C.Dialog {
    id: finder
    property string mode: "search"
    property var selected: []
    readonly property var recipients: selected.map(person=>person.id)
    property bool grouping: false
    property bool pending: false
    property string issue: ""
    property string team: ""
    property string conversation: ""
    readonly property bool scoped: mode==="channelSearch"
    readonly property bool tv: client.bigscreen
    readonly property Item closeButton: tv ? dismiss.item : standardButton(C.Dialog.Close)
    readonly property color foreground: tv ? ui.fg : palette.windowText
    readonly property color onAccent: ui.accent.hslLightness>.56 ? "#09172a" : "white"
    readonly property bool activity: ["mentions","threads","unreadThreads","saved"].includes(mode)
    readonly property Item activeTab: mode==="mentions" ? mentions : mode==="saved" ? saved : threads
    readonly property var rooms: {
        const byId = Object.create(null)
        if (visible && (activity || mode==="search" || mode==="pinned" || mode==="channels")) {
            for (const room of client.channels) {
                const name=room.display_name || room.name || ""
                byId[room.id]=(["P","O"].includes(room.type) ? "# " : "") + name
            }
        }
        return byId
    }
    font.pixelSize: Math.round((tv ? 16 : 14)*ui.scale)
    function focusResults() {
        if (results.count) {
            if (results.currentIndex<0) results.currentIndex=0
            results.forceActiveFocus(Qt.TabFocusReason)
        } else closeButton.forceActiveFocus(Qt.TabFocusReason)
    }
    function submit() {
        searchDelay.stop()
        issue=""
        pending=true
    }
    function resetAction() {
        if (pending) client.cancelFinder()
        pending=false
        issue=""
    }
    function removeRecipient(index) {
        issue=""
        selected=selected.filter((user,i)=>i!==index)
        if (!selected.length) groupButton.takeFocus()
        else {
            picks.currentIndex=Math.min(index,selected.length-1)
            picks.forceActiveFocus(Qt.TabFocusReason)
        }
    }
    onClosed: {
        searchDelay.stop()
        resetAction()
        selected=[]
        grouping=false
    }
    Connections {
        target: client
        function onNavigation() {
            if (finder.visible && (finder.team!==client.teamId ||
                    (finder.scoped && finder.conversation!==client.channelId))) finder.clearSession()
        }
        function onFinderFinished(error) {
            if (!finder.pending) return
            finder.pending=false
            finder.issue=error
            if (!error) {
                create.close()
                finder.close()
            } else if (create.visible) name.forceActiveFocus(Qt.TabFocusReason)
            else if (finder.grouping) startGroup.takeFocus()
            else finder.focusResults()
        }
    }
    function clearSession() {
        searchDelay.stop()
        ui.dismissForSwitch(create)
        ui.dismissForSwitch(finder)
        query.clear()
        name.clear()
        purpose.clear()
        secret.checked=false
        selected=[]
        grouping=false
    }
    onOpened: if (tv) {
        if (query.visible) query.forceActiveFocus(Qt.TabFocusReason)
        else if (activity) activeTab.forceActiveFocus(Qt.TabFocusReason)
        else focusResults()
    }
    function find(kind,initial="") {
        resetAction()
        team=client.teamId
        conversation=client.channelId
        mode = kind; grouping=false; selected=[]
        query.text=initial
        open()
        searchDelay.stop()
        client.search(mode,initial)
        if (query.visible) query.forceActiveFocus()
    }
    title: scoped ? qsTr("Search in %1").arg(client.channel.display_name || qsTr("conversation")) :
            activity ? qsTr("Activity") : ({direct:qsTr("Direct messages"),people:qsTr("People"),channels:qsTr("Browse channels"),teams:qsTr("Browse teams"),search:qsTr("Search messages"),pinned:qsTr("Pinned messages")})[mode]
    anchors.centerIn: parent; modal: true; focus: true
    padding: 18*ui.scale
    width: Math.min(ui.width-48,620*ui.scale); height: Math.min(ui.height-48,(tv ? 530 : 630)*ui.scale)
    standardButtons: tv ? C.Dialog.NoButton : C.Dialog.Close
    // A closing popup must release its focus before a post opens in chat.
    exit: Transition {}
    background: Rectangle {
        color: finder.tv ? ui.bg : finder.palette.window
        radius: (finder.tv ? 16 : 8)*ui.scale
        border.color: finder.tv ? ui.line : finder.palette.mid
    }
    header: RowLayout {
        C.Label {
            Layout.leftMargin: finder.padding; Layout.topMargin: finder.padding
            Layout.fillWidth: true; Layout.minimumWidth: 0
            text: finder.title; color: finder.foreground
            textFormat: Text.PlainText; elide: Text.ElideRight
            font.weight: Font.DemiBold; font.pixelSize: Math.round((finder.tv ? 24 : 20)*ui.scale)
        }
        C.Label {
            Layout.topMargin: finder.padding
            Layout.rightMargin: finder.tv ? 8*ui.scale : finder.padding
            Layout.fillWidth: true; Layout.minimumWidth: 0
            visible: finder.activity && !!text
            horizontalAlignment: Text.AlignRight; textFormat: Text.PlainText
            elide: Text.ElideRight; color: finder.tv ? ui.muted : finder.foreground
            text: finder.mode==="saved" ? ui.serverName : sidebar.team.display_name || ""
        }
        C.Label {
            visible: finder.tv && results.count>1 && results.activeFocus
            Layout.topMargin: finder.padding; Layout.rightMargin: 8*ui.scale
            text: qsTr("%1 of %2").arg(results.currentIndex+1).arg(results.count)
            color: ui.muted
        }
        AdaptiveButton {
            id: dismiss
            visible: finder.tv
            Layout.topMargin: finder.padding; Layout.rightMargin: finder.padding
            title: qsTr("Close")
            glyph: "dialog-close"
            tvDown: finder.activity ? finder.activeTab : query.visible ? query : results
            tvUp: results.count ? results : tvDown
            onTriggered: finder.close()
        }
    }
    Timer { id: searchDelay; interval: 300; onTriggered: client.search(finder.mode,query.text) }
    component FeedTab: PanelButton {
        id: tab
        required property string feed
        objectName: "activity-"+feed
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        highlighted: tab===finder.activeTab
        Accessible.role: Accessible.PageTab
        Accessible.selected: highlighted
        Rectangle {
            visible: !finder.tv && tab.highlighted
            anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter }
            width: parent.width-16; height: 3; radius: 2; color: ui.accent
        }
        onClicked: {
            // Pressing the selected tab again refreshes that feed.
            if (!highlighted) finder.mode=feed
            client.search(finder.mode,"")
        }
        Keys.onPressed: event=>{
            if (event.key===Qt.Key_Left || event.key===Qt.Key_Right) {
                const tabs=[mentions,threads,saved]
                tabs[(tabs.indexOf(tab)+(event.key===Qt.Key_Left ? 2 : 1))%3].forceActiveFocus(Qt.TabFocusReason)
            } else if (event.key===Qt.Key_Up && finder.tv) {
                dismiss.takeFocus()
            } else if (event.key===Qt.Key_Select) {
                if (!event.isAutoRepeat) tab.click()
            } else if (event.key===Qt.Key_Down) {
                if (!highlighted) tab.click()
                if (threadFilter.visible) threadFilter.forceActiveFocus(Qt.TabFocusReason)
                else if (results.count) results.forceActiveFocus(Qt.TabFocusReason)
            } else return
            event.accepted=true
        }
    }
    contentItem: ColumnLayout {
        spacing: 9*ui.scale
        RowLayout {
            Layout.fillWidth: true
            visible: finder.activity
            spacing: 10*ui.scale
            FeedTab { id: mentions; feed: "mentions"; text: qsTr("Mentions"); icon.name: "notifications" }
            FeedTab { id: threads; feed: "threads"; text: qsTr("Threads"); icon.name: "view-conversation-balloon" }
            FeedTab { id: saved; feed: "saved"; text: qsTr("Saved"); icon.name: "bookmarks" }
        }
        RowLayout {
            visible: finder.scoped || ["channels","teams","search","people","direct"].includes(finder.mode)
            enabled: !finder.pending
            C.TextField {
                id: query
                objectName: "finderQuery"
                readonly property Item tvDown: createButton.visible ? createButton.item : groupButton.visible ? groupButton.item :
                    results.count ? results : finder.closeButton
                readonly property Item tvUp: finder.closeButton
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                font.pixelSize: Math.round(16*ui.scale)
                placeholderText: finder.scoped ? qsTr("Keywords, from:user…") :
                    finder.mode==="search" ? qsTr("Keywords, from:user, in:channel…") :
                    finder.mode==="channels" ? qsTr("Find by name or purpose") : qsTr("Find by name")
                onTextEdited: searchDelay.restart()
                onAccepted: { searchDelay.stop(); client.search(finder.mode,text) }
            }
            AdaptiveButton {
                id: createButton
                objectName: "newChannel"
                tvUp: query; tvDown: results.count ? results : finder.closeButton
                visible: finder.mode==="channels"
                title: qsTr("Create"); glyph: "list-add"
                onTriggered: {
                    finder.issue=""
                    name.clear()
                    purpose.clear()
                    secret.checked=false
                    create.open()
                }
            }
            AdaptiveButton {
                id: groupButton
                objectName: "pickRecipients"
                tvUp: query; tvDown: picks.visible ? picks : results.count ? results : finder.closeButton
                visible: finder.mode==="people"
                title: finder.grouping ? qsTr("Cancel") : qsTr("Group")
                glyph: finder.grouping ? "dialog-cancel" : "system-users"
                onTriggered: {
                    finder.grouping=!finder.grouping
                    finder.issue=""
                    finder.selected=[]
                }
            }
        }
        ListView {
            id: picks
            objectName: "pickedRecipients"
            readonly property bool nativeKeys: true
            Layout.fillWidth: true; Layout.preferredHeight: (finder.tv ? 46 : 36)*ui.scale
            visible: finder.grouping && count>0
            enabled: !finder.pending
            orientation: ListView.Horizontal
            clip: true; spacing: 6*ui.scale
            model: finder.selected
            activeFocusOnTab: true
            highlightMoveDuration: 0
            Keys.onPressed: event=>{
                if (event.key===Qt.Key_Up) groupButton.takeFocus()
                else if (event.key===Qt.Key_Down) startGroup.takeFocus()
                else if (event.key===Qt.Key_Left) decrementCurrentIndex()
                else if (event.key===Qt.Key_Right) incrementCurrentIndex()
                else if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return,Qt.Key_Delete].includes(event.key)) {
                    if (currentItem && !event.isAutoRepeat) currentItem.click()
                } else return
                event.accepted=true
            }
            delegate: PanelButton {
                required property var modelData
                required property int index
                objectName: "removeRecipient-"+modelData.id
                text: "×  @"+modelData.username
                Accessible.name: qsTr("Remove @%1").arg(modelData.username)
                activeFocusOnTab: !finder.tv
                onClicked: finder.removeRecipient(index)
            }
        }
        AdaptiveButton {
            id: startGroup
            objectName: "startConversation"
            Layout.fillWidth: true
            tvUp: picks; tvDown: results.count ? results : finder.closeButton
            visible: picks.visible
            enabled: !finder.pending
            primary: true
            title: finder.selected.length>1 ? qsTr("Start group message (%1)").arg(finder.selected.length)
                                            : qsTr("Message")
            onTriggered: {
                finder.submit()
                client.group(finder.recipients)
            }
        }
        C.Label {
            Layout.fillWidth: true
            visible: !create.visible && (!!finder.issue || finder.pending)
            maximumLineCount: 2; wrapMode: Text.Wrap; elide: Text.ElideRight
            color: finder.foreground; textFormat: Text.PlainText
            text: finder.issue || qsTr("Opening conversation…")
        }
        AdaptiveCheckBox {
            id: threadFilter
            objectName: "unreadThreadsOnly"
            visible: ["threads","unreadThreads"].includes(finder.mode)
            text: qsTr("Unread threads only")
            checked: finder.mode==="unreadThreads"
            readonly property Item tvUp: threads
            readonly property Item tvDown: results.count ? results : finder.closeButton
            onClicked: {
                finder.mode=checked ? "unreadThreads" : "threads"
                client.search(finder.mode,"")
            }
        }
        ListView {
            id: results
            objectName: "finderResults"
            enabled: !finder.pending
            readonly property bool nativeKeys: finder.tv
            onActiveFocusChanged: if (activeFocus && count && currentIndex<0) currentIndex=0
            Keys.onPressed: event=>{
                if (!finder.tv) return
                if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key)) {
                    if (currentItem) currentItem.click()
                } else if (event.key===Qt.Key_Up || event.key===Qt.Key_Left) {
                    if (event.key===Qt.Key_Up && currentIndex>0) decrementCurrentIndex()
                    else if (startGroup.visible && startGroup.enabled) startGroup.takeFocus()
                    else if (threadFilter.visible) threadFilter.forceActiveFocus(Qt.TabFocusReason)
                    else if (finder.activity) finder.activeTab.forceActiveFocus(Qt.TabFocusReason)
                    else if (query.visible) query.forceActiveFocus(Qt.TabFocusReason)
                    else finder.closeButton.forceActiveFocus(Qt.TabFocusReason)
                } else if (event.key===Qt.Key_Down || event.key===Qt.Key_Right) {
                    if (event.key===Qt.Key_Down && currentIndex<count-1) incrementCurrentIndex()
                    else finder.closeButton.forceActiveFocus(Qt.TabFocusReason)
                } else return
                event.accepted=true
            }
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true
            spacing: finder.tv ? 6*ui.scale : 0
            highlightMoveDuration: 0
            model: finder.grouping ? client.results.filter(person=>person.id!==client.myId) : client.results
            C.ScrollBar.vertical: C.ScrollBar {
                id: scrollbar
                policy: finder.tv ? C.ScrollBar.AlwaysOff : C.ScrollBar.AsNeeded
            }
            C.BusyIndicator { anchors.centerIn: parent; running: client.searching; visible: running }
            C.Label {
                anchors.centerIn: parent
                width: parent.width-20*ui.scale
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                maximumLineCount: 3; elide: Text.ElideRight; textFormat: Text.PlainText
                visible: !client.searching && !results.count
                color: finder.tv ? ui.muted : finder.foreground
                text: client.searchError || (finder.scoped && !query.text.trim() ? qsTr("Search this conversation") :
                      finder.mode==="search" && !query.text ? qsTr("Search across this team") :
                      finder.mode==="mentions" ? qsTr("No mentions of @%1 in this team.").arg(client.me.username || "") :
                      finder.mode==="saved" ? qsTr("No saved messages yet.") :
                      finder.mode==="threads" ? qsTr("No followed threads yet.") :
                      finder.mode==="unreadThreads" ? qsTr("No unread threads.") : qsTr("No results"))
            }
            delegate: C.ItemDelegate {
                id: row
                objectName: "finderResult-"+modelData.id
                required property var modelData
                readonly property bool person: finder.mode==="people"
                readonly property bool room: finder.mode==="channels"
                readonly property bool picked: finder.grouping && finder.recipients.includes(modelData.id)
                readonly property string membership: room ? (finder.rooms[modelData.id] ? qsTr("Joined") : qsTr("Join")) : ""
                readonly property string channel: finder.rooms[modelData.channel_id] || ""
                property string author: modelData.user_id ? client.resultAuthor(modelData.user_id) : ""
                property string presence: person ? client.resultPresence(modelData.id) : ""
                Connections {
                    target: client
                    enabled: finder.visible && (row.person || !!row.modelData.user_id)
                    function onRoster() {
                        if (row.person) row.presence=client.resultPresence(row.modelData.id)
                        else row.author=client.resultAuthor(row.modelData.user_id)
                    }
                }
                width: Math.max(0,results.width-(finder.tv ? 0 : scrollbar.width+2))
                height: Math.ceil(Math.max((finder.tv ? 46 : 36)*ui.scale, details.implicitHeight+row.topPadding+row.bottomPadding))
                leftPadding: (person ? 58 : 12)*ui.scale
                rightPadding: indicator.visible ? indicator.implicitWidth+24*ui.scale : 12*ui.scale
                highlighted: finder.tv && results.activeFocus && ListView.isCurrentItem
                Accessible.name: [row.author,row.channel,heading.text,subtitle.text,indicator.text].filter(Boolean).join(", ")
                Accessible.selected: picked
                activeFocusOnTab: !finder.tv
                readonly property bool nativeKeys: finder.tv
                readonly property color ink: finder.tv ? highlighted ? finder.onAccent : ui.fg : palette.text
                Binding { target: row.background; property: "visible"; value: false; when: finder.tv }
                Rectangle {
                    visible: finder.tv; z: -1
                    anchors.fill: parent
                    color: row.highlighted ? ui.accent : row.hovered ? ui.subtle : ui.panel
                    radius: 10*ui.scale
                }
                Loader {
                    id: portrait
                    active: row.person && finder.visible
                    anchors { left: parent.left; leftMargin: 10*ui.scale; verticalCenter: parent.verticalCenter }
                    sourceComponent: Avatar { user: row.modelData; status: row.presence; size: 36*ui.scale }
                }
                C.Label {
                    id: indicator
                    anchors { right: parent.right; rightMargin: 12*ui.scale; verticalCenter: parent.verticalCenter }
                    visible: !!text
                    color: finder.tv && !row.highlighted ? ui.accent : row.ink
                    font.weight: Font.DemiBold
                    text: row.picked ? qsTr("✓ Selected") : row.membership
                }
                contentItem: ColumnLayout {
                    id: details
                    C.Label {
                        Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                        visible: !!text
                        font.pixelSize: Math.round((finder.tv ? 17 : 14)*ui.scale)
                        font.weight: Font.DemiBold
                        color: finder.tv && !row.highlighted ? ui.accent : row.ink
                        text: [row.author,row.channel].filter(Boolean).join("  ·  ")
                    }
                    C.Label {
                        id: heading
                        Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 3; textFormat: Text.PlainText
                        font.pixelSize: (finder.tv ? 17 : 15)*ui.scale
                        font.weight: row.person || row.room ? Font.DemiBold : Font.Normal
                        color: row.ink
                        text: row.person ? ui.fullname(row.modelData) : row.room ? row.modelData.display_name || row.modelData.name || "" :
                            row.modelData.message || row.modelData.display_name || row.modelData.username || qsTr("Attachment")
                        elide: Text.ElideRight
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        visible: threadFilter.visible
                        Repeater {
                            model: row.modelData.participants || []
                            Avatar { required property var modelData; user: modelData; size: 23*ui.scale }
                        }
                        C.Label {
                            Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                            text: qsTr("%1 replies · %2 unread · %3 mentions").arg(row.modelData.reply_count||0).arg(row.modelData.unreadReplies||0).arg(row.modelData.unreadMentions||0)
                            font.bold: !!row.modelData.unreadReplies
                            color: row.ink
                        }
                    }
                    C.Label {
                        id: subtitle
                        Layout.fillWidth: true; elide: Text.ElideRight; opacity: .8; textFormat: Text.PlainText
                        readonly property double timestamp: row.modelData.last_reply_at || row.modelData.create_at || 0
                        wrapMode: row.room ? Text.Wrap : Text.NoWrap; maximumLineCount: row.room ? 2 : 1
                        color: row.ink
                        visible: !!text
                        text: row.person ? ["@"+row.modelData.username, row.modelData.is_bot ? qsTr("Bot") : "",
                                            row.modelData.id===client.myId ? qsTr("You") : "",portrait.item?.presenceLabel].filter(Boolean).join("  ·  ")
                            : row.room ? [row.modelData.type==="P" ? qsTr("Private") : qsTr("Public"),row.modelData.purpose].filter(Boolean).join("  ·  ")
                            : finder.mode==="direct" ? (row.modelData.muted ? qsTr("Muted") : row.modelData.unread ? qsTr("Unread") : "")
                            : timestamp ? Qt.formatDateTime(new Date(timestamp),"ddd d MMM, hh:mm") : row.modelData.purpose || ""
                    }
                }
                onClicked: {
                    if (finder.grouping) {
                        const personId=modelData.id
                        finder.issue=""
                        if (picked) finder.selected=finder.selected.filter(user=>user.id!==personId)
                        else {
                            finder.selected=finder.selected.concat([{id:personId,username:modelData.username}])
                            picks.currentIndex=finder.selected.length-1
                        }
                    } else if (room) {
                        finder.submit()
                        client.result("channels",modelData.id)
                    } else { finder.close(); client.result(finder.mode,modelData.id) }
                }
            }
        }
    }
    C.Dialog {
        id: create
        parent: C.Overlay.overlay
        anchors.centerIn: parent; modal: true; focus: true
        padding: 18*ui.scale
        width: Math.min(ui.width-48,480*ui.scale)
        exit: Transition {}
        onOpened: name.forceActiveFocus(Qt.TabFocusReason)
        onClosed: finder.resetAction()
        background: Rectangle {
            color: finder.tv ? ui.bg : create.palette.window
            radius: (finder.tv ? 16 : 8)*ui.scale
            border.color: finder.tv ? ui.line : create.palette.mid
        }
        contentItem: ColumnLayout {
            spacing: 12*ui.scale
            enabled: !finder.pending
            C.Label {
                text: qsTr("Create channel"); color: finder.foreground
                font.weight: Font.DemiBold; font.pixelSize: Math.round((finder.tv ? 24 : 20)*ui.scale)
            }
            C.TextField {
                id: name
                objectName: "channelDisplayName"
                Layout.fillWidth: true
                readonly property Item tvUp: cancel.item
                readonly property Item tvDown: purpose
                placeholderText: qsTr("Channel name")
                maximumLength: 64
                font.pixelSize: Math.round(16*ui.scale)
                onAccepted: purpose.forceActiveFocus(Qt.TabFocusReason)
            }
            C.TextField {
                id: purpose
                objectName: "channelPurpose"
                Layout.fillWidth: true
                readonly property Item tvUp: name
                readonly property Item tvDown: secret
                placeholderText: qsTr("Purpose (optional)")
                maximumLength: 250
                font.pixelSize: Math.round(16*ui.scale)
                onAccepted: secret.forceActiveFocus(Qt.TabFocusReason)
            }
            AdaptiveCheckBox {
                id: secret
                objectName: "channelPrivate"
                text: qsTr("Private channel")
                readonly property Item tvUp: purpose
                readonly property Item tvDown: save.enabled ? save.item : cancel.item
            }
            C.Label {
                Layout.fillWidth: true
                maximumLineCount: 3; wrapMode: Text.Wrap; elide: Text.ElideRight
                color: finder.tv ? ui.muted : finder.foreground; textFormat: Text.PlainText
                text: finder.issue || (finder.pending ? qsTr("Creating channel…") : secret.checked ?
                      qsTr("Only invited people can join.") : qsTr("Anyone on the team can join."))
            }
            RowLayout {
                AdaptiveButton {
                    id: cancel
                    Layout.fillWidth: true
                    title: qsTr("Cancel")
                    tvUp: secret; tvDown: name; tvRight: save.enabled ? save.item : name
                    onTriggered: create.close()
                }
                AdaptiveButton {
                    id: save
                    objectName: "saveChannel"
                    Layout.fillWidth: true
                    title: qsTr("Create")
                    primary: true
                    enabled: !!name.text.trim()
                    tvUp: secret; tvDown: name; tvLeft: cancel.item
                    onTriggered: {
                        finder.submit()
                        client.createChannel(name.text,secret.checked,purpose.text)
                    }
                }
            }
        }
    }
}
