import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

Rectangle {
    id: bar
    objectName: "shareBar"
    readonly property real u: ui.scale
    readonly property bool ready: client.signedIn && !client.isDemo && !!client.channelId
                                   && !client.restoring && !chat.editing
    readonly property bool hasText: !!share.text
    visible: share.files.length > 0 || hasText
    implicitHeight: review.visible ? 0 : Math.ceil(51*u)
    color: ui.panel

    RowLayout {
        visible: !review.visible
        anchors.fill: parent
        anchors.leftMargin: ui.tv ? ui.tvSafe : 12
        anchors.rightMargin: anchors.leftMargin
        spacing: 10*bar.u
        K.Icon {
            source: bar.hasText ? "text-plain" : "mail-attachment"
            implicitWidth: 22*bar.u
            implicitHeight: implicitWidth
            isMask: true
            color: ui.accent
        }
        C.Label {
            Layout.fillWidth: true
            color: ui.fg
            textFormat: Text.PlainText
            elide: Text.ElideRight
            text: !client.signedIn || client.isDemo ? qsTr("Sign in to share")
                : chat.editing ? qsTr("Finish editing to share")
                : !bar.ready ? qsTr("Choose a conversation to share")
                : bar.hasText ? qsTr("Text ready for review")
                : share.files.length===1 ? qsTr("One file ready for review")
                : qsTr("%1 files ready for review").arg(share.files.length)
            font.pixelSize: Math.round(16*bar.u)
        }
        AdaptiveButton {
            objectName: "reviewFiles"
            title: qsTr("Review")
            enabled: bar.ready
            onTriggered: review.present()
        }
        AdaptiveButton {
            objectName: "cancelShare"
            title: qsTr("Cancel")
            onTriggered: share.cancel()
        }
    }

    // Wait for sign-in and channel focus to settle. A change of workspace or
    // thread always requires a fresh review, even with matching channel IDs.
    function schedule() {
        if (review.visible) ui.dismissForSwitch(review)
        if (visible && ready) settle.restart()
    }
    Timer {
        id: settle
        interval: 180
        onTriggered: if (!ui.popupFocused && !review.visible) review.present()
    }
    Connections {
        target: share
        function onTextAdded() { chat.enter() }
    }
    Connections {
        target: client
        function onOpenChat() { bar.schedule() }
        function onSessionEnded() { bar.schedule() }
    }
    Connections {
        target: ui
        function onPopupFocusedChanged() {
            if (bar.visible && bar.ready && !ui.popupFocused && !review.visible) settle.restart()
        }
    }
    onReadyChanged: schedule()
    onVisibleChanged: schedule()

    C.Popup {
        id: review
        objectName: "shareReview"
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(596*bar.u,ui.width-32*bar.u)
        height: Math.min((bar.hasText ? 514 : 354+Math.min(3,share.files.length)*52)*bar.u,ui.height-46*bar.u)
        padding: Math.ceil(17*bar.u)
        modal: true
        focus: true
        dim: true
        C.Overlay.modal: Rectangle { color: ui.tv ? Qt.rgba(0.01,0.03,0.08,0.57) : ui.dim }
        closePolicy: C.Popup.NoAutoClose
        background: Rectangle { radius: 16*bar.u; color: ui.bg; border.color: ui.line }
        property string step: ""
        readonly property string teamName: client.teams.find(t=>t.id===client.teamId)?.display_name || client.teamId
        readonly property bool full: !bar.hasText && share.files.length+client.attachments.length>10
        readonly property Item preview: bar.hasText ? words : files
        function roomName(c) {
            const title=c.display_name || c.name || c.id || ""
            if (c.type==="D") return qsTr("Direct message · %1").arg(title)
            if (c.type==="G") return qsTr("Group message · %1").arg(title)
            return c.name && c.name!==title ? title+"  ·  #"+c.name : "#"+title
        }
        readonly property var choices: {
            if (step==="server") return client.accounts.filter(a=>!a.retrying).map(a=>({
                key:a.url, name:(a.username ? "@"+a.username+"  ·  " : "")+a.url, selected:a.url===client.site
            }))
            if (step==="team") return client.teams.map(t=>({
                key:t.id, name:t.display_name || t.name, selected:t.id===client.teamId
            }))
            if (step==="room") return client.channels.map(c=>({
                key:c.id, name:review.roomName(c), selected:c.id===client.channelId && !client.rootId
            }))
            return []
        }
        function present() {
            if (!bar.visible || !bar.ready || !share.review()) return
            step=""
            open()
        }
        function startPicker(which) {
            step=which
            options.currentIndex=Math.max(0,choices.findIndex(a=>a.selected))
            options.positionViewAtIndex(options.currentIndex,ListView.Contain)
            options.forceActiveFocus(Qt.TabFocusReason)
        }
        function back() {
            if (!step) {
                share.cancel()
                return
            }
            const origin=step==="server" ? server : step==="team" ? team : room
            step=""
            origin.forceActiveFocus(Qt.TabFocusReason)
        }
        function choose(row) {
            if (!row || row.selected) { back(); return }
            if (step==="server") client.activateServer(row.key)
            else if (step==="team") client.selectTeam(row.key)
            else if (step==="room") client.selectChannel(row.key)
        }
        onOpened: {
            words.contentY=0
            files.currentIndex=0
            files.positionViewAtBeginning()
            cancel.takeFocus()
        }
        component Destination: C.AbstractButton {
            id: dest
            required property string label
            required property string value
            readonly property bool nativeKeys: true
            Layout.fillWidth: true
            Layout.preferredHeight: Math.round(43*bar.u)
            Accessible.name: label+" "+value
            background: Rectangle {
                radius: 8*bar.u
                color: dest.activeFocus ? ui.tint : dest.hovered ? ui.subtle : ui.panel
                border.color: dest.activeFocus ? ui.accent : ui.line
                border.width: dest.activeFocus ? Math.ceil(2*bar.u) : 1
            }
            contentItem: RowLayout {
                spacing: 8*bar.u
                C.Label {
                    textFormat: Text.PlainText
                    Layout.leftMargin: 12*bar.u
                    Layout.preferredWidth: 80*bar.u
                    color: ui.muted
                    text: dest.label
                    font.pixelSize: Math.round(15*bar.u)
                }
                C.Label {
                    Layout.fillWidth: true
                    color: ui.fg
                    elide: Text.ElideMiddle
                    textFormat: Text.PlainText
                    text: dest.value
                    font.pixelSize: Math.round(16*bar.u)
                }
                C.Label {
                    textFormat: Text.PlainText
                    text: dest.enabled ? "›" : ""
                    color: ui.accent
                    Layout.rightMargin: 12*bar.u
                    font.pixelSize: Math.round(23*bar.u)
                }
            }
            Keys.onPressed: event=>{
                const controls=[server,team,room].filter(a=>a.enabled)
                const i=controls.indexOf(dest)
                if (event.key===Qt.Key_Up) (controls[i-1] || review.preview).forceActiveFocus(Qt.TabFocusReason)
                else if (event.key===Qt.Key_Down) (controls[i+1] || cancel.item).forceActiveFocus(Qt.TabFocusReason)
                else if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key)) click()
                else return
                event.accepted=true
            }
        }
        function first() { return [server,team,room,cancel.item].find(a=>a.enabled) }
        function last() { return [room,team,server,review.preview].find(a=>a.enabled) }
        contentItem: ColumnLayout {
            spacing: Math.round(8*bar.u)
            Keys.onShortcutOverride: event=>{ if (event.key===Qt.Key_Escape) event.accepted=true }
            Keys.onEscapePressed: review.back()
            RowLayout {
                Layout.fillWidth: true
                C.Label {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    color: ui.fg
                    font.pixelSize: Math.round(23*bar.u)
                    font.weight: Font.DemiBold
                    text: review.step==="server" ? qsTr("Choose a server") : review.step==="team" ?
                          qsTr("Choose a team") : review.step==="room" ? qsTr("Choose a conversation") :
                          share.files.length>1 ? qsTr("Share %1 files").arg(share.files.length) : qsTr("Share with Matty")
                }
                TvHint { visible: ui.tv; button: qsTr("Back"); action: review.step ? qsTr("Return") : qsTr("Cancel") }
            }
            ListView {
                id: options
                objectName: "shareChoices"
                readonly property bool nativeKeys: true
                visible: !!review.step
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: review.choices
                clip: true
                highlightMoveDuration: 0
                spacing: 5*bar.u
                C.ScrollBar.vertical: C.ScrollBar {}
                WheelScroll { view: options }
                delegate: C.AbstractButton {
                    id: option
                    readonly property bool nativeKeys: true
                    required property var modelData
                    width: options.width-12*bar.u
                    height: 48*bar.u
                    text: modelData.name
                    readonly property bool chosen: ListView.isCurrentItem
                    background: Rectangle {
                        color: option.chosen ? ui.tint : option.hovered ? ui.subtle : ui.panel
                        border.color: option.chosen ? ui.accent : "transparent"
                        radius: 9*bar.u
                    }
                    contentItem: C.Label {
                        verticalAlignment: Text.AlignVCenter
                        leftPadding: 14*bar.u
                        elide: Text.ElideMiddle
                        color: ui.fg
                        textFormat: Text.PlainText
                        font.pixelSize: Math.round(18*bar.u)
                        text: (option.modelData.selected ? "✓  " : "")+option.text
                    }
                    onClicked: review.choose(modelData)
                }
                Keys.onPressed: event=>{
                    if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key)) {
                        review.choose(review.choices[currentIndex])
                        event.accepted=true
                    }
                }
            }
            Flickable {
                id: words
                objectName: "shareTextPreview"
                readonly property bool nativeKeys: true
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: bar.hasText && !review.step
                clip: true
                contentWidth: width
                contentHeight: previewText.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                C.ScrollBar.vertical: C.ScrollBar {}
                WheelScroll { view: words }
                C.Label {
                    id: previewText
                    objectName: "shareText"
                    text: review.visible ? share.text : ""
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    width: words.width-14*bar.u
                    font.pixelSize: Math.round(17*bar.u)
                    color: words.activeFocus ? ui.accent : ui.fg
                }
                Keys.onPressed: event=>{
                    if (event.key===Qt.Key_Up) {
                        if (atYBeginning) cancel.takeFocus()
                        else contentY=Math.max(0,contentY-height*0.7)
                    } else if (event.key===Qt.Key_Down) {
                        if (atYEnd) review.first().forceActiveFocus(Qt.TabFocusReason)
                        else contentY=Math.min(contentHeight-height,contentY+height*0.7)
                    } else return
                    event.accepted=true
                }
            }
            ListView {
                id: files
                objectName: "shareFiles"
                readonly property bool nativeKeys: true
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !review.step && !bar.hasText
                model: share.files
                clip: true
                spacing: 3*bar.u
                highlightMoveDuration: 0
                C.ScrollBar.vertical: C.ScrollBar {}
                WheelScroll { view: files }
                delegate: Rectangle {
                    id: doc
                    readonly property bool nativeKeys: true
                    required property var modelData
                    width: files.width-12*bar.u
                    height: Math.ceil(49*bar.u)
                    color: ListView.isCurrentItem && files.activeFocus ? ui.tint : "transparent"
                    radius: 8*bar.u
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 7*bar.u
                        spacing: 0
                        RowLayout {
                            Layout.fillWidth: true
                            C.Label {
                                Layout.fillWidth: true
                                elide: Text.ElideMiddle
                                color: ui.fg
                                font.pixelSize: Math.round(17*bar.u)
                                textFormat: Text.PlainText
                                text: doc.modelData.name
                            }
                            C.Label {
                                textFormat: Text.PlainText
                                text: Qt.locale().formattedDataSize(doc.modelData.size)
                                font.pixelSize: Math.round(15*bar.u)
                                color: ui.accent
                            }
                        }
                        C.Label {
                            Layout.fillWidth: true
                            elide: Text.ElideMiddle
                            color: ui.muted
                            font.pixelSize: Math.round(14*bar.u)
                            textFormat: Text.PlainText
                            text: doc.modelData.folder
                        }
                    }
                }
                Keys.onPressed: event=>{
                    if (event.key===Qt.Key_Down && currentIndex>=count-1) review.first().forceActiveFocus(Qt.TabFocusReason)
                    else if (event.key===Qt.Key_Up && currentIndex<=0) cancel.takeFocus()
                    else return
                    event.accepted=true
                }
            }
            Destination {
                id: server
                objectName: "shareServer"
                visible: !review.step
                label: qsTr("Server")
                value: (client.me.username ? "@"+client.me.username+"  ·  " : "")+client.site
                enabled: client.accounts.filter(a=>!a.retrying).length>1
                onClicked: review.startPicker("server")
            }
            Destination {
                id: team
                objectName: "shareTeam"
                visible: !review.step && !!review.teamName
                label: qsTr("Team")
                value: review.teamName
                enabled: client.teams.length>1
                onClicked: review.startPicker("team")
            }
            Destination {
                id: room
                objectName: "shareRoom"
                visible: !review.step
                label: client.rootId ? qsTr("Thread in") : qsTr("Chat")
                value: review.roomName(client.channel)
                enabled: review.visible && client.channels.length>0
                onClicked: review.startPicker("room")
            }
            ExtraText {
                visible: !review.step
                color: ui.muted
                font.pixelSize: Math.round(15*bar.u)
                text: bar.hasText ? qsTr("Add this text to your draft, then edit or send it when you’re ready.")
                    : review.full ? qsTr("This draft can hold up to 10 files. Remove attachments or choose another chat.")
                    : qsTr("Upload adds files to your draft. You choose when to send the message.")
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12*bar.u
                AdaptiveButton {
                    id: cancel
                    objectName: "shareCancel"
                    title: review.step ? qsTr("Back") : qsTr("Cancel")
                    tvUp: review.step ? options : review.last()
                    tvDown: review.step ? options : review.preview
                    tvRight: upload.enabled && upload.visible ? upload.item : null
                    onTriggered: review.back()
                }
                Item { Layout.fillWidth: true }
                AdaptiveButton {
                    id: upload
                    objectName: "shareUpload"
                    visible: !review.step
                    title: bar.hasText ? qsTr("Add to draft") : qsTr("Upload to draft")
                    primary: true
                    enabled: bar.ready && !client.composerBusy && !review.full
                    tvLeft: cancel.item
                    tvUp: review.last()
                    tvDown: review.preview
                    onTriggered: {
                        if (share.attach()) ui.resumeChat()
                        else bar.schedule()
                    }
                }
            }
        }
    }
}
