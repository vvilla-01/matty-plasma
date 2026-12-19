import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import QtQuick.Dialogs as Native
import org.kde.kirigami as K

FocusScope {
    id: chat
    property real u: ui.scale
    readonly property bool tv: client.bigscreen
    Keys.onShortcutOverride: event=>{
        if (client.bigscreen && event.key===Qt.Key_Escape) event.accepted=true
    }
    Keys.onEscapePressed: event=>{
        event.accepted=client.bigscreen
        if (event.accepted) ui.back()
    }
    readonly property bool menuOpen: actions.visible || remove.visible || expressions.visible
    function focusMessages() {
        if (messages.count && messages.currentIndex<0) messages.currentIndex=messages.count-1
        messages.forceActiveFocus(Qt.TabFocusReason)
    }
    function handleBack() {
        if (!chat.activeFocus || messages.activeFocus || !visible) return false
        if (compose.activeFocus) chat.options=[]
        focusMessages()
        return true
    }
    function moveButton(button, event) {
        if (!tv) return
        const header=[backButton,follow,pins,find,members]
        const inHeader=header.includes(button)
        const buttons=(inHeader ? header : [attachButton,compose,emotes,sendButton]).filter(b=>b.visible && b.enabled)
        const index=buttons.indexOf(button)
        const key=event.key
        if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(key)) button.click()
        else if (key===Qt.Key_Up || key===Qt.Key_Down) focusMessages()
        else if (key===Qt.Key_Left || key===Qt.Key_Right) {
            const next=index+(key===Qt.Key_Left ? -1 : 1)
            if (next<0) {
                ui.showNav=true
                sidebar.focusActive()
            } else if (next>=buttons.length) focusMessages()
            else buttons[next].forceActiveFocus(Qt.TabFocusReason)
        } else return
        event.accepted=true
    }
    component ChatButton: ActionIcon {
        id: action
        readonly property bool nativeKeys: chat.tv
        Keys.onPressed: event=>chat.moveButton(action,event)
    }
    property string editing: ""
    property string editReason: ""
    property var target: ({})
    property var attachment: ({})
    readonly property bool galleryOpen: viewer.visible
    readonly property bool pasteOpen: pasteDialog.visible
    readonly property var targetMedia: media.galleryFiles(target.files || [])
    property int unread: 0
    property string anchorPost: ""
    property real anchorOffset: 0
    property real scrollOffset: 0
    property var options: []
    property bool restoring: false
    function enter() {
        chat.editing = ""
        compose.text = client.currentDraft()
        compose.cursorPosition=compose.length
        chat.unread=0
        jump()
        if (client.bigscreen) { messages.currentIndex=messages.count-1; messages.forceActiveFocus(Qt.TabFocusReason) }
        else compose.forceActiveFocus()
    }
    function jump() {
        anchorPost=""
        messages.positionViewAtEnd()
        unread=0
        chat.scrollOffset=0
    }
    function keepPlace() {
        if (restoring) return
        chat.scrollOffset=Math.max(0,messages.contentHeight - messages.height - (messages.contentY-messages.originY))
        const top=messages.itemAt(2,messages.contentY+1)
        anchorPost=top?.modelData?.id || ""
        anchorOffset=top ? messages.contentY-top.y : 0
        if (chat.scrollOffset<20) chat.unread=0
        else if (chat.unread>0) {
            const bottom=messages.indexAt(2, messages.contentY+messages.height-1)
            if (bottom>=0) chat.unread=Math.min(chat.unread, messages.count-1-bottom)
        }
        client.visibleState(chat.visible,chat.scrollOffset<20)
    }
    function menu(post,item) {
        chat.target = post
        chat.editReason=client.editReason(post.id)
        if (tv) {
            const overlay=C.Overlay.overlay
            actions.popup(overlay, (overlay.width-actions.width)/2, Math.max(12,(overlay.height-actions.height)/2))
        } else actions.popup(item,0,item.height)
    }
    function saveAttachment(file) {
        chat.attachment=file
        download.selectedFile=media.saveTarget(file.name || "")
        download.open()
    }
    function append(text) {
        compose.insert(compose.cursorPosition,text)
        compose.forceActiveFocus()
        if (!chat.editing) client.draft(emojiEditor.message())
    }
    function submit() { if (compose.text.trim() || client.attachments.length) client.send(emojiEditor.message(),chat.editing) }
    function suggest() {
        if (!compose.activeFocus || !compose.text) { chat.options=[]; return }
        const value = compose.text.slice(0,compose.cursorPosition)
        if (value.startsWith("/")) { chat.options=extras.suggestions.slice(0,6); return }
        const m = value.match(/(?:^|\s)([@~:])([\w.\-]*)$/)
        let out=[]
        if (m) {
            const list=m[1]==="@" ? client.members : m[1]==="~" ? client.channels : client.emoji
            for (const row of list) {
                let name=row.username||row.name
                if (!name || !name.toLowerCase().includes(m[2].toLowerCase())) continue
                let token=m[1]+name+(m[1]===":" ? ":" : "")
                out.push({label:(row.symbol||"")+" "+token,from:value.length-m[2].length-1,insert:token+" "})
                if (out.length===6) break
            }
        }
        chat.options=out
    }
    function take(row) {
        const start=row.from || 0
        compose.remove(start,compose.cursorPosition)
        compose.insert(start,row.insert)
        compose.cursorPosition=start+row.insert.length
        compose.forceActiveFocus()
        chat.options=[]
        if (!chat.editing) client.draft(emojiEditor.message())
    }
    onVisibleChanged: client.visibleState(visible,chat.scrollOffset<20)
    Connections {
        target: extras
        function onSuggestionsChanged() { chat.suggest() }
    }
    Connections {
        target: client
        function onPosted() {
            const edit=chat.editing
            chat.editing=""
            compose.text=edit ? client.currentDraft() : ""
            chat.options=[]
            jump()
        }
        function onNewPost(mine) { if (mine) Qt.callLater(chat.jump); else if (chat.scrollOffset>=20) chat.unread++ }
        function onFocusComposer(text) { ui.showingPlugin=false; chat.append(text) }
        function onSessionEnded() {
            viewer.reset()
            download.close()
            upload.close()
            actions.close()
            remove.close()
            expressions.close()
            compose.clear()
            chat.target={}
            chat.attachment={}
            chat.options=[]
        }
    }
    ColumnLayout {
        anchors.fill: parent; spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.preferredHeight: 62*chat.u; Layout.leftMargin: 17; Layout.rightMargin: 12
            spacing: 7*chat.u
            ChatButton { id: backButton; visible: !!client.rootId || ui.narrow; glyph: "go-previous"; tip: qsTr("Back"); onClicked: ui.back() }
            C.Label { text: "#"; color: ui.muted; visible: !client.rootId && ["O","P"].includes(client.channel.type); font.pixelSize: 23*chat.u }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 1
                C.Label {
                    text: client.rootId ? qsTr("Thread in %1").arg(client.channel.display_name) : client.channel.display_name || qsTr("Conversations")
                    textFormat: Text.PlainText; color: ui.fg; Layout.fillWidth: true; elide: Text.ElideRight
                    font.pixelSize: 18*chat.u; font.weight: Font.DemiBold
                }
                C.Label {
                    text: client.channelDescription(client.channel.header || client.channel.purpose || "")
                    textFormat: Text.RichText; visible: !!text; Layout.fillWidth: true
                    Layout.maximumHeight: 23*chat.u
                    clip: true; font.pixelSize: 12*chat.u; color: ui.muted
                    onLinkActivated: link=>client.openLink(link)
                }
            }
            C.Button {
                id: follow
                readonly property bool nativeKeys: chat.tv
                visible: !!client.rootId
                text: client.following ? qsTr("Unfollow") : qsTr("Follow")
                onClicked: client.follow()
                Keys.onPressed: event=>chat.moveButton(follow,event)
            }
            ChatButton { id: pins; objectName: "chat-pins"; glyph: "pin"; tip: qsTr("Pinned messages"); onClicked: ui.search("pinned") }
            ChatButton { id: find; objectName: "chat-find"; glyph: "search"; tip: qsTr("Search"); onClicked: ui.search("search") }
            ChatButton { id: members; objectName: "chat-members"; glyph: "group"; tip: qsTr("Members"); selected: ui.showPeople; onClicked: {
                if (!client.bigscreen && ui.width>=1080*ui.scale) client.setting("members",!ui.membersVisible)
                else ui.search("people")
            } }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: ui.line }
        Item {
            Layout.fillHeight: true; Layout.fillWidth: true
            ListView {
                id: messages
                objectName: "timeline"
                anchors.fill: parent
                property bool nativeKeys: true
                model: client.posts
                clip: true
                cacheBuffer: 1400
                onHeightChanged: if (visible && chat.scrollOffset<20) Qt.callLater(chat.jump)
                onContentHeightChanged: if (visible && !moving && chat.scrollOffset<20) Qt.callLater(chat.jump)
                reuseItems: true
                C.ScrollBar.vertical: C.ScrollBar {}
                header: Item {
                    width: messages.width
                    height: older.visible ? older.implicitHeight+12 : 8
                    readonly property alias olderButton: older
                    C.ToolButton {
                        id: older
                        visible: !client.isDemo && !client.rootId && !!messages.count
                        anchors.centerIn: parent
                        text: qsTr("Earlier messages")
                        icon.name: "go-up"
                        readonly property var tvUp: pins
                        readonly property var tvDown: messages
                        onClicked: { client.older(); if (chat.tv) chat.focusMessages() }
                    }
                }
                delegate: Post {
                    required property var modelData
                    required property int index
                    width: messages.width
                    post: modelData
                    first: index===0 || new Date(modelData.create_at).toDateString()!==new Date(client.posts[index-1]?.create_at).toDateString()
                    selected: messages.activeFocus && messages.currentIndex===index && client.bigscreen
                    onMenuRequested: button=>chat.menu(modelData,button)
                    onReactionRequested: expressions.pick(modelData.id)
                    onSaveRequested: file=>chat.saveAttachment(file)
                    onViewRequested: (files, position)=>viewer.present(files, position)
                }
                onMovementEnded: chat.keepPlace()
                onContentYChanged: if (moving || C.ScrollBar.vertical.pressed || atYEnd) chat.keepPlace()
                onCountChanged: {
                    const offset=chat.scrollOffset
                    const post=chat.anchorPost, dy=chat.anchorOffset
                    chat.restoring=true
                    Qt.callLater(()=>{
                        messages.forceLayout()
                        if (chat.tv && messages.activeFocus && offset<20) messages.currentIndex=messages.count-1
                        const index=post && offset>=20 ? client.posts.findIndex(p=>p.id===post) : -1
                        if (offset<20 || chat.scrollOffset<20) messages.positionViewAtEnd()
                        else if (index>=0) {
                            messages.positionViewAtIndex(index,ListView.Beginning)
                            const item=messages.itemAtIndex(index)
                            if (item) messages.contentY=Math.max(messages.originY,Math.min(item.y+dy,messages.originY+messages.contentHeight-messages.height))
                        } else messages.contentY=Math.max(messages.originY,messages.originY+messages.contentHeight-messages.height-offset)
                        chat.restoring=false
                        chat.keepPlace()
                    })
                }
                Keys.onSpacePressed: if (currentItem?.galleryFiles.length) viewer.present(currentItem.galleryFiles, 0)
                Keys.onLeftPressed: ui.back()
                Keys.onRightPressed: if (compose.visible) compose.forceActiveFocus(Qt.TabFocusReason)
                Keys.onReturnPressed: if (currentItem) chat.menu(currentItem.modelData,currentItem)
                Keys.onEnterPressed: if (currentItem) chat.menu(currentItem.modelData,currentItem)
                Keys.onPressed: event=>{
                    if (chat.tv && event.key===Qt.Key_Menu) {
                        pins.forceActiveFocus(Qt.TabFocusReason)
                        event.accepted=true
                    }
                    else if (chat.tv && event.key===Qt.Key_End) {
                        currentIndex=count-1
                        chat.jump()
                        event.accepted=true
                    }
                    else if (event.key===Qt.Key_Select && currentItem) { chat.menu(currentItem.modelData,currentItem);event.accepted=true }
                    else if (event.key===Qt.Key_Down && currentIndex===count-1) {compose.forceActiveFocus(Qt.TabFocusReason);event.accepted=true}
                    else if (chat.tv && event.key===Qt.Key_Up && currentIndex<=0) {
                        if (headerItem?.olderButton?.visible) {
                            positionViewAtBeginning()
                            headerItem.olderButton.forceActiveFocus(Qt.TabFocusReason)
                        } else pins.forceActiveFocus(Qt.TabFocusReason)
                        event.accepted=true
                    }
                    else if (chat.tv && (event.key===Qt.Key_Up || event.key===Qt.Key_Down)) {
                        currentIndex=Math.max(0, Math.min(count-1, currentIndex+(event.key===Qt.Key_Up ? -1 : 1)))
                        positionViewAtIndex(currentIndex,ListView.Contain)
                        Qt.callLater(chat.keepPlace)
                        event.accepted=true
                    }
                }
            }
            C.Button {
                anchors { bottom: parent.bottom; bottomMargin: 7; horizontalCenter: parent.horizontalCenter }
                visible: chat.scrollOffset>150 || chat.unread>0
                text: !chat.unread ? qsTr("Jump to present") : client.rootId
                      ? (chat.unread===1 ? qsTr("1 new reply") : qsTr("%1 new replies").arg(chat.unread))
                      : (chat.unread===1 ? qsTr("1 new message") : qsTr("%1 new messages").arg(chat.unread))
                icon.name: "go-down"
                onClicked: chat.jump()
            }
            C.BusyIndicator { anchors.centerIn: parent; running: client.loading && !messages.count; visible: running }
            K.PlaceholderMessage {
                anchors.centerIn: parent; width: parent.width*.82
                visible: !client.loading && !messages.count && client.signedIn
                text: client.channelId ? qsTr("Start the conversation") : qsTr("Select a channel")
                icon.name: "view-conversation-balloon"
            }
        }
        ColumnLayout {
            Layout.fillWidth: true; Layout.margins: 12*chat.u; spacing: 4
            visible: !!client.channelId
            C.Label { text: client.typing; visible: !!text; color: ui.muted; textFormat: Text.PlainText }
            RowLayout {
                visible: !!chat.editing
                C.Label { Layout.fillWidth: true; text: qsTr("Editing message"); color: ui.muted }
                C.ToolButton { text: qsTr("Cancel"); onClicked: { chat.editing=""; compose.text=client.currentDraft() } }
            }
            Flow {
                Layout.fillWidth: true; spacing: 6
                Repeater {
                    model: client.attachments
                    C.Button {
                        required property int index
                        required property var modelData
                        text: modelData.name.slice(0,34)+(modelData.id?"":"…"); icon.name: "edit-delete"; onClicked: client.removeUpload(index)
                    }
                }
            }
            Repeater {
                model: chat.options
                C.ItemDelegate {
                    required property var modelData
                    Layout.fillWidth: true
                    text: modelData.label
                    onClicked: chat.take(modelData)
                }
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: inputRow.implicitHeight + 12
                radius: 11*chat.u; color: ui.panel
                border.color: compose.activeFocus ? ui.accent : ui.line
                border.width: chat.tv && compose.activeFocus ? Math.ceil(2*chat.u) : 1
                RowLayout {
                    id: inputRow
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 7 }
                    spacing: 4
                    ChatButton { id: attachButton; objectName: "chat-attachButton"; glyph: "mail-attachment"; tip: qsTr("Attach files"); enabled: !chat.editing; onClicked: upload.open() }
                    C.ScrollView {
                        id: composeFrame
                        Layout.preferredWidth: 0
                        contentWidth: availableWidth
                        Layout.fillWidth: true; Layout.preferredHeight: Math.min(140,Math.max(38*chat.u,compose.implicitHeight))
                        clip: true
                        C.TextArea {
                            id: compose
                            implicitWidth: 1
                            objectName: "composer"
                            readonly property var tvUp: messages
                            readonly property var tvDown: sendButton.enabled ? sendButton : emotes
                            wrapMode: TextEdit.Wrap; font.pixelSize: (chat.tv ? 17 : 15)*chat.u
                            textFormat: TextEdit.PlainText; color: ui.fg
                            verticalAlignment: TextEdit.AlignVCenter
                            background: Item {}
                            readOnly: client.sending
                            placeholderTextColor: ui.muted
                            placeholderText: client.rootId ? qsTr("Reply to thread") : qsTr("Message %1").arg(client.channel.display_name || "")
                            Component.onCompleted: emojiEditor.attach(textDocument,Math.round(20*chat.u))
                            onTextChanged: {
                                emojiEditor.schedule()
                                if ((activeFocus || ui.tvEditing(compose)) && !chat.editing) {
                                    const source=emojiEditor.message()
                                    client.draft(source)
                                    extras.complete(source,client.rootId)
                                    Qt.callLater(chat.suggest)
                                }
                            }
                            Keys.onPressed: event=>{
                                if (chat.tv && !event.modifiers && event.key===Qt.Key_Left && cursorPosition===0 && attachButton.enabled) {
                                    attachButton.forceActiveFocus(Qt.TabFocusReason)
                                    event.accepted=true
                                } else if (chat.tv && !event.modifiers && event.key===Qt.Key_Right && cursorPosition===length) {
                                    emotes.forceActiveFocus(Qt.TabFocusReason)
                                    event.accepted=true
                                } else if (event.matches(StandardKey.Paste) && !readOnly && !chat.editing) {
                                    const result=client.previewPaste()
                                    event.accepted=!!result.handled
                                    if (result.names) {
                                        pasteDialog.review=result
                                        pasteDialog.open()
                                    }
                                } else if ((event.matches(StandardKey.Copy) || event.matches(StandardKey.Cut)) && selectedText.length) {
                                    emojiEditor.copy(selectionStart,selectionEnd)
                                    if (event.matches(StandardKey.Cut) && !readOnly) remove(selectionStart,selectionEnd)
                                    event.accepted=true
                                } else if (event.key===Qt.Key_Tab && chat.options.length) {
                                    chat.take(chat.options[0]); event.accepted=true
                                } else if ((event.key===Qt.Key_Return || event.key===Qt.Key_Enter) && !(event.modifiers & Qt.ShiftModifier)) {
                                    event.accepted=true
                                    chat.submit()
                                }
                            }
                        }
                    }
                    ChatButton { id: emotes; objectName: "chat-emotes"; glyph: "smiley-add"; tip: qsTr("Emoji and GIFs"); onClicked: expressions.pick() }
                    ChatButton { id: sendButton; objectName: "chat-sendButton"; glyph: "mail-send"; tip: qsTr("Send"); selected: true; enabled: !client.sending && (!!compose.text.trim() || client.attachments.length>0); opacity: enabled ? 1 : .55; onClicked: chat.submit() }
                }
                DropArea { anchors.fill: parent; onDropped: drop=>{ for(const file of drop.urls) client.upload(file) } }
            }
        }
    }
    C.Menu {
        id: actions
        objectName: "messageActions"
        font.pixelSize: chat.tv ? Math.round(16*chat.u) : ui.font.pixelSize
        modal: chat.tv
        onOpened: {
            if (chat.tv) {
                x=Math.round((parent.width-width)/2)
                y=Math.max(8,Math.round((parent.height-height)/2))
                currentIndex=chat.targetMedia.length>0 ? 0 : 1
                itemAt(currentIndex).forceActiveFocus(Qt.TabFocusReason)
            }
        }
        onClosed: if (chat.tv && client.signedIn && chat.visible && !chat.activeFocus && !viewer.visible &&
                      !remove.visible && !expressions.visible) chat.focusMessages()
        C.MenuItem {
            text: qsTr("View photos and videos")
            icon.name: "view-preview"
            visible: chat.targetMedia.length>0
            height: visible ? implicitHeight : 0
            enabled: visible
            onTriggered: viewer.present(chat.targetMedia, 0)
        }
        C.MenuItem { text: qsTr("Reply in thread"); icon.name: "mail-reply-sender"; onTriggered: client.thread(chat.target.root_id || chat.target.id) }
        C.MenuItem { text: qsTr("React"); icon.name: "smiley-add"; onTriggered: expressions.pick(chat.target.id) }
        C.MenuItem { text: qsTr("Quote"); onTriggered: chat.append("> "+chat.target.message.replace(/\n/g,"\n> ")+"\n") }
        C.MenuItem { text: chat.target.saved ? qsTr("Unsave") : qsTr("Save"); onTriggered: client.postAction(chat.target.id,"save") }
        C.MenuItem { text: chat.target.is_pinned ? qsTr("Unpin") : qsTr("Pin"); onTriggered: client.postAction(chat.target.id,"pin") }
        C.MenuItem { text: qsTr("Mark unread"); onTriggered: client.postAction(chat.target.id,"unread") }
        C.MenuItem { text: qsTr("Copy text"); onTriggered: client.postAction(chat.target.id,"copy") }
        C.MenuItem { text: qsTr("Copy link"); enabled: !client.isDemo; onTriggered: client.postAction(chat.target.id,"link") }
        C.MenuItem {
            text: chat.editReason && chat.target.user_id===client.myId ? qsTr("Edit window closed") : qsTr("Edit")
            enabled: !chat.editReason
            C.ToolTip.visible: hovered && !!chat.editReason
            C.ToolTip.text: chat.editReason
             onTriggered: { chat.editing=chat.target.id; compose.text=chat.target.message; compose.forceActiveFocus() } }
        C.MenuItem { text: qsTr("Delete"); enabled: chat.target.user_id===client.myId; onTriggered: remove.open() }
    }
    C.Dialog {
        id: remove
        title: qsTr("Delete this message?")
        anchors.centerIn: parent
        modal: true
        standardButtons: C.Dialog.Yes|C.Dialog.Cancel
        onAccepted: client.postAction(chat.target.id,"delete")
    }
    ExpressionPicker { id: expressions; onInsert: value=>chat.append(value) }
    ExtraSheet {
        id: pasteDialog
        objectName: "pasteConfirmation"
        property var review: ({})
        readonly property string conversation: client.channelId+"/"+client.rootId
        onConversationChanged: if (visible) close()
        title: review.names?.length>1 ? qsTr("Upload files?") : qsTr("Upload file?")
        primary: qsTr("Upload")
        canSubmit: !!review.names && !client.sending && !chat.editing
        onSubmitted: {
            client.confirmPaste()
            accept()
        }
        onAboutToHide: {
            client.cancelPaste()
            review={}
        }
        Connections {
            target: client
            function onSessionEnded() { pasteDialog.close() }
            function onOpenChat() { pasteDialog.close() }
        }
        ExtraText {
            font.weight: Font.DemiBold
            text: pasteDialog.review.thread ? qsTr("Thread in %1").arg(pasteDialog.review.destination || "") :
                                             (pasteDialog.review.destination || "")
        }
        ExtraText { text: pasteDialog.review.site || ""; color: ui.muted }
        Image {
            visible: !!source.toString()
            source: pasteDialog.review.preview || ""
            cache: false
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(210*ui.scale,ui.height*.32)
            fillMode: Image.PreserveAspectFit
        }
        Repeater {
            model: pasteDialog.review.names || []
            ExtraText { required property string modelData; text: modelData; wrapMode: Text.WrapAnywhere }
        }
        ExtraText {
            color: ui.muted
            text: qsTr("Upload adds these attachments to your draft. Send the message when you’re ready.")
        }
    }
    Native.FileDialog { id: upload; fileMode: Native.FileDialog.OpenFiles; onAccepted: {for (const url of selectedFiles) client.upload(url)} }
    Native.FileDialog {
        id: download
        fileMode: Native.FileDialog.SaveFile
        onAccepted: if (chat.attachment.id) client.download(chat.attachment.id,selectedFile)
    }
    Gallery {
        id: viewer
        onSaveRequested: file=>chat.saveAttachment(file)
        onClosed: Qt.callLater(()=>{
            if (client.bigscreen && client.signedIn && chat.visible && !viewer.visible)
                messages.forceActiveFocus(Qt.TabFocusReason)
        })
    }
}
