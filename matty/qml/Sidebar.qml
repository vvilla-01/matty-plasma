import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K
Rectangle {
    id: nav
    color: ui.panel
    readonly property bool tv: client.bigscreen
    Keys.onShortcutOverride: event=>{
        if (client.bigscreen && event.key===Qt.Key_Escape) event.accepted=true
    }
    Keys.onEscapePressed: event=>{
        event.accepted=client.bigscreen
        if (event.accepted) ui.back()
    }
    readonly property bool menuOpen: account.visible || chooser.visible || !!editor.item?.visible
    readonly property color onAccent: ui.accent.hslLightness>.56 ? "#111723" : "white"
    readonly property var team: client.teams.find(t=>t.id===client.teamId) || ({})
    readonly property real u: ui.scale
    // Of all that changes about the plugin, only this changes the rooms.
    readonly property bool plugged: plugin.enabled
    readonly property var rooms: visible && plugged ? voice.channels.filter(c=>c.number>=0) : []
    readonly property var conversations: {
        // A hidden TV guide needs no Python list conversion or delegate rebuild.
        if (!visible) return []
        return ui.copied(client.sidebarRows).concat(rooms.map(r=>({type:"V",room:r})))
    }
    // In a window the direct messages take the place of the team's channels. A television has its own inbox.
    property bool direct: false
    readonly property bool inbox: direct && !tv
    readonly property string teamChannel: ["O","P"].includes(client.channel.type) ? client.channelId : ""
    onTeamChannelChanged: if (teamChannel) direct=false
    function showDirect() {
        if (tv) { ui.search("direct"); return }
        if (!direct) messages.reset()
        direct=true
    }
    function showTeam(id) {
        // This team is loaded already. Only the conversation may have to change.
        const back=inbox && id===client.teamId
        direct=false
        if (!back) client.selectTeam(id)
        // In a narrow window the chat would cover the channels that were asked for.
        else if (!ui.narrow) client.leaveDirect()
    }
    readonly property string serversTip: client.alertCount ? qsTr("Servers · %1 alerts").arg(client.alertCount) : qsTr("Servers")
    function switchServer() {
        if (client.isDemo) account.open()
        else chooser.open()
    }
    function endSession() {
        closeMenus()
        direct=false
    }
    function closeMenus() {
        account.close()
        chooser.close()
        editor.item?.close()
    }
    function organize(row) {
        if (!client.teamId || !client.signedIn) return
        editor.active=true
        editor.item?.show(row)
    }
    Loader {
        id: editor
        active: false
        sourceComponent: CategoryEditor {
            onClosed: {
                if (!nav.visible || !client.signedIn) return
                if (nav.tv && ownerTeam===client.teamId) {
                    const index=nav.conversations.findIndex(c=>channelList.rowKey(c)===origin)
                    if (index>=0) nav.moveFocus(index)
                    else nav.focusActive()
                } else if (nav.inbox) messages.focusActive()
                else nav.focusItem(workspace)
            }
        }
    }
    function choose(url) {
        chooser.close()
        if (url===client.site) return
        if (url) client.activateServer(url)
        else client.chooseServers()
    }
    function fold(category) {
        if (!category) return
        client.foldCategory(category)
        if (tv) Qt.callLater(()=>moveFocus(nav.conversations.findIndex(c=>c.type==="H" && c.category===category)))
    }
    function focusItem(item) {
        if (item && item.visible && item.enabled) item.forceActiveFocus(Qt.TabFocusReason)
    }
    function shortcuts() {
        return [workspace,search,activity,threads,saved,voiceButton,panel,unreads].filter(item=>item.visible)
    }
    // Keep the highlighted row rather than the open chat when crossing
    // columns. Channel delegates can be replaced while the rail has focus.
    property Item previousAction: null
    function focusActions() {
        channelList.pendingRow=""
        focusItem(previousAction?.visible && previousAction.enabled ? previousAction : search)
    }
    function focusChannels() {
        const index=nav.conversations.findIndex(c=>channelList.rowKey(c)===channelList.focusedRow)
        if (index>=0) moveFocus(index)
        else focusActive()
    }
    function moveFocus(index) {
        channelList.pendingRow=""
        // In the TV guide each column has its own vertical navigation.
        if (browser.guide && channelList.count && (index<0 || index>=channelList.count)) return
        if (index<0) {
            const list=shortcuts()
            focusItem(tv ? list[list.length-1] : search)
            return
        }
        if (index>=channelList.count) { focusItem(newMessage); return }
        // The first TV layout can reach us before the guide has a viewport.
        // Remember the row by ID until the layout can create a delegate.
        if (tv && (!channelList.width || !channelList.height)) {
            channelList.pendingRow=channelList.rowKey(nav.conversations[index])
            return
        }
        channelList.positionViewAtIndex(index,ListView.Contain)
        channelList.forceLayout()
        const item=channelList.itemAtIndex(index)
        if (item) item.focusEntry()
    }
    function focusActive() {
        if (inbox) { messages.focusActive(); return }
        const index=nav.conversations.findIndex(c=>c.id===client.channelId)
        if (index>=0) moveFocus(index)
        else if (tv && nav.conversations.length) moveFocus(0)
        else focusItem(search)
    }
    function railItems() {
        const list=tv ? [servers,directMessages] : [directMessages]
        for (let i=0; i<teamButtons.count; i++) {
            const team=teamButtons.itemAt(i)
            if (team) list.push(team)
        }
        return list.concat([browseTeams,settingsButton,profile])
    }
    function focusRail(item) {
        const target=item || railItems().find(team=>team.chosen) || railItems()[0]
        if (target.parent===teamsColumn) {
            const view=teamsView.contentItem
            view.contentY=Math.max(0, Math.min(target.y, Math.max(view.contentY,target.y+target.height-view.height)))
        }
        focusItem(target)
    }
    function handleBack() {
        const item=ui.activeFocusItem
        if (!nav.visible || !item) return false
        if (railItems().includes(item) || shortcuts().includes(item) || item===newMessage) {
            focusActive()
            return true
        }
        if (channelList.activeFocus && client.channelId) {
            if (ui.narrow) ui.showNav=false
            chat.focusMessages()
            return true
        }
        return false
    }
    function navigate(item,event) {
        if (!tv) return
        const key=event.key
        const rail=railItems()
        const i=rail.indexOf(item)
        if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(key)) {
            if (!event.isAutoRepeat) item.click()
        } else if (key===Qt.Key_Left) {
            if (i<0) {
                previousAction=item
                focusRail()
            }
        } else if (key===Qt.Key_Right) {
            if (i>=0) focusActions()
            else {
                previousAction=item
                focusChannels()
            }
        } else if (key===Qt.Key_Up || key===Qt.Key_Down) {
            const step=key===Qt.Key_Up ? -1 : 1
            if (i===0 && step<0 && ui.hasBars) ui.focusActivity()
            else if (i>=0) focusRail(rail[(i+step+rail.length)%rail.length])
            else if (item===newMessage) {
                if (step<0 && browser.guide) focusItem(shortcuts().pop())
                else if (step<0) moveFocus(channelList.count-1)
                else focusItem(workspace)
            } else {
                const list=shortcuts()
                const j=list.indexOf(item)+step
                if (j<0) focusItem(newMessage)
                else if (j===list.length && browser.guide) focusItem(newMessage)
                else if (j===list.length) moveFocus(0)
                else focusItem(list[j])
            }
        } else return
        event.accepted=true
    }
    component RailButton: C.ToolButton {
        id: railControl
        property bool standardFocusRing: true
        readonly property bool nativeKeys: nav.tv
        Keys.onPressed: event=>nav.navigate(railControl,event)
        C.ToolTip.visible: hovered || (nav.tv && activeFocus)
        C.ToolTip.text: Accessible.name
        Rectangle {
            anchors.fill: parent
            visible: railControl.standardFocusRing && nav.tv && railControl.activeFocus
            color: "transparent"
            radius: 11*nav.u
            border.width: Math.round(3*nav.u)
            border.color: ui.accent
        }
    }
    component Counter: Rectangle {
        id: counter
        z: 5
        required property int count
        visible: count>0
        anchors { right: parent.right; bottom: parent.bottom }
        height: 18*nav.u; width: Math.max(height,counterText.implicitWidth+8)
        radius: height/2; color: "#b42444"
        C.Label { textFormat: Text.PlainText; id: counterText; anchors.centerIn: parent; text: counter.count>99 ? "99+" : counter.count; font.bold: true; color: "white"; font.pixelSize: 12*nav.u }
    }
    component SideAction: ActionIcon {
        id: sideControl
        readonly property bool nativeKeys: nav.tv
        Keys.onPressed: event=>nav.navigate(sideControl,event)
    }
    component NavItem: C.ItemDelegate {
        id: link
        readonly property bool nativeKeys: nav.tv
        readonly property bool focused: nav.tv && activeFocus
        readonly property color symbol: focused ? nav.onAccent : chosen ? ui.accent : ui.muted
        Keys.onPressed: event=>nav.navigate(link,event)
        property string label
        property string glyph
        property bool chosen: false
        property int count: 0
        property bool bold: false
        property var person
        // The name of a group, and a conversation with nothing new. Both step back on the desktop.
        property bool caption: false
        property bool quiet: false
        // What a count is of, where a bare number does not say it. Such a count is no alarm.
        property string counted: ""
        text: ui.plain(label)
        width: parent ? parent.width : 0
        implicitHeight: Math.round((nav.tv ? nav.height<465*nav.u ? 38 : 48 : caption ? 30 : person ? 40 : 34)*nav.u)
        leftPadding: 10*nav.u
        rightPadding: 9*nav.u
        background: Rectangle {
            radius: 7
            color: link.focused ? ui.accent : link.chosen ? ui.tint : link.hovered || link.down ? Qt.alpha(ui.fg,.065) : "transparent"
            border.width: link.visualFocus ? 2 : 0
            border.color: ui.accent
        }
        contentItem: RowLayout {
            spacing: 10*nav.u
            Avatar { visible: !!link.person; user: link.person || ({}); size: 28*nav.u }
            MediaGlyph { glyph: link.glyph || "user"; visible: !!link.glyph; Layout.preferredWidth: nav.tv ? 19*nav.u : ui.smallIcon; Layout.preferredHeight: Layout.preferredWidth; ink: link.symbol }
            C.Label { visible: !link.glyph && !link.person; text: "#"; font.pixelSize: (nav.tv ? 19 : 18)*nav.u; color: link.symbol; Layout.preferredWidth: nav.tv ? 19*nav.u : ui.smallIcon; horizontalAlignment: Text.AlignHCenter }
            C.Label {
                text: link.label; textFormat: Text.PlainText
                font.pixelSize: (nav.tv ? 18 : link.caption ? 12 : 14)*nav.u; font.weight: link.focused || link.chosen || link.bold || link.caption ? Font.DemiBold : Font.Normal
                font.capitalization: link.caption ? Font.AllUppercase : Font.MixedCase
                color: link.focused ? nav.onAccent : nav.tv || link.chosen || link.bold || !link.quiet && !link.caption ? ui.fg : ui.muted
                Layout.fillWidth: true; elide: Text.ElideRight
            }
            Rectangle {
                visible: link.count>0; implicitWidth: Math.max(19*nav.u,badge.implicitWidth+10); implicitHeight: 19*nav.u
                radius: height/2; color: link.counted ? ui.tint : link===unreads && !client.unreadMentions ? "#146690" : "#c02749"
                C.Label { textFormat: Text.PlainText; id: badge; text: link.counted || (link===unreads && client.unreadMentions ? "@ " : "")+(link.count>99 ? "99+" : link.count); anchors.centerIn: parent; color: link.counted ? ui.fg : "white"; font.pixelSize: 12*nav.u; font.bold: true }
            }
            Rectangle { visible: !link.count && link.bold; implicitHeight: 8*nav.u; implicitWidth: implicitHeight; radius: height/2; color: link.focused ? nav.onAccent : ui.accent }
        }
    }
    HeadStrip {}
    RowLayout {
        anchors.fill: parent; spacing: 0
        anchors.leftMargin: nav.tv ? ui.tvSafe/2 : 0
        anchors.rightMargin: nav.tv ? ui.tvSafe : 0
        anchors.topMargin: nav.tv ? 14*nav.u : 0
        anchors.bottomMargin: nav.tv ? 14*nav.u : 0
        Rectangle {
            id: rail
            Layout.fillHeight: true; implicitWidth: 63*nav.u; color: nav.tv ? ui.rail : "transparent"
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 7*nav.u; spacing: 8*nav.u
                // On the desktop the title has the strip to itself, from edge to edge.
                anchors.topMargin: (nav.tv ? 0 : ui.headHeight)+7*nav.u
                RailButton {
                    id: servers
                    objectName: "servers"
                    visible: nav.tv
                    Layout.alignment: Qt.AlignHCenter
                    implicitWidth: 45*nav.u; implicitHeight: implicitWidth
                    Accessible.name: nav.serversTip
                    contentItem: Image { source: "../matty.svg"; sourceSize.width: 96; fillMode: Image.PreserveAspectFit }
                    Counter { count: client.alertCount }
                    onClicked: nav.switchServer()
                }
                Rectangle { visible: nav.tv; Layout.fillWidth: true; color: ui.line; implicitHeight: 1 }
                SideAction {
                    id: directMessages
                    objectName: "directMessages"
                    tip: qsTr("Direct messages")
                    Layout.alignment: Qt.AlignHCenter
                    glyph: "mail-message"
                    mediaAction: true
                    selected: nav.inbox
                    ink: nav.tv ? (ui.dark ? "#b3a5ff" : "#6b4bb6") : selected ? ui.accent : ui.fg
                    implicitWidth: (nav.tv ? 45 : 46)*nav.u; implicitHeight: implicitWidth
                    onClicked: nav.showDirect()
                    Counter { count: client.directCount }
                }
                C.ScrollView {
                    id: teamsView
                    Layout.fillHeight: true; Layout.fillWidth: true; clip: true
                    contentWidth: availableWidth
                    contentHeight: teamsColumn.implicitHeight
                    WheelScroll { area: teamsView }
                    Column {
                        id: teamsColumn
                        width: teamsView.availableWidth; spacing: 8*nav.u
                        Repeater {
                            id: teamButtons
                            model: client.teams
                            delegate: RailButton {
                                id: teamItem
                                objectName: "team-"+modelData.id
                                required property var modelData
                                readonly property bool current: client.teamId===modelData.id
                                readonly property bool chosen: current && !nav.inbox
                                width: 46*nav.u; height: width
                                Accessible.name: modelData.display_name
                                onClicked: nav.showTeam(modelData.id)
                                // Selection stays visible while the remote moves
                                // between teams. Never tint transparent logo pixels.
                                standardFocusRing: false
                                readonly property bool pointing: visualFocus || (nav.tv && activeFocus)
                                background: Rectangle {
                                    objectName: "teamFrame"
                                    radius: 12*nav.u
                                    color: "transparent"
                                    border.color: teamItem.chosen ? ui.accent : Qt.alpha(ui.fg, .42)
                                    border.width: teamItem.chosen ? Math.ceil(3*nav.u) : teamItem.hovered ? 1 : 0
                                    Rectangle {
                                        objectName: "teamFocus"
                                        visible: teamItem.pointing
                                        anchors.fill: parent
                                        anchors.margins: teamItem.chosen ? parent.border.width : 0
                                        radius: Math.max(0, parent.radius - x)
                                        color: "transparent"
                                        border.color: ui.fg
                                        border.width: Math.ceil(2*nav.u)
                                    }
                                }
                                contentItem: C.Label {
                                    visible: teamImage.status!==Image.Ready
                                    color: ui.fg; font.bold: true; font.pixelSize: 18*nav.u
                                    horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                    textFormat: Text.PlainText
                                    text: teamItem.modelData.display_name.slice(0,2).toUpperCase()
                                }
                                Picture {
                                    id: teamImage
                                    anchors.fill: parent
                                    anchors.margins: Math.ceil(3*nav.u) + Math.ceil(2*nav.u) + 1
                                    path: teamItem.modelData.last_team_icon_update ?
                                          "teams/"+teamItem.modelData.id+"/image?_="+teamItem.modelData.last_team_icon_update : ""
                                }
                                Rectangle {
                                    visible: teamItem.current ? client.unreadChannels : !!teamItem.modelData.unread
                                    anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                                    width: 4*nav.u; height: 15*nav.u; radius: width/2
                                    color: teamItem.chosen ? ui.fg : ui.accent
                                }
                                Counter {
                                    count: teamItem.current ? client.channelMentions : teamItem.modelData.mentions||0
                                }
                            }
                        }
                        SideAction { id: browseTeams; objectName: "browseTeams"; glyph: "list-add"; tip: qsTr("Browse teams"); onClicked: ui.search("teams"); x: (parent.width-width)/2 }
                    }
                }
                SideAction { id: settingsButton; objectName: "workspaceSettings"; Layout.alignment: Qt.AlignHCenter; glyph: "configure"; tip: qsTr("Settings"); onClicked: ui.settings() }
                RailButton {
                    id: profile
                    objectName: "myProfile"
                    Layout.alignment: Qt.AlignHCenter; Accessible.name: qsTr("My profile")
                    contentItem: Avatar { user: client.me; size: 37*nav.u }
                    onClicked: ui.profile(client.me)
                }
            }
        }
        ColumnLayout {
            Layout.fillHeight: true; Layout.fillWidth: true; spacing: 0
            RowLayout {
                Layout.fillWidth: true; Layout.preferredHeight: nav.tv ? 72*nav.u : ui.headHeight; Layout.rightMargin: 7
                // On the desktop also above the teams.
                Layout.leftMargin: nav.tv ? 16 : 6-rail.width
                ColumnLayout {
                    visible: nav.tv
                    Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 1
                    C.Label {
                        visible: !!text; text: ui.serverName
                        Layout.fillWidth: true; textFormat: Text.PlainText; elide: Text.ElideMiddle
                        font.pixelSize: (nav.tv ? 14 : 12)*nav.u; color: ui.muted
                        TapHandler { onTapped: nav.switchServer() }
                    }
                    C.Label { text: title.text; textFormat: Text.PlainText; color: ui.fg; font.pixelSize: 24*nav.u; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
                }
                // The way to the other servers, and what waits there.
                C.AbstractButton {
                    id: place
                    objectName: "sidebarServers"
                    visible: !nav.tv
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    implicitHeight: 34
                    leftPadding: 10; rightPadding: 6
                    Accessible.name: [title.text,ui.serverName,nav.serversTip].filter(Boolean).join(" · ")
                    C.ToolTip.visible: hovered
                    C.ToolTip.text: nav.serversTip
                    C.ToolTip.delay: 450
                    background: Rectangle {
                        radius: 6
                        color: place.down ? ui.tint : place.hovered ? Qt.alpha(ui.fg,.08) : "transparent"
                        border.width: place.visualFocus ? 2 : 0
                        border.color: ui.accent
                    }
                    contentItem: RowLayout {
                        spacing: 8
                        C.Label {
                            id: title
                            objectName: "sidebarTitle"
                            Layout.maximumWidth: Math.ceil(implicitWidth)
                            Layout.fillWidth: true
                            text: nav.inbox ? qsTr("Direct messages") : nav.team.display_name || "Matty"
                            textFormat: Text.PlainText; elide: Text.ElideRight
                            color: ui.fg; font.pixelSize: 16; font.weight: Font.DemiBold
                        }
                        C.Label {
                            objectName: "currentServer"
                            visible: !!text && text!==title.text
                            Layout.fillWidth: true; Layout.minimumWidth: 0
                            text: ui.serverName
                            textFormat: Text.PlainText; elide: Text.ElideMiddle
                            color: ui.muted; font.pixelSize: 12
                        }
                        Item { visible: client.alertCount>0; implicitWidth: waiting.width; implicitHeight: waiting.height; Counter { id: waiting; objectName: "serverAlerts"; count: client.alertCount } }
                    }
                    onClicked: nav.switchServer()
                }
                TvHint {
                    visible: browser.guide && channelList.activeFocus && !channelList.focusedRow.startsWith("room-")
                    button: ui.menuKey
                    action: qsTr("Categories")
                    Layout.rightMargin: 16*nav.u
                }
                SideAction { id: workspace; objectName: "workspaceMenu"; glyph: "application-menu"; tip: qsTr("Workspace menu"); onClicked: account.open() }
            }
            Rectangle { visible: nav.tv; implicitHeight: 1; Layout.fillWidth: true; color: ui.line }
            DirectMessages {
                id: messages
                visible: nav.inbox
                Layout.fillHeight: true; Layout.fillWidth: true
                onOrganize: row=>nav.organize(row)
            }
            // The list delegates derive their width from the viewport. Keep
            // that width independent of the delegates' implicit sizes.
            Item {
                id: browser
                visible: !nav.inbox
                readonly property bool guide: nav.tv && nav.width>=740*nav.u
                readonly property int gap: Math.round(8*nav.u)
                Layout.fillHeight: true; Layout.fillWidth: true
                Column {
                    id: links
                    x: browser.gap; y: browser.gap
                    width: browser.guide ? Math.round(220*nav.u) : Math.max(0,browser.width-2*x)
                    spacing: browser.guide ? 5*nav.u : 0
                    NavItem { id: search; objectName: "sidebarSearch"; label: qsTr("Search"); glyph: "search"; onClicked: ui.search("search") }
                    // One way to everything that is waiting, on the page that has something new.
                    NavItem {
                        id: activity
                        objectName: "sidebarActivity"
                        visible: !nav.tv
                        label: qsTr("Activity")
                        glyph: "notifications"
                        readonly property int threadMentions: nav.team.threadMentions||0
                        count: client.unreadMentions || threadMentions
                        bold: !!client.unreadRows.length || !!nav.team.threadCount
                        Accessible.name: [label, client.unreadRows.length ? qsTr("%1 unread chats, %2 mentions").arg(client.unreadRows.length).arg(client.unreadMentions) : "",
                            nav.team.threadCount ? qsTr("unread threads") : ""].filter(Boolean).join(", ")
                        onClicked: ui.search(client.unreadRows.length ? "unread" : nav.team.threadCount ? "threads" : "mentions")
                    }
                    NavItem { id: threads; visible: nav.tv; objectName: "sidebarThreads"; bold: !!nav.team.threadCount; count: nav.team.threadMentions||0; label: qsTr("Threads"); glyph: "view-conversation-balloon"; onClicked: ui.search("threads") }
                    NavItem { id: saved; visible: nav.tv; objectName: "sidebarSaved"; label: qsTr("Saved"); glyph: "bookmarks"; onClicked: ui.search("saved") }
                    NavItem { id: voiceButton; objectName: "sidebarMumble"; label: qsTr("Mumble"); glyph: "audio-headphones"; chosen: ui.inCall && !routing.mismatch; onClicked: ui.directVoice() }
                    NavItem { id: panel; objectName: "sidebarMatty"; label: plugin.name; visible: plugin.available; glyph: "video-display"; chosen: ui.showingPlugin; count: plugin.liveCount; counted: nav.tv ? "" : qsTr("%1 live").arg(count); onClicked: ui.showPlugin() }
                    NavItem {
                        id: unreads
                        visible: nav.tv
                        objectName: "sidebarUnreads"
                        label: qsTr("Unread")
                        glyph: "mail-unread"
                        count: client.unreadMentions || client.unreadRows.length
                        Accessible.name: qsTr("%1 unread chats, %2 mentions").arg(client.unreadRows.length).arg(client.unreadMentions)
                        onClicked: ui.search("unread")
                    }
                }
                Rectangle { visible: !browser.guide; x: 12; y: links.height+2*browser.gap; height: 1; width: Math.max(0,parent.width-24); color: ui.line }
                ListView {
                    id: channelList
                    x: browser.guide ? links.width+4*browser.gap : browser.gap
                    y: browser.guide ? browser.gap : links.height+3*browser.gap+1
                    // On the desktop the scroll bar has the gap beside the rows.
                    width: Math.max(0,browser.width-x-(nav.tv ? browser.gap : 0))
                    height: Math.max(0,(browser.guide ? browser.height : newMessage.y)-y-browser.gap)
                    clip: true
                    model: nav.conversations
                    // Read receipts and voice events can rebuild the delegates while
                    // a remote user is choosing a channel. Keep the same button focused.
                    property string focusedRow: ""
                    property string pendingRow: ""
                    function focusWhenReady() {
                        if (!pendingRow || !width || !height) return
                        const key=pendingRow
                        pendingRow=""
                        if (!nav.visible || !nav.tv || ui.popupFocused || ui.focusInActivity) return
                        const index=nav.conversations.findIndex(c=>rowKey(c)===key)
                        if (index>=0) nav.moveFocus(index)
                        else nav.focusActive()
                    }
                    onWidthChanged: if (pendingRow) Qt.callLater(focusWhenReady)
                    onHeightChanged: if (pendingRow) Qt.callLater(focusWhenReady)
                    onVisibleChanged: if (!visible) {
                        pendingRow=""
                        nav.previousAction=null
                    }
                    function rowKey(item) {
                        if (item.type==="H") return "category-"+item.category
                        if (item.type==="V") return "room-"+item.room.number
                        return "channel-"+item.id
                    }
                    function restoreRow() {
                        if (!visible || !activeFocus || !focusedRow) return
                        nav.focusChannels()
                    }
                    onModelChanged: if (nav.tv && activeFocus) Qt.callLater(restoreRow)
                    spacing: 2
                    WheelScroll { view: channelList }
                    delegate: Column {
                        id: entry
                        required property int index
                        required property var modelData
                        readonly property bool heading: modelData.type==="H"
                        readonly property bool audio: modelData.type==="V"
                        readonly property var room: modelData.room || ({})
                        readonly property var call: routing.direct ? mumble : voice
                        readonly property bool here: audio && !routing.mismatch && call.connected && call.channel===room.number
                        width: channelList.width-(!nav.tv ? browser.gap : channelList.contentHeight>channelList.height ? 13 : 0)
                        function focusEntry() { row.forceActiveFocus(Qt.TabFocusReason) }
                        // Qt can focus a container after a popup or model reset.
                        // Wait for the list to settle before restoring the last
                        // button. The first delegate can be a category heading.
                        function restoreButton() {
                            if (!activeFocus || !nav.visible || !nav.tv) return
                            if (channelList.focusedRow) channelList.restoreRow()
                            else nav.focusActive()
                        }
                        onActiveFocusChanged: if (nav.tv && activeFocus) Qt.callLater(restoreButton)
                        RowLayout {
                            width: parent.width
                            visible: (entry.index===0 && !entry.heading) || (entry.audio && nav.conversations[entry.index-1]?.type!=="V")
                            C.Label {
                                textFormat: Text.PlainText
                                Layout.fillWidth: true; Layout.leftMargin: (nav.tv ? 9 : 10)*nav.u
                                font.weight: Font.DemiBold; color: ui.muted; font.pixelSize: (nav.tv ? 13 : 12)*nav.u
                                font.capitalization: nav.tv ? Font.MixedCase : Font.AllUppercase
                                text: entry.audio ? qsTr("Voice channels") : qsTr("Channels")
                            }
                            ActionIcon {
                                glyph: entry.audio ? "go-next" : "list-add"
                                tip: entry.audio ? qsTr("Open voice panel") : qsTr("Browse channels")
                                onClicked: entry.audio ? ui.panelVoice() : ui.search("channels")
                            }
                        }
                        NavItem {
                            id: row
                            objectName: channelList.rowKey(entry.modelData)
                            label: entry.audio ? entry.room.name : entry.modelData.display_name || entry.modelData.name
                            leftPadding: (10 + (entry.audio ? Math.min(entry.room.depth,3)*10 : 0))*nav.u
                            glyph: entry.heading ? (entry.modelData.folded ? "arrow-right" : "arrow-down")
                                : entry.modelData.muted ? "notifications-disabled" : entry.audio ? "audio-volume-high" : entry.modelData.type==="P" ? "lock" : entry.modelData.type==="G" ? "group" : ""
                            caption: entry.heading && !nav.tv
                            quiet: !entry.heading
                            person: entry.modelData.person
                            chosen: entry.heading ? false : entry.audio ? entry.here || (ui.showingPlugin && plugin.section===3 && ui.voiceSelection===entry.room.number) : client.channelId===entry.modelData.id && !ui.showingPlugin
                            bold: !!entry.modelData.unread && !entry.modelData.muted
                            count: entry.modelData.mentions || 0
                            onClicked: {
                                if (entry.heading) nav.fold(entry.modelData.category)
                                else if (entry.audio) ui.panelVoice(entry.room.number)
                                else client.selectChannel(entry.modelData.id)
                            }
                            TapHandler {
                                enabled: !nav.tv && !entry.audio
                                acceptedButtons: Qt.RightButton
                                onTapped: nav.organize(entry.modelData)
                            }
                            Keys.onReturnPressed: click()
                            Keys.onEnterPressed: click()
                            Keys.onPressed: event=>{
                                if (event.key===Qt.Key_Menu && !entry.audio) nav.organize(entry.modelData)
                                else if (event.key===Qt.Key_Select) click()
                                else return
                                event.accepted=true
                            }
                            Keys.onUpPressed: nav.moveFocus(entry.index-1)
                            Keys.onDownPressed: nav.moveFocus(entry.index+1)
                            Keys.onRightPressed: event=>{ if (nav.tv && !event.isAutoRepeat) click() }
                            Keys.onLeftPressed: nav.tv ? nav.focusActions() : search.forceActiveFocus(Qt.TabFocusReason)
                            onActiveFocusChanged: if (activeFocus) {
                                channelList.focusedRow=objectName
                                channelList.positionViewAtIndex(entry.index,ListView.Contain)
                            }
                        }
                        Repeater {
                            model: entry.audio ? (entry.room.people||[]) : []
                            delegate: RowLayout {
                                id: occupant
                                required property var modelData
                                property bool talking: !routing.mismatch && entry.call.connected && entry.call.talking.includes(modelData.session)
                                width: entry.width
                                height: 24*nav.u
                                spacing: 6*nav.u
                                Rectangle {
                                    Layout.leftMargin: (33 + Math.min(entry.room.depth,3)*10)*nav.u
                                    implicitWidth: 7*nav.u; implicitHeight: implicitWidth; radius: width/2
                                    color: occupant.talking ? "#23b781" : ui.muted
                                }
                                C.Label {
                                    Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                                    text: occupant.modelData.name || ""
                                    color: occupant.talking ? ui.fg : ui.muted
                                    font.pixelSize: 12*nav.u; font.bold: occupant.talking
                                }
                                K.Icon {
                                    visible: !!occupant.modelData.muted || !!occupant.modelData.deaf
                                    implicitWidth: nav.tv ? 15*nav.u : ui.smallIcon; implicitHeight: implicitWidth
                                    color: ui.muted; isMask: true
                                    source: occupant.modelData.deaf ? "audio-volume-muted" : "microphone-sensitivity-muted"
                                }
                                TapHandler { onTapped: ui.panelVoice(entry.room.number) }
                            }
                        }
                    }
                }
                NavItem { id: newMessage; x: links.x; width: links.width; y: browser.height-height-browser.gap; label: qsTr("New message"); glyph: "document-edit"; onClicked: ui.search("people") }
            }
        }
    }
    C.Dialog {
        id: chooser
        objectName: "serverSwitcher"
        // Release popup focus before the next server or Setup claims it.
        exit: Transition {}
        title: qsTr("Servers")
        padding: 18*nav.u
        PageFrame { id: chooserFrame; popup: chooser; above: 20*nav.u; below: 16*nav.u }
        header: RowLayout {
            PageTop {
                id: chooserTop
                visible: nav.tv
                Layout.fillWidth: true
                Layout.margins: chooserFrame.edge
                Layout.bottomMargin: 0
                glyph: "network-server"
                over: ""
                title: chooser.title
                onDismissed: chooser.close()
                closeButton.tvDown: connected.count ? connected : manage.item
                closeButton.tvLeft: closeButton.tvDown
            }
            C.Label {
                visible: !nav.tv
                Layout.fillWidth: true; Layout.minimumWidth: 0
                Layout.topMargin: chooser.padding; Layout.leftMargin: chooser.padding
                text: chooser.title; textFormat: Text.PlainText; elide: Text.ElideRight; color: ui.fg
                font.pixelSize: 19*nav.u; font.weight: Font.DemiBold
            }
            SheetCross { objectName: "chooserCross"; edge: chooser.padding; onClicked: chooser.close() }
        }
        footer: ColumnLayout {
            visible: nav.tv
            PageFoot { Layout.fillWidth: true; Layout.margins: chooserFrame.edge; Layout.topMargin: 0; select: qsTr("Open") }
        }
        background: Rectangle {
            color: ui.bg
            border.color: ui.line
            border.width: nav.tv ? 0 : 1
            radius: nav.tv ? 0 : 12*nav.u
        }
        modal: true; focus: true
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(ui.width-48,470*nav.u)
        height: implicitHeight  // Said, so that PageFrame can give it back.
        font.pixelSize: Math.round((nav.tv ? 17 : 14)*nav.u)
        closePolicy: nav.tv ? C.Popup.CloseOnEscape : C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
        // Keep the focused row intact while sockets reconnect or alerts arrive.
        property var urls: []
        function sync() {
            const next=client.accounts.map(a=>a.url)
            if (next.length===urls.length && next.every((url,i)=>urls[i]===url)) return
            const selected=urls[connected.currentIndex]
            urls=next
            connected.currentIndex=Math.max(0,next.indexOf(selected))
        }
        Connections {
            target: client
            function onAccountChanged() { if (chooser.visible) chooser.sync() }
        }
        onAboutToShow: {
            sync()
            connected.currentIndex=Math.max(0,urls.indexOf(client.site))
        }
        onOpened: {
            if (connected.count) {
                connected.positionViewAtIndex(connected.currentIndex,ListView.Contain)
                connected.forceActiveFocus(Qt.TabFocusReason)
            } else manage.takeFocus()
        }
        contentItem: ColumnLayout {
            spacing: 10*nav.u
            ListView {
                id: connected
                objectName: "connectedServers"
                Layout.fillWidth: true
                readonly property real rowHeight: Math.round((nav.tv ? 92 : 84)*nav.u)
                spacing: nav.tv ? 8*nav.u : 0
                Layout.preferredHeight: nav.tv ? Math.min(contentHeight,ui.height-(ui.hasBars ? 330 : 270)*nav.u) :
                    Math.min(5*rowHeight,ui.height*(ui.hasBars ? .42 : .53),count*rowHeight)
                clip: true
                model: chooser.urls
                readonly property bool nativeKeys: true
                WheelScroll { view: connected }
                Keys.onPressed: event=>{
                    if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(event.key)) {
                        if (currentItem) currentItem.click()
                    } else if (event.key===Qt.Key_Up) {
                        if (currentIndex>0) decrementCurrentIndex()
                        else if (nav.tv) chooserTop.closeButton.takeFocus()
                        else manage.takeFocus()
                    } else if (event.key===Qt.Key_Down) {
                        if (currentIndex<count-1) incrementCurrentIndex()
                        else manage.takeFocus()
                    } else return
                    event.accepted=true
                }
                delegate: C.ItemDelegate {
                    id: connection
                    required property string modelData
                    required property int index
                    objectName: "connectedServer"+index
                    readonly property bool nativeKeys: true
                    readonly property var info: ui.accountFor(modelData) || ({})
                    readonly property bool selected: connected.activeFocus && ListView.isCurrentItem
                    readonly property bool calling: ui.inCall && routing.callSite===modelData
                    readonly property bool playing: ui.attachmentSite===modelData ||
                        (client.playback.active && client.playbackSite===modelData)
                    width: connected.width-(connected.contentHeight>connected.height ? 14 : 0)
                    height: connected.rowHeight
                    Binding { target: connection; property: "leftInset"; value: 0; when: nav.tv }
                    Binding { target: connection; property: "rightInset"; value: 0; when: nav.tv }
                    Binding { target: connection; property: "leftPadding"; value: 12*nav.u; when: nav.tv }
                    Binding { target: connection; property: "rightPadding"; value: 20*nav.u; when: nav.tv }
                    activeFocusOnTab: false
                    Accessible.name: [info.name,modelData,ui.accountStatus(info),
                        calling ? qsTr("In call") : "",playing ? qsTr("Playing") : "",
                        info.active ? qsTr("Current server") : "",info.alerts ? qsTr("%1 alerts").arg(info.alerts) : ""].filter(Boolean).join(" · ")
                    background: Rectangle {
                        radius: (nav.tv ? 11 : 8)*nav.u
                        color: connection.selected || connection.down ? ui.tint : connection.hovered ? Qt.alpha(ui.fg,.065) : nav.tv ? ui.panel : "transparent"
                        border.width: connection.selected ? Math.ceil(2*nav.u) : 0
                        border.color: ui.accent
                    }
                    contentItem: RowLayout {
                        spacing: 10*nav.u
                        Rectangle {
                            Layout.leftMargin: 7*nav.u
                            implicitWidth: 9*nav.u; implicitHeight: implicitWidth; radius: width/2
                            color: connection.info.online ? "#24a074" : ui.muted
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 1
                            C.Label {
                                Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                                text: connection.info.name || connection.modelData
                                font.pixelSize: (nav.tv ? 18 : 15)*nav.u; font.bold: true; color: ui.fg
                            }
                            C.Label {
                                Layout.fillWidth: true; elide: Text.ElideMiddle; textFormat: Text.PlainText
                                text: connection.modelData; color: ui.muted; font.pixelSize: (nav.tv ? 14 : 13)*nav.u
                            }
                            C.Label {
                                Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                                text: ui.accountStatus(connection.info); color: ui.muted; font.pixelSize: (nav.tv ? 14 : 13)*nav.u
                            }
                        }
                        MediaGlyph {
                            visible: connection.calling
                            glyph: "audio-headphones"; ink: ui.accent
                            Layout.preferredWidth: nav.tv ? 22*nav.u : ui.smallIcon; Layout.preferredHeight: Layout.preferredWidth
                        }
                        MediaGlyph {
                            visible: connection.playing
                            glyph: "video-display"; ink: ui.accent
                            Layout.preferredWidth: nav.tv ? 22*nav.u : ui.smallIcon; Layout.preferredHeight: Layout.preferredWidth
                        }
                        MediaGlyph {
                            visible: !!connection.info.active
                            glyph: "emblem-ok-symbolic"; ink: ui.accent
                            Layout.preferredWidth: nav.tv ? 22*nav.u : ui.smallIcon; Layout.preferredHeight: Layout.preferredWidth
                        }
                        Item {
                            visible: !!connection.info.alerts
                            implicitHeight: badge.height; implicitWidth: badge.width
                            Counter { id: badge; count: connection.info.alerts || 0 }
                        }
                    }
                    onClicked: nav.choose(modelData)
                }
            }
            AdaptiveButton {
                id: manage
                objectName: "manageServers"
                Layout.fillWidth: true
                title: qsTr("Add or manage servers"); glyph: "list-add"
                tvUp: connected.count ? connected : null
                tvDown: controls.visible ? controls.item : item
                onTriggered: nav.choose("")
            }
            AdaptiveButton {
                id: controls
                objectName: "showActivity"
                visible: ui.hasBars
                Layout.fillWidth: true
                glyph: ui.hasActivity ? "configure" : "documentinfo"
                title: !ui.hasActivity ? qsTr("System-wide notification") : !ui.inCall ? qsTr("Playback controls") :
                    ui.hasPlayback ? qsTr("Call and playback controls") : qsTr("Call controls")
                tvUp: manage.item
                tvDown: item
                onTriggered: { chooser.close(); Qt.callLater(ui.hasActivity ? ui.focusActivity : ui.readSystemWide) }
            }
            Item { visible: nav.tv; Layout.fillHeight: true }
        }
    }
    WorkspaceMenu {
        id: account
        exit: Transition {}
        onOpened: if (nav.tv) itemAt(0).forceActiveFocus(Qt.TabFocusReason)
        // Below its button, with both right edges in line.
        parent: nav.tv ? nav : workspace
        x: nav.tv ? (parent.width-width)/2 : parent.width-width
        y: nav.tv ? (parent.height-height)/2 : parent.height+4
        // The rail has both of these on the desktop.
        WorkspaceAction { visible: nav.tv; height: visible ? implicitHeight : 0; text: qsTr("My profile"); icon.name: "user-identity"; onTriggered: ui.profile(client.me) }
        WorkspaceAction { text: qsTr("Browse channels"); icon.name: "irc-channel-active"; onTriggered: ui.search("channels") }
        WorkspaceAction { objectName: "openCategories"; text: qsTr("Categories"); icon.name: "folder-new"; onTriggered: nav.organize(null) }
        WorkspaceAction { text: qsTr("People"); icon.name: "system-users"; onTriggered: ui.search("people") }
        WorkspaceAction { text: qsTr("Server plugins"); icon.name: "plugins"; onTriggered: extraUI.plugins() }
        WorkspaceAction { text: qsTr("Server admin"); icon.name: "security-high"; visible: (client.me.roles||"").split(" ").includes("system_admin"); height: visible ? implicitHeight : 0; onTriggered: extraUI.admin() }
        WorkspaceAction { visible: nav.tv; height: visible ? implicitHeight : 0; text: qsTr("Settings"); icon.name: "configure"; onTriggered: ui.settings() }
        C.MenuSeparator {}
        WorkspaceAction { objectName: "switchServer"; icon.name: client.isDemo ? "application-exit" : "network-server"; text: client.isDemo ? qsTr("Exit demo") : qsTr("Switch server"); onTriggered: client.isDemo ? client.disconnectServer() : nav.choose("") }
        WorkspaceAction { visible: !client.isDemo; height: visible ? implicitHeight : 0; text: qsTr("Sign out"); icon.name: "system-log-out"; onTriggered: client.logout() }
        WorkspaceAction { visible: client.bigscreen; height: visible ? implicitHeight : 0; text: qsTr("Quit Matty"); icon.name: "application-exit"; onTriggered: Qt.callLater(ui.leaveHome) }
    }
}
