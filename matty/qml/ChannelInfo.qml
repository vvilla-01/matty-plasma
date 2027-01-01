import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

C.Dialog {
    id: details
    property string channelId
    readonly property var channel: client.channel
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property bool canLeave: ["O","P","G"].includes(channel.type) && channel.name!=="town-square"
    readonly property bool profile: channel.type==="D" && !!channel.person?.id
    readonly property color ink: tv ? ui.fg : palette.windowText
    readonly property color secondary: ui.muted
    readonly property bool hasLinks: !!sections.links?.length
    property var sections: ({})
    property string purpose
    property string headerText
    objectName: "channelInfo"
    font.pixelSize: Math.round((tv ? 17 : 14)*u)
    title: qsTr("Channel details")
    header: null
    modal: true
    focus: true
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(ui.width-32,580*u)
    height: implicitHeight  // Said, so that PageFrame can give it back.
    padding: 18*u
    closePolicy: tv ? C.Popup.CloseOnEscape : C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    exit: Transition {}
    component Surface: Rectangle {
        color: ui.bg
        radius: (details.tv ? 16 : 12)*details.u
        border.color: ui.line
    }
    component Control: PanelButton {
        id: action
        mediaAction: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Keys.onPressed: event=>{
            if (event.key!==Qt.Key_Select) return
            if (!event.isAutoRepeat) action.click()
            event.accepted=true
        }
    }
    background: Surface { radius: details.tv ? 0 : 12*details.u; border.width: details.tv ? 0 : 1 }
    PageFrame { popup: details }
    function render() {
        purpose=channel.purpose || ""
        headerText=channel.header || ""
        sections=client.channelSections(channelId)
    }
    function inspect() {
        if (!client.channelId) return
        channelId=client.channelId
        render()
        client.inspectChannel()
        open()
    }
    function follow(target) {
        if (!visible || channelId!==client.channelId || !sections.links?.includes(target)) return
        close()
        client.openLink(target)
    }
    onOpened: {
        description.contentY=0
        if (tv) mute.forceActiveFocus(Qt.TabFocusReason)
    }
    onClosed: {
        if (management.item) management.item.close()
        confirm.close()
        destinations.close()
        sections=({})
        channelId=purpose=headerText=""
    }
    Connections {
        target: client
        function onNavigation() {
            if (!details.visible) return
            if (details.channelId!==client.channelId) details.close()
            else if (details.purpose!==(details.channel.purpose || "") ||
                     details.headerText!==(details.channel.header || "")) details.render()
        }
        function onSessionEnded() { details.close() }
    }
    readonly property string summary: {
        const type=({D:qsTr("Direct message"),G:qsTr("Group message"),
                     P:qsTr("Private channel"),O:qsTr("Public channel")})[channel.type]
        const info=client.channelInfo
        return [type, info.member_count===undefined ? "" :
                info.member_count===1 ? qsTr("1 member") : qsTr("%1 members").arg(info.member_count),
                !info.guest_count ? "" : info.guest_count===1 ? qsTr("1 guest") : qsTr("%1 guests").arg(info.guest_count)]
            .filter(Boolean).join("  ·  ")
    }
    contentItem: ColumnLayout {
        spacing: (details.tv ? 16 : 12)*details.u
        RowLayout {
            Layout.fillWidth: true
            spacing: (details.tv ? 10 : 5)*details.u
            PageTop {
                visible: details.tv
                Layout.fillWidth: true
                glyph: details.profile ? "user" : details.channel.type==="G" ? "group" : "mail-message"
                over: details.summary
                title: details.channel.display_name || details.title
                leave: ""
            }
            ColumnLayout {
                visible: !details.tv
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                C.Label {
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    textFormat: Text.PlainText
                    text: details.channel.display_name || details.title
                    elide: Text.ElideRight; color: details.ink
                    font.weight: Font.DemiBold; font.pixelSize: 19*details.u
                }
                C.Label {
                    objectName: "channelSummary"
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    textFormat: Text.PlainText
                    elide: Text.ElideRight; color: details.secondary
                    text: details.summary
                }
            }
            Control {
                id: manage
                objectName: "channelManage"
                Layout.fillWidth: false
                visible: ["O","P"].includes(details.channel.type)
                text: qsTr("Manage"); icon.name: "configure"
                KeyNavigation.up: leave.visible ? leave : links.visible ? links : members
                KeyNavigation.down: description.canScroll ? description : mute
                KeyNavigation.right: details.tv ? dismiss : cross
                onClicked: {
                    if (client.channelBusy || details.channelId!==client.channelId) return
                    management.active=true
                    management.item?.inspect(details.channelId)
                }
            }
            Control {
                id: dismiss
                objectName: "channelClose"
                visible: details.tv
                Layout.fillWidth: false
                text: qsTr("Close"); icon.name: "window-close"
                KeyNavigation.left: manage.visible ? manage : null
                KeyNavigation.up: leave.visible ? leave : links.visible ? links : members
                KeyNavigation.down: description.canScroll ? description : mute
                onClicked: details.close()
            }
            SheetCross { id: cross; objectName: "channelCross"; edge: 0; onClicked: details.close() }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(copy.implicitHeight+24*details.u,220*details.u,ui.height-(details.tv ? 400 : 320)*details.u)
            visible: !!details.sections.purpose || !!details.sections.header
            color: ui.panel
            border.color: description.activeFocus ? ui.accent : ui.line
            border.width: description.activeFocus ? Math.ceil(2*details.u) : 1
            radius: 10*details.u
            Flickable {
                id: description
                objectName: "channelDescription"
                readonly property bool nativeKeys: true
                readonly property bool canScroll: visible && contentHeight>height+1
                activeFocusOnTab: canScroll
                anchors.fill: parent; anchors.margins: 12*details.u
                clip: true; boundsBehavior: Flickable.StopAtBounds
                contentWidth: width
                contentHeight: copy.implicitHeight
                C.ScrollBar.vertical: C.ScrollBar { policy: description.canScroll ? C.ScrollBar.AlwaysOn : C.ScrollBar.AlwaysOff }
                WheelScroll { view: description }
                Keys.onPressed: event=>{
                    if (event.key===Qt.Key_Up || event.key===Qt.Key_Down) {
                        const up=event.key===Qt.Key_Up
                        if (up && atYBeginning) dismiss.forceActiveFocus(Qt.TabFocusReason)
                        else if (!up && atYEnd) mute.forceActiveFocus(Qt.TabFocusReason)
                        else contentY=Math.max(0,Math.min(contentHeight-height,contentY+(up ? -1 : 1)*height*.7))
                    } else if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key) && links.visible) {
                        if (!event.isAutoRepeat) links.click()
                    } else return
                    event.accepted=true
                }
                ColumnLayout {
                    id: copy
                    width: Math.max(1,description.width-14*details.u)
                    spacing: 5*details.u
                    Repeater {
                        model: [qsTr("Purpose"),qsTr("Header")]
                        delegate: ColumnLayout {
                            required property int index
                            required property string modelData
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            visible: !!body.text
                            C.Label {
                                textFormat: Text.PlainText
                                text: modelData; font.weight: Font.DemiBold
                                color: details.tv ? ui.accent : details.palette.text
                            }
                            C.Label {
                                id: body
                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                objectName: index===0 ? "channelPurposeText" : "channelHeaderText"
                                color: details.tv ? ui.fg : details.palette.text
                                textFormat: Text.RichText; wrapMode: Text.Wrap
                                text: ((index===0 ? details.sections.purpose : details.sections.header) || "")
                                    .replace(/style=" color:#0000ff;/g,'style=" color:'+(details.tv ? ui.accent : details.palette.link)+';')
                                onLinkActivated: link=>details.follow(link)
                            }
                        }
                    }
                }
            }
        }
        C.Label {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            wrapMode: Text.Wrap; color: details.secondary
            text: details.channel.muted ? qsTr("Muted. Mentions still notify you.") :
                                          qsTr("Mute to keep notifications for mentions only.")
        }
        GridLayout {
            columns: 2
            columnSpacing: 10*details.u; rowSpacing: 9*details.u
            uniformCellWidths: true
            Layout.fillWidth: true
            Control {
                id: mute
                objectName: "channelMute"
                row: true
                // Disabling a focused control during a network round trip drops remote focus.
                icon.name: details.channel.muted ? "notifications" : "notifications-disabled"
                text: client.channelBusy ? qsTr("Updating…") :
                      details.channel.muted ? qsTr("Unmute channel") : qsTr("Mute channel")
                KeyNavigation.up: description.canScroll ? description : manage.visible ? manage : dismiss
                KeyNavigation.down: search
                KeyNavigation.right: pins
                onClicked: if (!client.channelBusy) client.muteChannel(!details.channel.muted)
            }
            Control {
                id: pins
                objectName: "channelPins"
                row: true
                icon.name: "pin"
                text: client.channelInfo.pinnedpost_count!==undefined ?
                      qsTr("Pinned messages (%1)").arg(client.channelInfo.pinnedpost_count) : qsTr("Pinned messages")
                KeyNavigation.up: dismiss
                KeyNavigation.down: members
                KeyNavigation.left: mute
                onClicked: { details.close(); ui.search("pinned") }
            }
            Control {
                id: search
                objectName: "channelSearch"
                row: true
                icon.name: "search"
                text: qsTr("Search here")
                KeyNavigation.up: mute
                KeyNavigation.down: links.visible ? links : leave.visible ? leave : dismiss
                KeyNavigation.right: members
                onClicked: { details.close(); ui.search("channelSearch") }
            }
            Control {
                id: members
                objectName: "channelMembers"
                row: true
                text: details.profile ? qsTr("View profile") : qsTr("Members")
                icon.name: details.profile ? "user-identity" : "group"
                KeyNavigation.up: pins
                KeyNavigation.down: leave.visible ? leave : links.visible ? links : dismiss
                KeyNavigation.left: search
                onClicked: {
                    details.close()
                    if (details.profile) ui.profile(details.channel.person)
                    else extraUI.members()
                }
            }
            Control {
                id: links
                objectName: "channelShowLinks"
                row: true
                visible: details.hasLinks
                Layout.columnSpan: leave.visible ? 1 : 2
                text: qsTr("Links (%1)").arg(details.sections.links?.length || 0)
                icon.name: "insert-link"
                KeyNavigation.up: search
                KeyNavigation.down: dismiss
                KeyNavigation.right: leave.visible ? leave : dismiss
                onClicked: destinations.show(details.channelId)
            }
            Control {
                id: leave
                objectName: "channelLeave"
                row: true
                Layout.columnSpan: links.visible ? 1 : 2
                enabled: !client.channelBusy; visible: details.canLeave
                icon.name: "list-remove"
                text: details.channel.type==="G" ? qsTr("Leave group") : qsTr("Leave channel")
                KeyNavigation.up: members
                KeyNavigation.down: dismiss
                KeyNavigation.left: links.visible ? links : search
                onClicked: confirm.open()
            }
        }
        Item { visible: details.tv; Layout.fillHeight: true }
        PageFoot { visible: details.tv; Layout.fillWidth: true }
    }
    MessageLinks {
        id: destinations
        z: details.z+1
        forChannel: true
        onChosenElsewhere: target=>details.follow(target)
    }
    Loader {
        id: management
        active: false
        sourceComponent: ChannelAdmin {
            z: details.z+1
            onClosed: if (details.visible && manage.visible && details.channelId===client.channelId)
                          manage.forceActiveFocus(Qt.TabFocusReason)
        }
    }
    C.Dialog {
        id: confirm
        z: details.z+1
        objectName: "confirmLeave"
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(ui.width-32,580*details.u)
        modal: true
        focus: true
        exit: Transition {}
        padding: 20*details.u
        font.pixelSize: details.font.pixelSize
        background: Surface {}
        onOpened: cancel.forceActiveFocus(Qt.TabFocusReason)
        contentItem: ColumnLayout {
            spacing: 14*details.u
            C.Label {
                Layout.fillWidth: true
                text: qsTr("Leave conversation?"); color: details.ink
                font.pixelSize: 22*details.u; font.weight: Font.DemiBold
            }
            C.Label {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                textFormat: Text.PlainText; wrapMode: Text.Wrap
                color: details.ink
                text: qsTr("Leave %1 and remove its local history and drafts? You may need an invitation to rejoin.").arg(details.channel.display_name || "")
            }
            RowLayout {
                Layout.fillWidth: true
                Control {
                    id: cancel
                    objectName: "channelStay"
                    text: qsTr("Cancel")
                    KeyNavigation.right: accept
                    onClicked: confirm.close()
                }
                Control {
                    id: accept
                    objectName: "channelConfirmLeave"
                    enabled: !client.channelBusy && details.canLeave && details.channelId===client.channelId
                    text: qsTr("Leave")
                    KeyNavigation.left: cancel
                    onClicked: {
                        confirm.close()
                        mute.forceActiveFocus(Qt.TabFocusReason)
                        client.leaveChannel(details.channelId)
                    }
                }
            }
        }
    }
}
