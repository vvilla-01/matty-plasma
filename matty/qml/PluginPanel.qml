import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC
import QtQuick.Dialogs as Dialogs
import org.kde.kirigami as Kirigami

FocusScope {
    id: root
    signal closeRequested()
    readonly property real u: ui.scale
    readonly property bool narrow: width < 600 * u
    readonly property int section: plugin.enabled ? plugin.section : 5
    readonly property bool linked: plugin.access === "linked"
    property bool topOrder: false
    property int ready: 0
    property int imageRev: 0
    readonly property var tabLabels: [
        [qsTr("Live"), "video-display"],
        [qsTr("Clips"), "media-playback-start"],
        [qsTr("Up next"), "view-calendar-day"],
        [qsTr("Voice"), "audio-headphones"],
        [qsTr("Boards"), "view-list-details"]
    ]

    function firstFocus() {
        if (!visible) return
        const item = tabs.itemAt(section)
        if (item) item.forceActiveFocus(Qt.TabFocusReason)
        else if (unlock.visible) unlock.forceActiveFocus(Qt.TabFocusReason)
        else if (retry.visible) retry.forceActiveFocus(Qt.TabFocusReason)
        else if (unlinkButton.visible) unlinkButton.forceActiveFocus(Qt.TabFocusReason)
        else close.forceActiveFocus(Qt.TabFocusReason)
    }
    function focusContent() {
        if (section === 3) voicePane.firstFocus()
        else if (filters.visible) order.forceActiveFocus(Qt.TabFocusReason)
        else if (cards.visible && cards.count) cards.focusCard()
    }
    function requestShare(type, item) {
        share.kind = type
        share.key = item.id
        share.channelId = client.channelId
        share.title = qsTr("Share to %1?").arg(client.channel.display_name || client.channel.name || qsTr("this chat"))
        share.open()
    }
    function elapsed(ms) {
        const sec = Math.round(ms / 1000)
        return Math.floor(sec / 60) + ":" + String(sec % 60).padStart(2, "0")
    }
    function shareable() {
        return linked && !plugin.demoMode && !!client.channelId
    }
    function syncVisible() {
        if (visible) Qt.callLater(firstFocus)
        else unlock.clear()
        plugin.panelVisible(visible)
    }
    Component.onCompleted: {
        ready = 1
        syncVisible()
    }
    onVisibleChanged: if (ready) syncVisible()
    Component.onDestruction: if (plugin) plugin.panelVisible(false)
    Connections {
        target: plugin
        function onImagesChanged() { root.imageRev++ }
    }
    Connections {
        target: client
        function onSessionEnded() {
            ui.dismissForSwitch(share)
            ui.dismissForSwitch(unlink)
            file.close()
            share.title = share.kind = share.key = share.channelId = file.key = ""
            unlock.clear()
            order.popup.close()
        }
    }

    Keys.onPressed: event => {
        if (event.key === Qt.Key_Escape || event.key === Qt.Key_Back || event.key === Qt.Key_Close) {
            root.closeRequested()
            event.accepted = true
        } else if (event.key === Qt.Key_Select) {
            const item = root.Window.window.activeFocusItem
            if (item === cards && cards.currentItem) {
                cards.currentItem.activate()
                event.accepted = true
            } else if (item && item.click) {
                item.click()
                event.accepted = true
            }
        } else if (event.key === Qt.Key_Left || event.key === Qt.Key_Right ||
                   event.key === Qt.Key_Up || event.key === Qt.Key_Down) {
            const item = root.Window.window.activeFocusItem
            const forward = event.key === Qt.Key_Right || event.key === Qt.Key_Down
            const header = [close, refresh, settings].filter(x => x.visible && x.enabled)
            const index = header.indexOf(item)
            if (index >= 0) {
                if (event.key === Qt.Key_Up) {
                    if (plugin.player.active) playback.focusControls()
                } else if (event.key === Qt.Key_Down) root.firstFocus()
                else header[(index + (forward ? 1 : -1) + header.length) % header.length].forceActiveFocus(Qt.TabFocusReason)
            } else if (account.visible) {
                const controls = [settings, unlock, link, unlinkButton, retry].filter(x => x.visible && x.enabled)
                const next = controls.indexOf(item) + (forward ? 1 : -1)
                if (controls[next]) controls[next].forceActiveFocus(Qt.TabFocusReason)
            }
            event.accepted = true
        }
    }

    component Caption: QQC.Label {
        textFormat: Text.PlainText
        color: ui.fg
        font.pixelSize: 14 * root.u
        elide: Text.ElideRight
    }
    component Secondary: Caption {
        font.pixelSize: 13 * root.u
        color: ui.muted
    }
    component Press: QQC.Button {
        readonly property bool nativeKeys: true
        font.pixelSize: 14 * root.u
        implicitHeight: Math.max(34 * root.u, implicitContentHeight + 10)
        focusPolicy: Qt.StrongFocus
        Keys.onReturnPressed: click()
        Keys.onEnterPressed: click()
    }
    component Tool: Press {
        flat: true
        property string hint: ""
        Accessible.name: hint
        QQC.ToolTip.visible: hovered && !!hint
        QQC.ToolTip.text: hint
        QQC.ToolTip.delay: 450
    }

    Rectangle { anchors.fill: parent; color: ui.bg }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Math.round(14 * root.u)
        spacing: 10 * root.u
        RowLayout {
            Layout.fillWidth: true
            spacing: 7 * root.u
            Tool {
                id: close
                icon.name: "go-previous"
                hint: qsTr("Back to conversation")
                onClicked: root.closeRequested()
            }
            Caption {
                Layout.fillWidth: true
                text: ui.narrow && ui.serverName ? ui.serverName+" · "+plugin.name : plugin.name
                font.pixelSize: 20 * root.u
                font.weight: Font.DemiBold
            }
            QQC.BusyIndicator {
                visible: running
                running: plugin.busy
                implicitHeight: 24 * root.u
                implicitWidth: implicitHeight
            }
            Tool {
                id: refresh
                icon.name: "view-refresh"
                hint: qsTr("Refresh plugin")
                visible: !plugin.demoMode
                enabled: !plugin.busy
                onClicked: plugin.refresh()
            }
            Tool {
                id: settings
                icon.name: "configure"
                hint: qsTr("Plugin access")
                highlighted: root.section === 5
                onClicked: {
                    plugin.selectSection(root.section === 5 ? 0 : 5)
                    Qt.callLater(root.firstFocus)
                }
            }
        }
        RowLayout {
            visible: plugin.enabled
            Layout.fillWidth: true
            spacing: 2 * root.u
            Repeater {
                id: tabs
                model: root.tabLabels
                delegate: QQC.AbstractButton {
                    id: tab
                    readonly property bool nativeKeys: true
                    required property int index
                    required property var modelData
                    objectName: "pluginTab" + index
                    readonly property bool selected: root.section === index
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    implicitHeight: 42 * root.u
                    Accessible.name: modelData[0]
                    Accessible.role: Accessible.PageTab
                    focusPolicy: Qt.StrongFocus
                    onClicked: {
                        if (root.section !== index) plugin.selectSection(index)
                        else if (client.bigscreen && activeFocus) root.focusContent()
                    }
                    Keys.onReturnPressed: click()
                    Keys.onEnterPressed: click()
                    Keys.onUpPressed: close.forceActiveFocus(Qt.TabFocusReason)
                    Keys.onLeftPressed: {
                        const other = tabs.itemAt((index + tabs.count - 1) % tabs.count)
                        other.forceActiveFocus(Qt.TabFocusReason)
                        plugin.selectSection(other.index)
                    }
                    Keys.onRightPressed: {
                        const other = tabs.itemAt((index + 1) % tabs.count)
                        other.forceActiveFocus(Qt.TabFocusReason)
                        plugin.selectSection(other.index)
                    }
                    Keys.onDownPressed: {
                        if (root.section !== index) plugin.selectSection(index)
                        root.focusContent()
                    }
                    background: Rectangle {
                        radius: 7 * root.u
                        color: tab.selected ? Qt.alpha(ui.accent, 0.16) : tab.hovered ? ui.subtle : "transparent"
                        border.color: tab.visualFocus ? ui.accent : "transparent"
                        border.width: 2
                    }
                    contentItem: RowLayout {
                        spacing: 5 * root.u
                        Item { Layout.fillWidth: true }
                        Kirigami.Icon {
                            visible: !root.narrow || tab.width < 58 * root.u
                            source: tab.modelData[1]
                            implicitHeight: 17 * root.u
                            implicitWidth: implicitHeight
                            color: tab.selected ? ui.accent : ui.fg
                        }
                        Caption {
                            visible: tab.width >= 58 * root.u
                            text: tab.modelData[0]
                            font.pixelSize: (root.narrow ? 13 : 14) * root.u
                            font.weight: tab.selected ? Font.DemiBold : Font.Normal
                            color: tab.selected ? ui.accent : ui.fg
                        }
                        Item { Layout.fillWidth: true }
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; color: ui.line; implicitHeight: 1 }
        Secondary {
            visible: plugin.contract > 4
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: qsTr("This server uses a newer Matty Plugin contract. Some features may be missing.")
        }
        Secondary {
            visible: !!plugin.error && root.section !== 5
            text: plugin.error
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        RowLayout {
            id: filters
            visible: root.section === 1 || root.section === 4
            Layout.fillWidth: true
            Secondary {
                Layout.fillWidth: true
                text: root.section === 4 ? qsTr("Leaderboard") :
                        plugin.keepTop ? qsTr("The three most upvoted clips are kept.") : qsTr("Clips")
                wrapMode: Text.Wrap
            }
            QQC.ComboBox {
                id: order
                objectName: "pluginOrder"
                readonly property bool nativeKeys: true
                font.pixelSize: 14 * root.u
                implicitHeight: Math.max(34 * root.u, implicitContentHeight + 10)
                implicitWidth: Math.min(root.width * 0.5, 216 * root.u)
                Accessible.name: qsTr("View")
                model: root.section === 1 ? [qsTr("Newest"),qsTr("Top")] :
                    [qsTr("Airtime this month"), qsTr("Airtime all time")].concat(
                        plugin.boards.watchBoards ? [qsTr("Watching this month"),qsTr("Watching all time")] : [])
                Keys.onShortcutOverride: event => {
                    if (popup.visible && event.key === Qt.Key_Escape) event.accepted = true
                }
                Keys.onPressed: event => {
                    if ([Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter].includes(event.key)) {
                        if (popup.visible) {
                            if (highlightedIndex >= 0) currentIndex = highlightedIndex
                            popup.close()
                        } else popup.open()
                    } else if (popup.visible) return
                    else if (event.key === Qt.Key_Down) cards.focusCard()
                    else if (event.key === Qt.Key_Up) root.firstFocus()
                    else return
                    event.accepted = true
                }
                Keys.onReleased: event => {
                    if ([Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter].includes(event.key)) event.accepted = true
                }
            }
        }
        ListView {
            id: cards
            objectName: "pluginCards"
            readonly property bool nativeKeys: true
            visible: root.section !== 3 && root.section !== 5
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10 * root.u
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            keyNavigationEnabled: true
            highlightMoveDuration: 120
            QQC.ScrollBar.vertical: QQC.ScrollBar {}
            readonly property var board: plugin.boards[["month","allTime","watchMonth","watchAllTime"][order.currentIndex]] || []
            model: {
                if (root.section === 0) return plugin.streams
                if (root.section === 1) return order.currentIndex === 1 ?
                        plugin.clips.slice().sort((a,b) => b.upvotes-a.upvotes) : plugin.clips
                if (root.section === 2) return plugin.plans
                if (root.section === 4) return board
                return []
            }
            property string selectedKey: ""
            onModelChanged: if (activeFocus && selectedKey) Qt.callLater(restoreSelection)
            function restoreSelection() {
                if (!activeFocus) return
                if (!count) { root.firstFocus(); return }
                const index = model.findIndex(x => (x.id || x.handle || "") === selectedKey)
                if (index >= 0) currentIndex = index
                focusCard()
            }
            function focusCard() {
                if (!count) return
                if (currentIndex < 0) currentIndex = 0
                const row = model[currentIndex]
                selectedKey = row?.id || row?.handle || ""
                if (currentItem) currentItem.forceActiveFocus(Qt.TabFocusReason)
                else forceActiveFocus(Qt.TabFocusReason)
            }
            function advance(delta) {
                if (delta < 0 && currentIndex <= 0) {
                    if (filters.visible) order.forceActiveFocus(Qt.TabFocusReason)
                    else root.firstFocus()
                } else {
                    currentIndex = Math.max(0, Math.min(count-1, currentIndex+delta))
                    focusCard()
                }
            }
            Keys.onUpPressed: advance(-1)
            Keys.onDownPressed: advance(1)
            Keys.onLeftPressed: root.firstFocus()
            Keys.onReturnPressed: if (currentItem) currentItem.activate()
            Keys.onEnterPressed: if (currentItem) currentItem.activate()
            Keys.onRightPressed: if (currentItem) currentItem.extraFocus()
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Select && currentItem) {
                    currentItem.activate()
                    event.accepted = true
                }
            }

            delegate: Rectangle {
                id: tile
                // Qt transfers active focus to the delegate when the list is focused.
                readonly property bool nativeKeys: true
                objectName: "pluginCard" + index
                required property var modelData
                required property int index
                readonly property bool stream: root.section === 0
                readonly property bool clipItem: root.section === 1
                readonly property bool plan: root.section === 2
                readonly property bool board: root.section === 4
                readonly property bool watching: modelData.source === "twitch"
                readonly property bool highlighted: !!plugin.selectedId && modelData.id === plugin.selectedId
                readonly property bool focused: ListView.isCurrentItem && cards.activeFocus
                readonly property string imageData: {
                    root.imageRev
                    if (!visible || !root.visible || (!stream && !clipItem)) return ""
                    return plugin.preview(stream ? "stream" : "clip", modelData.handle || modelData.id || "")
                }
                function activate() {
                    if (stream) {
                        if (watching && /^[a-z0-9_]{1,25}$/.test(modelData.twitchLogin || "")) {
                            client.openLink("https://www.twitch.tv/" + modelData.twitchLogin)
                        } else plugin.watch(modelData.handle)
                    } else if (clipItem) plugin.playClip(modelData.id)
                    else if (plan && join.enabled && join.visible) join.click()
                }
                function extraFocus() {
                    for (const item of [vote, save, send, join]) {
                        if (item.visible && item.enabled) {
                            item.forceActiveFocus(Qt.TabFocusReason)
                            return
                        }
                    }
                }
                width: cards.width - 12
                height: row.implicitHeight + (board ? 12 : 22) * root.u
                color: tile.highlighted ? Qt.alpha(ui.accent, 0.13) : pointer.hovered ? ui.subtle : ui.panel
                border.color: focused || tile.highlighted ? ui.accent : ui.line
                border.width: focused ? 2 : 1
                radius: 10 * root.u
                Accessible.role: Accessible.Button
                Accessible.name: title.text
                Accessible.onPressAction: activate()
                HoverHandler { id: pointer }
                TapHandler {
                    enabled: !tile.board
                    onTapped: {
                        cards.currentIndex = tile.index
                        tile.activate()
                    }
                }
                RowLayout {
                    id: row
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.margins: 12 * root.u
                    spacing: 12 * root.u
                    Rectangle {
                        visible: tile.stream || tile.clipItem
                        Layout.preferredWidth: Math.round(Math.min(180 * root.u, tile.width * 0.30))
                        Layout.preferredHeight: Math.round(width * 9 / 16)
                        radius: 7 * root.u
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0; color: ["#143d59","#573377","#273362"][tile.index % 3] }
                            GradientStop { position: 1; color: ["#267d83","#934763","#5c62a0"][tile.index % 3] }
                        }
                        Image {
                            anchors.fill: parent
                            fillMode: Image.PreserveAspectCrop
                            clip: true
                            asynchronous: true
                            cache: false
                            source: tile.imageData
                        }
                        Rectangle {
                            anchors.centerIn: parent
                            width: 30 * root.u
                            height: width
                            radius: width / 2
                            color: "#77000000"
                            Kirigami.Icon {
                                anchors.centerIn: parent
                                width: 18 * root.u
                                height: width
                                source: tile.watching ? "internet-services" : "media-playback-start"
                                color: "white"
                                isMask: true
                            }
                        }
                        Rectangle {
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            anchors.margins: 4 * root.u
                            color: tile.stream && !modelData.paused && !modelData.alwaysOn ? "#bc2646" : "#b0000000"
                            radius: 3 * root.u
                            width: duration.width + 10 * root.u
                            height: duration.height + 4 * root.u
                            Caption {
                                id: duration
                                anchors.centerIn: parent
                                text: tile.clipItem ? root.elapsed(modelData.durationMs || 0) : modelData.paused ?
                                      qsTr("Paused") : modelData.alwaysOn ? "24/7" : qsTr("LIVE")
                                color: "white"
                                font.pixelSize: 10 * root.u
                                font.weight: Font.DemiBold
                            }
                        }
                    }
                    Rectangle {
                        visible: tile.plan || tile.board
                        Layout.preferredHeight: (tile.board ? 36 : 52) * root.u
                        Layout.preferredWidth: height
                        radius: 8 * root.u
                        color: Qt.alpha(ui.accent, 0.12)
                        Caption {
                            anchors.centerIn: parent
                            horizontalAlignment: Text.AlignHCenter
                            font.weight: Font.DemiBold
                            font.pixelSize: 15 * root.u
                            color: ui.accent
                            text: tile.plan ? Qt.formatDate(new Date(modelData.startsAt || 0), "MMM\nd") :
                                  tile.board ? ("#" + modelData.rank) : ""
                        }
                    }
                    ColumnLayout {
                        spacing: 3 * root.u
                        Layout.fillWidth: true
                        Caption {
                            id: title
                            Layout.fillWidth: true
                            text: modelData.title || modelData.displayName || qsTr("Untitled")
                            font.weight: Font.DemiBold
                            font.pixelSize: 16 * root.u
                        }
                        Secondary {
                            Layout.fillWidth: true
                            visible: !!text
                            text: {
                                const m = tile.modelData
                                if (tile.stream) return [m.nowPlaying?.title, tile.watching ? "Twitch" : "",
                                    qsTr("%n watching", "", m.viewers || 0)].filter(Boolean).join("  ·  ")
                                if (tile.clipItem) return [m.streamer?.name, m.top ? qsTr("Top %1").arg(m.top) : ""].filter(Boolean).join("  ·  ")
                                if (tile.plan) return [Qt.formatTime(new Date(m.startsAt || 0), Qt.DefaultLocaleShortDate), m.who].filter(Boolean).join("  ·  ")
                                return ""
                            }
                        }
                        Secondary {
                            visible: !!text
                            Layout.fillWidth: true
                            text: tile.stream ? modelData.motd || "" : tile.plan ? modelData.attendees || "" : ""
                        }
                        Secondary {
                            visible: tile.stream && !!text && !root.narrow
                            Layout.fillWidth: true
                            text: (modelData.awards || []).map(x => x.label).join("  ·  ")
                        }
                        RowLayout {
                            visible: tile.clipItem || tile.plan
                            spacing: 5 * root.u
                            Keys.onPressed: event => {
                                const items = [vote, save, send, join].filter(x => x.visible && x.enabled)
                                const index = items.indexOf(ui.activeFocusItem)
                                if (index < 0) return
                                if (event.key === Qt.Key_Select) items[index].click()
                                else if (event.key === Qt.Key_Up) cards.advance(-1)
                                else if (event.key === Qt.Key_Down) cards.advance(1)
                                else if (event.key === Qt.Key_Left || event.key === Qt.Key_Right) {
                                    const next = items[index + (event.key === Qt.Key_Right ? 1 : -1)]
                                    if (next) next.forceActiveFocus(Qt.TabFocusReason)
                                    else cards.focusCard()
                                } else return
                                event.accepted = true
                            }
                            Tool {
                                id: vote
                                visible: tile.clipItem
                                enabled: root.linked && !!modelData.canVote
                                highlighted: !!modelData.voted
                                icon.name: highlighted ? "like-liked" : "like"
                                text: String(modelData.upvotes || 0)
                                hint: highlighted ? qsTr("Remove upvote") : qsTr("Upvote clip")
                                onClicked: plugin.vote(modelData.id, !modelData.voted)
                            }
                            Tool {
                                id: save
                                visible: tile.clipItem && root.linked && !!modelData.canDownload && !plugin.demoMode
                                icon.name: "document-save"
                                hint: qsTr("Download clip")
                                onClicked: {
                                    file.key = modelData.id
                                    file.open()
                                }
                            }
                            Tool {
                                id: send
                                visible: root.shareable() && (tile.plan || (tile.clipItem && !!modelData.canShare))
                                hint: qsTr("Share to this conversation")
                                icon.name: "document-share"
                                onClicked: root.requestShare(tile.clipItem ? "clip" : "plan", tile.modelData)
                            }
                            Press {
                                id: join
                                visible: tile.plan && modelData.userId !== client.myId
                                enabled: !!modelData.attending || (root.linked && !modelData.full)
                                highlighted: !!modelData.attending
                                text: modelData.attending ? qsTr("Leave") : modelData.full ? qsTr("Full") : qsTr("Join")
                                icon.name: modelData.attending ? "checkmark" : "list-add"
                                onClicked: plugin.join(modelData.id, !modelData.attending)
                            }
                        }
                    }
                    Secondary {
                        visible: tile.board
                        text: tile.board ? qsTr("%1h %2m").arg(Math.floor(modelData.seconds / 3600))
                                                       .arg(Math.floor(modelData.seconds / 60) % 60) : ""
                    }
                }
            }
            QQC.Label {
                visible: cards.count === 0 && !plugin.busy
                anchors.centerIn: parent
                width: parent.width - 24
                horizontalAlignment: Text.AlignHCenter
                color: ui.muted
                font.pixelSize: 15 * root.u
                wrapMode: Text.Wrap
                text: [qsTr("Nobody is streaming right now."), qsTr("No clips are available."),
                       qsTr("No upcoming plans."), "", qsTr("No entries on this board yet.")][root.section] || ""
            }
        }
        VoicePane {
            id: voicePane
            visible: root.section === 3
            onHeaderRequested: root.firstFocus()
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
        QQC.ScrollView {
            id: account
            visible: root.section === 5
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            QQC.ScrollBar.horizontal.policy: QQC.ScrollBar.AlwaysOff
            ColumnLayout {
                width: account.availableWidth - 14
                spacing: 12 * root.u
                Caption {
                    text: root.linked ? qsTr("Stream account linked") :
                          plugin.access === "letIn" ? qsTr("Watch access") : qsTr("Plugin access")
                    Layout.fillWidth: true
                    font.pixelSize: 18 * root.u
                    font.weight: Font.DemiBold
                }
                Secondary {
                    visible: !!text
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: plugin.error
                }
                Secondary {
                    visible: !root.linked && plugin.available && !plugin.error
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: qsTr("Use your Broadcast Box stream token to unlock %1.").arg(plugin.name)
                }
                QQC.TextField {
                    id: unlock
                    visible: !root.linked && plugin.available && !plugin.error
                    Layout.fillWidth: true
                    font.pixelSize: 15 * root.u
                    implicitHeight: 40 * root.u
                    placeholderText: qsTr("Stream token")
                    echoMode: TextInput.Password
                    onAccepted: if (link.enabled) link.click()
                }
                Press {
                    id: link
                    visible: unlock.visible
                    enabled: !!unlock.text.trim()
                    text: qsTr("Link account")
                    highlighted: true
                    icon.name: "unlock"
                    onClicked: {
                        plugin.link(unlock.text)
                        unlock.clear()
                    }
                }
                Press {
                    id: unlinkButton
                    visible: root.linked && !plugin.demoMode
                    text: qsTr("Unlink stream account…")
                    onClicked: unlink.open()
                }
                Press {
                    id: retry
                    visible: !!plugin.error && !plugin.busy
                    text: qsTr("Try again")
                    onClicked: plugin.refresh()
                }
                Secondary {
                    Layout.fillWidth: true
                    visible: plugin.available
                    wrapMode: Text.Wrap
                    text: qsTr("Matty Plugin %1  ·  Contract %2").arg(plugin.version).arg(plugin.contract)
                }
                Secondary {
                    Layout.fillWidth: true
                    visible: !!text
                    wrapMode: Text.Wrap
                    text: plugin.verification
                }
            }
        }
    }
    ExtraSheet {
        id: share
        property string kind
        property string key
        property string channelId
        primary: qsTr("Share")
        onSubmitted: {
            plugin.share(kind, key, channelId)
            close()
        }
    }
    ExtraSheet {
        id: unlink
        title: qsTr("Unlink your stream account?")
        primary: qsTr("Unlink")
        onSubmitted: {
            plugin.unlink()
            close()
        }
    }
    Dialogs.FileDialog {
        id: file
        property string key
        fileMode: Dialogs.FileDialog.SaveFile
        defaultSuffix: "mp4"
        nameFilters: [qsTr("MP4 video (*.mp4)")]
        onAccepted: plugin.download(key, selectedFile.toString())
    }
}
