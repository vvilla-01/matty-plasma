import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC

FocusScope {
    id: root
    signal closeRequested()
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property bool compact: tv && height < 455*u
    // A player fills the screen in front of this page.
    property bool covered: false
    readonly property color onAccent: ui.dark ? "#07182a" : "white"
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
        // The arrow keys work at once. Somebody with a mouse needs no ring around a tab.
        if (item) item.forceActiveFocus(tv ? Qt.TabFocusReason : Qt.PopupFocusReason)
        else if (unlock.visible) unlock.forceActiveFocus(Qt.TabFocusReason)
        else if (retry.visible) retry.forceActiveFocus(Qt.TabFocusReason)
        else if (ownToken.visible) ownToken.enter()
        else if (unlinkButton.visible) unlinkButton.forceActiveFocus(Qt.TabFocusReason)
        else if (verificationButton.visible) verificationButton.forceActiveFocus(Qt.TabFocusReason)
        else close.forceActiveFocus(Qt.TabFocusReason)
    }
    // What had the focus may be gone with the lock, or with an offer of the server's. While the
    // access is read again, it may only be away for as long as that takes.
    function refocus() {
        if (!plugin.busy && root.activeFocus && root.Window.window.activeFocusItem?.visible === false) root.firstFocus()
    }
    function showOwnToken() {
        if (root.section !== 5) plugin.selectSection(5)
        Qt.callLater(root.firstFocus)
    }
    function focusContent() {
        if (section === 3) voicePane.firstFocus()
        else if (filters.visible) order.forceActiveFocus(Qt.TabFocusReason)
        else if (cards.visible && cards.headerItem.visible) cards.headerItem.enter(false)
        else if (cards.visible && cards.count) cards.focusCard()
    }
    function requestShare(type, item) {
        share.kind = type
        share.key = item.id
        share.channelId = client.channelId
        share.title = qsTr("Share to %1?").arg(client.channel.display_name || client.channel.name || qsTr("this chat"))
        share.open()
    }
    function saveVideo(key) {
        plugin.saveClip(key, tv)
    }
    function restoreActivityFocus(key=cards.selectedKey) {
        if (!visible) return
        const index = cards.visible && key ? cards.indexForKey(key) : -1
        if (index<0) { firstFocus(); return }
        cards.currentIndex=index
        cards.focusCard()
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
    // Unlinked from elsewhere, there is nothing left to ask.
    onLinkedChanged: if (!linked) unlink.close()
    Component.onDestruction: if (plugin) plugin.panelVisible(false)
    Connections {
        target: plugin
        function onImagesChanged() { root.imageRev++ }
        function onChanged() { Qt.callLater(root.refocus) }
    }
    Connections {
        target: plugin.ownToken
        function onUnlinkAsked(after) {
            if (!root.visible) return
            unlink.after = after
            unlink.open()
        }
    }
    Connections {
        target: client
        function onSessionEnded() {
            cards.selectedKey=""
            ui.dismissForSwitch(share)
            ui.dismissForSwitch(unlink)
            ui.dismissForSwitch(streamEditor)
            hoursEditor.dismiss()
            planEditor.dismiss()
            share.title = share.kind = share.key = share.channelId = ""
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
            const header = [close, unreadButton, yours, links, refresh, settings].filter(x => x.visible && x.enabled)
            const index = header.indexOf(item)
            if (index >= 0) {
                if (event.key === Qt.Key_Up) {
                    if (ui.hasBars) ui.focusActivity()
                } else if (event.key === Qt.Key_Down) {
                    if (newToken.visible) newToken.forceActiveFocus(Qt.TabFocusReason)
                    else root.firstFocus()
                } else header[(index + (forward ? 1 : -1) + header.length) % header.length].forceActiveFocus(Qt.TabFocusReason)
            }
            event.accepted = true
        }
    }

    component Caption: QQC.Label {
        textFormat: Text.PlainText
        color: ui.fg
        font.pixelSize: (root.tv ? 17 : 14) * root.u
        elide: Text.ElideRight
    }
    component Secondary: Caption {
        font.pixelSize: (root.tv ? 16 : 13) * root.u
        color: ui.muted
    }
    component Press: PanelButton { mediaAction: true }
    component Tool: Press {
        flat: true
        // KDE gives a button the small icons. These stand in the bar at the top.
        icon.width: ui.barIcon
        icon.height: ui.barIcon
        property string hint: ""
        Accessible.name: hint
        QQC.ToolTip.visible: hovered && !!hint
        QQC.ToolTip.text: hint
        QQC.ToolTip.delay: 450
    }

    Rectangle { anchors.fill: parent; color: ui.bg }
    HeadStrip {}
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.tv ? ui.tvSafe : Math.round(14 * root.u)
        anchors.topMargin: !root.tv ? 0 : (ui.hasBars ? 8*root.u : ui.tvSafe)
        anchors.bottomMargin: root.compact ? 15*root.u : anchors.margins
        spacing: (root.compact ? 6 : 10) * root.u
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: root.tv ? -1 : ui.headHeight
            spacing: 7 * root.u
            Tool {
                id: close
                objectName: "pluginBack"
                icon.name: "go-previous"
                text: root.tv ? qsTr("Back") : ""
                hint: root.tv ? text : qsTr("Back to conversation")
                onClicked: root.closeRequested()
            }
            Caption {
                Layout.fillWidth: true
                text: ui.narrow && ui.serverName ? ui.serverName+" · "+plugin.name : plugin.name
                font.pixelSize: (root.tv ? 24 : 16) * root.u
                Layout.minimumWidth: 0
                Layout.leftMargin: root.tv ? 10*root.u : 0
                font.weight: Font.DemiBold
            }
            QQC.BusyIndicator {
                visible: running
                running: plugin.busy
                implicitHeight: 24 * root.u
                implicitWidth: implicitHeight
            }
            Tool {
                id: unreadButton
                objectName: "panelUnread"
                // The list beside the panel says the same.
                visible: client.unreadRows.length>0 && (root.tv || ui.narrow)
                icon.name: "mail-unread"
                text: client.unreadMentions ? "@ "+client.unreadMentions :
                      root.narrow ? String(client.unreadRows.length) : qsTr("%1 unread").arg(client.unreadRows.length)
                hint: qsTr("Unread chats on all servers")
                onClicked: ui.search("unread")
                onVisibleChanged: if (!visible && activeFocus && root.visible) root.firstFocus()
            }
            Tool {
                id: yours
                objectName: "panelYourStream"
                visible: root.linked && !plugin.demoMode && !plugin.appBlocked
                icon.name: "document-edit"
                text: root.narrow ? "" : qsTr("Your stream")
                hint: qsTr("Edit your stream")
                onClicked: streamEditor.edit()
                onVisibleChanged: if (!visible && activeFocus && root.visible) root.firstFocus()
            }
            Tool {
                id: links
                objectName: "panelAccounts"
                // Your profile has it as well, for a television and a window too small for one more button.
                visible: root.linked && plugin.accountsOffered && !client.bigscreen && root.width >= 520 * ui.scale
                icon.name: "insert-link"
                text: root.narrow ? "" : qsTr("Accounts")
                hint: qsTr("Connected accounts")
                onClicked: ui.connectedAccounts()
                onVisibleChanged: if (!visible && activeFocus && root.visible) root.firstFocus()
            }
            Tool {
                id: refresh
                icon.name: "view-refresh"
                text: root.tv && !root.narrow ? qsTr("Refresh") : ""
                hint: qsTr("Refresh plugin")
                visible: !plugin.demoMode
                enabled: !plugin.busy
                onClicked: plugin.refresh()
            }
            Tool {
                id: settings
                icon.name: "configure"
                text: root.tv && !root.narrow ? qsTr("Access") : ""
                hint: qsTr("Plugin access")
                highlighted: root.section === 5
                onClicked: {
                    plugin.selectSection(root.section === 5 ? 0 : 5)
                    Qt.callLater(root.firstFocus)
                }
            }
        }
        QQC.AbstractButton {
            id: newToken
            objectName: "tokenReplaced"
            readonly property bool nativeKeys: true
            readonly property bool lit: root.tv && activeFocus
            // The page it leads to says the same.
            visible: plugin.ownToken.replaced && root.section !== 5
            Layout.fillWidth: true
            padding: (root.tv ? 12 : 9) * root.u
            focusPolicy: Qt.StrongFocus
            text: ownToken.news
            onClicked: root.showOwnToken()
            onVisibleChanged: if (!visible && activeFocus && root.visible) root.firstFocus()
            Keys.onReturnPressed: click()
            Keys.onEnterPressed: click()
            Keys.onUpPressed: close.forceActiveFocus(Qt.TabFocusReason)
            Keys.onDownPressed: root.firstFocus()
            background: Rectangle {
                radius: (root.tv ? 11 : 7) * root.u
                color: newToken.lit ? ui.accent : newToken.hovered ? ui.subtle : Qt.alpha(ui.accent, .13)
                border.color: newToken.lit ? ui.fg : ui.accent
                border.width: newToken.lit || newToken.visualFocus ? Math.ceil(2*root.u) : 1
            }
            contentItem: RowLayout {
                spacing: 10 * root.u
                Caption {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    color: newToken.lit ? root.onAccent : ui.fg
                    text: newToken.text
                    wrapMode: Text.Wrap
                }
                MediaGlyph {
                    glyph: "go-next"
                    ink: newToken.lit ? root.onAccent : ui.accent
                    Layout.preferredHeight: root.tv ? 26 * root.u : ui.smallIcon
                    Layout.preferredWidth: Layout.preferredHeight
                }
            }
        }
        RowLayout {
            visible: plugin.enabled
            Layout.fillWidth: true
            spacing: (root.tv ? 8 : 2) * root.u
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
                    readonly property color ink: root.tv && activeFocus ? root.onAccent : selected ? ui.accent : ui.fg
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    implicitHeight: (root.tv ? (root.compact ? 48 : 53) : 42) * root.u
                    Accessible.name: modelData[0]
                    Accessible.role: Accessible.PageTab
                    focusPolicy: Qt.StrongFocus
                    onClicked: {
                        if (root.section !== index) plugin.selectSection(index)
                        else if (client.bigscreen && activeFocus) root.focusContent()
                    }
                    Keys.onReturnPressed: click()
                    Keys.onEnterPressed: click()
                    Keys.onUpPressed: (newToken.visible ? newToken : close).forceActiveFocus(Qt.TabFocusReason)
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
                        radius: (root.tv ? 11 : 7) * root.u
                        color: root.tv && tab.activeFocus ? ui.accent : tab.selected ? root.tv ? Qt.alpha(ui.accent,.16) : ui.tint
                               : tab.hovered ? ui.subtle : root.tv ? ui.panel : "transparent"
                        border.color: root.tv ? tab.activeFocus ? ui.fg : tab.selected ? ui.accent : ui.line
                                             : tab.visualFocus ? ui.accent : "transparent"
                        border.width: root.tv ? (tab.activeFocus ? Math.ceil(2*root.u) : 1) : 2
                    }
                    contentItem: RowLayout {
                        spacing: (root.tv ? 10 : 5) * root.u
                        Item { Layout.fillWidth: true }
                        MediaGlyph {
                            visible: !root.narrow || tab.width < 58 * root.u
                            glyph: tab.modelData[1]
                            Layout.preferredHeight: root.tv ? Math.round(30 * root.u) : ui.smallIcon
                            Layout.preferredWidth: Layout.preferredHeight
                            ink: tab.ink
                        }
                        Caption {
                            visible: tab.width >= 58 * root.u
                            text: tab.modelData[0]
                            font.pixelSize: (root.tv && !root.narrow ? 18 : root.narrow ? 13 : 14) * root.u
                            font.weight: tab.selected ? Font.DemiBold : Font.Normal
                            color: root.tv ? tab.ink : ui.fg
                        }
                        Item { Layout.fillWidth: true }
                    }
                }
            }
        }
        Rectangle { visible: !root.tv; Layout.fillWidth: true; color: ui.line; implicitHeight: 1 }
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
                text: root.section === 4 ? (order.board === "chat" && plugin.boards.chatTotal > 10 ?
                            qsTr("Top 10 of %1").arg(plugin.boards.chatTotal) : qsTr("Leaderboard")) :
                        plugin.keepTop ? qsTr("The three most upvoted clips are kept.") : qsTr("Clips")
                wrapMode: Text.Wrap
            }
            QQC.ComboBox {
                id: order
                objectName: "pluginOrder"
                readonly property bool nativeKeys: true
                font.pixelSize: (root.tv ? 17 : 14) * root.u
                implicitHeight: Math.max((root.tv ? 48 : 34) * root.u, implicitContentHeight + 10)
                implicitWidth: Math.min(root.width * 0.5, (root.tv ? 248 : 216) * root.u)
                Binding { target: order.popup; property: "width"; value: order.width; when: root.tv }
                Binding { target: order; property: "delegate"; value: tvOrderOption; when: root.tv }
                Component {
                    id: tvOrderOption
                    QQC.ItemDelegate {
                        id: option
                        required property int index
                        width: ListView.view ? ListView.view.width : order.width
                        implicitHeight: Math.round(45*root.u)
                        highlighted: order.highlightedIndex===index
                        text: ui.plain(order.textAt(index))
                        leftPadding: 14*root.u
                        contentItem: Caption {
                            color: option.highlighted ? root.onAccent : ui.fg
                            text: option.text
                            font.weight: Font.DemiBold
                        }
                        background: Rectangle { color: option.highlighted ? ui.accent : ui.panel }
                    }
                }
                Binding { target: order.background; property: "visible"; value: false; when: root.tv }
                Binding { target: order.indicator; property: "visible"; value: false; when: root.tv }
                Binding { target: order.contentItem; property: "visible"; value: false; when: root.tv }
                Rectangle {
                    visible: root.tv
                    anchors.fill: parent
                    radius: 11*root.u
                    color: order.activeFocus ? ui.accent : ui.panel
                    border.color: order.activeFocus ? ui.fg : ui.line
                    border.width: order.activeFocus ? Math.ceil(2*root.u) : 1
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 16*root.u
                        anchors.rightMargin: 16*root.u
                        Caption {
                            Layout.fillWidth: true
                            color: order.activeFocus ? root.onAccent : ui.fg
                            text: order.currentText
                            font.weight: Font.DemiBold
                        }
                        MediaGlyph {
                            glyph: "go-down"
                            ink: order.activeFocus ? root.onAccent : ui.accent
                            Layout.preferredHeight: 28*root.u
                            Layout.preferredWidth: Layout.preferredHeight
                        }
                    }
                }
                Accessible.name: qsTr("View")
                readonly property var boardKeys: ["month","allTime"].concat(
                    plugin.boards.watchBoards ? ["watchMonth","watchAllTime"] : [],
                    plugin.levelsOn || plugin.boards.chat ? ["chat"] : [])
                readonly property string board: boardKeys[currentIndex] || "month"
                model: root.section === 1 ? [qsTr("Newest"),qsTr("Top")] : boardKeys.map(key => ({
                    month: qsTr("Airtime this month"), allTime: qsTr("Airtime all time"),
                    watchMonth: qsTr("Watching this month"), watchAllTime: qsTr("Watching all time"), chat: qsTr("Chat levels")
                })[key])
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
            WheelScroll { view: cards }
            readonly property var board: plugin.boards[order.board] || []
            readonly property var rows: {
                if (root.section === 0) return plugin.streams
                if (root.section === 1) return order.currentIndex === 1 ?
                        ui.copied(plugin.clips).sort((a,b) => b.upvotes-a.upvotes) : plugin.clips
                if (root.section === 2) return plugin.plans
                if (root.section === 4) return board
                return []
            }
            property string selectedKey: ""
            // The remote was on who is watching when the rows were made anew.
            property bool among: false
            readonly property bool timed: root.section === 2 && plugin.canJoin && plugin.freeTimes.shown
            // On TV what is planned comes first, and when everybody is free after it. A reader who is not
            // counted is asked above both, where they see it.
            readonly property bool split: timed && root.tv && count > 0
            readonly property bool asked: split && !plugin.freeTimes.mine
            readonly property bool timesLast: split && (!asked || plugin.freeTimes.calendar)
            // The reader can be counted, or no longer, from another device while the remote is on them.
            readonly property string places: [timed, asked, timesLast, plugin.freeTimes.calendar].join()
            onPlacesChanged: Qt.callLater(followTimes)
            // The focus is above or below the rows.
            readonly property bool beside: !!(headerItem?.activeFocus || footerItem?.activeFocus)
            onModelChanged: if (activeFocus && selectedKey && !beside) Qt.callLater(restoreSelection)
            // New rows take the focus and go back to the first of them, also from what is beside them.
            onRowsChanged: {
                // Two answers can come at once, and then the first one has moved the focus already.
                if (root.section === 0 && activeFocus && (ui.activeFocusItem?.objectName || "").startsWith("streamWatchers")) among = true
                const held = beside ? ui.activeFocusItem : null
                const reason = held?.focusReason ?? Qt.TabFocusReason
                model = rows
                if (!held) return
                forceLayout()
                held.forceActiveFocus(reason)
                followTimes()
            }
            // The first plan or the last one moves the free times, and a remote in them goes along.
            // It can come back to them from a sheet that was open meanwhile.
            onActiveFocusChanged: Qt.callLater(followTimes)
            function followTimes() {
                if (!beside || ui.activeFocusItem.visible) return
                if (timesLast) footerItem.enter(false)
                else if (headerItem.visible) headerItem.enter(false)
                else if (count) focusCard()
                else root.firstFocus()
            }
            function indexForKey(key) {
                return model.findIndex(x => (x.id || x.handle || "") === key)
            }
            function restoreSelection() {
                const back = among
                among = false
                if (!activeFocus || beside) return
                if (!count) { root.firstFocus(); return }
                const index = indexForKey(selectedKey)
                if (index >= 0) currentIndex = index
                focusCard()
                if (back && index >= 0) currentItem?.extraFocus()
            }
            // The card may be another one by the time that the list is closed.
            function listWatchers(key) {
                selectedKey = key
                ui.watchers(key, 0, () => returnTo(key))
            }
            function returnTo(key) {
                if (!root.visible) { ui.returnFromActivity(); return }
                // The plugin may have been locked meanwhile.
                if (root.section !== 0) { root.firstFocus(); return }
                root.restoreActivityFocus(key)
                if (indexForKey(key) >= 0) currentItem?.extraFocus()
            }
            function focusCard() {
                if (!count) return
                if (currentIndex < 0) currentIndex = 0
                const row = model[currentIndex]
                selectedKey = row?.id || row?.handle || ""
                if (root.tv) positionViewAtIndex(currentIndex,ListView.Contain)
                if (currentItem) currentItem.forceActiveFocus(Qt.TabFocusReason)
                else forceActiveFocus(Qt.TabFocusReason)
            }
            function advance(delta) {
                if (delta < 0 && currentIndex <= 0) {
                    if (headerItem.visible) headerItem.enter(true)
                    else if (filters.visible) order.forceActiveFocus(Qt.TabFocusReason)
                    else root.firstFocus()
                } else if (delta > 0 && timesLast && currentIndex === count - 1) footerItem.enter(false)
                else {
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

            // What stands above the plans: when everybody is free, and the way to plan a stream.
            header: FocusScope {
                id: top
                readonly property bool timed: cards.timed && (!cards.split || cards.asked)
                visible: root.section === 2 && (timed || plugin.canPlan)
                width: cards.width - (root.tv ? 0 : 12)
                height: visible ? above.implicitHeight + cards.spacing : 0
                // It grows upwards when the answer comes, out of what is on screen.
                // A list that was at its beginning goes back there.
                property real was: 0
                onHeightChanged: {
                    if (cards.contentY <= cards.originY + height - was + 1) Qt.callLater(cards.positionViewAtBeginning)
                    was = height
                }
                function enter(below) {
                    if (below && plugin.canPlan) planNew.forceActiveFocus(Qt.TabFocusReason)
                    else if (timed) freeTimes.enter(below)
                    else planNew.forceActiveFocus(Qt.TabFocusReason)
                }
                function leave() {
                    if (cards.count) {
                        cards.currentIndex = 0
                        cards.focusCard()
                        cards.positionViewAtIndex(0, ListView.Contain)
                    }
                }
                ColumnLayout {
                    id: above
                    width: parent.width
                    spacing: cards.spacing
                    FreeTimesCard {
                        id: freeTimes
                        visible: top.timed
                        brief: cards.asked
                        Layout.fillWidth: true
                        onHoursRequested: hoursEditor.edit()
                        onPlanRequested: start => planEditor.plan(start)
                        onUpRequested: root.firstFocus()
                        onDownRequested: plugin.canPlan ? planNew.forceActiveFocus(Qt.TabFocusReason) : top.leave()
                    }
                    RowLayout {
                        visible: plugin.canPlan
                        Layout.fillWidth: true
                        Secondary {
                            Layout.fillWidth: true
                            Layout.leftMargin: 2*root.u
                            text: cards.count ? qsTr("Planned") : qsTr("No upcoming plans.")
                        }
                        Press {
                            id: planNew
                            objectName: "planNew"
                            icon.name: "list-add"
                            text: qsTr("Plan a stream")
                            onClicked: planEditor.plan(0)
                            Keys.onUpPressed: top.timed ? freeTimes.enter(true) : root.firstFocus()
                            Keys.onDownPressed: top.leave()
                            Keys.onLeftPressed: root.firstFocus()
                            Keys.onRightPressed: event => event.accepted = true
                        }
                    }
                    Secondary {
                        visible: !plugin.canPlan && !cards.count && !plugin.busy
                        Layout.fillWidth: true
                        Layout.topMargin: 12*root.u
                        horizontalAlignment: Text.AlignHCenter
                        text: qsTr("No upcoming plans.")
                    }
                }
            }
            footer: FocusScope {
                visible: cards.timesLast
                width: cards.width
                height: visible ? last.height + cards.spacing : 0
                function enter(below) { last.item.enter(below) }
                Loader {
                    id: last
                    active: root.tv
                    y: cards.spacing
                    width: parent.width
                    sourceComponent: FreeTimesCard {
                        asking: !cards.asked
                        onHoursRequested: hoursEditor.edit()
                        onPlanRequested: start => planEditor.plan(start)
                        onUpRequested: {
                            cards.currentIndex = cards.count - 1
                            cards.focusCard()
                        }
                    }
                }
            }
            // Rows scroll by themselves, and what is above and below them does not.
            function reveal(item) {
                let part = item
                while (part && part !== headerItem && part !== footerItem) part = part.parent
                if (!part) return
                const from = item.mapToItem(contentItem, 0, 0).y - 14*root.u
                const to = from + item.height + 28*root.u
                // Nothing moves away under a mouse that is pressing it.
                if (item.focusReason === Qt.MouseFocusReason && from >= contentY && to <= contentY + height) return
                const end = Math.max(originY, originY + contentHeight - height)
                // All of a part that fits, and of another one what is wanted.
                if (part.height <= height) contentY = part === headerItem ? originY : end
                else if (from < contentY) contentY = Math.max(originY, from)
                else if (to > contentY + height) contentY = Math.min(end, to - height)
            }
            // What the remote is on stays in sight while the page grows or shrinks round it.
            onContentHeightChanged: if (root.tv && beside) Qt.callLater(() => reveal(ui.activeFocusItem))
            Connections {
                target: root.Window.window
                function onActiveFocusItemChanged() { cards.reveal(target.activeFocusItem) }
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
                readonly property bool replay: clipItem && !!modelData.id && plugin.player.replayId===modelData.id
                // Progress has its own notifier. Never rebuild the card list or
                // move remote focus as each percentage arrives.
                readonly property int downloadPercent: {
                    if (!clipItem) return -2
                    const value = plugin.clipDownloads[modelData.id]
                    return typeof value === "number" ? value : -2
                }
                readonly property bool downloading: downloadPercent !== -2
                readonly property string downloadStatus: {
                    if (!clipItem) return ""
                    if (downloading) return downloadPercent < 0 ? qsTr("Downloading…") :
                        qsTr("Downloading %1%").arg(downloadPercent)
                    const message = plugin.downloadResults[modelData.id]
                    return typeof message === "string" ? message : ""
                }
                readonly property bool plan: root.section === 2
                readonly property bool board: root.section === 4
                readonly property bool watching: modelData.source === "twitch"
                readonly property bool here: watching && client.twitch.site === client.site &&
                    client.twitch.login === modelData.twitchLogin
                readonly property bool embedded: watching && plugin.twitchEmbed && client.settings.embedTwitch &&
                    !client.settings.disposableLinks && /^[a-z0-9_]{1,25}$/.test(modelData.twitchLogin || "")
                readonly property var audience: stream ? plugin.audience(modelData.handle || "") : ({})
                readonly property bool highlighted: !!plugin.selectedId && modelData.id === plugin.selectedId
                readonly property bool focused: ListView.isCurrentItem && cards.activeFocus && !cards.beside
                readonly property string imageData: {
                    root.imageRev
                    if (!visible || !root.visible || (!stream && !clipItem)) return ""
                    return plugin.preview(stream ? "stream" : "clip", modelData.handle || modelData.id || "")
                }
                function activate() {
                    if (stream) {
                        cards.selectedKey = modelData.id || modelData.handle || ""
                        if (watching) client.twitch.watch(modelData.twitchLogin || "")
                        else plugin.watch(modelData.handle)
                    } else if (clipItem) plugin.playClip(modelData.id)
                    else if (plan && change.visible) change.click()
                    else if (plan && join.enabled && join.visible) join.click()
                }
                function extraFocus() {
                    for (const item of [outside, watchers.item, vote, save, change, send, join]) {
                        if (item?.visible && item.enabled) {
                            item.forceActiveFocus(Qt.TabFocusReason)
                            return
                        }
                    }
                }
                readonly property bool poster: root.tv && (stream || clipItem)
                readonly property real posterHeight: Math.max(90*root.u,Math.min(190*root.u,(cards.height-cards.spacing)/2 - 22*root.u))
                width: cards.width - (root.tv ? 0 : 12)
                height: row.implicitHeight + (board ? 12 : 22) * root.u
                color: root.tv && focused ? Qt.tint(ui.panel,Qt.alpha(ui.accent,.15)) :
                       tile.highlighted ? Qt.alpha(ui.accent, 0.13) : pointer.hovered ? ui.subtle : ui.panel
                border.color: focused || tile.highlighted ? ui.accent : ui.line
                border.width: focused ? (root.tv ? Math.ceil(3*root.u) : 2) : 1
                radius: (root.tv ? 14 : 10) * root.u
                Accessible.role: Accessible.Button
                Accessible.name: replay ? qsTr("Replay %1").arg(title.text) : title.text
                Accessible.description: !tile.stream ? tile.downloadStatus :
                    tile.here ? (client.twitch.waiting ? qsTr("Cancel") : qsTr("Return to Twitch")) :
                    tile.watching ? qsTr("Open Twitch") : qsTr("Open live stream")
                Accessible.onPressAction: activate()
                QQC.ProgressBar {
                    objectName: "clipProgress" + tile.index
                    visible: tile.downloading
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.leftMargin: 14 * root.u
                    anchors.rightMargin: 14 * root.u
                    anchors.bottomMargin: 4 * root.u
                    height: (root.tv ? 6 : 4) * root.u
                    from: 0
                    to: 100
                    value: Math.max(0, tile.downloadPercent)
                    indeterminate: visible && tile.downloadPercent < 0
                    Accessible.name: tile.downloadStatus
                }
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
                    spacing: (root.tv ? 22 : 12) * root.u
                    Rectangle {
                        visible: tile.stream || tile.clipItem
                        Layout.preferredWidth: Math.round(tile.poster ? Math.min(tile.posterHeight*16/9,tile.width*.38)
                                                                      : Math.min(180 * root.u, tile.width * 0.30))
                        Layout.preferredHeight: Math.round(width * 9 / 16)
                        radius: 7 * root.u
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0; color: ["#143d59","#573377","#273362"][tile.index % 3] }
                            GradientStop { position: 1; color: ["#267d83","#934763","#5c62a0"][tile.index % 3] }
                        }
                        // Keep the poster area useful before the authenticated
                        // thumbnail arrives, and in the fully offline demo.
                        Loader {
                            anchors.fill: parent
                            active: tile.poster && preview.status!==Image.Ready && root.visible
                            sourceComponent: Item {
                                Landscape {
                                    anchors.fill: parent
                                    transform: Scale { origin.x: parent.width/2; xScale: tile.index%2 ? -1 : 1 }
                                }
                                Rectangle { anchors.fill: parent; color: ["#332d6371","#50884278","#4727274d"][tile.index%3] }
                            }
                        }
                        Image {
                            id: preview
                            objectName: "pluginPicture" + tile.index
                            anchors.fill: parent
                            fillMode: Image.PreserveAspectCrop
                            clip: true
                            cache: false
                            source: tile.imageData
                        }
                        Rectangle {
                            anchors.centerIn: parent
                            width: (tile.poster ? 54 : 30) * root.u
                            height: width
                            radius: width / 2
                            color: tile.poster ? "#bb0a1729" : "#77000000"
                            border.color: tile.poster && tile.focused ? ui.accent : "transparent"
                            border.width: Math.ceil(2*root.u)
                            MediaGlyph {
                                anchors.centerIn: parent
                                width: (tile.poster ? 30 : 18) * root.u
                                height: width
                                glyph: tile.watching ? "internet-services" : tile.replay ? "view-refresh" : "media-playback-start"
                                ink: "white"
                            }
                        }
                        Rectangle {
                            visible: tile.replay
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.margins: 6*root.u
                            radius: 5*root.u
                            color: "#de071324"
                            width: replayLabel.implicitWidth+16*root.u
                            height: replayLabel.implicitHeight+6*root.u
                            Caption {
                                id: replayLabel
                                objectName: "clipReplay"+tile.index
                                anchors.centerIn: parent
                                color: "white"
                                text: qsTr("Replay")
                                font.weight: Font.DemiBold
                            }
                        }
                        Rectangle {
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            anchors.margins: (tile.poster ? 8 : 4) * root.u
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
                                font.pixelSize: (tile.poster ? 14 : 10) * root.u
                                font.weight: Font.DemiBold
                            }
                        }
                    }
                    Rectangle {
                        visible: tile.plan || tile.board
                        Layout.preferredHeight: (tile.board ? 36 : root.tv ? 74 : 52) * root.u
                        Layout.preferredWidth: height
                        radius: 8 * root.u
                        color: Qt.alpha(ui.accent, 0.12)
                        Caption {
                            anchors.centerIn: parent
                            horizontalAlignment: Text.AlignHCenter
                            font.weight: Font.DemiBold
                            font.pixelSize: (tile.plan && root.tv ? 21 : 15) * root.u
                            color: ui.accent
                            text: tile.plan ? Qt.formatDate(new Date(modelData.startsAt || 0), "MMM\nd") :
                                  tile.board ? ("#" + modelData.rank) : ""
                        }
                    }
                    ColumnLayout {
                        id: details
                        spacing: (root.tv && !root.compact ? 6 : 3) * root.u
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Caption {
                            id: title
                            Layout.fillWidth: true
                            text: modelData.title || modelData.displayName || qsTr("Untitled")
                            font.weight: Font.DemiBold
                            font.pixelSize: (tile.poster && !root.compact ? 24 : root.tv ? 20 : 16) * root.u
                        }
                        Secondary {
                            Layout.fillWidth: true
                            visible: !!text
                            color: tile.downloadStatus ? ui.accent : ui.muted
                            font.weight: tile.downloadStatus ? Font.DemiBold : Font.Normal
                            text: {
                                const m = tile.modelData
                                if (tile.downloadStatus) return tile.downloadStatus
                                if (tile.stream) return [m.nowPlaying?.title, tile.here ? (client.twitch.waiting ? qsTr("Starting Twitch…") : qsTr("Playing on Twitch")) : tile.watching ? "Twitch" : "",
                                    qsTr("%n watching", "", tile.audience.count)].filter(Boolean).join("  ·  ")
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
                            visible: tile.stream && !!text && !root.narrow && !root.compact
                            Layout.fillWidth: true
                            text: (modelData.awards || []).map(x => x.label).join("  ·  ")
                        }
                        RowLayout {
                            visible: tile.clipItem || tile.plan || tile.embedded || watchers.active
                            spacing: (root.tv ? 10 : 5) * root.u
                            Keys.onPressed: event => {
                                const items = [outside, watchers.item, vote, save, change, send, join].filter(x => x?.visible && x.enabled)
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
                                id: outside
                                objectName: "twitchExternal" + tile.index
                                visible: tile.embedded
                                readonly property string page: "https://www.twitch.tv/" + modelData.twitchLogin
                                readonly property string app: visible && client.settings && client.playerStatus ? client.linkApp(page) : ""
                                icon.name: "internet-web-browser"
                                text: root.tv || root.narrow ? "" : app ? qsTr("Open in %1").arg(app) : qsTr("Open on Twitch")
                                hint: root.tv ? "" : app ? qsTr("Open the channel in %1").arg(app) : qsTr("Open in browser")
                                Accessible.name: app ? qsTr("Open the channel in %1").arg(app) : qsTr("Open Twitch in browser")
                                onClicked: {
                                    if (tile.here) client.twitch.stop()
                                    client.openLink(page)
                                }
                            }
                            Loader {
                                id: watchers
                                active: root.tv && tile.stream && tile.audience.people.length > 0
                                visible: active
                                sourceComponent: Watchers {
                                    objectName: "streamWatchers" + tile.index
                                    audience: tile.audience
                                    asleep: root.covered
                                    room: Math.max(0, details.width)
                                    onClicked: cards.listWatchers(tile.modelData.handle)
                                }
                            }
                            Tool {
                                id: vote
                                objectName: "clipVote" + tile.index
                                visible: tile.clipItem
                                enabled: plugin.canVote && !!modelData.canVote
                                highlighted: !!modelData.voted
                                icon.name: highlighted ? "like-liked" : "like"
                                text: String(modelData.upvotes || 0)
                                hint: highlighted ? qsTr("Remove upvote") : qsTr("Upvote clip")
                                onClicked: plugin.vote(modelData.id, !modelData.voted)
                            }
                            Tool {
                                id: save
                                objectName: "clipSave" + tile.index
                                visible: tile.clipItem && root.linked && modelData.canDownload === true && !plugin.demoMode
                                Layout.preferredWidth: root.tv && !root.narrow ? 125 * root.u : implicitWidth
                                icon.name: tile.downloading ? "process-stop" : "document-save"
                                text: root.tv && !root.narrow ? (tile.downloading ? qsTr("Cancel") : qsTr("Save")) : ""
                                hint: tile.downloading ? qsTr("Cancel clip download") :
                                      root.tv ? qsTr("Save clip to Downloads") : qsTr("Download clip")
                                onClicked: {
                                    if (tile.downloading) plugin.cancelDownload(modelData.id)
                                    else root.saveVideo(modelData.id)
                                }
                            }
                            Tool {
                                id: change
                                objectName: "planChange" + tile.index
                                visible: tile.plan && plugin.canPlan && modelData.userId === client.myId
                                text: root.narrow ? "" : qsTr("Change")
                                hint: qsTr("Change this plan")
                                icon.name: "document-edit"
                                onClicked: planEditor.change(modelData.id)
                            }
                            Tool {
                                id: send
                                objectName: "pluginShare" + tile.index
                                visible: root.shareable() && (tile.plan || (tile.clipItem && !!modelData.canShare))
                                text: root.tv && !root.narrow ? qsTr("Share") : ""
                                hint: qsTr("Share to this conversation")
                                icon.name: "document-share"
                                onClicked: root.requestShare(tile.clipItem ? "clip" : "plan", tile.modelData)
                            }
                            Press {
                                id: join
                                objectName: "planJoin" + tile.index
                                visible: tile.plan && modelData.userId !== client.myId
                                enabled: !!modelData.attending || (plugin.canJoin && !modelData.full)
                                highlighted: !!modelData.attending
                                text: modelData.attending ? qsTr("Leave") : modelData.full ? qsTr("Full") : qsTr("Join")
                                icon.name: modelData.attending ? "checkmark" : "list-add"
                                onClicked: plugin.join(modelData.id, !modelData.attending)
                            }
                        }
                    }
                    Caption {
                        visible: tile.stream && tile.poster && tile.here &&
                                 !root.compact && !root.narrow && tile.focused && tile.activeFocus
                        text: client.twitch.waiting ? qsTr("Cancel") : qsTr("Return")
                        color: ui.accent
                        font.weight: Font.DemiBold
                        Layout.rightMargin: 12*root.u
                    }
                    Secondary {
                        visible: tile.board
                        text: tile.board && modelData.xp !== undefined ? qsTr("Lv %1  ·  %2 XP").arg(modelData.level).arg(modelData.xp) :
                              tile.board ? qsTr("%1h %2m").arg(Math.floor(modelData.seconds / 3600))
                                                       .arg(Math.floor(modelData.seconds / 60) % 60) : ""
                    }
                }
            }
            QQC.Label {
                textFormat: Text.PlainText
                visible: cards.count === 0 && !plugin.busy && !cards.headerItem.visible
                anchors.centerIn: parent
                width: parent.width - 24
                horizontalAlignment: Text.AlignHCenter
                color: ui.muted
                font.pixelSize: (root.tv ? 19 : 15) * root.u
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
            contentHeight: accountPage.implicitHeight
            QQC.ScrollBar.horizontal.policy: QQC.ScrollBar.AlwaysOff
            WheelScroll { area: account }
            // Here and not above, because the view would scroll with these keys instead.
            Keys.onPressed: event => {
                const forward = event.key === Qt.Key_Right || event.key === Qt.Key_Down
                if (!forward && event.key !== Qt.Key_Left && event.key !== Qt.Key_Up) return
                const controls = [settings, unlock, link, setUp, copyAddress, ...ownToken.controls, unlinkButton, retry, verificationButton]
                    .filter(x => x.visible && x.enabled && x.activeFocusOnTab !== false)
                const next = controls[controls.indexOf(root.Window.window.activeFocusItem) + (forward ? 1 : -1)]
                if (next) next.forceActiveFocus(Qt.TabFocusReason)
                event.accepted = true
            }
            // A remote goes to what is out of view as well.
            function reveal(item) {
                let part = item
                while (part && part !== accountPage) part = part.parent
                if (!part) return
                const top = item.mapToItem(accountPage, 0, 0).y - 8*root.u
                const bottom = top + item.height + 16*root.u
                const end = Math.max(0, contentItem.contentHeight - contentItem.height)
                if (top < contentItem.contentY) contentItem.contentY = Math.max(0, top)
                else if (bottom > contentItem.contentY + contentItem.height) contentItem.contentY = Math.min(end, bottom - contentItem.height)
            }
            Connections {
                target: root.Window.window
                // Nothing moves away under a mouse that is pressing it.
                function onActiveFocusItemChanged() {
                    if (target.activeFocusItem?.focusReason !== Qt.MouseFocusReason) account.reveal(target.activeFocusItem)
                }
            }
            ColumnLayout {
                id: accountPage
                width: account.availableWidth - 14
                spacing: 12 * root.u
                Caption {
                    text: plugin.appBlocked ? qsTr("Plugin access restricted") : root.linked ? qsTr("Stream account linked") :
                          plugin.member ? qsTr("Member access") : plugin.access === "letIn" ? qsTr("Watch access") : qsTr("Plugin access")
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
                    text: qsTr("Use your Broadcast Box bearer token to unlock %1.").arg(plugin.name)
                }
                QQC.TextField {
                    id: unlock
                    objectName: "bearerToken"
                    visible: !root.linked && plugin.available && !plugin.error
                    readOnly: !!plugin.entering
                    Layout.fillWidth: true
                    font.pixelSize: 15 * root.u
                    implicitHeight: 40 * root.u
                    placeholderText: qsTr("Bearer token")
                    echoMode: TextInput.Password
                    onAccepted: if (link.enabled) link.click()
                }
                Press {
                    id: link
                    objectName: "linkAccount"
                    visible: unlock.visible
                    // While the server is at work it keeps the focus, and does nothing more.
                    enabled: plugin.entering === "link" || (!!unlock.text.trim() && !plugin.entering)
                    text: qsTr("Link account")
                    highlighted: true
                    icon.name: "unlock"
                    onClicked: {
                        plugin.link(unlock.text)
                        unlock.clear()
                    }
                    // After a refusal there is nothing left to press but the field.
                    onEnabledChanged: if (!enabled && focus && account.activeFocus && unlock.visible) unlock.forceActiveFocus(Qt.TabFocusReason)
                }
                Secondary {
                    objectName: "setUpHint"
                    // Behind the lock the token's field stays the first thing.
                    visible: setUp.visible && plugin.enabled
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: qsTr("No bearer token yet? %1 can make one for you, for OBS or anything else that streams with WHIP.").arg(plugin.name)
                }
                Press {
                    id: setUp
                    objectName: "setUpStreaming"
                    visible: unlock.visible && plugin.canSetUp
                    enabled: plugin.entering !== "link"
                    text: plugin.entering === "make" ? qsTr("Setting up…") : qsTr("Set up streaming")
                    onClicked: plugin.setUpStreaming()
                }
                OwnToken {
                    id: ownToken
                    visible: plugin.ownToken.made
                    Layout.fillWidth: true
                    onGone: if (root.visible) Qt.callLater(root.firstFocus)
                }
                Secondary {
                    objectName: "streamAddressHint"
                    visible: !!plugin.streamAddress && !ownToken.visible
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: qsTr("Stream to this address from OBS or another WHIP app, with your bearer token.")
                }
                RowLayout {
                    visible: !!plugin.streamAddress && !ownToken.visible
                    Layout.fillWidth: true
                    Caption {
                        objectName: "streamAddress"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: plugin.streamAddress
                        elide: Text.ElideMiddle
                    }
                    Press {
                        id: copyAddress
                        objectName: "copyStreamAddress"
                        text: qsTr("Copy address")
                        icon.name: "edit-copy"
                        onClicked: client.copyCode(plugin.streamAddress)
                    }
                }
                Press {
                    id: unlinkButton
                    objectName: "unlinkAccount"
                    visible: root.linked && !plugin.demoMode && !plugin.appBlocked
                    text: qsTr("Unlink stream account…")
                    onClicked: plugin.ownToken.askUnlink()
                }
                Press {
                    id: retry
                    objectName: "tryAgain"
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
                Press {
                    id: verificationButton
                    objectName: "pluginVerification"
                    icon.name: "security-medium"
                    text: qsTr("Verification")
                    onClicked: ui.showVerification()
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
            share.close()
        }
    }
    StreamEditor {
        id: streamEditor
        // What opened it may be gone by now.
        onClosed: if (root.visible && !yours.visible) Qt.callLater(root.firstFocus)
    }
    HoursEditor { id: hoursEditor }
    PlanEditor {
        id: planEditor
        // A changed plan is a new card, and the one that opened this is gone.
        onClosed: Qt.callLater(() => { if (!root.activeFocus) root.restoreActivityFocus() })
    }
    ExtraSheet {
        id: unlink
        objectName: "unlinkQuestion"
        // What the reader is without their stream, if the server makes them a token again.
        property string after: ""
        title: qsTr("Unlink your stream account?")
        primary: qsTr("Unlink")
        onSubmitted: {
            plugin.unlink()
            unlink.close()
        }
        // The button that asked may be gone by now.
        onClosed: if (root.visible && !unlinkButton.visible) Qt.callLater(root.firstFocus)
        ExtraText {
            objectName: "unlinkAfter"
            visible: !!text
            text: unlink.after === "letIn" ? qsTr("You will be able to watch only, until you set up streaming again or enter a bearer token.") :
                  unlink.after === "locked" ? qsTr("%1 locks for you until you set up streaming again or enter a bearer token.").arg(plugin.name) : ""
        }
    }
}
