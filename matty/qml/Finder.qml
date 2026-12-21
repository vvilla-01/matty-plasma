import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
C.Dialog {
    id: finder
    property string mode: "search"
    property var selected: []
    property bool grouping: false
    readonly property bool tv: client.bigscreen
    readonly property Item closeButton: tv ? dismiss.item : standardButton(C.Dialog.Close)
    readonly property color foreground: tv ? ui.fg : palette.windowText
    readonly property color onAccent: ui.accent.hslLightness>.56 ? "#09172a" : "white"
    readonly property bool activity: ["mentions","threads","unreadThreads","saved"].includes(mode)
    readonly property Item activeTab: mode==="mentions" ? mentions : mode==="saved" ? saved : threads
    readonly property var rooms: {
        const byId = Object.create(null)
        if (visible && (activity || mode==="search" || mode==="pinned")) {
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
    onClosed: searchDelay.stop()
    function clearSession() {
        searchDelay.stop()
        ui.dismissForSwitch(create)
        ui.dismissForSwitch(finder)
        query.clear()
        name.clear()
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
        mode = kind; grouping=false; selected=[]
        query.text=initial
        open()
        searchDelay.stop()
        client.search(mode,initial)
        if (query.visible) query.forceActiveFocus()
    }
    title: activity ? qsTr("Activity") : ({direct:qsTr("Direct messages"),people:qsTr("People"),channels:qsTr("Browse channels"),teams:qsTr("Browse teams"),search:qsTr("Search messages"),pinned:qsTr("Pinned messages")})[mode]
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
            visible: ["channels","teams","search","people","direct"].includes(finder.mode)
            C.TextField {
                id: query
                objectName: "finderQuery"
                readonly property Item tvDown: createButton.visible ? createButton : groupButton.visible ? groupButton :
                    results.count ? results : finder.closeButton
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                font.pixelSize: Math.round(16*ui.scale)
                placeholderText: finder.mode==="search" ? qsTr("Keywords, from:user, in:channel…") : qsTr("Find by name"); onTextEdited: searchDelay.restart(); onAccepted: client.search(finder.mode,text) }
            C.Button { id: createButton; readonly property Item tvUp: query; readonly property Item tvDown: results; visible: finder.mode==="channels"; text: qsTr("Create"); icon.name: "list-add"; onClicked: create.open() }
            C.Button { id: groupButton; readonly property Item tvUp: query; readonly property Item tvDown: startGroup.enabled ? startGroup : results; visible: finder.mode==="people"; text: qsTr("Group"); checkable: true; checked: finder.grouping; onClicked: finder.grouping=checked }
        }
        C.Button {
            id: startGroup
            readonly property Item tvDown: results
            visible: finder.grouping; enabled: finder.selected.length>=2
            text: qsTr("Start group message (%1)").arg(finder.selected.length)
            onClicked: { client.group(finder.selected); finder.close() }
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
            readonly property bool nativeKeys: finder.tv
            onActiveFocusChanged: if (activeFocus && count && currentIndex<0) currentIndex=0
            Keys.onPressed: event=>{
                if (!finder.tv) return
                if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key)) {
                    if (currentItem) currentItem.click()
                } else if (event.key===Qt.Key_Up || event.key===Qt.Key_Left) {
                    if (event.key===Qt.Key_Up && currentIndex>0) decrementCurrentIndex()
                    else if (startGroup.visible && startGroup.enabled) startGroup.forceActiveFocus(Qt.TabFocusReason)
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
            model: client.results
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
                text: client.searchError || (finder.mode==="search" && !query.text ? qsTr("Search across this team") :
                      finder.mode==="mentions" ? qsTr("No mentions of @%1 in this team.").arg(client.me.username || "") :
                      finder.mode==="saved" ? qsTr("No saved messages yet.") :
                      finder.mode==="threads" ? qsTr("No followed threads yet.") :
                      finder.mode==="unreadThreads" ? qsTr("No unread threads.") : qsTr("No results"))
            }
            delegate: C.ItemDelegate {
                id: row
                objectName: "finderResult-"+modelData.id
                required property var modelData
                readonly property string channel: finder.rooms[modelData.channel_id] || ""
                property string author: modelData.user_id ? client.resultAuthor(modelData.user_id) : ""
                Connections {
                    target: client
                    enabled: finder.visible && !!row.modelData.user_id
                    function onRoster() { row.author=client.resultAuthor(row.modelData.user_id) }
                }
                width: Math.max(0,results.width-(finder.tv ? 0 : scrollbar.width+2))
                height: Math.ceil(Math.max((finder.tv ? 46 : 36)*ui.scale, details.implicitHeight+row.topPadding+row.bottomPadding))
                highlighted: finder.selected.includes(modelData.id) || (finder.tv && results.activeFocus && ListView.isCurrentItem)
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
                        Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 3; textFormat: Text.PlainText
                        font.pixelSize: (finder.tv ? 17 : 15)*ui.scale
                        color: row.ink
                        text: row.modelData.message || row.modelData.display_name || row.modelData.username || qsTr("Attachment")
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
                        Layout.fillWidth: true; elide: Text.ElideRight; opacity: .8; textFormat: Text.PlainText
                        readonly property double timestamp: row.modelData.last_reply_at || row.modelData.create_at || 0
                        color: row.ink
                        visible: !!text
                        text: finder.mode==="direct" ? (row.modelData.muted ? qsTr("Muted") : row.modelData.unread ? qsTr("Unread") : "")
                            : timestamp ? Qt.formatDateTime(new Date(timestamp),"ddd d MMM, hh:mm") : row.modelData.purpose || ""
                    }
                }
                onClicked: {
                    if (finder.grouping) {
                        if (modelData.id!==client.myId)
                            finder.selected = finder.selected.includes(modelData.id) ? finder.selected.filter(k=>k!==modelData.id) : finder.selected.concat([modelData.id])
                    } else { finder.close(); client.result(finder.mode,modelData.id) }
                }
            }
        }
    }
    C.Dialog {
        id: create
        anchors.centerIn: parent; modal: true
        title: qsTr("Create channel")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: { client.createChannel(name.text,secret.checked); finder.close() }
        ColumnLayout {
            C.TextField { id: name; placeholderText: qsTr("Channel name") }
            C.CheckBox { id: secret; text: qsTr("Private channel") }
        }
    }
}
