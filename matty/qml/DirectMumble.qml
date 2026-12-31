import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K
C.Dialog {
    id: pane
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property color ink: tv ? ui.fg : palette.windowText
    padding: (tv ? 20 : 18)*u
    font.pixelSize: (tv ? 17 : 14) * u
    title: pane.inCall ? qsTr("Mumble · %1").arg(ui.callName) : qsTr("Direct Mumble")
    width: Math.min(ui.width-36, (tv ? 655 : 565)*u)
    height: Math.min(ui.height-(tv ? 46*u : 36), !tv && !inCall ? implicitHeight : (tv && recovering ? 355 : 605)*u)
    anchors.centerIn: parent
    footer: null
    background: Rectangle {
        color: ui.bg
        border.color: ui.line
        radius: (pane.tv ? 16 : 12)*pane.u
    }
    header: RowLayout {
        spacing: 12*pane.u
        K.Icon {
            visible: pane.tv
            Layout.leftMargin: pane.padding
            Layout.topMargin: pane.padding
            Layout.preferredHeight: 31*pane.u
            Layout.preferredWidth: Layout.preferredHeight
            source: "audio-headphones"
            isMask: true
            color: ui.accent
        }
        C.Label {
            Layout.leftMargin: pane.tv ? 0 : pane.padding
            Layout.topMargin: pane.padding
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            textFormat: Text.PlainText
            elide: Text.ElideRight
            text: pane.title
            color: pane.ink
            font.pixelSize: (pane.tv ? 23 : 19)*pane.u
            font.weight: Font.DemiBold
        }
        AdaptiveButton {
            id: dismiss
            objectName: "voiceClose"
            Layout.rightMargin: pane.padding
            Layout.topMargin: pane.padding
            visible: pane.tv
            title: qsTr("Close")
            glyph: "dialog-close"
            tvDown: pane.inCall ? leave.item : server
            onTriggered: pane.close()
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
    component Field: C.TextField {
        Layout.fillWidth: true
        Layout.minimumHeight: pane.tv ? 46*pane.u : implicitHeight
        font.pixelSize: (pane.tv ? 18 : 14)*pane.u
        color: pane.tv ? ui.fg : palette.text
        placeholderTextColor: pane.tv ? ui.muted : palette.placeholderText
        background: Rectangle {
            radius: (pane.tv ? 8 : 6)*pane.u
            color: ui.panel
            border.width: parent.activeFocus ? Math.ceil(2*pane.u) : 1
            border.color: parent.activeFocus ? ui.accent : ui.line
        }
    }
    contentItem: ColumnLayout {
        spacing: 9*ui.scale
        Copy {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            font.pixelSize: (client.bigscreen ? 18 : 14)*ui.scale
            text: client.isDemo ? qsTr("Sign in to a Mattermost server to use direct voice. The local demo stays offline.") :
                mumble.status || (mumble.connected ? mumble.label + "  ·  " + (mumble.restricted ? qsTr("Server muted") : mumble.deafened ? qsTr("Deafened") :
                    mumble.muted ? qsTr("Listening") : qsTr("Microphone on")) :
                qsTr("Connect directly over TLS. You’ll join muted."))
        }
        C.ScrollView {
            Layout.fillWidth: true; Layout.fillHeight: true; visible: !mumble.active
            Layout.preferredHeight: fields.implicitHeight
            id: form
            clip: true
            contentWidth: availableWidth
            contentHeight: fields.implicitHeight
            WheelScroll { area: form }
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
        RowLayout {
            visible: !mumble.active
            Item { visible: !pane.tv; Layout.fillWidth: true }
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
        ColumnLayout {
            visible: pane.recovering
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
        RowLayout {
            visible: mumble.active
            spacing: 9*pane.u
            AdaptiveButton {
                visible: mumble.connected && !pane.recovering && !mumble.holdMode
                title: mumble.muted ? qsTr("Unmute") : qsTr("Mute")
                glyph: mumble.muted ? "microphone-sensitivity-muted" : "audio-input-microphone"
                enabled: !mumble.busy && !mumble.restricted && !mumble.deafened
                onTriggered: mumble.toggleMute()
            }
            AdaptiveButton {
                visible: mumble.connected && !pane.recovering
                enabled: !mumble.busy
                title: mumble.deafened ? qsTr("Enable audio") : qsTr("Deafen")
                glyph: mumble.deafened ? "audio-volume-muted" : "audio-headphones"
                onTriggered: mumble.toggleDeafen()
            }
            Item { Layout.fillWidth: true }
            AdaptiveButton {
                id: leave
                objectName: "directVoiceLeave"
                tvDown: output.visible ? output : dismiss.item
                tvUp: dismiss.item
                title: pane.recovering ? qsTr("Cancel reconnect") : mumble.connected ? qsTr("Leave") : qsTr("Cancel")
                glyph: "call-stop"
                onTriggered: mumble.leave()
            }
        }
        RowLayout {
            visible: mumble.connected && !pane.recovering
            Layout.fillWidth: true
            spacing: 10*pane.u
            PanelButton {
                id: output
                objectName: "directVoiceOutput"
                text: qsTr("Output")
                icon.name: "audio-volume-high"
                onClicked: outputs.chooseFrom(output)
                Keys.onUpPressed: leave.takeFocus()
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
            readonly property var tvUp: output
            visible: mumble.connected && !pane.recovering
            enabled: !mumble.busy
            readonly property var tvDown: rooms.currentItem
            text: qsTr("Push to talk · hold F8 while Matty is active")
            checked: mumble.holdMode
            onToggled: { mumble.setHoldMode(checked); ui.playCue(checked ? "on" : "off") }
        }
        ListView {
            id: rooms
            property int selectedRoom: -1
            function focusRoom(index) {
                if (index < 0) { (hold.enabled ? hold : leave.item).forceActiveFocus(Qt.TabFocusReason); return }
                if (index >= count) { (pane.tv ? dismiss.item : cross).forceActiveFocus(Qt.TabFocusReason); return }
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
            Layout.fillHeight: true; Layout.fillWidth: true; clip: true
            C.ScrollBar.vertical: C.ScrollBar {}
            WheelScroll { view: rooms }
            model: mumble.channels
            delegate: C.ItemDelegate {
                id: room
                readonly property bool nativeKeys: true
                required property int index
                required property var modelData
                objectName: "directRoom" + modelData.number
                width: rooms.width
                leftPadding: (14+Math.min(12,modelData.depth)*18)*pane.u
                topPadding: (pane.tv ? 10 : 5)*pane.u
                bottomPadding: topPadding
                background: Rectangle {
                    color: room.highlighted ? ui.tint : room.hovered ? Qt.alpha(pane.ink,.07) : "transparent"
                    radius: 5*pane.u
                }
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
    }
}
