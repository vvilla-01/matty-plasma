pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Popup {
    id: picker
    signal insert(string text)
    signal pickedEmoji(string name, string serverId)
    signal backToMessage()
    // Where a reaction and a GIF go: the conversation, or the chat of a stream.
    property var room: client
    property string postId: ""
    property bool emojiOnly: false
    property bool builtInOnly: false
    property bool rememberChoice: true
    property bool sendImmediately: false
    property bool gifMode: false
    property bool loading: false
    property string loadError: ""
    property var available: []
    property var recents: []
    property var results: []
    property Item origin
    // Where the message is written. Send and the text in it take a click at once, also while this is open.
    property Item messageBar
    property bool quick: false
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    property bool serverAvailable: false
    property bool awaitingServer: false
    property bool composing: false
    readonly property int tileSize: tv ? 68 : quick ? 48 : 44
    readonly property int section: gifMode ? -1 : category.currentIndex
    readonly property var sections: {
        const icons=["view-grid", "document-open-recent", "network-server", "face-smile",
                     "system-users", "folder-nature", "food", "games-config-options", "globe",
                     "applications-other", "draw-star", "flag"]
        let order=[0,1,3,4,5,6,7,8,9,10,11]
        if (serverAvailable) order.unshift(2)
        if (allowGifs) order.splice(order.indexOf(1)+1,0,-1)
        return order.map(i=>i<0 ? {value:-1,label:qsTr("GIFs"),icon:"image-gif"} :
                         {value:i,label:category.model[i],icon:icons[i]})
    }
    readonly property bool quickSearch: !quick || available.length > 12
    readonly property bool anchored: quick && !!origin && !client.bigscreen
    readonly property bool allowGifs: !emojiOnly && !postId && client.canGif
    readonly property var categories: ["", "recent", "custom", "smileys-emotion", "people-body", "animals-nature",
                                        "food-drink", "activities", "travel-places", "objects", "symbols", "flags"]
    readonly property var tones: ["", "light", "medium_light", "medium", "medium_dark", "dark"]
    readonly property var rows: gifMode ? results : filterEmoji(available, categories[category.currentIndex], query.text)
    parent: Overlay.overlay
    x: anchored ? Math.max(12, Math.min(parent.width-width-12, origin.mapToItem(parent,origin.width,0).x-width))
                : Math.round(((parent?.width || 0) - width) / 2)
    y: anchored ? Math.max(12, origin.mapToItem(parent,0,0).y-height-8*ui.scale)
                : Math.round(((parent?.height || 0) - height) / 2)
    width: Math.min((tv ? 830 : 540)*u, (parent?.width || 800) - 32)
    readonly property int tileRows: Math.min(4,Math.max(1,Math.ceil(available.length / grid.columns)))
    height: Math.min((tv ? 506 : quick ? (quickSearch ? 192 : 145) + tileSize*tileRows : 520)*u, (parent?.height || 800) - 32)
    font.pixelSize: Math.round(14 * ui.scale)
    padding: Math.round(16 * ui.scale)
    modal: true
    // A window keeps its light while something is picked for a message.
    Overlay.modal: Rectangle {
        id: shade
        color: picker.tv ? "#77020710" : "transparent"
        // Any other click beside the picker only closes it.
        containmentMask: QtObject {
            function contains(at: point): bool { return !picker.forBar(at,shade) }
        }
        Item {
            anchors.fill: parent
            containmentMask: QtObject {
                function contains(at: point): bool { return picker.forBar(at,shade) }
            }
            // No tips from under the picker. One that fades out takes the next click from it.
            HoverHandler { blocking: true }
            // Sees the press first and leaves it to what is under it.
            PointHandler {
                acceptedButtons: Qt.AllButtons
                onActiveChanged: {
                    if (!active) return
                    // The end of a fade would take the focus from what was clicked.
                    const fade=picker.exit
                    picker.exit=null
                    picker.close()
                    picker.exit=fade
                }
            }
        }
    }
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle { color: ui.bg; radius: (picker.tv ? 20 : 12)*picker.u; border.color: ui.line }
    onOpened: {
        if (tv || (quick && !quickSearch)) focusGrid()
        else query.forceActiveFocus(Qt.TabFocusReason)
    }
    onClosed: {
        const writing=composing && !client.bigscreen
        search.stop()
        timeout.stop()
        gifMode = false
        loading = false
        awaitingServer = false
        composing = false
        serverAvailable = false
        available = []
        recents = []
        results = []
        query.clear()
        postId = ""
        if (quick && origin?.visible && origin.enabled && client.bigscreen)
            origin.forceActiveFocus(Qt.TabFocusReason)
        else if (writing && origin?.visible) backToMessage()
        quick = false
        origin = null
    }
    onAllowGifsChanged: if (!allowGifs && gifMode) setMode(false)
    onRowsChanged: {
        grid.currentIndex = rows.length ? 0 : -1
        grid.positionViewAtBeginning()
    }

    // Over the chat bar, with neither this nor one of its own menus in between.
    function forBar(at,shade) {
        if (tv || !composing || !messageBar) return false
        const over=item=>!!item?.visible && item.contains(item.mapFromItem(parent,at))
        return over(messageBar) && !over(origin) && !parent.children.some(item=>item!==shade && over(item))
    }
    function focusGrid() {
        const hasResults=grid.count>0
        if (hasResults && grid.currentIndex<0) grid.currentIndex=0
        const destination=hasResults ? grid : tv && !gifMode && !query.text ? rail : query
        destination.forceActiveFocus(Qt.TabFocusReason)
    }
    function forMessage(button) {
        origin=button
        start("",true)
    }
    function pick(targetId = "") {
        origin=null
        start(targetId,false)
    }
    function start(targetId,chatInput) {
        composing=chatInput
        postId=targetId
        gifMode=false
        loadError=""
        query.clear()
        serverAvailable=!builtInOnly && client.serverEmojiRows().length>0
        awaitingServer=!builtInOnly && !serverAvailable
        applySection(serverAvailable ? 2 : 0)
        open()
    }
    function applySection(value) {
        quick=composing && value===2
        category.currentIndex=Math.max(0,value)
        if (quick) {
            available=client.serverEmojiRows()
            return
        }
        const all=client.emojiRows()
        available=builtInOnly ? all.filter(e=>!e.id) : all
        const byName=new Map(available.map(e=>[e.name,e]))
        recents=client.recentEmoji().map(name=>byName.get(name)).filter(Boolean)
    }
    function selectSection(value) {
        if (value<0 && !allowGifs) return
        awaitingServer=false
        search.stop()
        timeout.stop()
        if (query.text) query.clear()
        loadError=""
        results=[]
        loading=false
        gifMode=value<0
        applySection(value)
        if (gifMode) findGifs()
        if (tv) focusGrid()
        else query.forceActiveFocus(Qt.TabFocusReason)
    }
    function setMode(gifs) {
        if (gifMode!==gifs) selectSection(gifs ? -1 : serverAvailable ? 2 : 0)
    }
    function refreshServer() {
        if (!visible || builtInOnly) return
        const saved=grid.currentIndex
        serverAvailable=client.serverEmojiRows().length>0
        const initial=awaitingServer && serverAvailable && !query.text && !gifMode && saved<=0
        if (initial) awaitingServer=false
        if (gifMode) return
        applySection(initial ? 2 : section)
        if (!initial && saved>=0 && saved<grid.count) {
            grid.currentIndex=saved
            grid.positionViewAtIndex(saved,GridView.Contain)
        }
    }
    function filterEmoji(source, section, searchText) {
        if (!source.length) return []
        const term = searchText.toLowerCase().trim().replace(/:/g, "").replace(/\s+/g, "_")
        let data = source
        if (section === "recent") data = recents
        else if (section === "custom") data = data.filter(x => !!x.id)
        else if (section) data = data.filter(x => x.group === section)
        if (term) {
            let exact = [], matches = []
            for (const e of data) {
                const keys = (e.aliases || e.name).toLowerCase()
                if (keys.startsWith(term) || keys.includes("," + term) || e.symbol === term) exact.push(e)
                else if (keys.includes(term)) matches.push(e)
            }
            return exact.concat(matches)
        }
        if (!section && recents.length) {
            const names = new Set(recents.map(x => x.name))
            return recents.concat(data.filter(x => !names.has(x.name)))
        }
        return data
    }
    function findGifs() {
        if (!gifMode || !allowGifs || !visible) return
        search.stop()
        loadError = ""
        results = []
        loading = true
        timeout.restart()
        media.searchGif(query.text.trim().slice(0, 100))
    }
    function choose(index) {
        awaitingServer=false
        const item = rows[index]
        if (!item) return
        if (quick) {
            if (!item.id || client.composerBusy) return
            client.noteEmoji(item.name)
            insert(":" + item.name + ":")
            return
        }
        const pid = postId
        if (gifMode) {
            if (!allowGifs || !item.url) return
            close()
            if (sendImmediately) room.sendGif(item.url)
            else insert("![gif](" + item.url + ") ")
        } else {
            const result = item.id ? item : extras.emojiVariant(item.name, tones[tone.currentIndex] || "")
            if (!postId && !builtInOnly && rememberChoice) client.noteEmoji(item.name)
            close()
            if (pid) room.react(pid, result.name)
            else {
                pickedEmoji(result.name, item.id || "")
                insert(":" + result.name + ": ")
            }
        }
    }

    Timer { id: search; interval: 450; onTriggered: picker.findGifs() }
    Timer {
        id: timeout
        interval: 16500
        onTriggered: { picker.loading = false; picker.loadError = qsTr("Giphy did not respond. Try again.") }
    }
    Connections {
        target: media
        function onGifs(data) {
            if (!picker.visible || !picker.gifMode || !picker.allowGifs || search.running) return
            picker.results = data
            picker.loading = false
            timeout.stop()
        }
        function onGifsFailed(why) {
            if (!picker.visible || !picker.gifMode || search.running) return
            picker.loading = false
            picker.loadError = why
            timeout.stop()
        }
    }
    Connections {
        target: client
        function onEmojiChanged() { picker.refreshServer() }
        function onSessionEnded() {
            picker.close()
            picker.recents = []
            tone.currentIndex = 0
        }
    }

    contentItem: ColumnLayout {
        spacing: 9 * ui.scale
        RowLayout {
            visible: picker.tv
            Layout.fillWidth: true
            ExtraText {
                text: picker.gifMode ? (picker.sendImmediately ? qsTr("Choose a GIF to send now") : qsTr("GIFs")) :
                      picker.postId ? qsTr("Add a reaction") : picker.section===2 && ui.serverName ?
                      qsTr("%1 emoji").arg(ui.serverName) : qsTr("Choose an emoji")
                maximumLineCount: 1
                elide: Text.ElideRight
                font.pixelSize: Math.round(23*picker.u)
                font.weight: Font.DemiBold
            }
            TvHint {
                visible: ui.remoteDigits && !query.activeFocus && picker.width>655*picker.u
                button: "2–9"; action: qsTr("Search")
            }
            TvHint { button: qsTr("Back"); action: qsTr("Close") }
        }
        RowLayout {
            visible: !picker.tv
            Layout.fillWidth: true
            ExtraText {
                text: picker.quick ? (ui.serverName ? qsTr("%1 emoji").arg(ui.serverName) : qsTr("Server emoji")) :
                      picker.gifMode && picker.sendImmediately ? qsTr("Select a GIF to send now") : picker.emojiOnly ? qsTr("Choose an emoji") :
                      picker.postId ? qsTr("Add a reaction") : qsTr("Add an expression")
                maximumLineCount: 1
                elide: Text.ElideRight
                font.pixelSize: Math.round(18 * ui.scale)
                font.weight: Font.DemiBold
            }
            PanelButton {
                id: allEmoji
                objectName: "allExpressions"
                visible: picker.quick
                text: picker.allowGifs ? qsTr("All emoji and GIFs") : qsTr("All emoji")
                readonly property Item tvDown: picker.quickSearch ? query : grid
                Keys.onPressed: event=>{
                    if (event.key === Qt.Key_Select) { click(); event.accepted = true }
                    else if (event.key === Qt.Key_Down) {
                        tvDown.forceActiveFocus(Qt.TabFocusReason)
                        event.accepted = true
                    }
                }
                onClicked: picker.selectSection(0)
            }
            RowLayout {
                visible: !picker.quick && picker.allowGifs
                Button {
                    text: qsTr("Emoji")
                    checkable: true
                    checked: !picker.gifMode
                    onClicked: picker.setMode(false)
                }
                Button {
                    text: qsTr("GIFs")
                    checkable: true
                    checked: picker.gifMode
                    onClicked: picker.setMode(true)
                }
            }
            ToolButton {
                text: qsTr("Close")
                display: AbstractButton.IconOnly
                icon.name: "window-close"
                icon.color: ui.fg
                onClicked: picker.close()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: picker.tv || picker.quickSearch
            PanelButton {
                id: toneButton
                objectName: "emojiTone"
                visible: picker.tv && !picker.gifMode && picker.section!==2
                Layout.preferredWidth: 178*picker.u
                text: tone.currentText
                icon.name: "draw-brush"
                onClicked: tone.currentIndex=(tone.currentIndex+1)%picker.tones.length
                Keys.onPressed: event=>{
                    if (event.key===Qt.Key_Right) query.forceActiveFocus(Qt.TabFocusReason)
                    else if (event.key===Qt.Key_Down) rail.forceActiveFocus(Qt.TabFocusReason)
                    else if (event.key===Qt.Key_Select) click()
                    else return
                    event.accepted=true
                }
            }
            TextField {
                id: query
                objectName: "expressionQuery"
                readonly property bool remoteEntry: picker.tv && ui.remoteDigits
                Component.onCompleted: remotePad.remoteEditor(query,remoteEntry)
                onRemoteEntryChanged: remotePad.remoteEditor(query,remoteEntry)
                onActiveFocusChanged: if (activeFocus && remoteEntry) Qt.inputMethod.hide()
                readonly property Item tvUp: toneButton.visible ? toneButton : rail
                readonly property Item tvDown: grid.count ? grid : rail
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                placeholderText: picker.section===2 ? qsTr("Search server emoji") : picker.gifMode ? qsTr("Search Giphy") : qsTr("Search emoji")
                color: ui.fg
                placeholderTextColor: ui.muted
                font.pixelSize: Math.round((client.bigscreen ? 17 : 14) * ui.scale)
                background: Rectangle {
                    implicitHeight: (client.bigscreen ? 42 : 34) * ui.scale
                    radius: 7 * ui.scale
                    color: ui.panel
                    border.color: query.activeFocus ? ui.accent : ui.line
                    border.width: query.activeFocus ? Math.ceil(2*ui.scale) : 1
                }
                maximumLength: 100
                onTextEdited: {
                    picker.awaitingServer=false
                    if (picker.gifMode) {
                        picker.results = []
                        picker.loading = true
                        search.restart()
                    }
                }
                onAccepted: {
                    if (picker.gifMode && !picker.results.length) picker.findGifs()
                    else if (picker.tv) picker.focusGrid()
                    else picker.choose(grid.currentIndex)
                }
                Keys.onDownPressed: if (grid.count) grid.forceActiveFocus(Qt.TabFocusReason)
                Keys.onLeftPressed: event=>{
                    if (picker.tv && cursorPosition===0) (toneButton.visible ? toneButton : rail).forceActiveFocus(Qt.TabFocusReason)
                    else event.accepted=false
                }
            }
            ActionIcon {
                visible: !!query.text
                glyph: "edit-clear"
                tip: qsTr("Clear")
                readonly property Item tvDown: grid.count ? grid : rail
                readonly property Item tvLeft: query
                onClicked: {
                    query.clear()
                    if (picker.gifMode) picker.findGifs()
                    query.forceActiveFocus()
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !picker.tv && !picker.gifMode && !picker.quick
            ComboBox {
                id: category
                onActivated: picker.awaitingServer=false
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Accessible.name: qsTr("Category")
                model: [qsTr("All emoji"), qsTr("Recent"), qsTr("Server emoji"), qsTr("Smileys"), qsTr("People"),
                        qsTr("Nature"), qsTr("Food"), qsTr("Activities"), qsTr("Travel"), qsTr("Objects"),
                        qsTr("Symbols"), qsTr("Flags")]
            }
            ComboBox {
                id: tone
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Accessible.name: qsTr("Skin tone")
                model: [qsTr("Default tone"), qsTr("Light"), qsTr("Medium light"), qsTr("Medium"),
                        qsTr("Medium dark"), qsTr("Dark")]
            }
        }
        Kirigami.Separator { Layout.fillWidth: true }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12*picker.u
            TvEmojiSections {
                id: rail
                visible: picker.tv
                Layout.preferredWidth: 178*picker.u
                Layout.fillHeight: true
                sections: picker.sections
                selected: picker.section
                emojiSearch: query
                onChoose: value=>picker.selectSection(value)
                onReturnToGrid: picker.focusGrid()
            }
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                Layout.minimumHeight: 0
                BusyIndicator { anchors.centerIn: parent; running: picker.loading && picker.visible; visible: running }
                ExtraText {
                    anchors.centerIn: parent
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    color: ui.muted
                    visible: !picker.loading && !grid.count
                    text: picker.gifMode ? picker.loadError || qsTr("No GIFs found.") :
                          category.currentIndex === 1 ? qsTr("Emoji you use during this session appear here.") :
                          category.currentIndex === 2 ? qsTr("No matching emoji on this server.") : qsTr("No matching emoji.")
                }
                GridView {
                    id: grid
                    objectName: "expressionGrid"
                    readonly property bool handlesDpad: true
                    readonly property Item emojiSearch: query
                    readonly property int columns: Math.max(1, Math.floor(width / ((picker.gifMode ? 150 : picker.tileSize) * ui.scale)))
                    anchors.fill: parent
                    anchors.rightMargin: picker.tv ? 5*picker.u : 8
                    activeFocusOnTab: activeFocus || count > 0
                    clip: true
                    cellWidth: Math.floor(width / columns)
                    cellHeight: Math.round((picker.gifMode ? 106 : picker.tileSize) * ui.scale)
                    model: picker.rows
                    reuseItems: true
                    cacheBuffer: 0
                    boundsBehavior: Flickable.StopAtBounds
                    WheelScroll { view: grid }
                    readonly property int pageRows: Math.max(1,Math.floor((height+2*picker.u)/cellHeight))
                    function move(key) {
                        const i=currentIndex
                        if (key===Qt.Key_Menu || (key===Qt.Key_Left && i%columns===0))
                            rail.forceActiveFocus(Qt.TabFocusReason)
                        else if (key===Qt.Key_Up && i<columns) query.forceActiveFocus(Qt.TabFocusReason)
                        else if (key===Qt.Key_Left) currentIndex=i-1
                        else if (key===Qt.Key_Right) currentIndex=Math.min(count-1,i+1)
                        else if (key===Qt.Key_Down) {
                            if (Math.floor(i/columns)<Math.floor((count-1)/columns))
                                currentIndex=Math.min(count-1,i+columns)
                        }
                        else if (key===Qt.Key_Up) currentIndex=i-columns
                        else if (key===Qt.Key_PageUp || key===Qt.Key_ChannelUp)
                            currentIndex=Math.max(0,i-pageRows*columns)
                        else if (key===Qt.Key_PageDown || key===Qt.Key_ChannelDown)
                            currentIndex=Math.min(count-1,i+pageRows*columns)
                        else if (key===Qt.Key_Home) currentIndex=0
                        else if (key===Qt.Key_End) currentIndex=count-1
                        else return false
                        picker.awaitingServer=false
                        if (currentIndex!==i) positionViewAtIndex(currentIndex,GridView.Contain)
                        return true
                    }
                    Keys.onPressed: event => {
                        if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select, Qt.Key_Space].includes(event.key)) {
                            if (!event.isAutoRepeat) picker.choose(currentIndex)
                            event.accepted = true
                        } else if (picker.tv) {
                            event.accepted=move(event.key)
                        } else if (event.key === Qt.Key_Up && currentIndex < columns) {
                            const above = picker.quickSearch ? query : allEmoji
                            above.forceActiveFocus(Qt.TabFocusReason)
                            event.accepted = true
                        } else if (event.key === Qt.Key_Left && currentIndex % columns === 0 && !picker.gifMode) {
                            if (picker.quick) allEmoji.forceActiveFocus(Qt.TabFocusReason)
                            else category.forceActiveFocus(Qt.TabFocusReason)
                            event.accepted = true
                        } else if (event.key === Qt.Key_Down && currentIndex + columns >= count) {
                            currentIndex = count - 1
                            event.accepted = true
                        }
                    }
                    delegate: Item {
                        id: cell
                        readonly property bool handlesDpad: true
                        readonly property Item emojiSearch: query
                        required property int index
                        required property var modelData
                        readonly property var entry: picker.gifMode || modelData.id ? modelData :
                                                     extras.emojiVariant(modelData.name, picker.tones[tone.currentIndex] || "")
                        width: grid.cellWidth
                        height: grid.cellHeight
                        Accessible.role: Accessible.Button
                        Accessible.onPressAction: picker.choose(index)
                        Accessible.name: picker.gifMode ? qsTr("GIF %1").arg(index + 1) : entry.name || ""
                        HoverHandler {
                            id: hover
                            onHoveredChanged: if (hovered) grid.currentIndex = cell.index
                        }
                        TapHandler {
                            // The press is the picker's alone. Otherwise a button in the chat behind it is pressed too.
                            gesturePolicy: TapHandler.ReleaseWithinBounds
                            onTapped: picker.choose(cell.index)
                        }
                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: picker.tv ? 3*picker.u : 0
                            radius: picker.tv ? 12*picker.u : 6
                            color: cell.GridView.isCurrentItem ? ui.tint : picker.tv ? ui.panel : "transparent"
                            border.color: cell.GridView.isCurrentItem && (grid.activeFocus || hover.hovered) ? ui.accent : "transparent"
                            border.width: client.bigscreen ? Math.ceil(2.5 * ui.scale) : 2
                        }
                        Text {
                            anchors.centerIn: parent
                            text: cell.entry.id ? "" : (cell.entry.symbol || "")
                            textFormat: Text.PlainText
                            font.family: "Noto Color Emoji"
                            font.pixelSize: Math.round((picker.tv ? 36 : 26)*picker.u)
                            color: ui.fg
                        }
                        Loader {
                            anchors.fill: parent
                            anchors.margins: picker.tv ? Math.ceil(10*picker.u) : 3
                            active: picker.gifMode || !!cell.entry.id
                            sourceComponent: picker.gifMode ? gif : custom
                            Component {
                                id: custom
                                Picture {
                                    path: picker.visible && cell.entry?.id ? "emoji/" + cell.entry.id + "/image" : ""
                                    fillMode: Image.PreserveAspectFit
                                    Label {
                                        visible: parent.status!==Image.Ready && picker.tv
                                        anchors.centerIn: parent
                                        width: parent.width
                                        text: cell.entry?.name || ""
                                        textFormat: Text.PlainText
                                        horizontalAlignment: Text.AlignHCenter
                                        elide: Text.ElideRight
                                        font.pixelSize: Math.round(14*picker.u)
                                        color: ui.fg
                                    }
                                }
                            }
                            Component {
                                id: gif
                                Picture {
                                    visible: picker.visible && picker.allowGifs
                                    path: visible ? media.searchKey(cell.entry.thumb || "") : ""
                                    marked: true
                                    playing: visible && client.settings.autoplayGifs !== false
                                }
                            }
                        }
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 14*picker.u
            ExtraText {
                color: picker.tv ? ui.fg : ui.muted
                font.pixelSize: Math.round((picker.tv ? 17 : 14)*picker.u)
                maximumLineCount: 1
                elide: Text.ElideRight
                text: picker.gifMode ? qsTr("Powered by GIPHY") :
                      grid.currentItem?.entry?.name ? ":" + grid.currentItem.entry.name + ":" : " "
            }
            ExtraText {
                visible: picker.tv && grid.count>0
                Layout.fillWidth: false
                color: ui.muted
                text: qsTr("%1 of %2").arg(grid.currentIndex+1).arg(grid.count)
            }
            TvHint { visible: picker.tv && grid.activeFocus && picker.width>675*picker.u; button: ui.menuKey; action: qsTr("Categories") }
            TvHint { visible: picker.tv && grid.activeFocus && grid.count>grid.pageRows*grid.columns; button: "CH ±"; action: qsTr("Page") }
            TvHint { visible: picker.tv; button: qsTr("OK"); action: rail.activeFocus ? qsTr("Open") : picker.postId ? qsTr("React") :
                     picker.gifMode && picker.sendImmediately ? qsTr("Send") : picker.emojiOnly ? qsTr("Choose") : qsTr("Insert") }
        }
    }
}
