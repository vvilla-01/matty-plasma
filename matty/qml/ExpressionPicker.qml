pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Popup {
    id: picker
    signal insert(string text)
    signal quickClosed()
    property string postId: ""
    property bool emojiOnly: false
    property bool builtInOnly: false
    property bool sendImmediately: false
    property bool gifMode: false
    property bool loading: false
    property string loadError: ""
    property var available: []
    property var recents: []
    property var results: []
    property Item origin
    property bool quick: false
    readonly property int tileSize: quick ? (client.bigscreen ? 66 : 48) : 44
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
    width: Math.min((quick && client.bigscreen ? 670 : 540) * ui.scale, (parent?.width || 800) - 32)
    readonly property int tileRows: Math.min(4,Math.max(1,Math.ceil(available.length / grid.columns)))
    height: Math.min((quick ? (quickSearch ? 192 : 145) + tileSize*tileRows : 520) * ui.scale, (parent?.height || 800) - 32)
    font.pixelSize: Math.round(14 * ui.scale)
    padding: Math.round(16 * ui.scale)
    modal: true
    Overlay.modal: Rectangle { color: "#77020710" }
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle { color: ui.bg; radius: 12 * ui.scale; border.color: ui.line }
    onOpened: (quick && (client.bigscreen || !quickSearch) ? grid : query).forceActiveFocus(Qt.TabFocusReason)
    onClosed: {
        search.stop()
        timeout.stop()
        gifMode = false
        loading = false
        available = []
        results = []
        query.clear()
        postId = ""
        if (quick && origin?.visible && origin.enabled && client.bigscreen)
            origin.forceActiveFocus(Qt.TabFocusReason)
        else if (quick && origin?.visible && !client.bigscreen) quickClosed()
        quick = false
        origin = null
    }
    onAllowGifsChanged: if (!allowGifs && gifMode) setMode(false)
    onRowsChanged: {
        grid.currentIndex = rows.length ? 0 : -1
        grid.positionViewAtBeginning()
    }

    function forMessage(button) {
        const serverRows = client.serverEmojiRows()
        if (!serverRows.length) { pick(); return }
        origin = button
        postId = ""
        quick = true
        gifMode = false
        query.clear()
        category.currentIndex = 2
        available = serverRows
        open()
    }
    function pick(targetId = "") {
        quick = false
        postId = targetId
        gifMode = false
        category.currentIndex = 0
        query.clear()
        const all = client.emojiRows()
        available = builtInOnly ? all.filter(e=>!e.id) : all
        recents = client.recentEmoji().map(name=>available.find(e=>e.name===name)).filter(Boolean)
        if (visible) query.forceActiveFocus(Qt.TabFocusReason)
        else open()
    }
    function setMode(gifs) {
        if (gifMode === gifs || (gifs && !allowGifs)) return
        search.stop()
        timeout.stop()
        query.clear()
        gifMode = gifs
        category.currentIndex = 0
        loadError = ""
        query.forceActiveFocus(Qt.TabFocusReason)
        if (gifMode) findGifs()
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
            if (sendImmediately) client.sendGif(item.url)
            else insert("![gif](" + item.url + ") ")
        } else {
            const result = item.id ? item : extras.emojiVariant(item.name, tones[tone.currentIndex] || "")
            if (!postId && !builtInOnly) client.noteEmoji(item.name)
            close()
            if (pid) client.react(pid, result.name)
            else insert(":" + result.name + ": ")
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
    }
    Connections {
        target: client
        function onSessionEnded() {
            picker.close()
            picker.recents = []
            tone.currentIndex = 0
        }
    }

    contentItem: ColumnLayout {
        spacing: 9 * ui.scale
        RowLayout {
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
                onClicked: picker.pick()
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
            visible: picker.quickSearch
            TextField {
                id: query
                objectName: "expressionQuery"
                readonly property Item tvUp: picker.quick ? allEmoji : null
                readonly property Item tvDown: grid.count ? grid : category.visible ? category : null
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                placeholderText: picker.quick ? qsTr("Search server emoji") : picker.gifMode ? qsTr("Search Giphy") : qsTr("Search emoji")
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
                    if (picker.gifMode) {
                        picker.results = []
                        picker.loading = true
                        search.restart()
                    }
                }
                onAccepted: {
                    if (picker.gifMode && !picker.results.length) picker.findGifs()
                    else picker.choose(grid.currentIndex)
                }
                Keys.onDownPressed: if (grid.count) grid.forceActiveFocus(Qt.TabFocusReason)
            }
            ToolButton {
                visible: !!query.text
                icon.name: "edit-clear"
                text: qsTr("Clear")
                display: AbstractButton.IconOnly
                onClicked: {
                    query.clear()
                    if (picker.gifMode) picker.findGifs()
                    query.forceActiveFocus()
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !picker.gifMode && !picker.quick
            ComboBox {
                id: category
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
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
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
                readonly property int columns: Math.max(1, Math.floor(width / ((picker.gifMode ? 150 : picker.tileSize) * ui.scale)))
                anchors.fill: parent
                anchors.rightMargin: 16
                activeFocusOnTab: count > 0
                clip: true
                cellWidth: Math.floor(width / columns)
                cellHeight: Math.round((picker.gifMode ? 106 : picker.tileSize) * ui.scale)
                model: picker.rows
                reuseItems: true
                cacheBuffer: 0
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { parent: grid.parent; anchors.right: parent.right; height: parent.height }
                Keys.onPressed: event => {
                    if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select, Qt.Key_Space].includes(event.key)) {
                        picker.choose(currentIndex)
                        event.accepted = true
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
                    TapHandler { onTapped: picker.choose(cell.index) }
                    Rectangle {
                        anchors.fill: parent
                        radius: 6
                        color: cell.GridView.isCurrentItem ? ui.tint : "transparent"
                        border.color: cell.GridView.isCurrentItem && (grid.activeFocus || hover.hovered) ? ui.accent : "transparent"
                        border.width: client.bigscreen ? Math.ceil(2.5 * ui.scale) : 2
                    }
                    Text {
                        anchors.centerIn: parent
                        text: cell.entry.id ? "" : (cell.entry.symbol || "")
                        textFormat: Text.PlainText
                        font.family: "Noto Color Emoji"
                        font.pixelSize: Math.round(26 * ui.scale)
                        color: ui.fg
                    }
                    Loader {
                        anchors.fill: parent
                        anchors.margins: picker.quick && client.bigscreen ? Math.ceil(7*ui.scale) : 3
                        active: picker.gifMode || !!cell.entry.id
                        sourceComponent: picker.gifMode ? gif : custom
                        Component {
                            id: custom
                            Picture {
                                path: picker.visible && cell.entry?.id ? "emoji/" + cell.entry.id + "/image" : ""
                                fillMode: Image.PreserveAspectFit
                            }
                        }
                        Component {
                            id: gif
                            Picture {
                                visible: picker.visible && picker.allowGifs
                                path: visible ? media.gifKey(cell.entry.thumb || "") : ""
                                playing: visible && client.settings.autoplayGifs !== false
                            }
                        }
                    }
                }
            }
        }
        ExtraText {
            color: ui.muted
            maximumLineCount: 1
            elide: Text.ElideRight
            text: picker.gifMode ? qsTr("Powered by GIPHY") :
                  grid.currentItem?.entry?.name ? ":" + grid.currentItem.entry.name + ":" : " "
        }
    }
}
