import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K
C.Dialog {
    id: pane
    font.pixelSize: 14 * ui.scale
    title: pane.inCall ? qsTr("Mumble · %1").arg(ui.callName) : qsTr("Direct Mumble")
    width: Math.min(ui.width-36,565*ui.scale)
    height: Math.min(ui.height-36,605*ui.scale)
    anchors.centerIn: parent
    standardButtons: C.Dialog.Close
    modal: true
    focus: true
    readonly property bool inCall: mumble.active
    property var returnTo: null
    property bool otherServer: false
    function firstFocus() {
        if (opened) (inCall ? leave : server).forceActiveFocus(Qt.TabFocusReason)
    }
    onInCallChanged: {
        // A call opened from Setup or another server has no local join form.
        if (visible && !inCall && otherServer) close()
        else Qt.callLater(firstFocus)
    }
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
    MumbleOutput { id: outputs; z: pane.z+1 }
    component CallButton: C.Button {
        id: action
        font.pixelSize: Math.round((client.bigscreen ? 17 : 14)*ui.scale)
        Layout.minimumHeight: client.bigscreen ? 43*ui.scale : implicitHeight
        Rectangle {
            visible: client.bigscreen && action.activeFocus
            anchors.fill: parent
            color: "transparent"
            border.color: action.palette.highlight
            border.width: Math.ceil(2*ui.scale)
            radius: 5*ui.scale
        }
    }
    contentItem: ColumnLayout {
        spacing: 9*ui.scale
        C.Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            font.pixelSize: 14*ui.scale
            text: client.isDemo ? qsTr("Sign in to a Mattermost server to use direct voice. The local demo stays offline.") :
                mumble.status || (mumble.connected ? mumble.label + "  ·  " + (mumble.restricted ? qsTr("Server muted") : mumble.deafened ? qsTr("Deafened") :
                    mumble.muted ? qsTr("Listening") : qsTr("Microphone on")) :
                qsTr("Connect directly over TLS. You’ll join muted."))
        }
        C.ScrollView {
            Layout.fillWidth: true; Layout.fillHeight: true; visible: !mumble.active
            id: form
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                id: fields
                width: form.availableWidth-14; spacing: 9*ui.scale
                C.Label { text: qsTr("Voice server") }
                C.TextField { id: server; Layout.fillWidth: true; placeholderText: "voice.example.org:64738" }
                C.Label { text: qsTr("Mumble username") }
                C.TextField { id: user; Layout.fillWidth: true }
                C.TextField { id: password; Layout.fillWidth: true; placeholderText: qsTr("Mumble password, if required"); echoMode: TextInput.Password }
                C.Label { text: qsTr("Server certificate SHA-256 (optional)") }
                C.TextField { id: pin; Layout.fillWidth: true; placeholderText: qsTr("Fingerprint from your administrator") }
                C.Label {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; opacity: .8
                    text: qsTr("For a self-signed certificate, verify the fingerprint with the server owner. Leave blank for system trust.")
                }
                C.Label {
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                    text: qsTr("The Matty Plugin panel uses the saved Mumble address for voice channels.")
                }
                C.CheckBox { id: save; checked: true; text: qsTr("Remember address and fingerprint for this server") }
            }
        }
        RowLayout {
            visible: mumble.active
            CallButton {
                visible: mumble.connected && !mumble.holdMode
                text: mumble.muted ? qsTr("Unmute") : qsTr("Mute")
                icon.name: mumble.muted ? "microphone-sensitivity-muted" : "audio-input-microphone"
                enabled: !mumble.busy && !mumble.restricted && !mumble.deafened
                onClicked: mumble.toggleMute()
            }
            CallButton {
                visible: mumble.connected
                enabled: !mumble.busy
                text: mumble.deafened ? qsTr("Enable audio") : qsTr("Deafen")
                icon.name: mumble.deafened ? "audio-volume-muted" : "audio-headphones"
                onClicked: mumble.toggleDeafen()
            }
            Item { Layout.fillWidth: true }
            CallButton {
                id: leave
                readonly property var tvDown: output.visible ? output : null
                text: mumble.connected ? qsTr("Leave") : qsTr("Cancel")
                icon.name: "call-stop"
                onClicked: mumble.leave()
            }
        }
        RowLayout {
            visible: !mumble.active
            AdaptiveButton {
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
                enabled: !client.isDemo && !ui.inCall && !!user.text.trim() && !!server.text.trim()
                title: qsTr("Join muted"); glyph: "audio-headphones"; primary: true
                onTriggered: {
                    if (save.checked && !client.saveMumble(server.text,pin.text)) return
                    mumble.join(server.text,user.text,password.text,pin.text)
                    password.clear()
                }
            }
        }
        RowLayout {
            visible: mumble.connected
            Layout.fillWidth: true
            PanelButton {
                id: output
                objectName: "directVoiceOutput"
                text: qsTr("Output")
                icon.name: "audio-volume-high"
                onClicked: outputs.chooseFrom(output)
                Keys.onUpPressed: leave.forceActiveFocus(Qt.TabFocusReason)
                Keys.onDownPressed: {
                    if (hold.enabled) hold.forceActiveFocus(Qt.TabFocusReason)
                    else rooms.focusRoom(0)
                }
                Keys.onPressed: event=>{
                    if (event.key===Qt.Key_Select) {
                        click()
                        event.accepted=true
                    }
                }
            }
            C.Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: mumble.outputName || qsTr("No audio output")
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.pixelSize: (client.bigscreen ? 16 : 14)*ui.scale
            }
        }
        C.CheckBox {
            id: hold
            visible: mumble.connected
            enabled: !mumble.busy
            readonly property var tvDown: rooms.currentItem
            text: qsTr("Push to talk · hold F8 while Matty is active")
            checked: mumble.holdMode
            onToggled: mumble.setHoldMode(checked)
        }
        ListView {
            id: rooms
            property int selectedRoom: -1
            function focusRoom(index) {
                if (index < 0) { (hold.enabled ? hold : leave).forceActiveFocus(Qt.TabFocusReason); return }
                if (index >= count) { pane.standardButton(C.Dialog.Close).forceActiveFocus(Qt.TabFocusReason); return }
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
            visible: mumble.active
            Layout.fillHeight: true; Layout.fillWidth: true; clip: true
            C.ScrollBar.vertical: C.ScrollBar {}
            model: mumble.channels
            delegate: C.ItemDelegate {
                id: room
                readonly property bool nativeKeys: true
                required property int index
                required property var modelData
                objectName: "directRoom" + modelData.number
                width: rooms.width
                leftPadding: 14+modelData.depth*18
                Rectangle {
                    anchors.fill: parent
                    visible: room.activeFocus && client.bigscreen
                    color: "transparent"
                    radius: 5 * ui.scale
                    border.width: 2
                    border.color: ui.accent
                }
                onActiveFocusChanged: if (activeFocus) {
                    rooms.currentIndex = index
                    if (modelData) rooms.selectedRoom = modelData.number
                    rooms.positionViewAtIndex(index,ListView.Contain)
                }
                Keys.onUpPressed: rooms.focusRoom(index-1)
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
                    C.Label { font.bold: true; text: room.modelData.name; textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight }
                    Repeater {
                        model: room.modelData.people
                        C.Label {
                            required property var modelData
                            text: "    "+(modelData.speaking ? "●  " : "")+modelData.name+(modelData.deaf ? qsTr("  ·  deafened") : modelData.muted ? qsTr("  ·  muted") : "")
                            color: modelData.speaking ? "#27b57e" : K.Theme.textColor
                            textFormat: Text.PlainText
                            Layout.fillWidth: true; elide: Text.ElideRight
                        }
                    }
                }
            }
        }
    }
}
