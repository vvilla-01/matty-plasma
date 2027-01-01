import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC
import org.kde.kirigami as Kirigami

Item {
    id: root
    readonly property real unit: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property bool split: tv && width >= 800*unit
    readonly property color live: "#23ad77"
    readonly property var call: routing.direct ? mumble : voice
    readonly property bool ownCall: !routing.mismatch && call.active
    readonly property bool listening: ownCall && call.connected && !call.busy
    objectName: "voicePane"
    signal headerRequested()

    function controls() {
        return [leave, route, settings, sounds, mic, audio, hold, output].filter(x => x.visible && x.enabled)
    }
    // A roster update can recreate the delegates while focus is in the
    // controls column. Remember a room by its number, including channel 0.
    property int returnRoom: -1
    onVisibleChanged: if (!visible) returnRoom = -1

    function roomByNumber(number) {
        for (let i = 0; i < roomList.count; ++i) {
            const card = roomList.itemAt(i)
            if (card && card.modelData.number === number) return card
        }
        return null
    }
    function firstJoin() {
        for (let i = 0; i < roomList.count; ++i) {
            const card = roomList.itemAt(i)
            if (card?.joinAvailable) return card
        }
        return null
    }
    function firstFocus() {
        returnRoom = -1
        const room = firstJoin()
        if (room) room.focusRoom()
        else {
            const first = controls()[0]
            if (first) first.forceActiveFocus(Qt.TabFocusReason)
            else roomList.itemAt(0)?.focusRoom()
        }
    }
    function move(item, key, roomIndex) {
        if (split && roomIndex >= 0) {
            if (key === Qt.Key_Left) {
                returnRoom = roomList.itemAt(roomIndex)?.modelData.number ?? -1
                const target = settings.visible && settings.enabled ? settings : controls()[0]
                target?.forceActiveFocus(Qt.TabFocusReason)
            } else if (key === Qt.Key_Up && roomIndex === 0) {
                root.headerRequested()
            } else if (key === Qt.Key_Up || key === Qt.Key_Down) {
                roomList.itemAt(roomIndex + (key === Qt.Key_Down ? 1 : -1))?.focusRoom()
            }
            return
        }
        if (split && key === Qt.Key_Right && roomList.count) {
            const previous = returnRoom >= 0 ? roomByNumber(returnRoom) : null
            const room = previous || firstJoin() || roomList.itemAt(0)
            room?.focusRoom()
            return
        }
        const actions = controls()
        const forward = key === Qt.Key_Down || key === Qt.Key_Right
        const start = roomIndex >= 0 ? actions.length + roomIndex : actions.indexOf(item)
        const next = start + (forward ? 1 : -1)
        if (next < 0) root.headerRequested()
        else if (next < actions.length) actions[next].forceActiveFocus(Qt.TabFocusReason)
        else if (next < actions.length + roomList.count) roomList.itemAt(next - actions.length)?.focusRoom()
    }
    function reveal(item) {
        const view = scroller.contentItem
        if (!view || !item || !item.parent) return
        const top = item.mapToItem(body, 0, 0).y
        view.contentY = Math.max(0, Math.min(view.contentHeight - view.height,
            Math.min(top - 10, Math.max(view.contentY, top + item.height + 10 - view.height))))
    }

    Connections {
        target: ui
        function onFocusRoom(number) { root.roomByNumber(number)?.focusRoom() }
    }

    component Caption: QQC.Label {
        color: ui.fg
        textFormat: Text.PlainText
        font.pixelSize: (root.tv ? 17 : 14) * root.unit
        elide: Text.ElideRight
    }

    component VoiceButton: PanelButton {
        id: button
        mediaAction: true
        property int roomIndex: -1
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Select) {
                click()
                event.accepted = true
            } else if (event.key === Qt.Key_Up || event.key === Qt.Key_Down
                    || event.key === Qt.Key_Left || event.key === Qt.Key_Right) {
                root.move(button, event.key, roomIndex)
                event.accepted = true
            }
        }
        onActiveFocusChanged: if (activeFocus) root.reveal(root.tv && roomIndex>=0 ? roomList.itemAt(roomIndex) : button)
    }

    MumbleOutput {
        id: outputs
        call: root.call
        controller: routing.direct ? mumble : audioRoutes
    }
    QQC.ScrollView {
        id: scroller
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth
        contentHeight: body.implicitHeight
        QQC.ScrollBar.horizontal.policy: QQC.ScrollBar.AlwaysOff
        QQC.ScrollBar.vertical.policy: root.tv ? QQC.ScrollBar.AlwaysOff : QQC.ScrollBar.AsNeeded
        WheelScroll { area: scroller }

        GridLayout {
            id: body
            width: scroller.availableWidth
            columns: root.split ? 2 : 1
            rowSpacing: 10 * root.unit
            columnSpacing: 24 * root.unit
            ColumnLayout {
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: root.split ? body.width*.35 : body.width
                Layout.minimumWidth: 0
                Layout.fillWidth: !root.split
                spacing: 10 * root.unit
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 6
                    spacing: 10 * root.unit
                    Kirigami.Icon {
                        source: "audio-headphones"
                        implicitWidth: (root.tv ? 28 : 24) * root.unit
                        isMask: root.tv
                        implicitHeight: width
                        color: ui.accent
                    }
                    Caption {
                        text: root.listening ? root.call.label : qsTr("Voice channels")
                        font.bold: true
                        font.pixelSize: (root.tv ? 22 : 18) * root.unit
                        Layout.fillWidth: true
                    }
                    QQC.BusyIndicator {
                        implicitWidth: 22 * root.unit
                        implicitHeight: width
                        visible: running
                        running: root.ownCall && (!root.call.connected || root.call.busy)
                    }
                    VoiceButton {
                        id: leave
                        visible: root.ownCall
                        text: root.listening ? qsTr("Leave") : qsTr("Cancel")
                        icon.name: "call-stop"
                        onClicked: { root.call.leave(); root.headerRequested() }
                    }
                }
                GridLayout {
                    columns: root.split ? 1 : 3
                    rowSpacing: 10*root.unit
                    Layout.fillWidth: true
                    Caption {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: routing.direct ? qsTr("Direct Mumble · %1").arg(routing.host) : qsTr("Plugin bridge · WebRTC")
                        color: ui.accent
                        font.weight: Font.DemiBold
                    }
                    VoiceButton {
                        id: route
                        visible: !ui.inCall && !!routing.host && client.settings.allowWebRTC
                        objectName: "switchVoiceRoute"
                        text: routing.direct ? qsTr("Use bridge") : qsTr("Use direct")
                        onClicked: routing.useBridge(routing.direct)
                    }
                    VoiceButton {
                        id: settings
                        objectName: "panelVoiceSettings"
                        visible: !root.ownCall && !client.isDemo
                        text: routing.mismatch ? qsTr("Current call") : qsTr("Mumble settings")
                        onClicked: ui.directVoice()
                    }
                    // Also for a reader who is in voice with another program.
                    VoiceButton {
                        id: sounds
                        objectName: "panelSoundboard"
                        visible: plugin.soundboard.offered
                        text: qsTr("Soundboard")
                        icon.name: "music-note-16th"
                        onClicked: ui.showSounds(sounds)
                    }
                }
                Flow {
                    visible: root.listening
                    Layout.fillWidth: true
                    spacing: 8*root.unit
                    VoiceButton {
                        id: mic
                        visible: !routing.direct || !mumble.holdMode
                        text: root.call.muted ? qsTr("Unmute") : qsTr("Mute")
                        icon.name: root.call.muted ? "microphone-sensitivity-muted" : "audio-input-microphone"
                        enabled: !root.call.busy && !root.call.restricted && !root.call.deafened
                        highlighted: !root.call.muted
                        onClicked: root.call.toggleMute()
                    }
                    VoiceButton {
                        id: audio
                        text: root.call.deafened ? qsTr("Enable audio") : qsTr("Deafen")
                        icon.name: root.call.deafened ? "audio-volume-muted" : "audio-headphones"
                        enabled: !root.call.busy
                        onClicked: root.call.toggleDeafen()
                    }
                    VoiceButton {
                        id: hold
                        visible: routing.direct
                        text: mumble.holdMode ? qsTr("Disable push to talk") : qsTr("Push to talk · F8")
                        highlighted: mumble.holdMode
                        onClicked: mumble.setHoldMode(!mumble.holdMode)
                    }
                }
                RowLayout {
                    visible: root.listening && (routing.direct || audioRoutes.outputOptions.length > 0)
                    Layout.fillWidth: true
                    VoiceButton {
                        id: output
                        objectName: "panelVoiceOutput"
                        text: qsTr("Output")
                        icon.name: "audio-volume-high"
                        onClicked: outputs.chooseFrom(output)
                    }
                    Caption {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: outputs.controller.outputName || qsTr("No audio output")
                        color: ui.muted
                    }
                }
                Caption {
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: {
                        if (routing.mismatch) return qsTr("In a call on %1. Leave it before joining another channel here.").arg(ui.callName)
                        if (root.call.status) return root.call.status
                        if (root.call.restricted) return qsTr("The server has muted you.")
                        if (root.listening) {
                            if (root.call.deafened) return qsTr("Audio and microphone are off.")
                            if (!root.call.muted) return qsTr("Your microphone is on.")
                            if (routing.direct && mumble.holdMode) return qsTr("Hold F8 while Matty is active to talk.")
                            return qsTr("Listening with the microphone off.")
                        }
                        if (voice.reason) return voice.reason
                        if (routing.direct) return qsTr("Join muted as %1 over TLS. Matty will ask if the server needs a password.").arg(client.me.username || "")
                        if (!client.settings.allowWebRTC) return qsTr("Save a Mumble address or enable WebRTC in Settings to use the bridge.")
                        return qsTr("You’ll join muted.")
                    }
                    wrapMode: Text.Wrap
                    color: root.listening && !root.call.muted ? root.live : ui.muted
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.alignment: Qt.AlignTop
                spacing: 10*root.unit
                Repeater {
                    id: roomList
                    model: voice.channels
                    delegate: Rectangle {
                        id: card
                        objectName: "voiceRoom" + modelData.number
                        readonly property bool nativeKeys: true
                        required property int index
                        readonly property bool joinAvailable: join.visible && join.enabled
                        function focusRoom() {
                            const target = joinAvailable ? join : card
                            target.forceActiveFocus(Qt.TabFocusReason)
                        }
                        onActiveFocusChanged: if (activeFocus) root.reveal(card)
                        Keys.onPressed: event => {
                            if ([Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down].includes(event.key)) {
                                root.move(card, event.key, index)
                                event.accepted = true
                            }
                        }
                        required property var modelData
                        readonly property bool joined: root.listening && root.call.channel === modelData.number
                        Layout.fillWidth: true
                        Layout.leftMargin: modelData.depth * 12 * root.unit
                        implicitHeight: details.implicitHeight + (root.tv ? 30 : 22) * root.unit
                        radius: (root.tv ? 13 : 9) * root.unit
                        color: root.tv && (card.activeFocus || join.activeFocus) ? Qt.tint(ui.panel,Qt.alpha(ui.accent,.15)) :
                               card.joined ? Qt.tint(ui.panel, Qt.alpha(ui.accent, 0.1)) : ui.panel
                        border.color: card.activeFocus || join.activeFocus || card.joined || ui.voiceSelection===modelData.number ? ui.accent : ui.line
                        border.width: card.activeFocus || join.activeFocus ? (root.tv ? Math.ceil(3*root.unit) : 2) : 1

                        ColumnLayout {
                            id: details
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.margins: (root.tv ? 16 : 12) * root.unit
                            spacing: (root.tv ? 10 : 6) * root.unit
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8 * root.unit
                                Kirigami.Icon {
                                    source: "audio-volume-high"
                                    implicitWidth: root.tv ? 23 * root.unit : ui.smallIcon
                                    isMask: root.tv
                                    implicitHeight: width
                                    color: card.joined ? ui.accent : ui.muted
                                }
                                Caption {
                                    Layout.fillWidth: true
                                    text: card.modelData.name
                                    Layout.minimumWidth: 0
                                    font.pixelSize: (root.tv ? 20 : 14)*root.unit
                                    font.bold: true
                                }
                                Caption {
                                    color: ui.muted
                                    text: root.tv && !card.modelData.max ? qsTr("%n here", "", card.modelData.people.length)
                                        : card.modelData.people.length + (card.modelData.max ? " / " + card.modelData.max : "")
                                }
                                VoiceButton {
                                    id: join
                                    roomIndex: card.index
                                    objectName: "voiceJoin"+card.modelData.number
                                    visible: !routing.mismatch && voice.panelAllowed && (routing.direct || client.settings.allowWebRTC) && card.modelData.number >= 0
                                    enabled: routing.canJoin && !card.joined && (!root.ownCall || root.listening)
                                    text: card.joined ? qsTr("Here") : root.listening ? qsTr("Move") : qsTr("Join muted")
                                    Accessible.name: text + " · " + card.modelData.name
                                    onClicked: {
                                        ui.voiceSelection=card.modelData.number
                                        routing.join(card.modelData.number)
                                        if (root.ownCall) leave.forceActiveFocus(Qt.TabFocusReason)
                                    }
                                }
                            }
                            Repeater {
                                model: card.modelData.people
                                delegate: RowLayout {
                                    required property var modelData
                                    readonly property bool speaking: root.listening && root.call.talking.includes(modelData.session)
                                    Layout.fillWidth: true
                                    Layout.leftMargin: 20 * root.unit
                                    spacing: 9 * root.unit
                                    Rectangle {
                                        implicitWidth: 8 * root.unit
                                        implicitHeight: width
                                        radius: width / 2
                                        color: parent.speaking ? root.live : ui.line
                                        visible: !root.tv
                                    }
                                    Rectangle {
                                        visible: root.tv
                                        implicitWidth: 31 * root.unit
                                        implicitHeight: implicitWidth
                                        radius: width/2
                                        readonly property color tone: parent.speaking ? root.live : ui.personColor(parent.modelData.userId || parent.modelData.name)
                                        color: Qt.alpha(tone,.16)
                                        border.color: parent.speaking ? root.live : "transparent"
                                        border.width: Math.ceil(1.5*root.unit)
                                        Caption {
                                            anchors.centerIn: parent
                                            font.pixelSize: 14*root.unit
                                            font.bold: true
                                            color: parent.tone
                                            text: (parent.parent.modelData.name || "").trim().split(/\s+/).slice(0,2).map(s=>s.charAt(0)).join("").toUpperCase()
                                        }
                                    }
                                    Caption {
                                        text: parent.modelData.name || ""
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        font.bold: parent.speaking
                                    }
                                    Caption {
                                        text: parent.speaking ? qsTr("Talking") : parent.modelData.deaf
                                              ? qsTr("Deafened") : parent.modelData.muted ? qsTr("Muted") : ""
                                        color: parent.speaking ? root.live : ui.muted
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
