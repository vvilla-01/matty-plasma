pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// The sounds of the server, played into the reader's Mumble channel. On the desktop
// a sound can also have a key. Plasma holds it, so it works in front of other programs.
C.Dialog {
    id: board
    objectName: "soundboard"
    property Item origin
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property var sounds: plugin.soundboard
    readonly property var phase: sounds.phase
    // How much of the reader's sound has played, or is left of their wait. Told when one of
    // them begins and with each second of a wait, and in between it runs on with the picture.
    property real part: 0
    readonly property bool keysOffered: !tv && shortcuts.offered
    readonly property bool searching: sounds.sounds.length >= 9
    readonly property var rows: {
        const words = searching ? query.text.trim().toLowerCase() : ""
        return words ? sounds.sounds.filter(s => [s.name, s.owner, s.emoji].some(x => x.toLowerCase().includes(words)))
                     : sounds.sounds
    }
    function openFrom(item) {
        if (!sounds.available) return
        origin = item
        query.clear()
        open()
    }
    function play(index) {
        const sound = rows[index]
        if (sound) sounds.play(sound.id)
    }
    title: qsTr("Soundboard")
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    popupType: C.Popup.Item
    width: Math.min(640*u, ui.width-36)
    height: Math.min(540*u, ui.height-36)
    padding: 18*u
    modal: true
    focus: true
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    background: Rectangle { radius: board.tv ? 0 : 15*board.u; color: ui.bg; border.color: ui.line; border.width: board.tv ? 0 : 1 }
    PageFrame { id: frame; popup: board; above: 12*board.u; below: 16*board.u }
    footer: ColumnLayout {
        visible: board.tv
        PageFoot { Layout.fillWidth: true; Layout.margins: frame.edge; Layout.topMargin: 0; select: qsTr("Play") }
    }
    onAboutToShow: sounds.show(true)
    onOpened: grid.forceActiveFocus(Qt.TabFocusReason)
    onClosed: {
        plugin.soundboard.show(false)
        if (origin?.visible && origin.enabled) origin.forceActiveFocus(Qt.TabFocusReason)
        origin = null
    }
    onPhaseChanged: {
        run.stop()
        part = phase.part || 0
        if (!visible || !phase.left) return
        run.to = phase.state === "playing" ? 1 : 0
        run.duration = phase.left
        run.start()
    }
    NumberAnimation { id: run; target: board; property: "part" }
    Connections {
        target: board.sounds
        function onChanged() { if (board.visible && !board.sounds.available) board.close() }
    }

    component Words: C.Label {
        textFormat: Text.PlainText
        color: ui.fg
        elide: Text.ElideRight
        font.pixelSize: Math.round((board.tv ? 17 : 14)*board.u)
    }

    header: ColumnLayout {
        spacing: 3*board.u
        PageTop {
            id: pageTop
            visible: board.tv
            Layout.fillWidth: true
            Layout.margins: frame.edge
            Layout.bottomMargin: 10*board.u
            glyph: "music-note-16th"
            title: board.title
            busy: board.visible && board.sounds.loading && !board.sounds.loaded
            onDismissed: board.close()
            closeButton.enabled: true
            closeButton.tvDown: query.visible ? query : grid
            closeButton.tvLeft: closeButton.tvDown
        }
        RowLayout {
            visible: !board.tv
            Layout.fillWidth: true
            Layout.margins: board.padding
            Layout.bottomMargin: 0
            spacing: 10*board.u
            Words {
                Layout.fillWidth: true
                text: board.title
                font.pixelSize: Math.round(19*board.u)
                font.weight: Font.DemiBold
            }
            C.BusyIndicator {
                visible: running
                running: board.visible && board.sounds.loading && !board.sounds.loaded
                implicitWidth: 24*board.u
                implicitHeight: implicitWidth
            }
        }
        Words {
            objectName: "soundboardNote"
            Layout.fillWidth: true
            Layout.leftMargin: board.padding
            Layout.rightMargin: board.padding
            // Keep the sounds where they are while this comes and goes.
            Layout.preferredHeight: Math.max(implicitHeight, 22*board.u)
            wrapMode: Text.Wrap
            maximumLineCount: 3
            color: board.sounds.said || board.phase.state === "off" ? ui.fg : ui.muted
            text: board.sounds.said || board.sounds.trouble || board.sounds.note
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    }

    contentItem: ColumnLayout {
        spacing: 10*board.u
        EntryField {
            id: query
            objectName: "soundboardSearch"
            visible: board.searching
            prose: true
            font.pixelSize: Math.round(14*board.u)
            placeholderText: qsTr("Search sounds")
            maximumLength: 64
            readonly property Item tvDown: grid
            readonly property Item tvUp: board.tv ? pageTop.closeButton.item : query
            onTextChanged: grid.go(0)
            onAccepted: if (grid.count) grid.forceActiveFocus(Qt.TabFocusReason)
            Keys.onDownPressed: grid.forceActiveFocus(Qt.TabFocusReason)
        }
        GridView {
            id: grid
            objectName: "soundboardGrid"
            readonly property bool handlesDpad: true
            readonly property real room: width - (board.tv ? 0 : 8*board.u)  // Beside the scroll bar.
            readonly property int columns: Math.max(1, Math.floor(room/((board.tv ? 170 : 142)*board.u)))
            Layout.fillWidth: true
            Layout.fillHeight: true
            activeFocusOnTab: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            cellWidth: Math.floor(room/columns)
            cellHeight: Math.round((board.tv ? 142 : 118)*board.u)
            model: board.rows
            // A changed list starts at its first sound. Then the reader's own place is looked up.
            property string place: ""
            property int spot: 0
            function go(index) {
                currentIndex = spot = index
                place = board.rows[index]?.id || ""
            }
            function comeBack() {
                const index = board.rows.findIndex(s => s.id === place)
                if (count) go(index >= 0 ? index : Math.min(spot, count-1))
            }
            onModelChanged: Qt.callLater(comeBack)
            WheelScroll { view: grid }
            Keys.onPressed: event => {
                const index = currentIndex
                if ([Qt.Key_Select, Qt.Key_Enter, Qt.Key_Return, Qt.Key_Space].includes(event.key)) {
                    if (!event.isAutoRepeat) board.play(index)
                } else if (event.key === Qt.Key_Menu && board.keysOffered && currentItem) {
                    keyMenu.openFor(board.rows[index], currentItem)
                } else if (event.key === Qt.Key_Left) go(Math.max(0, index-1))
                else if (event.key === Qt.Key_Right) go(Math.min(count-1, index+1))
                else if (event.key === Qt.Key_Up) {
                    if (index >= columns) go(index-columns)
                    else if (query.visible) query.forceActiveFocus(Qt.TabFocusReason)
                    else if (board.tv) pageTop.closeButton.takeFocus()
                } else if (event.key === Qt.Key_Down) {
                    if (Math.floor(index/columns) < Math.floor((count-1)/columns)) go(Math.min(count-1, index+columns))
                    else if (dismiss.visible) dismiss.forceActiveFocus(Qt.TabFocusReason)
                } else if ([Qt.Key_Back, Qt.Key_Close].includes(event.key)) board.close()
                else return
                event.accepted = true
            }
            delegate: Item {
                id: tile
                required property int index
                required property var modelData
                objectName: "sound" + index
                readonly property bool handlesDpad: true  // The grid has the keys.
                readonly property bool own: board.phase.id === modelData.id
                readonly property bool sounding: own && board.phase.state === "playing"
                readonly property bool lit: GridView.isCurrentItem && grid.activeFocus
                readonly property string key: shortcuts.keys[modelData.id] || ""
                readonly property bool asking: !!shortcuts.asking && shortcuts.asking === modelData.id
                width: grid.cellWidth
                height: grid.cellHeight
                Accessible.role: Accessible.Button
                Accessible.name: modelData.name
                Accessible.description: [modelData.length, modelData.owner, key].filter(Boolean).join(", ")
                Accessible.onPressAction: board.play(index)
                HoverHandler { id: hover }
                TapHandler {
                    gesturePolicy: TapHandler.ReleaseWithinBounds
                    onTapped: {
                        grid.go(tile.index)
                        board.play(tile.index)
                    }
                }
                TapHandler {
                    gesturePolicy: TapHandler.ReleaseWithinBounds
                    acceptedButtons: Qt.RightButton
                    enabled: board.keysOffered
                    onTapped: {
                        grid.go(tile.index)
                        keyMenu.openFor(tile.modelData, tile)
                    }
                }
                C.ToolTip.visible: hover.hovered && !keyMenu.visible && !!modelData.owner
                C.ToolTip.delay: 700
                C.ToolTip.text: qsTr("%1 · added by %2").arg(modelData.name).arg(modelData.owner)
                Rectangle {
                    id: face
                    anchors.fill: parent
                    anchors.margins: 4*board.u
                    radius: (board.tv ? 13 : 9)*board.u
                    clip: true
                    color: tile.sounding ? Qt.tint(ui.panel, Qt.alpha(ui.accent,.22)) : hover.hovered && !board.tv ? ui.subtle : ui.panel
                    border.color: tile.lit ? board.tv ? ui.fg : ui.accent : tile.sounding ? ui.accent : ui.line
                    border.width: tile.lit ? Math.ceil((board.tv ? 3 : 2)*board.u) : 1
                    Rectangle {
                        // How far the sound is, or how much of the wait after it is left.
                        objectName: "soundboardPart"
                        visible: tile.own && board.phase.part !== undefined
                        anchors.left: parent.left
                        anchors.bottom: parent.bottom
                        anchors.margins: face.border.width
                        height: Math.ceil(4*board.u)
                        width: visible ? (parent.width-2*face.border.width)*board.part : 0
                        radius: height/2
                        color: tile.sounding ? ui.accent : ui.muted
                    }
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 9*board.u
                        spacing: 3*board.u
                        opacity: tile.sounding || board.phase.state === "ready" ? 1 : .65
                        Item {
                            Layout.fillWidth: true
                            Layout.preferredHeight: (board.tv ? 46 : 36)*board.u
                            Text {
                                anchors.centerIn: parent
                                visible: !tile.modelData.image
                                text: tile.modelData.symbol
                                textFormat: Text.PlainText
                                font.family: "Noto Color Emoji"
                                font.pixelSize: Math.round((board.tv ? 36 : 28)*board.u)
                                color: ui.fg
                            }
                            Picture {
                                anchors.fill: parent
                                path: tile.modelData.image ? "emoji/" + tile.modelData.image + "/image" : ""
                            }
                        }
                        Words {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            text: tile.modelData.name
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            font.weight: Font.DemiBold
                        }
                        Words {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: tile.asking ? qsTr("Choose a key…") : tile.key || tile.modelData.length
                            color: tile.key || tile.asking ? ui.accent : ui.muted
                            font.pixelSize: Math.round((board.tv ? 14 : 12)*board.u)
                        }
                    }
                    ActionIcon {
                        objectName: "soundKey" + tile.index
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.margins: 2*board.u
                        visible: board.keysOffered && (hover.hovered || hovered)
                        focusPolicy: Qt.NoFocus
                        glyph: "input-keyboard"
                        tip: tile.key ? qsTr("Shortcut: %1").arg(tile.key) : qsTr("Set a shortcut")
                        onClicked: {
                            grid.go(tile.index)
                            if (tile.key) keyMenu.openFor(tile.modelData, tile)
                            else shortcuts.assign(tile.modelData.id, tile.modelData.name)
                        }
                    }
                }
            }
            Words {
                anchors.centerIn: parent
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: ui.muted
                visible: !grid.count && board.sounds.loaded && board.phase.why !== "not_in_voice"
                text: query.visible && query.text ? qsTr("No sound has that name.") : qsTr("There are no sounds yet.")
            }
        }
        RowLayout {
            visible: !board.tv
            Layout.fillWidth: true
            spacing: 8*board.u
            Words {
                objectName: "soundKeysNote"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                wrapMode: Text.Wrap
                maximumLineCount: 3
                color: ui.muted
                font.pixelSize: Math.round(12*board.u)
                text: shortcuts.trouble ? shortcuts.trouble : !shortcuts.offered ? "" :
                      Object.keys(shortcuts.keys).length ? qsTr("Shortcuts work in every app while you’re in voice on this server.") :
                      qsTr("Right-click a sound to give it a shortcut. It works in every app while you’re in voice on this server.")
            }
            PanelButton {
                id: all
                objectName: "soundKeysAll"
                visible: board.keysOffered && Object.keys(shortcuts.keys).length > 0
                text: qsTr("All shortcuts…")
                Keys.onUpPressed: grid.forceActiveFocus(Qt.TabFocusReason)
                onClicked: shortcuts.configure()
            }
            PanelButton {
                id: dismiss
                text: qsTr("Close")
                Keys.onUpPressed: grid.forceActiveFocus(Qt.TabFocusReason)
                onClicked: board.close()
            }
        }
    }
    C.Menu {
        id: keyMenu
        objectName: "soundKeyMenu"
        property var sound: ({})
        readonly property string key: shortcuts.keys[sound.id] || ""
        function openFor(row, item) {
            sound = row
            // The tile does not outlive a change of the list. The menu does.
            const at = item.mapToItem(grid, item.width/2, item.height/2)
            popup(grid, at.x, at.y)
        }
        C.MenuItem {
            text: qsTr("Play")
            icon.name: "media-playback-start"
            onTriggered: board.sounds.play(keyMenu.sound.id)
        }
        C.MenuItem {
            objectName: "soundKeySet"
            text: keyMenu.key ? qsTr("Change shortcut…") : qsTr("Set shortcut…")
            icon.name: "input-keyboard"
            enabled: !shortcuts.asking
            // Plasma only asks about a new one. System Settings changes one without losing it.
            onTriggered: keyMenu.key ? shortcuts.configure() : shortcuts.assign(keyMenu.sound.id, keyMenu.sound.name)
        }
        C.MenuItem {
            objectName: "soundKeyRemove"
            visible: !!keyMenu.key
            height: visible ? implicitHeight : 0
            text: qsTr("Remove shortcut")
            icon.name: "edit-delete"
            onTriggered: shortcuts.remove(keyMenu.sound.id)
        }
    }
}
