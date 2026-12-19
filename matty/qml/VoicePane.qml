import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC
import org.kde.kirigami as Kirigami

Item {
    id: root
    readonly property real unit: ui.scale
    readonly property color live: "#23ad77"
    readonly property var call: routing.direct ? mumble : voice
    readonly property bool ownCall: !routing.mismatch && call.active
    readonly property bool listening: ownCall && call.connected && !call.busy
    objectName: "voicePane"
    signal headerRequested()

    function controls() {
        return [leave, route, settings, mic, audio, hold].filter(x => x.visible && x.enabled)
    }
    function firstFocus() {
        const first = controls()[0]
        if (first) first.forceActiveFocus(Qt.TabFocusReason)
        else if (roomList.count) roomList.itemAt(0).focusRoom()
    }
    function move(item, forward, roomIndex) {
        const actions = controls()
        const start = roomIndex >= 0 ? actions.length + roomIndex : actions.indexOf(item)
        const next = start + (forward ? 1 : -1)
        if (next < 0) root.headerRequested()
        else if (next < actions.length) actions[next].forceActiveFocus(Qt.TabFocusReason)
        else if (next < actions.length + roomList.count) roomList.itemAt(next - actions.length).focusRoom()
    }
    function reveal(item) {
        const view = scroller.contentItem
        if (!view || !item.parent) return
        const top = item.mapToItem(body, 0, 0).y
        view.contentY = Math.max(0, Math.min(view.contentHeight - view.height,
            Math.min(top - 10, Math.max(view.contentY, top + item.height + 10 - view.height))))
    }

    Connections {
        target: ui
        function onFocusRoom(number) {
            for(let i=0;i<roomList.count;i++) {
                const card=roomList.itemAt(i)
                if (card && card.modelData.number===number) { card.focusRoom(); return }
            }
        }
    }

    component Caption: QQC.Label {
        color: ui.fg
        textFormat: Text.PlainText
        font.pixelSize: 14 * root.unit
        elide: Text.ElideRight
    }

    component VoiceButton: QQC.Button {
        id: button
        readonly property bool nativeKeys: true
        property int roomIndex: -1
        font.pixelSize: 14 * root.unit
        implicitHeight: Math.max(34 * root.unit, implicitContentHeight + 10)
        focusPolicy: Qt.StrongFocus
        Keys.onReturnPressed: click()
        Keys.onEnterPressed: click()
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Select) {
                click()
                event.accepted = true
            } else if (event.key === Qt.Key_Up || event.key === Qt.Key_Down
                    || event.key === Qt.Key_Left || event.key === Qt.Key_Right) {
                const fwd = event.key === Qt.Key_Down || event.key === Qt.Key_Right
                root.move(button, fwd, roomIndex)
                event.accepted = true
            }
        }
        onActiveFocusChanged: if (activeFocus) root.reveal(button)
    }

    QQC.ScrollView {
        id: scroller
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth
        QQC.ScrollBar.horizontal.policy: QQC.ScrollBar.AlwaysOff

        ColumnLayout {
            id: body
            width: scroller.availableWidth
            spacing: 10 * root.unit
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 6
                spacing: 10 * root.unit
                Kirigami.Icon {
                    source: "audio-headphones"
                    implicitWidth: 24 * root.unit
                    implicitHeight: width
                    color: ui.accent
                }
                Caption {
                    text: root.listening ? root.call.label : qsTr("Voice channels")
                    font.bold: true
                    font.pixelSize: 18 * root.unit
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
            RowLayout {
                Layout.fillWidth: true
                Caption {
                    Layout.fillWidth: true
                    text: routing.direct ? qsTr("Direct Mumble · %1").arg(routing.host) : qsTr("Plugin bridge · WebRTC")
                    color: ui.accent
                    font.weight: Font.DemiBold
                }
                VoiceButton {
                    id: route
                    visible: !voice.active && !mumble.active && !!routing.host && client.settings.allowWebRTC
                    objectName: "switchVoiceRoute"
                    text: routing.direct ? qsTr("Use bridge") : qsTr("Use direct")
                    onClicked: routing.useBridge(routing.direct)
                }
                VoiceButton {
                    id: settings
                    visible: !root.ownCall && !client.isDemo
                    text: routing.mismatch ? qsTr("Current call") : qsTr("Mumble settings")
                    onClicked: ui.directVoice()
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
            Caption {
                Layout.fillWidth: true
                visible: text.length > 0
                text: {
                    if (routing.mismatch) return qsTr("A different Mumble server is connected. Leave that call before joining here.")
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
                    return qsTr("The bridge uses UDP and replaces your other Matty voice session.")
                }
                wrapMode: Text.Wrap
                color: root.listening && !root.call.muted ? root.live : ui.muted
            }
            Repeater {
                id: roomList
                model: voice.channels
                delegate: Rectangle {
                    id: card
                    objectName: "voiceRoom" + modelData.number
                    readonly property bool nativeKeys: true
                    required property int index
                    function focusRoom() {
                        if (join.visible && join.enabled) join.forceActiveFocus(Qt.TabFocusReason)
                        else card.forceActiveFocus(Qt.TabFocusReason)
                    }
                    onActiveFocusChanged: if (activeFocus) root.reveal(card)
                    Keys.onPressed: event => {
                        if ([Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down].includes(event.key)) {
                            root.move(card, event.key === Qt.Key_Down || event.key === Qt.Key_Right, index)
                            event.accepted = true
                        }
                    }
                    required property var modelData
                    readonly property bool joined: root.listening && root.call.channel === modelData.number
                    Layout.fillWidth: true
                    Layout.leftMargin: modelData.depth * 12 * root.unit
                    implicitHeight: details.implicitHeight + 22 * root.unit
                    radius: 9 * root.unit
                    color: card.joined ? Qt.tint(ui.panel, Qt.alpha(ui.accent, 0.1)) : ui.panel
                    border.color: card.activeFocus || join.activeFocus || card.joined || ui.voiceSelection===modelData.number ? ui.accent : ui.line
                    border.width: card.activeFocus || join.activeFocus ? 2 : 1

                    ColumnLayout {
                        id: details
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.margins: 12 * root.unit
                        spacing: 6 * root.unit
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8 * root.unit
                            Kirigami.Icon {
                                source: "audio-volume-high"
                                implicitWidth: 19 * root.unit
                                implicitHeight: width
                                color: card.joined ? ui.accent : ui.muted
                            }
                            Caption {
                                Layout.fillWidth: true
                                text: card.modelData.name
                                font.bold: true
                            }
                            Caption {
                                color: ui.muted
                                text: card.modelData.people.length + (card.modelData.max ? " / " + card.modelData.max : "")
                            }
                            VoiceButton {
                                id: join
                                roomIndex: card.index
                                objectName: "voiceJoin"+card.modelData.number
                                visible: voice.panelAllowed && (routing.direct || client.settings.allowWebRTC) && card.modelData.number >= 0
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
                                }
                                Caption {
                                    text: parent.modelData.name || ""
                                    Layout.fillWidth: true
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
