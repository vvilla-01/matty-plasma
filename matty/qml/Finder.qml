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
    readonly property bool inbox: tv && mode==="direct"
    property bool filtering: false
    property bool fromInbox: false
    function showFilter() {
        filtering=true
        query.forceActiveFocus(Qt.TabFocusReason)
    }
    function toInbox() {
        resetAction()
        fromInbox=false
        grouping=false
        selected=[]
        filtering=false
        mode="direct"
        query.clear()
        searchDelay.stop()
        client.search(mode,"")
        focusResults()
    }
    function goBack() {
        if (fromInbox) toInbox()
        else if (inbox && filtering) toInbox()
        else close()
    }
    readonly property Item closeButton: tv ? dismiss.item : standardButton(C.Dialog.Close)
    readonly property color foreground: tv ? ui.fg : palette.windowText
    readonly property color onAccent: ui.accent.hslLightness>.56 ? "#09172a" : "white"
    readonly property bool unread: mode==="unread"
    readonly property bool activity: unread || ["mentions","threads","unreadThreads","saved"].includes(mode)
    readonly property Item activeTab: unread ? unreadTab : mode==="mentions" ? mentions : mode==="saved" ? saved : threads
    readonly property var unreadRows: visible && activity ? client.unreadRows : []
    function loadFeed(initial) {
        searchDelay.stop()
        // The unread list is local to the signed-in sessions. Discard a late
        // response from the previous feed without starting another search.
        if (unread) client.cancelFinder()
        else client.search(mode,initial)
    }
    function openUnread(id) {
        if (!id || !visible || !unread) return
        ui.dismissForSwitch(finder)
        client.openUnread(id)
    }
    readonly property var rooms: {
        const byId = Object.create(null)
        if (visible && !unread && (activity || mode==="search" || mode==="pinned" || mode==="channels")) {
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
        } else if (inbox) newMessage.forceActiveFocus(Qt.TabFocusReason)
        else closeButton.forceActiveFocus(Qt.TabFocusReason)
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
        fromInbox=false
        filtering=false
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
    onOpened: if (tv || unread) {
        if (inbox) focusResults()
        else if (query.visible) query.forceActiveFocus(Qt.TabFocusReason)
        else if (activity) activeTab.forceActiveFocus(Qt.TabFocusReason)
        else focusResults()
    }
    function find(kind,initial="") {
        resetAction()
        fromInbox=false
        filtering=false
        team=client.teamId
        conversation=client.channelId
        mode = kind; grouping=false; selected=[]
        query.text=initial
        loadFeed(initial)
        // Direct conversations are local. Populate before open(), which can
        // emit opened synchronously on styles without a transition.
        open()
        if (query.visible && !inbox) query.forceActiveFocus()
    }
    title: scoped ? qsTr("Search in %1").arg(client.channel.display_name || qsTr("conversation")) :
            activity ? qsTr("Activity") : ({direct:qsTr("Direct messages"),people:qsTr("People"),channels:qsTr("Browse channels"),teams:qsTr("Browse teams"),search:qsTr("Search messages"),pinned:qsTr("Pinned messages")})[mode]
    anchors.centerIn: parent; modal: true; focus: true
    margins: tv ? 0 : 12
    padding: tv ? Math.min(ui.tvSafe,24*ui.scale) : 18
    width: tv ? ui.width : Math.min(ui.width-48,620)
    height: tv ? ui.height : Math.min(ui.height-48,630)
    readonly property bool backToMessages: tv && (fromInbox || (inbox && filtering))
    closePolicy: backToMessages ? C.Popup.NoAutoClose : C.Popup.CloseOnEscape
    standardButtons: tv ? C.Dialog.NoButton : C.Dialog.Close
    // Take the first D-pad input and release focus before a post opens in chat.
    enter: Transition {}
    exit: Transition {}
    background: Rectangle {
        color: finder.tv ? ui.bg : finder.palette.window
        radius: finder.tv ? 0 : 8
        border.color: finder.tv ? ui.line : finder.palette.mid
    }
    header: RowLayout {
        Keys.onShortcutOverride: event=>{ if (finder.backToMessages && event.key===Qt.Key_Escape) event.accepted=true }
        Keys.onEscapePressed: event=>{ event.accepted=finder.backToMessages; if (event.accepted) finder.goBack() }
        C.Label {
            Layout.leftMargin: finder.padding; Layout.topMargin: finder.padding
            Layout.fillWidth: true; Layout.minimumWidth: 0
            text: finder.inbox ? qsTr("Messages") : finder.title; color: finder.foreground
            textFormat: Text.PlainText; elide: Text.ElideRight
            font.weight: Font.DemiBold; font.pixelSize: Math.round((finder.tv ? 29 : 20)*ui.scale)
        }
        C.Label {
            Layout.topMargin: finder.padding
            Layout.rightMargin: finder.tv ? 8*ui.scale : finder.padding
            Layout.fillWidth: true; Layout.minimumWidth: 0
            visible: finder.activity && !!text
            horizontalAlignment: Text.AlignRight; textFormat: Text.PlainText
            elide: Text.ElideRight; color: finder.tv ? ui.muted : finder.foreground
            text: finder.unread ? qsTr("All servers") : finder.mode==="saved" ? ui.serverName : sidebar.team.display_name || ""
        }
        C.Label {
            textFormat: Text.PlainText
            visible: finder.tv && results.count>1 && results.activeFocus
            Layout.topMargin: finder.padding; Layout.rightMargin: 8*ui.scale
            text: qsTr("%1 of %2").arg(results.currentIndex+1).arg(results.count)
            color: ui.muted
        }
        PanelButton {
            id: filterMessages
            objectName: "filterMessages"
            visible: finder.inbox
            Layout.topMargin: finder.padding; Layout.rightMargin: 10*ui.scale
            text: qsTr("Search"); icon.name: "search"
            onClicked: finder.showFilter()
            Keys.onLeftPressed: dismiss.takeFocus()
            Keys.onRightPressed: newMessage.forceActiveFocus(Qt.TabFocusReason)
            Keys.onDownPressed: finder.filtering ? query.forceActiveFocus(Qt.TabFocusReason) : finder.focusResults()
            Keys.onPressed: event=>{ if (event.key===Qt.Key_Select) { click(); event.accepted=true } }
        }
        PanelButton {
            id: newMessage
            objectName: "newDirect"
            visible: finder.inbox
            Layout.topMargin: finder.padding; Layout.rightMargin: 10*ui.scale
            text: qsTr("New message"); icon.name: "list-add"
            onClicked: {
                finder.find("people")
                finder.fromInbox=true
                groupButton.takeFocus()
            }
            Keys.onLeftPressed: filterMessages.forceActiveFocus(Qt.TabFocusReason)
            Keys.onRightPressed: dismiss.takeFocus()
            Keys.onDownPressed: finder.filtering ? query.forceActiveFocus(Qt.TabFocusReason) : finder.focusResults()
            Keys.onPressed: event=>{ if (event.key===Qt.Key_Select) { click(); event.accepted=true } }
        }
        AdaptiveButton {
            id: dismiss
            visible: finder.tv
            Layout.topMargin: finder.padding; Layout.rightMargin: finder.padding
            title: finder.inbox || finder.fromInbox ? qsTr("Back") : qsTr("Close")
            glyph: finder.inbox || finder.fromInbox ? "go-previous" : "dialog-close"
            tvLeft: finder.inbox ? newMessage : null
            tvRight: finder.inbox ? filterMessages : null
            tvDown: finder.activity ? finder.activeTab : query.visible ? query : results
            tvUp: results.count ? results : tvDown
            onTriggered: finder.goBack()
        }
    }
    Timer { id: searchDelay; interval: 300; onTriggered: client.search(finder.mode,query.text) }
    component FeedTab: PanelButton {
        id: tab
        required property string feed
        objectName: "activity-"+feed
        Layout.fillWidth: true
        Layout.minimumWidth: 0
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
            finder.loadFeed("")
        }
        Keys.onPressed: event=>{
            if (event.key===Qt.Key_Left || event.key===Qt.Key_Right) {
                const tabs=[mentions,threads,saved,unreadTab]
                tabs[(tabs.indexOf(tab)+(event.key===Qt.Key_Left ? tabs.length-1 : 1))%tabs.length].forceActiveFocus(Qt.TabFocusReason)
            } else if (event.key===Qt.Key_Up && finder.tv) {
                dismiss.takeFocus()
            } else if (event.key===Qt.Key_Select) {
                if (!event.isAutoRepeat) tab.click()
            } else if (event.key===Qt.Key_Down) {
                if (!highlighted) tab.click()
                if (threadFilter.visible) threadFilter.forceActiveFocus(Qt.TabFocusReason)
                else if (results.count) {
                    if (finder.unread) results.currentIndex=0
                    results.forceActiveFocus(Qt.TabFocusReason)
                }
            } else return
            event.accepted=true
        }
    }
    contentItem: ColumnLayout {
        id: finderBody
        transform: ViewMotion { page: finderBody; scene: finder.mode }
        Keys.onShortcutOverride: event=>{ if (finder.backToMessages && event.key===Qt.Key_Escape) event.accepted=true }
        Keys.onEscapePressed: event=>{ event.accepted=finder.backToMessages; if (event.accepted) finder.goBack() }
        spacing: 9*ui.scale
        RowLayout {
            Layout.fillWidth: true
            visible: finder.activity
            spacing: 10*ui.scale
            FeedTab { id: mentions; feed: "mentions"; text: qsTr("Mentions"); icon.name: "notifications" }
            FeedTab { id: threads; feed: "threads"; text: qsTr("Threads"); icon.name: "view-conversation-balloon" }
            FeedTab { id: saved; feed: "saved"; text: qsTr("Saved"); icon.name: "bookmarks" }
            FeedTab {
                id: unreadTab
                feed: "unread"
                readonly property int count: finder.unreadRows.length
                text: count ? qsTr("Unread (%1)").arg(count>99 ? "99+" : count) : qsTr("Unread")
                icon.name: width>155*ui.scale ? "mail-unread" : ""
            }
        }
        RowLayout {
            visible: finder.inbox ? finder.filtering : finder.scoped || ["channels","teams","search","people","direct"].includes(finder.mode)
            enabled: !finder.pending
            C.TextField {
                id: query
                objectName: "finderQuery"
                readonly property bool remoteEntry: finder.tv && ui.remoteDigits
                Component.onCompleted: remotePad.remoteEditor(query,remoteEntry)
                onRemoteEntryChanged: remotePad.remoteEditor(query,remoteEntry)
                onActiveFocusChanged: if (activeFocus && remoteEntry) Qt.inputMethod.hide()
                readonly property Item tvDown: createButton.visible ? createButton.item : groupButton.visible ? groupButton.item :
                    results.count ? results : finder.closeButton
                readonly property Item tvUp: finder.inbox ? filterMessages : finder.closeButton
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                font.pixelSize: Math.round(16*ui.scale)
                Layout.minimumHeight: finder.tv ? 46*ui.scale : implicitHeight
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
            // Replacing a QVariantList resets ListView's currentIndex. Preserve
            // the selected conversation across priority changes and new tags.
            readonly property var incoming: finder.unread ? finder.unreadRows : []
            property var unreadModel: []
            onIncomingChanged: {
                const index=currentIndex
                const key=unreadModel[index]?.id
                const focused=activeFocus
                unreadModel=incoming
                if (!finder.unread || !finder.visible) return
                if (!incoming.length) {
                    if (focused) unreadTab.forceActiveFocus(Qt.TabFocusReason)
                    return
                }
                const match=key ? incoming.findIndex(item=>item.id===key) : -1
                currentIndex=match>=0 ? match : key ? Math.min(index,incoming.length-1) : 0
                if (focused) positionViewAtIndex(currentIndex,ListView.Contain)
            }
            onActiveFocusChanged: if (activeFocus && count && currentIndex<0) currentIndex=0
            Keys.onPressed: event=>{
                if (!finder.tv && !finder.unread) return
                if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key)) {
                    if (finder.unread) {
                        if (!event.isAutoRepeat) finder.openUnread(unreadModel[currentIndex]?.id)
                    } else if (currentItem) currentItem.click()
                } else if (event.key===Qt.Key_Up || event.key===Qt.Key_Left) {
                    if (event.key===Qt.Key_Up && currentIndex>0) decrementCurrentIndex()
                    else if (finder.inbox && !finder.filtering) filterMessages.forceActiveFocus(Qt.TabFocusReason)
                    else if (startGroup.visible && startGroup.enabled) startGroup.takeFocus()
                    else if (threadFilter.visible) threadFilter.forceActiveFocus(Qt.TabFocusReason)
                    else if (finder.activity) finder.activeTab.forceActiveFocus(Qt.TabFocusReason)
                    else if (query.visible) query.forceActiveFocus(Qt.TabFocusReason)
                    else finder.closeButton.forceActiveFocus(Qt.TabFocusReason)
                } else if (event.key===Qt.Key_Down || event.key===Qt.Key_Right) {
                    if (event.key===Qt.Key_Down && currentIndex<count-1) incrementCurrentIndex()
                    else if (finder.inbox) newMessage.forceActiveFocus(Qt.TabFocusReason)
                    else finder.closeButton.forceActiveFocus(Qt.TabFocusReason)
                } else return
                event.accepted=true
            }
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true
            spacing: finder.tv ? 6*ui.scale : 0
            highlightMoveDuration: 0
            model: finder.unread ? unreadModel : finder.grouping ? client.results.filter(person=>person.id!==client.myId) : client.results
            C.ScrollBar.vertical: C.ScrollBar {
                id: scrollbar
                policy: finder.tv ? C.ScrollBar.AlwaysOff : C.ScrollBar.AsNeeded
            }
            C.BusyIndicator { anchors.centerIn: parent; running: !finder.unread && client.searching; visible: running }
            C.Label {
                anchors.centerIn: parent
                width: parent.width-20*ui.scale
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                maximumLineCount: 3; elide: Text.ElideRight; textFormat: Text.PlainText
                visible: (finder.unread || !client.searching) && !results.count
                color: finder.tv ? ui.muted : finder.foreground
                text: finder.unread ? qsTr("No unread conversations.") :
                      client.searchError || (finder.scoped && !query.text.trim() ? qsTr("Search this conversation") :
                      finder.mode==="search" && !query.text ? qsTr("Search across this team") :
                      finder.inbox && !finder.filtering ? qsTr("Choose New message to start a conversation.") :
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
                readonly property bool direct: finder.inbox && modelData.type==="D"
                readonly property bool room: finder.mode==="channels"
                readonly property bool tagged: finder.unread && modelData.mentions>0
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
                height: Math.ceil(Math.max((finder.inbox ? 76 : finder.unread ? finder.tv ? 80 : 60 : finder.tv ? 56 : 36)*ui.scale, details.implicitHeight+row.topPadding+row.bottomPadding))
                leftPadding: (finder.inbox ? 82 : person ? 58 : 12)*ui.scale
                rightPadding: indicator.visible ? indicator.implicitWidth+24*ui.scale : 12*ui.scale
                highlighted: (finder.tv || finder.unread) && results.activeFocus && ListView.isCurrentItem
                Accessible.name: [row.author,row.channel,heading.text,subtitle.text,
                    tagged ? qsTr("%1 mentions").arg(modelData.mentions) : indicator.text].filter(Boolean).join(", ")
                Accessible.selected: picked
                activeFocusOnTab: !finder.tv
                readonly property bool nativeKeys: finder.tv
                readonly property color ink: finder.tv ? highlighted ? finder.onAccent : ui.fg :
                    highlighted ? palette.highlightedText : palette.text
                Binding { target: row.background; property: "visible"; value: false; when: finder.tv }
                Rectangle {
                    visible: finder.tv; z: -1
                    anchors.fill: parent
                    color: row.highlighted ? ui.accent : row.hovered ? ui.subtle : ui.panel
                    radius: 10*ui.scale
                }
                Rectangle {
                    visible: finder.inbox
                    anchors.centerIn: portrait
                    width: portrait.width
                    height: width
                    radius: width/2
                    color: ui.bg
                }
                Loader {
                    id: portrait
                    active: (row.person || finder.inbox) && finder.visible
                    anchors { left: parent.left; leftMargin: (finder.inbox ? 16 : 10)*ui.scale; verticalCenter: parent.verticalCenter }
                    sourceComponent: Avatar {
                        user: row.person ? row.modelData : row.modelData.person || {id:row.modelData.peer || "",username:row.modelData.display_name || ""}
                        status: row.person ? row.presence : user.status || ""
                        size: (finder.inbox ? 46 : 36)*ui.scale
                    }
                }
                C.Label {
                    textFormat: Text.PlainText
                    id: indicator
                    anchors { right: parent.right; rightMargin: 12*ui.scale; verticalCenter: parent.verticalCenter }
                    visible: !!text
                    padding: finder.unread ? 5*ui.scale : 0
                    leftPadding: finder.unread ? 11*ui.scale : 0
                    rightPadding: leftPadding
                    color: finder.unread ? "white" : finder.tv && !row.highlighted ? ui.accent : row.ink
                    font.weight: Font.DemiBold
                    text: row.tagged ? "@ " + (row.modelData.mentions>99 ? "99+" : row.modelData.mentions) :
                          finder.unread ? (row.modelData.messages>0 ? qsTr("%1 new").arg(row.modelData.messages>99 ? "99+" : row.modelData.messages) : qsTr("Unread")) :
                          finder.inbox ? (row.modelData.muted ? qsTr("Muted") : row.modelData.unread ? qsTr("Unread") : "›") :
                          row.picked ? qsTr("✓ Selected") : row.membership
                    font.pixelSize: Math.round((finder.tv ? 17 : 14)*ui.scale)
                    background: Rectangle {
                        visible: finder.unread
                        color: row.tagged ? "#b8214b" : "#14599a"
                        radius: height/2
                    }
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
                        font.pixelSize: (finder.inbox || (finder.unread && finder.tv) ? 20 : finder.tv ? 17 : 15)*ui.scale
                        font.weight: finder.unread || finder.inbox || row.person || row.room ? Font.DemiBold : Font.Normal
                        color: row.ink
                        text: finder.unread ? row.modelData.label || "" :
                            row.person ? ui.fullname(row.modelData) : row.room ? row.modelData.display_name || row.modelData.name || "" :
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
                        readonly property double timestamp: row.modelData.last || row.modelData.last_reply_at || row.modelData.create_at || 0
                        wrapMode: row.room || finder.unread ? Text.Wrap : Text.NoWrap; maximumLineCount: row.room || finder.unread ? 2 : 1
                        color: row.ink
                        visible: !!text
                        text: finder.unread ? [
                            row.modelData.siteName, row.modelData.teamName,
                            row.modelData.thread ? qsTr("Thread") : row.modelData.direct ? qsTr("Direct message") : "",
                            row.tagged && row.modelData.messages>0 ? qsTr("%1 new").arg(row.modelData.messages) : "",
                            timestamp ? Qt.formatDateTime(new Date(timestamp),"ddd hh:mm") : ""
                        ].filter(Boolean).join("  ·  ")
                            : row.person ? ["@"+row.modelData.username, row.modelData.is_bot ? qsTr("Bot") : "",
                                            row.modelData.id===client.myId ? qsTr("You") : "",portrait.item?.presenceLabel].filter(Boolean).join("  ·  ")
                            : row.room ? [row.modelData.type==="P" ? qsTr("Private") : qsTr("Public"),row.modelData.purpose].filter(Boolean).join("  ·  ")
                            : finder.inbox ? (row.direct ? [qsTr("Direct message"),portrait.item?.presenceLabel].filter(Boolean).join("  ·  ") : qsTr("Group message"))
                            : finder.mode==="direct" ? (row.modelData.muted ? qsTr("Muted") : row.modelData.unread ? qsTr("Unread") : "")
                            : timestamp ? Qt.formatDateTime(new Date(timestamp),"ddd d MMM, hh:mm") : row.modelData.purpose || ""
                    }
                }
                onClicked: {
                    if (finder.unread) {
                        finder.openUnread(modelData.id)
                    } else if (finder.grouping) {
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
        RowLayout {
            Layout.fillWidth: true
            visible: finder.tv
            spacing: 16*ui.scale
            TvHint { button: "↑ ↓"; action: qsTr("Move") }
            TvHint { button: qsTr("OK"); action: finder.inbox || finder.unread ? qsTr("Open") : qsTr("Select") }
            Item { Layout.fillWidth: true }
            TvHint { visible: finder.inbox; button: "←"; action: qsTr("Search") }
            TvHint { visible: finder.inbox; button: "→"; action: qsTr("New message") }
            TvHint { button: qsTr("Back"); action: finder.fromInbox || finder.filtering ? qsTr("Messages") : qsTr("Close") }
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
