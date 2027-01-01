import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K
C.Dialog {
    id: pane
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property color ink: tv ? ui.fg : palette.windowText
    padding: 18*u
    font.pixelSize: (tv ? 17 : 14) * u
    title: pane.inCall ? qsTr("Mumble · %1").arg(ui.callName) : qsTr("Direct Mumble")
    width: Math.min(ui.width-36, 565*u)
    height: Math.min(ui.height-36, !inCall ? implicitHeight : 605*u)
    anchors.centerIn: parent
    background: Rectangle {
        color: ui.bg
        border.color: ui.line
        border.width: pane.tv ? 0 : 1
        radius: pane.tv ? 0 : 12*pane.u
    }
    PageFrame { id: frame; popup: pane; above: 20*pane.u; below: 16*pane.u }
    footer: ColumnLayout {
        visible: pane.tv
        PageFoot {
            Layout.fillWidth: true
            Layout.leftMargin: frame.edge
            Layout.rightMargin: frame.edge
            Layout.bottomMargin: frame.edge
        }
    }
    header: RowLayout {
        spacing: 12*pane.u
        PageTop {
            visible: pane.tv
            Layout.fillWidth: true
            Layout.leftMargin: frame.edge
            Layout.rightMargin: frame.edge
            Layout.topMargin: frame.edge
            glyph: "audio-headphones"
            title: pane.title
            leave: ""
            AdaptiveButton {
                id: dismiss
                objectName: "voiceClose"
                title: qsTr("Close")
                glyph: "dialog-close"
                tvDown: pane.inCall ? leave.item : server
                tvLeft: tvDown
                onTriggered: pane.close()
            }
        }
        C.Label {
            visible: !pane.tv
            Layout.leftMargin: pane.padding
            Layout.topMargin: pane.padding
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            textFormat: Text.PlainText
            elide: Text.ElideRight
            text: pane.title
            color: pane.ink
            font.pixelSize: 19*pane.u
            font.weight: Font.DemiBold
        }
        SheetCross { id: cross; objectName: "voiceCross"; edge: pane.padding; onClicked: pane.close() }
    }
    modal: true
    focus: true
    readonly property bool inCall: mumble.active
    readonly property bool recovering: mumble.reconnecting
    property var returnTo: null
    property bool otherServer: false
    function firstFocus() {
        if (opened) (inCall ? leave.item : server).forceActiveFocus(Qt.TabFocusReason)
    }
    onInCallChanged: {
        // A call opened from Setup or another server has no local join form.
        if (visible && !inCall && otherServer) close()
        else Qt.callLater(firstFocus)
    }
    // The focused microphone, output picker or room can disappear on a drop.
    onRecoveringChanged: if (recovering && client.bigscreen && opened) Qt.callLater(firstFocus)
    onAboutToShow: otherServer=ui.awayFromCall
    onOpened: {
        const site = client.servers.find(s=>s.url===client.site)
        server.text=site?.mumble||""
        pin.text=site?.sha256||""
        user.text=client.me.username || ""
        firstFocus()
    }
    onClosed: {
        password.clear()
        const origin = returnTo
        Qt.callLater(() => {
            if (pane.visible || !origin) return
            if (origin.visible && origin.enabled) origin.forceActiveFocus(Qt.TabFocusReason)
            else if (pane.otherServer) ui.returnFromActivity()
        })
        returnTo = null
    }
    Connections {
        target: ui
        function onActiveFocusItemChanged() {
            if (!pane.opened || !form.visible) return
            const item = ui.activeFocusItem
            if (![server, user, password, pin, save].includes(item)) return
            const view = form.contentItem
            const top = item.mapToItem(fields, 0, 0).y
            view.contentY = Math.max(0, Math.min(view.contentHeight - view.height,
                Math.min(top - 28*ui.scale, Math.max(view.contentY, top + item.height + 8 - view.height))))
        }
    }
    MumbleOutput {
        id: outputs
        z: pane.z+1
        onClosed: if (pane.recovering && pane.opened) Qt.callLater(pane.firstFocus)
    }
    component Copy: C.Label {
        textFormat: Text.PlainText
        color: pane.ink
        font.pixelSize: (pane.tv ? 17 : 14)*pane.u
    }
    component Field: EntryField {
        letters: 14*pane.u
        background: Rectangle {
            radius: 6*pane.u
            color: ui.panel
            border.width: parent.activeFocus ? Math.ceil(2*pane.u) : 1
            border.color: parent.activeFocus ? ui.accent : ui.line
        }
    }
    // On a television what to do is at the left, as on every page there, and the rest beside that.
    readonly property real sideWidth: Math.min(270*u, width*.3)
    contentItem: GridLayout {
        id: grid
        columns: pane.tv ? 2 : 1
        columnSpacing: 30*pane.u
        rowSpacing: 9*ui.scale
        // The arrow keys of a remote, by column. Main.qml asks for it.
        function tvStep(key) {
            if (!pane.tv || !pane.opened) return false
            const at = ui.activeFocusItem?.host ?? ui.activeFocusItem
            const left = item => item.mapToItem(grid, 0, 0).x < pane.sideWidth
            // From top to bottom, which is not the order they are written in below.
            const height = item => item.mapToItem(grid, 0, 0).y
            const all = arrows.controls(grid).sort((a, b) => height(a) - height(b))
            const mine = all.filter(x => left(x) === left(at))
            const go = item => { item?.forceActiveFocus(Qt.TabFocusReason); return true }
            if (key === Qt.Key_Up) return go(mine[mine.indexOf(at) - 1] ?? dismiss.item)
            if (key === Qt.Key_Down) return go(mine[mine.indexOf(at) + 1] ?? (left(at) ? null : all.find(left)))
            if (left(at) !== (key === Qt.Key_Right)) return true
            // The rooms have no stop of their own for Tab. Starts at the one you are in.
            if (rooms.visible && rooms.count) {
                rooms.focusRoom(Math.max(0, rooms.model.findIndex(x => x.number === mumble.channel)))
                return true
            }
            return go(all.find(x => left(x) !== left(at)))
        }
        Keys.onPressed: event => {
            if (!pane.tv || ui.activeFocusItem?.cursorPosition === undefined) return
            // OK in a field goes on to what is below, or to the button that joins.
            if (![Qt.Key_Return, Qt.Key_Enter].includes(event.key)) return
            if (!event.isAutoRepeat && ui.activeFocusItem === pin) save.forceActiveFocus(Qt.TabFocusReason)
            else if (!event.isAutoRepeat) tvStep(Qt.Key_Down)
            event.accepted = true
        }
        FormKeys { id: arrows; area: grid; enclosed: true }
        Copy {
            Layout.row: 0
            Layout.column: 0
            Layout.fillWidth: true
            Layout.maximumWidth: pane.tv ? pane.sideWidth : Infinity
            Layout.preferredWidth: Layout.maximumWidth === Infinity ? -1 : Layout.maximumWidth
            color: pane.tv ? ui.muted : pane.ink
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            font.pixelSize: (client.bigscreen ? 17 : 14)*ui.scale
            text: client.isDemo ? qsTr("Sign in to a Mattermost server to use direct voice. The local demo stays offline.") :
                mumble.status || (mumble.connected ? mumble.label + "  ·  " + (mumble.restricted ? qsTr("Server muted") : mumble.deafened ? qsTr("Deafened") :
                    mumble.muted ? qsTr("Listening") : qsTr("Microphone on")) :
                qsTr("Connect directly over TLS. You’ll join muted."))
        }
        C.ScrollView {
            Layout.fillWidth: true; Layout.fillHeight: true; visible: !mumble.active
            Layout.preferredHeight: fields.implicitHeight
            id: form
            // Left at the start of a field goes on to the buttons. It would scroll otherwise.
            Keys.onLeftPressed: event => event.accepted = grid.tvStep(event.key)
            Layout.row: pane.tv ? 0 : 1
            Layout.column: pane.tv ? 1 : 0
            Layout.rowSpan: pane.tv ? 6 : 1
            clip: true
            contentWidth: availableWidth
            contentHeight: fields.implicitHeight
            WheelScroll { area: form }
            C.ScrollBar.horizontal.policy: C.ScrollBar.AlwaysOff
            C.ScrollBar.vertical.policy: pane.tv ? C.ScrollBar.AlwaysOff : C.ScrollBar.AsNeeded
            SlimBar { parent: form; flick: form.contentItem; visible: pane.tv && flick.contentHeight > flick.height + 1; anchors { top: parent.top; bottom: parent.bottom; right: parent.right } }
            ColumnLayout {
                id: fields
                width: form.availableWidth-14; spacing: 9*ui.scale
                Copy { text: qsTr("Voice server") }
                Field { id: server; placeholderText: "voice.example.org:64738" }
                Copy { text: qsTr("Mumble username") }
                Field { id: user }
                Field { id: password; placeholderText: qsTr("Mumble password, if required"); echoMode: TextInput.Password }
                Copy { text: qsTr("Server certificate SHA-256 (optional)") }
                Field { id: pin; inputMethodHints: Qt.ImhNoPredictiveText; placeholderText: qsTr("Fingerprint from your administrator") }
                Copy {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; opacity: .8
                    text: qsTr("For a self-signed certificate, verify the fingerprint with the server owner. Leave blank for system trust.")
                }
                Copy {
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                    text: qsTr("The Matty Plugin panel uses the saved Mumble address for voice channels.")
                }
                AdaptiveCheckBox {
                    id: save
                    checked: true
                    text: qsTr("Remember address and fingerprint for this server")
                }
            }
        }
        GridLayout {
            visible: !mumble.active
            Layout.row: pane.tv ? 1 : 2
            Layout.column: 0
            Layout.fillWidth: true
            Layout.maximumWidth: pane.tv ? pane.sideWidth : Infinity
            columns: pane.tv ? 1 : 3
            columnSpacing: 5
            rowSpacing: 8*pane.u
            Item { visible: !pane.tv; Layout.fillWidth: true }
            AdaptiveButton {
                Layout.row: pane.tv ? 1 : 0
                Layout.column: pane.tv ? 0 : 1
                Layout.fillWidth: pane.tv
                enabled: !client.isDemo
                title: qsTr("Save address")
                glyph: "document-save"
                onTriggered: {
                    if (client.saveMumble(server.text,pin.text)) {
                        pane.close()
                        ui.toast(server.text.trim() ? qsTr("Direct Mumble is the default for this server.") : qsTr("Mumble address removed."))
                    }
                }
            }
            AdaptiveButton {
                Layout.row: 0
                Layout.column: pane.tv ? 0 : 2
                Layout.fillWidth: pane.tv
                enabled: !client.isDemo && !ui.inCall && !!user.text.trim() && !!server.text.trim()
                title: qsTr("Join muted"); glyph: "audio-headphones"; primary: true
                onTriggered: {
                    if (save.checked && !client.saveMumble(server.text,pin.text)) return
                    mumble.join(server.text,user.text,password.text,pin.text)
                    password.clear()
                }
            }
        }
        ColumnLayout {
            visible: pane.recovering
            Layout.row: pane.tv ? 0 : 1
            Layout.column: pane.tv ? 1 : 0
            Layout.rowSpan: pane.tv ? 6 : 1
            Layout.fillHeight: true
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 10*ui.scale
            Item { Layout.fillHeight: true }
            K.Icon {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredHeight: 38*pane.u
                Layout.preferredWidth: Layout.preferredHeight
                isMask: true
                source: "microphone-sensitivity-muted"
                color: pane.tv ? ui.accent : pane.ink
            }
            Copy {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: mumble.targetName
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.pixelSize: Math.round((client.bigscreen ? 25 : 19)*ui.scale)
                font.weight: Font.DemiBold
                horizontalAlignment: Text.AlignHCenter
            }
            Copy {
                Layout.fillWidth: true
                color: pane.tv ? ui.muted : pane.ink
                text: mumble.deafened ? qsTr("Audio and microphone will stay off.") : qsTr("Your microphone will stay off.")
                font.pixelSize: Math.round((client.bigscreen ? 17 : 14)*ui.scale)
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
            }
            Item { Layout.fillHeight: true }
        }
        GridLayout {
            visible: mumble.active
            Layout.row: pane.tv ? 1 : 2
            Layout.column: 0
            Layout.fillWidth: true
            Layout.maximumWidth: pane.tv ? pane.sideWidth : Infinity
            flow: pane.tv ? GridLayout.TopToBottom : GridLayout.LeftToRight
            rows: pane.tv ? -1 : 1
            columnSpacing: 9*pane.u
            rowSpacing: 8*pane.u
            AdaptiveButton {
                Layout.fillWidth: pane.tv
                visible: mumble.connected && !pane.recovering && !mumble.holdMode
                title: mumble.muted ? qsTr("Unmute") : qsTr("Mute")
                glyph: mumble.muted ? "microphone-sensitivity-muted" : "audio-input-microphone"
                enabled: !mumble.busy && !mumble.restricted && !mumble.deafened
                onTriggered: mumble.toggleMute()
            }
            AdaptiveButton {
                Layout.fillWidth: pane.tv
                visible: mumble.connected && !pane.recovering
                enabled: !mumble.busy
                title: mumble.deafened ? qsTr("Enable audio") : qsTr("Deafen")
                glyph: mumble.deafened ? "audio-volume-muted" : "audio-headphones"
                onTriggered: mumble.toggleDeafen()
            }
            Item { visible: !pane.tv; Layout.fillWidth: true }
            AdaptiveButton {
                id: leave
                Layout.fillWidth: pane.tv
                objectName: "directVoiceLeave"
                title: pane.recovering ? qsTr("Cancel reconnect") : mumble.connected ? qsTr("Leave") : qsTr("Cancel")
                glyph: "call-stop"
                onTriggered: mumble.leave()
            }
        }
        GridLayout {
            visible: mumble.connected && !pane.recovering
            Layout.row: pane.tv ? 2 : 3
            Layout.column: 0
            Layout.fillWidth: true
            Layout.maximumWidth: pane.tv ? pane.sideWidth : Infinity
            columns: pane.tv ? 1 : 2
            columnSpacing: 10*pane.u
            rowSpacing: 4*pane.u
            PanelButton {
                id: output
                objectName: "directVoiceOutput"
                mediaAction: true
                row: true
                Layout.fillWidth: pane.tv
                text: qsTr("Output")
                icon.name: "audio-volume-high"
                onClicked: outputs.chooseFrom(output)
                Keys.onPressed: event=>{
                    if ([Qt.Key_Up,Qt.Key_Down,Qt.Key_Left,Qt.Key_Right].includes(event.key)) {
                        if (pane.tv) grid.tvStep(event.key)
                        else if (event.key===Qt.Key_Up) leave.takeFocus()
                        else if (event.key!==Qt.Key_Down) return
                        else if (hold.enabled) hold.forceActiveFocus(Qt.TabFocusReason)
                        else rooms.focusRoom(0)
                        event.accepted=true
                        return
                    }
                    if (event.key===Qt.Key_Select) {
                        click()
                        event.accepted=true
                    }
                }
            }
            Copy {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: mumble.outputName || qsTr("No audio output")
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.pixelSize: (client.bigscreen ? 16 : 14)*ui.scale
            }
        }
        AdaptiveCheckBox {
            id: hold
            objectName: "directPushToTalk"
            Layout.row: pane.tv ? 3 : 4
            Layout.column: 0
            Layout.maximumWidth: pane.tv ? pane.sideWidth : Infinity
            visible: mumble.connected && !pane.recovering
            enabled: !mumble.busy
            text: qsTr("Push to talk · hold F8 while Matty is active")
            checked: mumble.holdMode
            onToggled: { mumble.setHoldMode(checked); ui.playCue(checked ? "on" : "off") }
        }
        ListView {
            id: rooms
            property int selectedRoom: -1
            function focusRoom(index) {
                if (index < 0) { (hold.enabled ? hold : leave.item).forceActiveFocus(Qt.TabFocusReason); return }
                if (index >= count) { if (!pane.tv) cross.forceActiveFocus(Qt.TabFocusReason); return }
                currentIndex = index
                positionViewAtIndex(index,ListView.Contain)
                if (currentItem) currentItem.forceActiveFocus(Qt.TabFocusReason)
            }
            function restoreRoom() {
                if (!activeFocus || !count) return
                const index = model.findIndex(x=>x.number===selectedRoom)
                focusRoom(index<0 ? 0 : index)
            }
            onModelChanged: if (activeFocus && selectedRoom>=0) Qt.callLater(restoreRoom)
            visible: mumble.active && !pane.recovering
            Layout.row: pane.tv ? 0 : 5
            Layout.column: pane.tv ? 1 : 0
            Layout.rowSpan: pane.tv ? 6 : 1
            spacing: pane.tv ? 6*pane.u : 0
            Layout.fillHeight: true; Layout.fillWidth: true; clip: true
            C.ScrollBar.vertical: C.ScrollBar { policy: pane.tv ? C.ScrollBar.AlwaysOff : C.ScrollBar.AsNeeded }
            SlimBar { parent: rooms; flick: rooms; visible: pane.tv && rooms.contentHeight > rooms.height + 1; anchors { top: parent.top; bottom: parent.bottom; right: parent.right } }
            WheelScroll { view: rooms }
            model: mumble.channels
            delegate: C.ItemDelegate {
                id: room
                readonly property bool nativeKeys: true
                required property int index
                required property var modelData
                objectName: "directRoom" + modelData.number
                readonly property real inset: pane.tv ? Math.min(12,modelData.depth)*18*pane.u : 0
                width: rooms.width - (pane.tv ? 14*pane.u : 0)
                leftPadding: (14+Math.min(12,modelData.depth)*18)*pane.u
                topPadding: (pane.tv ? 10 : 5)*pane.u
                bottomPadding: topPadding
                // KDE puts the background close around the words, which a television's rows are not.
                Binding on leftInset { when: pane.tv; value: room.inset }
                Binding on rightInset { when: pane.tv; value: 0 }
                Binding on topInset { when: pane.tv; value: 0 }
                Binding on bottomInset { when: pane.tv; value: 0 }
                background: Rectangle {
                    color: room.highlighted ? pane.tv ? Qt.tint(ui.panel,ui.tint) : ui.tint : pane.tv ? ui.panel : room.hovered ? Qt.alpha(pane.ink,.07) : "transparent"
                    radius: (pane.tv ? 11 : 5)*pane.u
                }
                Rectangle {
                    anchors { fill: parent; leftMargin: room.inset }
                    visible: room.activeFocus && client.bigscreen
                    color: "transparent"
                    radius: 11 * ui.scale
                    border.width: Math.ceil(2*ui.scale)
                    border.color: ui.accent
                }
                onActiveFocusChanged: if (activeFocus) {
                    rooms.currentIndex = index
                    if (modelData) rooms.selectedRoom = modelData.number
                    rooms.positionViewAtIndex(index,ListView.Contain)
                }
                Keys.onUpPressed: {
                    if (index || !pane.tv) rooms.focusRoom(index-1)
                    else dismiss.takeFocus()
                }
                Keys.onDownPressed: rooms.focusRoom(index+1)
                Keys.onLeftPressed: rooms.focusRoom(-1)
                Keys.onRightPressed: rooms.focusRoom(rooms.count)
                Keys.onPressed: event => {
                    if ([Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter].includes(event.key)) {
                        if (!mumble.busy) click()
                        event.accepted = true
                    }
                }
                highlighted: modelData.number===mumble.channel
                onClicked: if (!highlighted && !mumble.busy) mumble.move(modelData.number)
                contentItem: ColumnLayout {
                    Copy { font.bold: true; text: room.modelData.name; textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight }
                    Repeater {
                        model: room.modelData.people
                        Copy {
                            required property var modelData
                            text: "    "+(modelData.speaking ? "●  " : "")+modelData.name+(modelData.deaf ? qsTr("  ·  deafened") : modelData.muted ? qsTr("  ·  muted") : "")
                            color: modelData.speaking ? "#27b57e" : pane.ink
                            textFormat: Text.PlainText
                            Layout.fillWidth: true; elide: Text.ElideRight
                        }
                    }
                }
            }
        }
        Item {
            visible: pane.tv
            Layout.row: 5
            Layout.column: 0
            Layout.fillHeight: true
        }
    }
}
