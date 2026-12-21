import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

C.Dialog {
    id: details
    property string channelId
    readonly property var channel: client.channel
    readonly property real u: ui.scale
    readonly property bool canLeave: ["O","P","G"].includes(channel.type) && channel.name!=="town-square"
    objectName: "channelInfo"
    font.pixelSize: Math.round((client.bigscreen ? 17 : 14)*u)
    title: qsTr("Channel details")
    modal: true
    focus: true
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(ui.width-32,530*u)
    standardButtons: C.Dialog.Close
    function inspect() {
        channelId=client.channelId
        client.inspectChannel()
        open()
    }
    onOpened: if (client.bigscreen) mute.forceActiveFocus(Qt.TabFocusReason)
    onClosed: confirm.close()
    Connections {
        target: client
        function onNavigation() {
            if (details.visible && details.channelId!==client.channelId) details.close()
        }
        function onSessionEnded() { details.close() }
    }
    contentItem: ColumnLayout {
        spacing: 9*details.u
        C.Label {
            Layout.fillWidth: true; textFormat: Text.PlainText
            text: details.channel.display_name || ""; elide: Text.ElideRight
            font.bold: true; font.pixelSize: 20*details.u
        }
        C.Label {
            Layout.fillWidth: true; elide: Text.ElideRight
            text: {
                const type=({D:qsTr("Direct message"),G:qsTr("Group message"),P:qsTr("Private channel"),O:qsTr("Public channel")})[details.channel.type] || ""
                const count=client.channelInfo.member_count
                return count===undefined ? type : qsTr("%1 · %2 members").arg(type).arg(count)
            }
        }
        C.ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(150*details.u,ui.height*.19,description.implicitHeight)
            visible: !!description.text; clip: true
            contentWidth: availableWidth
            C.Label {
                id: description
                width: parent.width
                textFormat: Text.RichText; wrapMode: Text.Wrap
                text: [details.channel.header,details.channel.purpose].filter(t=>!!t).map(t=>client.channelDescription(t)).join("<br/><br/>")
                onLinkActivated: link=>client.openLink(link)
            }
        }
        C.Button {
            id: mute
            objectName: "channelMute"
            Layout.fillWidth: true
            enabled: !client.channelBusy
            icon.name: details.channel.muted ? "notifications" : "notifications-disabled"
            text: details.channel.muted ? qsTr("Unmute channel") : qsTr("Mute channel")
            onClicked: client.muteChannel(!details.channel.muted)
        }
        C.Button {
            Layout.fillWidth: true
            visible: ["P","O"].includes(details.channel.type)
            icon.name: "search"
            text: qsTr("Search in this channel")
            onClicked: { details.close(); ui.search("search","in:"+details.channel.name+" ") }
        }
        C.Button {
            Layout.fillWidth: true
            visible: !!details.channel.person?.id
            text: qsTr("View profile")
            icon.name: "user-identity"
            onClicked: { details.close(); ui.profile(details.channel.person) }
        }
        C.Button {
            Layout.fillWidth: true
            icon.name: "pin"
            text: qsTr("Pinned messages")
            onClicked: { details.close(); ui.search("pinned") }
        }
        C.Button {
            Layout.fillWidth: true
            objectName: "channelLeave"
            enabled: !client.channelBusy; visible: details.canLeave
            icon.name: "list-remove"
            text: details.channel.type==="G" ? qsTr("Leave group") : qsTr("Leave channel")
            onClicked: confirm.open()
        }
    }
    C.Dialog {
        id: confirm
        objectName: "confirmLeave"
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: details.width
        modal: true
        focus: true
        title: qsTr("Leave conversation?")
        standardButtons: C.Dialog.Cancel | C.Dialog.Yes
        onOpened: standardButton(C.Dialog.Cancel).forceActiveFocus(Qt.TabFocusReason)
        onAccepted: {
            if (details.channelId===client.channelId) client.leaveChannel(details.channelId)
            details.close()
        }
        C.Label {
            // Wrap against the channel sheet width even while the dialog is resizing.
            width: Math.max(1, details.width - confirm.leftPadding - confirm.rightPadding)
            textFormat: Text.PlainText; wrapMode: Text.Wrap
            text: qsTr("Leave %1 and remove its local history and drafts? You may need an invitation to rejoin.").arg(details.channel.display_name || "")
        }
    }
}
