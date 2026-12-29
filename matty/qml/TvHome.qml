import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as C
import org.kde.kirigami as K

FocusScope {
    id: screen
    readonly property real u: ui.scale
    readonly property bool compact: height < 480*u
    readonly property bool shortView: height < 385*u
    readonly property bool tight: width < 820*u
    readonly property string title: client.channel.display_name || client.channel.name || qsTr("Conversations")
    readonly property string teamName: sidebar.team.display_name || ui.serverName
    readonly property string description: client.channelDescription(client.channel.header || client.channel.purpose || "")
    readonly property var unreadRows: visible ? client.unreadRows : []
    readonly property var priority: unreadRows[0] || ({})
    readonly property int mentions: visible ? client.unreadMentions : 0
    readonly property string activityTitle: mentions ? (mentions===1 ? qsTr("1 mention") : qsTr("%1 mentions").arg(mentions)) :
        priority.direct ? qsTr("Direct message") : priority.thread ? qsTr("Thread reply") : qsTr("New messages")
    readonly property string activityLocation: {
        if (!client.settings.previews) return ""
        const location=[priority.label,priority.siteName].filter(Boolean).join("  ·  ")
        return unreadRows.length>1 ? qsTr("Includes %1").arg(location) : location
    }
    readonly property var others: {
        if (!visible) return []
        const rows=client.sidebarRows.filter(c=>c.id && c.id!==client.channelId && c.type!=="H")
        const rank=c=>c.mentions ? 2 : c.unread ? 1 : 0
        return rows.sort((a,b)=>rank(b)-rank(a)).slice(0, tight ? 3 : 4)
    }
    property var restore: resume
    property date now: new Date()
    Timer { running: screen.visible; interval: 15000; repeat: true; triggeredOnStart: true; onTriggered: screen.now=new Date() }

    function enter() {
        if (!visible || ui.popupFocused) return
        const next=restore?.visible && restore.enabled ? restore : resume
        next.forceActiveFocus(Qt.TabFocusReason)
    }
    function groups() {
        let tiles=[]
        for (let i=0;i<roomButtons.count;++i) tiles.push(roomButtons.itemAt(i))
        return [[servers,lookup,settings,activity],[resume],[channels,direct,live,clips,voiceRooms],tiles]
            .map(row=>row.filter(b=>b?.visible && b.enabled)).filter(row=>row.length>0)
    }
    function navigate(item,event) {
        const key=event.key
        const groups=screen.groups()
        const row=groups.findIndex(list=>list.includes(item))
        if (row<0) return
        const list=groups[row], col=list.indexOf(item)
        let next=null
        if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter,Qt.Key_Space].includes(key)) {
            if (!event.isAutoRepeat) item.click()
        } else if (key===Qt.Key_Escape) ui.leaveHome()
        else if (key===Qt.Key_Menu) sidebar.switchServer()
        else if (key===Qt.Key_Left || key===Qt.Key_Right) {
            next=list[col+(key===Qt.Key_Left ? -1 : 1)]
            if (item===resume) next=key===Qt.Key_Right ? live.visible ? live : direct : channels
        } else if (key===Qt.Key_Up || key===Qt.Key_Down) {
            const dest=groups[row+(key===Qt.Key_Up ? -1 : 1)]
            if (dest) next=dest[Math.min(col,dest.length-1)]
            else if (!row && ui.hasBars) ui.focusActivity()
        } else return
        if (next) next.forceActiveFocus(Qt.TabFocusReason)
        event.accepted=true
    }
    function section(index) {
        ui.showPlugin()
        plugin.selectSection(index)
    }
    onVisibleChanged: if (visible) Qt.callLater(enter)
    Connections {
        target: client
        function onSessionEnded() { screen.restore=resume }
    }

    // One picture behind the whole page: the server's emblem, which the web panel
    // has in its corner, or a landscape. The gradients preserve contrast
    // without putting the channel name or program guide in separate dialogs.
    Rectangle { anchors.fill: parent; color: ui.bg }
    Loader {
        objectName: "homeLandscape"
        active: screen.visible && plugin.emblem.absent
        anchors { right: parent.right; top: parent.top }
        width: Math.min(parent.width, height*2.15)
        height: parent.height*.72
        sourceComponent: Landscape {}
    }
    Image {
        id: emblem
        objectName: "homeEmblem"
        // Its middle is on the upper right crossing of a camera's grid of thirds.
        width: Math.min(parent.height*.62,parent.width*.5); height: width
        x: parent.width*2/3-width/2
        y: parent.height/3-height/2
        source: {
            const revision=plugin.emblem.revision
            return screen.visible ? plugin.emblem.picture(ui.dark) : ""
        }
        cache: false
        mipmap: true
        fillMode: Image.PreserveAspectFit
        // Its bright lines never leave their place either.
        opacity: status!==Image.Ready ? 0 : ui.sparePanel ? .2 : .5
        Behavior on opacity { NumberAnimation { duration: K.Units.longDuration } }
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: ui.bg }
            GradientStop { position: .31; color: ui.bg }
            GradientStop { position: .68; color: Qt.alpha(ui.bg,.19) }
            GradientStop { position: 1; color: Qt.alpha(ui.bg,.07) }
        }
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.alpha(ui.bg,.78) }
            GradientStop { position: .25; color: Qt.alpha(ui.bg,.02) }
            GradientStop { position: .47; color: Qt.alpha(ui.bg,.04) }
            GradientStop { position: .72; color: ui.bg }
        }
    }

    component Label: C.Label {
        textFormat: Text.PlainText
        color: ui.fg
        elide: Text.ElideRight
        font.pixelSize: Math.round(17*screen.u)
        Layout.minimumWidth: 0
    }

    component Tile: C.AbstractButton {
        id: tile
        property string symbol
        property string detail: ""
        property color tone: ui.accent
        property bool large: false
        property bool small: false
        property int badge: 0
        property bool unread: false
        readonly property bool nativeKeys: true
        readonly property bool lit: activeFocus || hovered
        readonly property color ink: lit ? ui.dark ? "#07182a" : "white" : ui.fg
        Accessible.name: [text,detail,badge ? qsTr("%1 alerts").arg(badge) : unread ? qsTr("Unread") : ""].filter(Boolean).join(", ")
        Layout.minimumWidth: 0
        Layout.fillWidth: !small
        Layout.preferredWidth: small ? Math.max(48*screen.u,implicitContentWidth+32*screen.u) : 1
        Layout.fillHeight: !small
        implicitHeight: Math.round(43*screen.u)
        leftPadding: (small ? 13 : 16)*screen.u
        rightPadding: leftPadding
        hoverEnabled: true
        onActiveFocusChanged: if (activeFocus) screen.restore=tile
        Keys.onShortcutOverride: event=>{ if (event.key===Qt.Key_Escape) event.accepted=true }
        Keys.onPressed: event=>screen.navigate(tile,event)
        scale: down ? .98 : activeFocus ? 1.025 : 1
        Behavior on scale { NumberAnimation { duration: 105; easing.type: Easing.OutQuad } }
        background: Rectangle {
            radius: (tile.small ? 23 : 14)*screen.u
            color: tile.lit ? ui.accent : tile.small ? Qt.alpha(ui.panel,.92) : Qt.tint(ui.panel,Qt.alpha(tile.tone,ui.dark ? .09 : .06))
            border.width: Math.max(1,screen.u)
            border.color: tile.lit ? "transparent" : Qt.alpha(tile.tone,.21)
            Rectangle {
                anchors.fill: parent
                anchors.margins: -4*screen.u
                radius: parent.radius+4*screen.u
                color: "transparent"
                border.width: Math.ceil(2*screen.u)
                border.color: ui.dark ? "white" : ui.accent
                visible: tile.activeFocus
            }
        }
        contentItem: Item {
            implicitWidth: caption.implicitWidth + (tile.symbol ? 31*screen.u : 0) + (dot.visible ? dot.width+9*screen.u : 0)
            K.Icon {
                id: icon
                visible: !!tile.symbol
                source: tile.symbol
                isMask: true
                color: tile.lit ? tile.ink : tile.tone
                width: (tile.large ? 30 : 21)*screen.u; height: width
                y: tile.large ? (parent.height-height-caption.height-8*screen.u)/2 : (parent.height-height)/2
            }
            Label {
                textFormat: Text.PlainText
                id: caption
                x: tile.large || !tile.symbol ? 0 : icon.width+9*screen.u
                width: Math.max(0,parent.width-x-(!tile.large && dot.visible ? dot.width+6*screen.u : 0))
                y: tile.large ? icon.y+icon.height+8*screen.u : (parent.height-height-(sub.visible ? sub.height+2*screen.u : 0))/2
                font.pixelSize: Math.round((tile.small ? 16 : 18)*screen.u)
                font.weight: Font.DemiBold
                color: tile.ink
                text: tile.text
            }
            Label {
                textFormat: Text.PlainText
                id: sub
                x: caption.x; width: caption.width
                y: caption.y+caption.height+2*screen.u
                visible: !!text; text: tile.detail
                color: tile.lit ? tile.ink : ui.muted
                font.pixelSize: Math.round(15*screen.u)
            }
            Rectangle {
                id: dot
                visible: tile.badge>0 || tile.unread
                width: tile.badge ? Math.max(height,count.implicitWidth+10*screen.u) : height
                height: (tile.badge ? 22 : 10)*screen.u
                radius: height/2
                color: tile.badge ? "#c72d55" : tile.lit ? tile.ink : tile.tone
                anchors.right: parent.right
                y: tile.large ? icon.y : (parent.height-height)/2
                Label {
                    textFormat: Text.PlainText
                    id: count
                    anchors.centerIn: parent
                    visible: !!tile.badge
                    text: tile.badge>99 ? "99+" : tile.badge
                    font.pixelSize: Math.round(14*screen.u); font.bold: true; color: "white"
                }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors { leftMargin: ui.tvSafe; rightMargin: ui.tvSafe; topMargin: (screen.compact ? 11 : 22)*screen.u; bottomMargin: 17*screen.u }
        spacing: (screen.compact ? 10 : 16)*screen.u
        RowLayout {
            Layout.fillWidth: true; spacing: 13*screen.u
            Image { source: "../matty.svg"; sourceSize.width: 120; Layout.preferredWidth: 36*screen.u; Layout.preferredHeight: Layout.preferredWidth }
            Label { text: "Matty"; font.pixelSize: Math.round(24*screen.u); font.bold: true }
            Label {
                textFormat: Text.PlainText
                visible: !screen.tight
                Layout.fillWidth: true
                color: ui.muted
                text: client.isDemo ? qsTr("Local demo") : !client.online ? qsTr("Reconnecting…") : ui.serverName
            }
            Item { visible: screen.tight; Layout.fillWidth: true }
            Tile { id: servers; objectName: "homeServers"; small: true; symbol: client.isDemo ? "application-exit" : "network-server"; text: client.isDemo ? qsTr("Exit demo") : qsTr("Servers"); badge: client.alertCount; onClicked: client.isDemo ? client.disconnectServer() : sidebar.switchServer() }
            Tile { id: lookup; objectName: "homeSearch"; small: true; symbol: "search"; text: qsTr("Search"); onClicked: ui.search("search") }
            Tile { id: settings; objectName: "homeSettings"; small: true; symbol: "configure"; text: qsTr("Settings"); onClicked: ui.settings() }
            Tile {
                id: activity; objectName: "homeActivity"; small: true
                symbol: "notifications"; text: qsTr("Activity")
                badge: screen.unreadRows.length
                Accessible.name: badge ? qsTr("Activity, %1 unread conversations").arg(badge) + ", " + screen.activityTitle : text
                onClicked: ui.search(badge ? "unread" : "mentions")
            }
            Label { textFormat: Text.PlainText; visible: !screen.tight; Layout.leftMargin: 10*screen.u; text: Qt.formatTime(screen.now,"hh:mm"); font.pixelSize: Math.round(20*screen.u); font.weight: Font.DemiBold }
        }
        RowLayout {
            Layout.fillHeight: true; Layout.fillWidth: true
            spacing: 20*screen.u
            ColumnLayout {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                spacing: 4*screen.u
                Label {
                    textFormat: Text.PlainText
                    visible: !screen.shortView && !!text; text: screen.teamName
                    Layout.maximumWidth: screen.width*.55
                    color: ui.accent
                    font.weight: Font.DemiBold
                }
                Label {
                    textFormat: Text.PlainText
                    Layout.maximumWidth: screen.width*.65
                    text: (["O","P"].includes(client.channel.type) ? "# " : "")+screen.title
                    font.pixelSize: Math.round((screen.compact ? 32 : 41)*screen.u)
                    font.bold: true
                }
                Label {
                    objectName: "homeDescription"
                    visible: !screen.compact && !!text; text: screen.description
                    textFormat: Text.RichText; color: ui.muted
                    // The words that fit on one line. Rich text cannot be elided, and its thin gray
                    // letters would be hard to read on an emblem.
                    Layout.maximumWidth: plugin.emblem.absent ? screen.width*.57 : emblem.x-ui.tvSafe-12*screen.u
                    Layout.maximumHeight: Math.ceil(1.4*font.pixelSize)
                    wrapMode: Text.Wrap; clip: true
                }
                Tile {
                    id: resume
                    objectName: "homeResume"
                    small: true
                    Layout.topMargin: (screen.compact ? 5 : 12)*screen.u
                    Layout.preferredHeight: 47*screen.u
                    symbol: "view-conversation-balloon"
                    text: qsTr("Open conversation")
                    badge: client.channel.mentions || 0
                    unread: !!client.channel.unread && !client.channel.muted
                    onClicked: ui.resumeChat()
                }
            }
            Item { Layout.fillWidth: true; visible: unreadSummary.visible }
            // A glance at the highest-priority conversation, without moving
            // focus from Open conversation or exposing message bodies.
            Rectangle {
                id: unreadSummary
                objectName: "homeUnreadSummary"
                visible: activity.badge>0 && screen.width>=660*screen.u
                Layout.preferredWidth: Math.min(325*screen.u,screen.width*.36)
                implicitHeight: summary.implicitHeight+(screen.compact ? 16 : 30)*screen.u
                radius: 16*screen.u
                color: Qt.alpha(ui.panel,.96)
                border.color: Qt.alpha(ui.fg,.16)
                ColumnLayout {
                    id: summary
                    anchors.verticalCenter: parent.verticalCenter
                    anchors { left: parent.left; right: parent.right; margins: 17*screen.u }
                    spacing: 4*screen.u
                    Label {
                        textFormat: Text.PlainText
                        Layout.fillWidth: true
                        color: ui.muted; font.weight: Font.DemiBold
                        font.pixelSize: Math.round(15*screen.u)
                        text: qsTr("Activity  ·  %1 unread").arg(activity.badge)
                    }
                    RowLayout {
                        spacing: 9*screen.u
                        Rectangle {
                            Layout.preferredHeight: 29*screen.u; Layout.preferredWidth: Layout.preferredHeight
                            radius: width/2
                            color: screen.mentions ? "#b8214b" : "#14599a"
                            Label {
                                visible: screen.mentions>0
                                anchors.centerIn: parent
                                text: "@"; font.bold: true; color: "white"
                            }
                            K.Icon {
                                visible: !screen.mentions
                                anchors.centerIn: parent
                                source: screen.priority.direct ? "mail-message" : "mail-unread"
                                width: 18*screen.u; height: width; color: "white"; isMask: true
                            }
                        }
                        Label {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            text: screen.activityTitle
                            font.pixelSize: Math.round(21*screen.u); font.bold: true
                        }
                    }
                    Label {
                        textFormat: Text.PlainText
                        visible: !screen.compact && !!text
                        Layout.fillWidth: true
                        text: screen.activityLocation
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 14*screen.u
            Layout.preferredHeight: (screen.compact ? 80 : 99)*screen.u
            Layout.maximumHeight: Layout.preferredHeight
            Tile { id: channels; objectName: "homeChannels"; large: true; symbol: "view-list-details"; text: qsTr("Channels"); badge: client.channelMentions; unread: client.unreadChannels; onClicked: ui.openChannels() }
            Tile { id: direct; objectName: "homeDirect"; large: true; symbol: "mail-message"; text: qsTr("Messages"); badge: client.directCount; tone: ui.dark ? "#b3a5ff" : "#6b4bb6"; onClicked: ui.search("direct") }
            Tile { id: live; objectName: "homeLive"; large: true; visible: plugin.available; symbol: "video-display-symbolic"; text: qsTr("Live"); tone: ui.dark ? "#ff9aaa" : "#a72d4b"; badge: plugin.liveCount; onClicked: screen.section(0) }
            Tile { id: clips; objectName: "homeClips"; large: true; visible: plugin.available; symbol: "media-playback-start"; text: qsTr("Clips"); tone: ui.dark ? "#ffd184" : "#a16010"; onClicked: screen.section(1) }
            Tile { id: voiceRooms; objectName: "homeVoice"; large: true; symbol: "audio-headphones-symbolic"; text: qsTr("Voice"); tone: ui.dark ? "#65e6be" : "#12795c"; onClicked: plugin.available ? ui.panelVoice() : ui.directVoice() }
        }
        ColumnLayout {
            visible: screen.others.length>0 && !screen.shortView
            Layout.fillWidth: true; spacing: 9*screen.u
            Label { text: qsTr("More conversations"); font.weight: Font.DemiBold; font.pixelSize: Math.round(18*screen.u) }
            RowLayout {
                Layout.fillWidth: true; spacing: 14*screen.u
                Layout.preferredHeight: (screen.compact ? 59 : 69)*screen.u
                Layout.maximumHeight: Layout.preferredHeight
                Repeater {
                    id: roomButtons
                    model: screen.others.length
                    Tile {
                        required property int index
                        readonly property var room: screen.others[index] || ({})
                        objectName: "homeRoom"+index
                        text: (["O","P"].includes(room.type) ? "# " : "") + (room.display_name || room.name || "")
                        detail: room.mentions ? qsTr("Mentions") : room.unread ? qsTr("Unread") : room.type==="D" ? qsTr("Direct message") : qsTr("Channel")
                        unread: !!room.unread; badge: room.mentions || 0
                        onClicked: if (room.id) client.selectChannel(room.id)
                    }
                }
            }
        }
        RowLayout {
            visible: !screen.shortView
            spacing: 12*screen.u
            TvHint { button: "← ↑ ↓ →"; action: qsTr("Move") }
            TvHint { button: qsTr("OK"); action: qsTr("Select") }
            Item { Layout.fillWidth: true }
            TvHint {
                visible: ui.hasBars && !screen.tight
                button: "↑"
                action: ui.hasActivity ? qsTr("Controls above Servers") : qsTr("Notification above Servers")
            }
            TvHint { button: qsTr("Back"); action: qsTr("Quit") }
        }
    }
}
