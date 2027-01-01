import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

FocusScope {
    id: chat
    property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property bool onTimeline: messages.activeFocus && !messages.earlierFocused
    readonly property bool chatReady: visible && ui.active && client.signedIn && !ui.popupFocused && !ui.mediaSurface &&
        !menuOpen && !pasteOpen && !sidebar.menuOpen && !preferences.visible && !finder.visible && !keyboard.visible
    // A delayed focus request can reach the timeline behind a modal sheet.
    // Check for its full-window backdrop too. The keypad's suggestion strip
    // uses a window-sized parent but leaves the conversation unobstructed.
    readonly property bool covered: {
        const overlay = C.Overlay.overlay
        return !!overlay && overlay.children.some(item => item !== remoteTyping && item.visible &&
            item.width >= overlay.width && item.height >= overlay.height)
    }
    // A popup can cover a visible timeline without deactivating the window.
    // Keep its reading position while covered, and only acknowledge the latest
    // post when the conversation is back in view and still following the end.
    readonly property bool readingChat: chatReady && !covered && ui.visible && ui.visibility !== Window.Minimized &&
        !ui.resting && !ui.launching && !ui.launchTransition && !ui.quitting && !ui.tvLanding && !ui.showingPlugin &&
        !ui.focusInActivity && !restore.visible && !quitTv.visible && !reactionDefaults.visible &&
        !details.visible && !directPane.visible && !voiceLogin.visible && !openLink.visible &&
        !client.choosing
    // Workspace changes can expose the timeline between two property writes
    // without painting it. Disarm immediately and wait for bindings to settle
    // before any scroll or focus callback can acknowledge the conversation.
    property bool receiptsReady: false
    function armReceipts() {
        if (!readingChat) return
        receiptsReady=true
        client.visibleState(true, followingEnd)
    }
    onReadingChatChanged: {
        if (readingChat) Qt.callLater(armReceipts)
        else {
            receiptsReady=false
            client.visibleState(false, followingEnd)
        }
    }
    readonly property bool vimEnabled: !!client.settings.vimKeys && ui.controller==="Keyboard" && chatReady
    readonly property bool dictationReady: chatReady && activeFocus && !ui.quitting && !client.template &&
        !!client.channelId && compose.visible && compose.enabled && !compose.readOnly && !compose.inputMethodComposing
    // A bridge can still report muted while an unmute request is in flight.
    readonly property bool openMic: ui.inCall && (!ui.call.muted || (ui.call!==mumble && ui.call.micPending))
    readonly property string destination: JSON.stringify([client.site,client.myId,client.channelId,client.rootId,editing])
    onDestinationChanged: if (dictation.busy) dictation.cancel()
    onDictationReadyChanged: if (!dictationReady && dictation.busy) dictation.cancel()
    onOpenMicChanged: if (openMic && dictation.busy) dictation.cancel()
    function dictationKey(action) {
        if (action==="press") {
            if (!dictationReady) return false
            if (openMic) ui.toast(qsTr("Mute your call before dictating."))
            else {
                if (!dictation.busy) remoteTyping.finish()
                dictation.start()
            }
        } else if (action==="release" && dictationReady && !openMic) dictation.finish()
        else dictation.cancel()
        return true
    }
    property bool dictated: false
    Connections {
        target: dictation
        function onCommitted(text) {
            if (!chat.dictationReady || chat.openMic) return
            const at=compose.cursorPosition
            const value=dictation.fitted(compose.text.slice(0,at),text,compose.text.slice(at))
            // The next recording can already be running. Only typing ends it.
            chat.dictated=true
            chat.append(value)
            chat.dictated=false
            compose.cursorPosition=at+value.length
        }
    }
    property string linkedPost: ""
    Timer { id: linkHighlight; interval: 3000; onTriggered: chat.linkedPost="" }
    function remoteWrite() {
        if (!compose.visible || !compose.enabled || compose.readOnly) return false
        compose.forceActiveFocus(Qt.TabFocusReason)
        return compose.activeFocus
    }
    function remoteEmoji() { if (emotes.enabled && emotes.visible) emotes.click() }
    function remoteInfo() {
        // DVD Menu, Hold Right and F6 only move focus. Keep the current
        // reading position until OK, even with repeated key presses.
        const target=jumpButton.visible && jumpButton.enabled ? jumpButton : pins
        if (!target.activeFocus && tv) ui.playCue("move")
        target.forceActiveFocus(Qt.TabFocusReason)
    }
    function remoteRecent() {
        messages.currentIndex=messages.count-1
        jump()
        focusMessages()
    }
    Keys.onShortcutOverride: event=>{
        if (client.bigscreen && event.key===Qt.Key_Escape) event.accepted=true
    }
    Keys.onEscapePressed: event=>{
        event.accepted=client.bigscreen
        if (event.accepted) ui.back()
    }
    readonly property bool menuOpen: qubeConfirm.visible || qubeFiles.visible || answers.visible || actions.visible || remove.visible || expressions.visible || reactions.visible || delivery.visible || links.visible
    ChannelInfo { id: details }
    function focusMessages() {
        if (messages.count && messages.currentIndex<0) messages.currentIndex=messages.count-1
        // ListView is a focus scope. Focusing it alone re-enters the last
        // focused child, even if the header has since scrolled off screen.
        const earlier=messages.headerItem?.olderButton
        if (earlier?.focus) earlier.focus=false
        messages.forceActiveFocus(Qt.TabFocusReason)
    }
    // False where there is nothing to show of it: a clip, a plan that is over, a desktop.
    function showPlan(post) {
        if (!planPage.item?.inspect(post)) return false
        // Posts that come in meanwhile must not take the selection with them, nor must a mouse leave it elsewhere.
        const row=client.timelineModel.locate(post.id)
        if (row>=0) messages.currentIndex=row
        rememberAnchor(true)
        followingEnd=false
        return true
    }
    function leavePlan(post) {
        if (!visible || !client.signedIn) return
        const there=client.timelineModel.locate(post.id)>=0
        // The list leaves its selection below the end where the latest post was deleted.
        if (messages.currentIndex>=messages.count) messages.currentIndex=messages.count-1
        // Another conversation has found its own place already.
        if (there || !followingEnd) keepPlace(true)
        focusMessages()
        // The list gives it back to the row that had it before, which may be another one.
        if (there) messages.currentItem?.forceActiveFocus(Qt.TabFocusReason)
    }
    function handleBack() {
        if (!chat.activeFocus || onTimeline || !visible) return false
        if (compose.activeFocus) chat.options=[]
        focusMessages()
        return true
    }
    function moveButton(button, event) {
        const header=[backButton,serverAlerts,jumpButton,followTool,follow,pins,find,members,infoButton]
        const inHeader=header.includes(button)
        if (!tv && (!inHeader || (event.modifiers & ~Qt.KeypadModifier))) return
        const buttons=(inHeader ? header : [attachButton,compose,keysButton,emotes,sendButton]).filter(b=>b.visible && b.enabled)
        const index=buttons.indexOf(button)
        const key=event.key
        if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(key)) { if (!event.isAutoRepeat) button.click() }
        else if (key===Qt.Key_Up && !inHeader && uploads.count) uploads.forceActiveFocus(Qt.TabFocusReason)
        else if (key===Qt.Key_Up && inHeader && tv && ui.hasBars) ui.focusActivity()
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
        mediaAction: true
        readonly property bool nativeKeys: chat.tv
        Keys.onPressed: event=>chat.moveButton(action,event)
    }
    component ChannelTool: ChatButton {
        id: tool
        required property string label
        readonly property bool labelled: chat.tv && (activeFocus || (chat.width>845*chat.u && !client.rootId && !jumpHost.visible))
        readonly property color foreground: tvFocus ? (ui.accent.hslLightness>.56 ? "#111723" : "white") : ink
        implicitWidth: labelled ? toolRow.implicitWidth+22*chat.u : implicitHeight
        implicitHeight: (chat.tv ? 46 : 34)*chat.u
        C.ToolTip.visible: !chat.tv && hovered
        contentItem: Item {
            Row {
                id: toolRow
                anchors.centerIn: parent
                spacing: 6*chat.u
                MediaGlyph {
                    anchors.verticalCenter: parent.verticalCenter
                    glyph: tool.glyph
                    width: chat.tv ? 26*chat.u : ui.barIcon; height: width
                    ink: tool.foreground
                }
                C.Label {
                    textFormat: Text.PlainText
                    anchors.verticalCenter: parent.verticalCenter
                    visible: tool.labelled
                    text: tool.label
                    font.pixelSize: 15*chat.u
                    font.weight: Font.DemiBold
                    color: tool.foreground
                }
            }
        }
    }
    property string editing: ""
    property string editReason: ""
    property var target: ({})
    property string targetLink: ""
    // What the menu offers other apps for: that link, or else the only one of
    // the message that an app can open.
    property string appLink: ""
    readonly property var linkApps: client.settings && client.playerStatus && appLink ? client.linkApps(appLink) : []
    readonly property alias viewer: galleryView
    readonly property bool galleryOpen: galleryView.visible
    readonly property bool pasteOpen: pasteDialog.visible
    readonly property bool routeFiles: client.settings.disposableLinks && !client.isDemo
    readonly property var targetMedia: routeFiles ? [] : media.galleryFiles(target.files || [])
    property int unread: 0
    property string anchorPost: ""
    property real anchorOffset: 0
    property real scrollOffset: 0
    property var options: []
    // A ListView with variable-height delegates estimates contentHeight. Layout
    // notifications must never be mistaken for a request to read older posts.
    property bool followingEnd: true
    property bool restoring: false
    property string selectedPost: ""
    function enter() {
        if (dictation.busy) dictation.cancel()
        chat.editing = ""
        compose.text = client.currentDraft()
        compose.cursorPosition=compose.length
        if (chat.visible && !ui.popupFocused && !preferences.visible && !reactionDefaults.visible) {
            if (client.bigscreen) focusMessages()
            else compose.forceActiveFocus()
        }
        schedulePosition()
    }
    function jump() {
        motion.stop()
        restoring=true
        messages.cancelFlick()
        anchorPost=""
        selectedPost=""
        anchorOffset=0
        followingEnd=true
        unread=0
        scrollOffset=0
        restoring=false
        client.visibleState(receiptsReady && readingChat,true)
        schedulePosition()
    }
    function schedulePosition() {
        if (restoring || !visible || !messages || motion.running || messages.interacting || turn.holding) return
        // Coalesce model notifications and use current state, never a captured
        // offset from the previously selected conversation.
        Qt.callLater(chat.positionTimeline)
        layoutPass.restart()
    }
    Timer {
        id: layoutPass
        interval: 20
        onTriggered: chat.positionTimeline()
    }
    function positionTimeline() {
        if (!visible || !messages.count || messages.height<=0 || motion.running || messages.interacting || restoring || turn.holding) return
        restoring=true
        messages.forceLayout()
        if (messages.earlierFocused) {
            // A page can arrive while the user is on Earlier messages.
            // Return to the same post when the previous page moves it down.
            if (messages.currentIndex===0 && (!selectedPost || client.timelineModel.locate(selectedPost)===0)) {
                messages.positionViewAtBeginning()
                restoring=false
                motion.shift=0
                refreshUnread()
                turn.placed()
                return
            }
            focusMessages()
        }
        if (followingEnd) {
            const index=messages.count-1
            if (messages.currentIndex!==index) messages.currentIndex=index
            // Once the last post is on screen, follow its actual edge. A
            // fresh positionViewAtEnd for every estimate change can churn
            // buffered rows while the previews are still arriving.
            let last=messages.itemAtIndex(index)
            if (!last || last.y>messages.contentY+messages.height || last.y+last.height<messages.contentY) {
                messages.positionViewAtEnd()
                messages.forceLayout()
                last=messages.itemAtIndex(index)
            }
            if (last) {
                const end=motion.bounded(last.y+last.height-messages.height)
                if (Math.abs(messages.contentY-end)>1) messages.contentY=end
            }
        } else if (anchorPost) {
            const index=client.timelineModel.locate(anchorPost)
            const selected=client.timelineModel.locate(selectedPost)
            if (selected>=0 && messages.currentIndex!==selected) messages.currentIndex=selected
            if (index>=0) {
                if (!messages.itemAtIndex(index)) messages.positionViewAtIndex(index,ListView.Beginning)
                messages.forceLayout()
                const top=messages.itemAtIndex(index)
                if (top) {
                    // Keep the focused post visible when its own size or the
                    // available height changes. A tall post may be partway
                    // through a screen-sized step.
                    const span=top.height-messages.height
                    const offset=selected===index ? Math.max(Math.min(0,span),Math.min(anchorOffset,Math.max(0,span)))
                                                 : Math.min(anchorOffset,top.height-1)
                    const y=motion.bounded(top.y+offset)
                    if (Math.abs(messages.contentY-y)>1) messages.contentY=y
                }
            } else {
                messages.contentY=messages.originY+Math.max(0,messages.contentHeight-messages.height-scrollOffset)
                anchorPost=""
            }
        }
        restoring=false
        motion.shift=0
        refreshUnread()
        turn.placed()
    }
    function refreshUnread() {
        if (followingEnd || !messages.count) {
            unread=0
            return
        }
        // Inspect the restored viewport, never the transient position just
        // after a model reset. The last row may end above the bottom pixel.
        const bottom=messages.contentY+messages.height
        const last=messages.itemAtIndex(messages.count-1)
        const row=last && last.y+last.height<=bottom ? last : messages.itemAt(2,bottom-1)
        unread=client.unreadBelow(row?.index ?? -1,row?.modelData?.id || "")
    }
    function rememberAnchor(remote=false) {
        // A preview between the viewport edge and the selected post can
        // expand by a full screen. Anchor a remote reader to the selection
        // itself. Mouse and touch readers keep the top line in place.
        const selected=remote ? messages.currentItem : null
        const row=selected || messages.itemAt(2,messages.contentY+1) || messages.itemAtIndex(0)
        anchorPost=row?.modelData?.id || ""
        anchorOffset=row ? messages.contentY-row.y : 0
        selectedPost=selected ? anchorPost : ""
    }
    function keepPlace(remote=false) {
        if (restoring || !messages.count) return
        motion.shift=0
        layoutPass.stop()
        const last=messages.itemAtIndex(messages.count-1)
        const bottom=messages.contentY+messages.height
        const remaining=last ? last.y+last.height-bottom :
            Math.max(20,messages.originY+messages.contentHeight-bottom)
        scrollOffset=Math.max(0,remaining)
        // The Earlier messages header can occupy the top pixel.
        rememberAnchor(remote)
        // Moving away from the latest post must disarm read receipts even
        // before the first frame of a wheel animation.
        followingEnd=scrollOffset<20 && (!remote || messages.currentIndex===messages.count-1) &&
                     !(motion.running && motion.direction<0)
        refreshUnread()
        client.visibleState(receiptsReady && readingChat,followingEnd)
        if (!followingEnd && (remote ? messages.currentIndex<=4 : messages.contentY-messages.originY<messages.height/2))
            client.nearStart()
    }
    function menu(post,item,at=null,link="") {
        chat.target = post
        chat.targetLink = link
        if (post.localOnly) {
            if (post.sendError) delivery.open()
            return
        }
        chat.appLink = link || client.appLink(post.links || [])
        client.checkLinkApps(chat.appLink)
        chat.editReason=client.editReason(post.id)
        if (tv) {
            const overlay=C.Overlay.overlay
            actions.popup(overlay, (overlay.width-actions.width)/2, Math.max(12,(overlay.height-actions.height)/2))
        } else if (at) {
            // Beside the pointer, wherever the message moves meanwhile.
            const overlay=C.Overlay.overlay
            const place=item.mapToItem(overlay,at)
            actions.popup(overlay,place.x,place.y)
        } else actions.popup(item,0,item.height)
    }
    function chooseAttachment(post) {
        if (!routeFiles || !post?.files?.length) return
        if (post.files.length===1) client.qubes.ask(post.id,post.files[0].id)
        else {
            qubeFiles.post=post
            qubeFiles.popup(C.Overlay.overlay)
        }
    }
    function attachFiles() {
        if (!chat.tv) return client.chooseAttachments()
        const style={scale: ui.scale}
        for (const name of ["bg","line","accent","fg","subtle","muted","tint","panel"]) style[name]=ui[name].toString()
        client.pickMedia(style)
    }
    function saveAttachment(file) {
        if (file.id) client.download(file.id,file.name || "")
    }
    function append(text, keepPicker = false) {
        compose.insert(compose.cursorPosition,text)
        if (!keepPicker) compose.forceActiveFocus()
        if (!chat.editing) client.draft(emojiEditor.message())
    }
    // On lines of its own, with a blank one below. Without it the answer
    // would belong to the quote.
    function quote(message) {
        const before=compose.text.slice(0,compose.cursorPosition)
        const gap=!before.trim() || before.endsWith("\n\n") ? "" : before.endsWith("\n") ? "\n" : "\n\n"
        const lines=message.replace(/^(?:[ \t]*\n)+|\s+$/g,"").split("\n")
        append(gap+lines.map(line=>("> "+line).replace(/\s+$/,"")).join("\n")+"\n\n")
    }
    function submit() {
        if (dictation.busy) return
        if (!compose.text.trim() && !client.attachments.length) return
        const message=emojiEditor.message()
        // Keep intentional whitespace (including Markdown line breaks).
        client.send(compose.t9Space && message.endsWith(" ") ? message.slice(0,-1) : message,chat.editing)
    }
    // Where the list above the chat bar was closed with Escape. It stays away from that word.
    property int declined: -1
    function suggest() {
        if (!compose.activeFocus || !compose.text) { chat.options=[]; declined=-1; return }
        const value = compose.text.slice(0,compose.cursorPosition)
        if (value.startsWith("/")) {
            if (chat.tv) chat.options=extras.suggestions.slice(0,6)
            else chat.options=declined===0 ? [] : extras.suggestions.map(row=>Object.assign({from:0},row))
            return
        }
        const m = value.match(/(?:^|\s)([@~:])([\w.\-]*)$/)
        let out=[]
        const from=m ? value.length-m[2].length-1 : -1
        if (from!==declined) declined=-1
        if (m && !chat.tv) {
            if (declined<0) out=client.matches(m[1],m[2]).map(row=>{
                const token=m[1]+row.name+(m[1]===":" ? ":" : "")
                return Object.assign({from:from,insert:token+" ",hint:m[1]===":" ? "" : token},row)
            })
        } else if (m) {
            const list=client.completions(m[1],m[2])
            for (const row of list) {
                const name=row.name
                let token=m[1]+name+(m[1]===":" ? ":" : "")
                out.push({label:(row.symbol||"")+" "+token,from:value.length-m[2].length-1,insert:token+" "})
            }
        }
        chat.options=out
    }
    function decline() {
        declined=chat.options[0].from
        chat.options=[]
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
    onVisibleChanged: {
        if (!visible) {
            motion.stop()
            remove.close()
        }
        if (visible) schedulePosition()
    }
    Connections {
        // Incoming messages and edits keep the selected delegate and its glide.
        // Stop only when the view is about to throw its delegates away.
        target: client.timelineModel
        function onModelAboutToBeReset() {
            messages.cancelOk()
            messages.cancelVim()
            if (motion.running && !chat.followingEnd) chat.rememberAnchor(motion.keyed)
            motion.stop()
        }
    }
    Connections {
        target: extras
        function onSuggestionsChanged() { chat.suggest() }
    }
    Connections {
        target: client
        function onOpenChat() {
            qubeConfirm.close()
            qubeFiles.close()
            answers.close()
            messages.cancelVim()
            chat.linkedPost=""
            linkHighlight.stop()
            reactions.close()
            links.close()
            delivery.close()
            expressions.close()
            actions.close()
            remove.close()
            turn.open()
            chat.jump()
        }
        function onFocusPost(id) {
            motion.stop()
            chat.linkedPost=id
            linkHighlight.restart()
            if (messages.count && client.timelineModel.locate(id)===messages.count-1) {
                chat.jump()
                return
            }
            chat.followingEnd=false
            chat.selectedPost=chat.anchorPost=id
            chat.anchorOffset=0
            client.visibleState(chat.receiptsReady && chat.readingChat,false)
            chat.schedulePosition()
            if (chat.tv) chat.focusMessages()
        }
        function onDraftRestored(message) {
            if (!chat.editing && !compose.text) {
                compose.text=message
                compose.cursorPosition=compose.length
            }
        }
        function onTimeline() {
            if (remove.pending && !remove.valid()) remove.close()
            if (delivery.visible && !client.posts.some(p=>p.id===chat.target.id && p.localOnly && p.sendError))
                delivery.close()
            chat.schedulePosition()
        }
        function onPosted() {
            const edit=chat.editing
            chat.editing=""
            compose.text=edit ? client.currentDraft() : ""
            chat.options=[]
            jump()
        }
        function onNewPost(mine) {
            if (mine && !messages.interacting) chat.jump()
        }
        function onFocusComposer(text) {
            if (ui.profileAside) {
                // Meant for those who watch that stream. Once its chat is gone it is for nobody.
                const room=client.streamChat
                if (!streamChat.visible || !room.on || room.handle!==ui.profileStream)
                    return ui.toast(qsTr("That chat is over."))
                return streamChat.append(text)
            }
            ui.showChat()
            chat.append(text)
        }
        function onSessionEnded() {
            messages.cancelOk()
            motion.stop()
            layoutPass.stop()
            turn.cancel()
            chat.editing=chat.editReason=""
            chat.anchorPost=chat.selectedPost=""
            chat.followingEnd=true
            chat.scrollOffset=chat.unread=0
            galleryView.switchWorkspace()
            qubeConfirm.close()
            qubeFiles.close()
            answers.close()
            actions.close()
            reactions.close()
            links.close()
            delivery.close()
            remove.close()
            expressions.close()
            compose.clear()
            chat.target={}
            chat.options=[]
        }
    }
    HeadStrip {}
    ColumnLayout {
        anchors.fill: parent; spacing: 0
        anchors.leftMargin: ui.tvSafe
        anchors.rightMargin: ui.tvSafe
        anchors.topMargin: chat.tv && !ui.hasBars ? Math.round(12*chat.u) : 0
        anchors.bottomMargin: chat.tv ? Math.round(14*chat.u) : 0
        RowLayout {
            Layout.fillWidth: true; Layout.preferredHeight: chat.tv ? 72*chat.u : ui.headHeight; Layout.leftMargin: chat.tv ? 0 : 17; Layout.rightMargin: chat.tv ? 0 : 12
            spacing: 7*chat.u
            ChatButton { id: backButton; visible: !!client.rootId || ui.narrow; glyph: chat.tv && !client.rootId ? "go-home" : "go-previous"; tip: chat.tv && !client.rootId ? qsTr("Home") : qsTr("Back"); onClicked: if (chat.tv && !client.rootId) ui.openHome(); else if (chat.tv) client.thread(""); else ui.back() }
            C.Label { text: "#"; color: ui.muted; visible: !client.rootId && ["O","P"].includes(client.channel.type); font.pixelSize: (chat.tv ? 23 : 18)*chat.u }
            // On the desktop on one line, the name first. Only one of the two others shows.
            GridLayout {
                id: heading
                Layout.fillWidth: true; Layout.minimumWidth: 0
                columnSpacing: 10; rowSpacing: 1
                RowLayout {
                    id: whose
                    visible: ui.narrow && !!ui.serverName
                    Layout.row: 0; Layout.column: chat.tv ? 0 : 1
                    Layout.fillWidth: true
                    C.Label {
                        objectName: "chatServer"
                        Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideMiddle
                        color: ui.muted; text: ui.serverName; textFormat: Text.PlainText
                        font.pixelSize: (chat.tv ? 14 : 12)*chat.u
                        Accessible.role: Accessible.Button
                        Accessible.name: qsTr("Switch server · %1").arg(ui.serverName)
                        Accessible.onPressAction: sidebar.switchServer()
                        TapHandler { onTapped: sidebar.switchServer() }
                    }
                    C.AbstractButton {
                        id: serverAlerts
                        objectName: "chatServerAlerts"
                        readonly property bool nativeKeys: chat.tv
                        readonly property int count: ui.narrow && ui.serverName ? client.unreadRows.length : 0
                        readonly property int mentions: count ? client.unreadMentions : 0
                        visible: count>0
                        implicitWidth: implicitContentWidth + 18*chat.u
                        implicitHeight: (chat.tv ? 28 : 23)*chat.u
                        text: (mentions ? "@ " : "") + qsTr("%1 unread").arg(count>99 ? "99+" : count)
                        Accessible.name: mentions ? qsTr("Open unread chats · %1 unread · %2 mentions").arg(count).arg(mentions)
                                                  : qsTr("Open unread chats · %1 unread").arg(count)
                        contentItem: C.Label {
                            textFormat: Text.PlainText
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            text: serverAlerts.text
                            color: serverAlerts.mentions || ui.accent.hslLightness<=.56 ? "white" : "#111723"
                            font.pixelSize: (chat.tv ? 15 : 12)*chat.u
                            font.weight: Font.DemiBold
                        }
                        background: Rectangle {
                            radius: height/2
                            color: serverAlerts.mentions ? "#b42444" : ui.accent
                            border.color: ui.fg
                            border.width: serverAlerts.activeFocus || (!chat.tv && serverAlerts.hovered) ? 2 : 0
                        }
                        onClicked: ui.search("unread")
                        onVisibleChanged: if (!visible && activeFocus && chat.chatReady) chat.focusMessages()
                        Keys.onPressed: event=>chat.moveButton(serverAlerts,event)
                    }
                }
                C.Label {
                    objectName: "chatTitle"
                    text: client.rootId ? qsTr("Thread in %1").arg(client.channel.display_name) : client.channel.display_name || qsTr("Conversations")
                    textFormat: Text.PlainText; color: ui.fg; elide: Text.ElideRight
                    // Without a description it has to fill the line. Or the heading is only as wide as its
                    // parts and the tools move over it.
                    Layout.fillWidth: chat.tv || !whose.visible && !about.visible
                    Layout.row: chat.tv ? 1 : 0; Layout.column: 0
                    Layout.preferredWidth: chat.tv ? -1 : Math.min(Math.ceil(implicitWidth),heading.width-(serverAlerts.visible ? serverAlerts.width+heading.columnSpacing : 0))
                    font.pixelSize: (chat.tv ? 23 : 16)*chat.u; font.weight: Font.DemiBold
                }
                C.Label {
                    id: about
                    objectName: "chatAbout"
                    Layout.row: chat.tv ? 2 : 0; Layout.column: chat.tv ? 0 : 1
                    Layout.minimumWidth: 0
                    text: client.channelDescription(client.channel.header || client.channel.purpose || "")
                    textFormat: Text.RichText; visible: !!text && !(ui.narrow && ui.serverName); Layout.fillWidth: true
                    Layout.maximumHeight: 23*chat.u
                    clip: true; font.pixelSize: (chat.tv ? 15 : 12)*chat.u; color: ui.muted
                    onLinkActivated: link=>client.openLink(link)
                    // Rich text has no end with dots. Let it fade where there is no more room.
                    Rectangle {
                        visible: !chat.tv && about.contentWidth>about.width
                        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
                        width: Math.min(40,parent.width)
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0; color: Qt.alpha(ui.head,0) }
                            GradientStop { position: 1; color: ui.head }
                        }
                    }
                }
            }
            Item {
                id: jumpHost
                visible: chat.tv && chat.width>830*chat.u && jumpButton.wanted
                implicitWidth: jumpButton.implicitWidth
                implicitHeight: jumpButton.implicitHeight
            }
            C.Button {
                id: follow
                readonly property bool nativeKeys: chat.tv
                visible: !!client.rootId && !chat.tv
                text: client.following ? qsTr("Unfollow") : qsTr("Follow")
                onClicked: client.follow()
                Keys.onPressed: event=>chat.moveButton(follow,event)
            }
            ChannelTool {
                id: followTool
                objectName: "chat-follow"
                visible: !!client.rootId && chat.tv
                label: client.following ? qsTr("Unfollow") : qsTr("Follow")
                glyph: "preferences-desktop-notification"
                tip: client.following ? qsTr("Unfollow this thread") : qsTr("Follow this thread")
                selected: client.following
                onClicked: client.follow()
            }
            TvHint { visible: chat.tv && chat.width>740*chat.u && !client.rootId; button: ui.toolsKey; action: qsTr("Tools") }
            ChannelTool { id: pins; label: qsTr("Pins"); objectName: "chat-pins"; glyph: "pin"; tip: qsTr("Pinned messages"); onClicked: ui.search("pinned") }
            ChannelTool { id: find; label: qsTr("Search"); objectName: "chat-find"; glyph: "search"; tip: qsTr("Search"); onClicked: ui.search("search") }
            ChannelTool { id: members; label: qsTr("Members"); objectName: "chat-members"; glyph: "group"; tip: qsTr("Members"); selected: ui.showPeople; onClicked: {
                if (ui.peopleFit) client.setting("members",!ui.membersVisible)
                else extraUI.members()
            } }
            ChannelTool { id: infoButton; label: qsTr("Channel info"); objectName: "chat-details"; glyph: "documentinfo"; tip: qsTr("Channel details"); onClicked: details.inspect() }
        }
        Rectangle { visible: chat.tv; Layout.fillWidth: true; implicitHeight: 1; color: ui.line }
        Item {
            id: history
            Layout.fillHeight: true; Layout.fillWidth: true
            clip: turn.covered
            ListView {
                id: messages
                objectName: "timeline"
                readonly property bool earlierFocused: !!headerItem?.olderButton?.activeFocus
                // Vim is an optional second set of list bindings. Never
                // claim keys in an editor, header button or popup.
                readonly property bool vimFocused: chat.vimEnabled && activeFocus &&
                    (ui.activeFocusItem===messages || ui.activeFocusItem===currentItem)
                property int pendingVim: 0
                Timer { id: firstG; interval: 800 }
                function cancelVim() {
                    pendingVim=0
                    firstG.stop()
                }
                onVimFocusedChanged: if (!vimFocused) cancelVim()
                function vimPress(event) {
                    if (!vimFocused) return false
                    const key=event.key
                    if (key!==Qt.Key_G || event.modifiers) firstG.stop()
                    if (!event.isAutoRepeat) pendingVim=0
                    if (key===Qt.Key_G && event.modifiers===Qt.ShiftModifier) {
                        if (!event.isAutoRepeat) chat.remoteRecent()
                        return true
                    }
                    if (event.modifiers) return false
                    if (key===Qt.Key_J || key===Qt.Key_K) {
                        motion.step(key===Qt.Key_J ? 1 : -1)
                        return true
                    }
                    if (key===Qt.Key_G) {
                        if (!event.isAutoRepeat && count) {
                            if (!firstG.running) firstG.start()
                            else {
                                firstG.stop()
                                motion.stop()
                                cancelFlick()
                                currentIndex=0
                                positionViewAtIndex(0,ListView.Beginning)
                                forceLayout()
                                chat.keepPlace(true)
                            }
                        }
                        return true
                    }
                    // A held i or / must not type repeats into the newly
                    // focused text field. Switch focus on release instead.
                    if (![Qt.Key_H,Qt.Key_L,Qt.Key_I,Qt.Key_Slash].includes(key)) return false
                    if (!event.isAutoRepeat) pendingVim=key
                    return true
                }
                Keys.onReleased: event=>{
                    if (!pendingVim || event.key!==pendingVim || event.isAutoRepeat) return
                    pendingVim=0
                    if (!vimFocused || event.modifiers) return
                    event.accepted=true
                    if (event.key===Qt.Key_H) ui.openChannels()
                    else if (event.key===Qt.Key_Slash) ui.search("search")
                    else chat.remoteWrite()
                }
                anchors.fill: parent
                property bool nativeKeys: true
                // Only act on a completed gesture for the same, still focused
                // post. Delegates can be pooled and reused during the wait.
                readonly property string okTarget: activeFocus && visible && chat.tv && ui.active
                        && (ui.activeFocusItem===messages || ui.activeFocusItem===currentItem)
                    ? currentItem?.modelData?.id || "" : ""
                property bool secondTap: false
                readonly property var destinations: activeFocus && chat.tv
                    ? (currentItem?.modelData.links || []).filter(url=>!url.startsWith("matty:")) : []
                onOkTargetChanged: cancelOk()
                function cancelOk() {
                    tapDelay.stop()
                    holdDelay.stop()
                    secondTap=false
                }
                function postOk(pressed: bool) {
                    if (!okTarget) return
                    if (pressed) {
                        secondTap=tapDelay.running
                        tapDelay.stop()
                        holdDelay.restart()
                    } else if (holdDelay.running) {
                        holdDelay.stop()
                        if (!secondTap) tapDelay.start()
                        else if (!currentItem.modelData.localOnly) client.quickReact(okTarget)
                    }
                }
                Timer {
                    id: holdDelay
                    interval: 520
                    onTriggered: if (messages.okTarget) chat.menu(messages.currentItem.modelData,messages.currentItem)
                }
                Timer {
                    id: tapDelay
                    interval: 300
                    onTriggered: {
                        if (!messages.okTarget) return
                        const item=messages.currentItem
                        const pictures=item.viewerFiles()
                        const first=pictures.findIndex(file=>!file.video)
                        if (item.modelData.localOnly) chat.menu(item.modelData,item)
                        else if (chat.showPlan(item.modelData)) return
                        else if (chat.routeFiles && item.modelData.files?.length) chat.chooseAttachment(item.modelData)
                        else if (pictures.length)
                            galleryView.present(pictures,Math.max(first,0),messages.okTarget,true)
                        else if (messages.destinations.length===1)
                            client.openPostLink(messages.destinations[0])
                        else if (messages.destinations.length>1) links.show(messages.okTarget)
                        else chat.menu(item.modelData,item)
                    }
                }
                model: client.timelineModel
                clip: true
                // Incubate a few rows ahead of the remote, off the critical
                // path of the next key event. Post pauses buffered media.
                cacheBuffer: visible ? Math.round(Math.min(height*.76,440*chat.u)) : 0
                readonly property bool interacting: moving || dragging || flicking || !!motion.bar?.pressed
                highlightFollowsCurrentItem: false
                // A late decode can move a row during ListView layout. Shift
                // the visual content for that frame, then reconcile contentY
                // after Qt has finished recycling delegates.
                contentItem.transform: Translate { y: motion.shift }
                transform: Translate { y: turn.offset }
                opacity: turn.shade
                // The height that a post can have on a TV without a second press to
                // leave it: this list with an empty message box below and the line
                // that says who is typing. Longer drafts, uploads, dictation and lost
                // connections come and go. They must not change the size of pictures.
                readonly property real postRoom: {
                    if (!chat.tv) return 0
                    const lost=connectionBar.visible ? connectionBar.height+(ui.inCall ? 0 : 1) : 0
                    const hints=ui.hasActivity || chat.height+lost<=435*chat.u ? 0 :
                        tvHints.implicitHeight+tvHints.Layout.topMargin+footer.spacing
                    return history.parent.height+lost-history.y-footer.Layout.topMargin-typingLine.implicitHeight-
                        footer.spacing-Math.max(38*chat.u,attachButton.implicitHeight)-12-hints
                }
                onHeightChanged: chat.schedulePosition()
                onWidthChanged: chat.schedulePosition()
                onContentHeightChanged: chat.schedulePosition()
                onCountChanged: {
                    if (!count) chat.unread=0
                    chat.schedulePosition()
                }
                reuseItems: true
                header: Item {
                    width: messages.width
                    height: older.visible ? older.implicitHeight+12 : 8
                    readonly property alias olderButton: older
                    PanelButton {
                        id: older
                        objectName: "earlierMessages"
                        visible: !client.historyStart && !client.isDemo && !client.rootId && !!messages.count
                        onVisibleChanged: if (!visible && focus && messages.activeFocus) chat.focusMessages()
                        anchors.centerIn: parent
                        text: qsTr("Earlier messages")
                        icon.name: "go-up"
                        Keys.onPressed: event=>{
                            if (!chat.tv) return
                            if (event.key===Qt.Key_Down) chat.focusMessages()
                            else if (event.key===Qt.Key_Up) chat.remoteInfo()
                            else if (event.key===Qt.Key_Select) {
                                if (!event.isAutoRepeat) click()
                            } else return
                            event.accepted=true
                        }
                        onClicked: {
                            if (chat.tv) chat.focusMessages()
                            client.older()
                        }
                    }
                }
                delegate: Post {
                    required property var entry
                    readonly property var modelData: entry
                    required property int index
                    width: messages.width
                    onHeightChanged: {
                        if (index===messages.count-1 && chat.followingEnd) motion.tailMoved(y+height)
                        else if (modelData?.id===chat.anchorPost || index===messages.count-1) chat.schedulePosition()
                    }
                    onYChanged: {
                        if (pooled || !modelData?.id) return
                        if (chat.followingEnd && index===messages.count-1) motion.tailMoved(y+height)
                        else if (modelData.id===chat.anchorPost || modelData.id===motion.anchorPost) motion.rowMoved(modelData.id,y)
                    }
                    post: modelData
                    first: index===0 || new Date(modelData.create_at).toDateString()!==new Date(modelData.previousStamp).toDateString()
                    selected: chat.linkedPost===modelData?.id ||
                              (chat.onTimeline && messages.currentIndex===index && (client.bigscreen || motion.keyed || messages.vimFocused))
                    onMenuRequested: button=>chat.menu(modelData,button)
                    onContextRequested: (at,link)=>chat.menu(modelData,this,at,link)
                    onReactionRequested: reactions.show(modelData.id)
                    onSaveRequested: file=>chat.saveAttachment(file)
                    onViewRequested: (files, position)=>galleryView.present(files, position, modelData.id, chat.tv)
                }
                onInteractingChanged: if (interacting) motion.stop()
                onMovementEnded: {
                    forceLayout()
                    chat.keepPlace()
                }
                // Discrete steps record at key/wheel input and at rest.
                // Never re-enter Python for every animation frame.
                onContentYChanged: if (interacting && !motion.running) chat.keepPlace()
                Keys.onSpacePressed: if (currentItem?.galleryFiles.length) galleryView.present(currentItem.galleryFiles, 0, currentItem.modelData.id)
                Keys.onLeftPressed: chat.tv && !client.rootId ? ui.openChannels() : ui.back()
                Keys.onRightPressed: if (compose.visible) compose.forceActiveFocus(Qt.TabFocusReason)
                Keys.onReturnPressed: if (currentItem) chat.menu(currentItem.modelData,currentItem)
                Keys.onEnterPressed: if (currentItem) chat.menu(currentItem.modelData,currentItem)
                Keys.onPressed: event=>{
                    if (vimPress(event)) event.accepted=true
                    else if (chat.tv && event.key===Qt.Key_Menu) {
                        chat.remoteInfo()
                        event.accepted=true
                    }
                    else if (event.key===Qt.Key_End) {
                        currentIndex=count-1
                        chat.jump()
                        event.accepted=true
                    }
                    else if (event.key===Qt.Key_Select && currentItem) { chat.menu(currentItem.modelData,currentItem);event.accepted=true }
                    else if (event.key===Qt.Key_Up || event.key===Qt.Key_Down) {
                        event.accepted=true
                        const down=event.key===Qt.Key_Down
                        if (motion.step(down ? 1 : -1)) return
                        // A held arrow should stop at the edge, never repeat
                        // into the composer, its buttons or the channel tools.
                        if (event.isAutoRepeat) return
                        if (down) compose.forceActiveFocus(Qt.TabFocusReason)
                        else if (chat.tv && headerItem?.olderButton?.visible) {
                            motion.stop()
                            positionViewAtBeginning()
                            chat.keepPlace(true)
                            headerItem.olderButton.forceActiveFocus(Qt.TabFocusReason)
                        } else if (chat.tv) chat.remoteInfo()
                    }
                }
            }
            TimelineScroll { id: motion; anchors.fill: parent; view: messages }
            PanelButton {
                id: jumpButton
                parent: jumpHost.visible ? jumpHost : history
                anchors { bottom: parent.bottom; bottomMargin: jumpHost.visible ? 0 : 7; horizontalCenter: parent.horizontalCenter }
                objectName: "jumpToPresent"
                readonly property bool wanted: chat.scrollOffset>150 || chat.unread>0
                visible: wanted
                readonly property string amount: chat.unread>99 ? qsTr("99+") : String(chat.unread)
                text: !chat.unread ? (chat.tv ? qsTr("Jump to recent") : qsTr("Jump to present")) : client.rootId
                      ? (chat.unread===1 ? qsTr("1 new reply") : qsTr("%1 new replies").arg(amount))
                      : (chat.unread===1 ? qsTr("1 new message") : qsTr("%1 new messages").arg(amount))
                Accessible.description: client.rootId ? qsTr("Jump to the newest reply") : qsTr("Jump to the newest message")
                onTextChanged: if (chat.visible && chat.unread>0) Accessible.announce(text)
                icon.name: "go-down"
                Keys.onPressed: event=>chat.moveButton(jumpButton,event)
                onClicked: {
                    if (chat.tv || activeFocus) chat.focusMessages()
                    chat.jump()
                }
            }
            C.BusyIndicator { anchors.centerIn: parent; running: client.loading && !messages.count; visible: running }
            K.PlaceholderMessage {
                anchors.centerIn: parent; width: parent.width*.82
                visible: !client.loading && !messages.count && client.signedIn
                text: client.channelId ? qsTr("Start the conversation") : qsTr("Select a channel")
                icon.name: "view-conversation-balloon"
            }
            ChatTurn { id: turn; anchors.fill: parent; view: messages }
        }
        ColumnLayout {
            id: footer
            Layout.fillWidth: true; Layout.margins: chat.tv ? 0 : 12*chat.u; Layout.topMargin: 12*chat.u; spacing: 4
            visible: !!client.channelId
            C.Label { id: typingLine; text: client.typing; visible: !!text; color: ui.muted; textFormat: Text.PlainText }
            RowLayout {
                visible: !!chat.editing
                C.Label { Layout.fillWidth: true; text: qsTr("Editing message"); color: ui.muted }
                C.ToolButton { text: qsTr("Cancel"); onClicked: { chat.editing=""; compose.text=client.currentDraft() } }
            }
            UploadStrip {
                id: uploads
                Layout.fillWidth: true
                onEditorRequested: if (chat.visible && client.signedIn) compose.forceActiveFocus(Qt.TabFocusReason)
                onTimelineRequested: chat.focusMessages()
            }
            Repeater {
                model: chat.tv ? chat.options : []
                C.ItemDelegate {
                    required property var modelData
                    Layout.fillWidth: true
                    text: ui.plain(modelData.label)
                    contentItem: ExtraText { text: modelData.label }
                    onClicked: chat.take(modelData)
                }
            }
            Rectangle {
                visible: dictation.busy
                Layout.fillWidth: true
                implicitHeight: Math.round((chat.tv ? 50 : 40)*chat.u)
                radius: 11*chat.u
                color: ui.panel
                border.color: ui.accent
                RowLayout {
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 14*chat.u }
                    spacing: 10*chat.u
                    Rectangle {
                        implicitWidth: 12*chat.u; implicitHeight: implicitWidth; radius: width/2
                        color: dictation.listening && dictation.hearing ? "#ef5350" : ui.accent
                    }
                    C.Label {
                        textFormat: Text.PlainText
                        text: !dictation.listening ? qsTr("Finishing…") : dictation.hearing ? qsTr("Listening…") : qsTr("Starting…")
                        color: ui.fg; font.bold: true; font.pixelSize: (chat.tv ? 18 : 15)*chat.u
                    }
                    C.Label {
                        Layout.fillWidth: true; Layout.minimumWidth: 0
                        text: dictation.preview || (!dictation.listening ? "" : dictation.hearing ?
                              qsTr("Release to add to your draft") : qsTr("Wait for the red light, then speak"))
                        textFormat: Text.PlainText; elide: Text.ElideLeft
                        color: dictation.preview ? ui.fg : ui.muted; font.pixelSize: (chat.tv ? 18 : 15)*chat.u
                    }
                }
            }
            Rectangle {
                id: editorBox
                Layout.fillWidth: true
                implicitHeight: inputRow.implicitHeight + 12
                radius: 11*chat.u; color: ui.panel
                readonly property bool composing: compose.activeFocus || ui.tvEditing(compose)
                CompletionList {
                    id: completions
                    objectName: "completionList"
                    visible: !chat.tv && compose.activeFocus && rows.length>0
                    anchors { bottom: parent.top; bottomMargin: 6 }
                    // Above the word that it completes.
                    x: {
                        if (!visible) return 0
                        const at=compose.positionToRectangle(rows[0].from)
                        return Math.max(0,Math.min(parent.width-width,compose.mapToItem(parent,at.x,0).x-9))
                    }
                    rows: chat.tv ? [] : chat.options
                    room: history.height
                    widest: Math.min(parent.width,560)
                    onChosen: row=>chat.take(row)
                }
                border.color: composing ? ui.accent : ui.line
                border.width: chat.tv && composing ? Math.ceil(2*chat.u) : 1
                RowLayout {
                    id: inputRow
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 7 }
                    spacing: 4
                    ChatButton { id: attachButton; objectName: "chat-attachButton"; glyph: "mail-attachment"; tip: qsTr("Attach files"); enabled: !chat.editing; onClicked: chat.attachFiles() }
                    C.ScrollView {
                        id: composeFrame
                        Layout.preferredWidth: 0
                        contentWidth: availableWidth
                        Layout.fillWidth: true; Layout.preferredHeight: Math.min(140,Math.max(38*chat.u,compose.implicitHeight))
                        clip: true
                        C.TextArea {
                            // Sonnet also enumerates the system's Flatpak
                            // runtimes. Keep draft suggestions local to Matty.
                            K.SpellCheck.enabled: false
                            id: compose
                            property bool t9Space: false
                            implicitWidth: 1
                            objectName: "composer"
                            readonly property bool remoteEntry: chat.tv && ui.remoteDigits
                            readonly property real draftSpace: chat.height-footer.parent.y-footer.y-editorBox.y
                            readonly property var tvUp: uploads.count ? uploads : messages
                            readonly property var tvDown: sendButton.enabled ? sendButton : emotes
                            wrapMode: TextEdit.Wrap; font.pixelSize: (chat.tv ? 17 : 15)*chat.u
                            textFormat: TextEdit.PlainText; color: ui.fg
                            verticalAlignment: TextEdit.AlignVCenter
                            background: Item {}
                            readOnly: client.composerBusy
                            placeholderTextColor: ui.muted
                            placeholderText: client.rootId ? qsTr("Reply to thread") : qsTr("Message %1").arg(ui.plain(client.channel.display_name || ""))
                            Component.onCompleted: {
                                emojiEditor.attach(textDocument,Math.round(20*chat.u))
                                remotePad.remoteEditor(compose,remoteEntry)
                            }
                            onRemoteEntryChanged: remotePad.remoteEditor(compose,remoteEntry)
                            onReadOnlyChanged: remotePad.remoteEditor(compose,remoteEntry)
                            onActiveFocusChanged: {
                                if (!activeFocus) pendingVimExit=false
                                else if (remoteEntry) Qt.inputMethod.hide()
                            }
                            onTextChanged: {
                                if (dictation.busy && !chat.dictated) dictation.cancel()
                                t9Space=false
                                emojiEditor.schedule()
                                if ((activeFocus || ui.tvEditing(compose)) && !chat.editing) {
                                    const source=emojiEditor.message()
                                    client.draft(source)
                                    extras.complete(source,client.rootId)
                                    Qt.callLater(chat.suggest)
                                }
                            }
                            property bool pendingVimExit: false
                            function vimEscape(event) {
                                return chat.vimEnabled && activeFocus && !inputMethodComposing &&
                                    !event.modifiers && event.key===Qt.Key_Escape
                            }
                            Keys.onShortcutOverride: event=>{
                                if (vimEscape(event) || completions.visible && event.key===Qt.Key_Escape) event.accepted=true
                            }
                            // The list stays with the word at the cursor.
                            onCursorPositionChanged: if (completions.visible) Qt.callLater(chat.suggest)
                            function steer(event) {
                                if (!completions.visible || event.modifiers & ~Qt.KeypadModifier) return false
                                if (event.key===Qt.Key_Escape) chat.decline()
                                else if (event.key===Qt.Key_Up || event.key===Qt.Key_Down) completions.move(event.key===Qt.Key_Up ? -1 : 1)
                                else if (event.key===Qt.Key_Tab) chat.take(chat.options[Math.max(0,completions.current)])
                                else if ((event.key===Qt.Key_Return || event.key===Qt.Key_Enter) && completions.current>=0)
                                    chat.take(chat.options[completions.current])
                                else return false
                                return true
                            }
                            Keys.onReleased: event=>{
                                if (!pendingVimExit || event.key!==Qt.Key_Escape || event.isAutoRepeat) return
                                pendingVimExit=false
                                if (vimEscape(event)) {
                                    event.accepted=true
                                    chat.handleBack()
                                }
                            }
                            Keys.onPressed: event=>{
                                if (!event.isAutoRepeat) pendingVimExit=false
                                if (steer(event)) event.accepted=true
                                else if (vimEscape(event)) {
                                    event.accepted=true
                                    if (!event.isAutoRepeat) pendingVimExit=true
                                } else if (chat.tv && !event.modifiers && event.key===Qt.Key_Left && cursorPosition===0 && attachButton.enabled) {
                                    attachButton.forceActiveFocus(Qt.TabFocusReason)
                                    event.accepted=true
                                } else if (chat.tv && !event.modifiers && event.key===Qt.Key_Right && cursorPosition===length) {
                                    keysButton.forceActiveFocus(Qt.TabFocusReason)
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
                                } else if ((event.key===Qt.Key_Return || event.key===Qt.Key_Enter) &&
                                           !(event.modifiers & Qt.ShiftModifier) &&
                                           (client.settings.enterToSend || (event.modifiers & Qt.ControlModifier))) {
                                    event.accepted=true
                                    chat.submit()
                                }
                            }
                        }
                        WheelScroll { area: composeFrame }
                    }
                    ChatButton {
                        id: keysButton
                        objectName: "chat-keyboard"
                        visible: chat.tv
                        enabled: !compose.readOnly
                        glyph: "input-keyboard"
                        tip: qsTr("Open keyboard")
                        onClicked: keyboard.typeIn(compose)
                    }
                    ChatButton { id: emotes; objectName: "chat-emotes"; glyph: "smiley-add"; tip: qsTr("Emoji and GIFs (Ctrl+E)"); onClicked: expressions.forMessage(emotes) }
                    ChatButton {
                        id: sendButton
                        objectName: "chat-sendButton"
                        glyph: "mail-send"
                        tip: qsTr("Send")
                        selected: true
                        enabled: !client.composerBusy && (!!compose.text.trim() || client.attachments.length>0)
                        opacity: enabled ? 1 : .55
                        // A click leaves the cursor in the text, for the next message.
                        focusPolicy: chat.tv ? Qt.StrongFocus : Qt.TabFocus
                        onClicked: {
                            // A word that an input method still holds belongs to this one.
                            Qt.inputMethod.commit()
                            chat.submit()
                        }
                    }
                }
                DropArea {
                    anchors.fill: parent
                    onDropped: drop=>{
                        const kind=["application/vnd.portal.filetransfer","application/vnd.portal.files"].find(name=>drop.formats.includes(name))
                        // Reading the names would use up the key.
                        if (kind) client.dropFiles(drop.getDataAsString(kind),[])
                        else client.dropFiles("",drop.urls)
                    }
                }
            }
            RowLayout {
                id: tvHints
                visible: chat.tv && !ui.hasActivity && !ui.tvEditing(compose) && chat.height>435*chat.u
                Layout.fillWidth: true; Layout.topMargin: Math.round(5*chat.u)
                spacing: 17*chat.u
                readonly property bool typing: compose.activeFocus && ui.remoteDigits
                readonly property bool picture: !!(messages.currentItem?.galleryFiles.some(file=>!file.video) ||
                                                   messages.currentItem?.readyGifs.length)
                readonly property bool movie: !picture && !!messages.currentItem?.galleryFiles.length
                readonly property bool plan: pointed.told
                SharedPostState { id: pointed; post: tvHints.visible ? messages.currentItem?.modelData : null }
                readonly property bool shortcut: plan || picture || movie || messages.destinations.length>0
                readonly property string tapAction: plan ? qsTr("Details") : picture ? qsTr("View") : movie ? qsTr("Play")
                    : messages.destinations.length>1 ? qsTr("Links") : shortcut ? qsTr("Open link") : qsTr("Actions")
                TvHint { button: parent.typing ? "2–9" : "←"; action: parent.typing ? qsTr("Type") : qsTr("Channels") }
                TvHint { button: parent.typing ? "Clear" : ui.controller==="Keyboard" ? qsTr("Enter") : qsTr("OK"); action: parent.typing ? qsTr("Erase") : parent.tapAction }
                TvHint { button: ui.controller==="Keyboard" ? qsTr("Hold Enter") : qsTr("Hold OK"); action: qsTr("Actions"); visible: !parent.typing && parent.shortcut && chat.width>750*chat.u }
                TvHint { button: ui.controller==="Keyboard" ? qsTr("Enter ×2") : qsTr("OK ×2"); action: qsTr("React"); visible: !parent.typing && chat.width>700*chat.u }
                TvHint { button: parent.typing ? (remoteTyping.mode || "#") : "→"; action: parent.typing ? qsTr("Mode") : qsTr("Write") }
                TvHint { button: "2–9"; action: qsTr("Type"); visible: !parent.typing && ui.remoteDigits && chat.width>(parent.shortcut ? 1040 : 870)*chat.u }
                TvHint { button: qsTr("Hold →"); action: qsTr("Tools"); visible: !parent.typing && ui.controller==="HP MCE" && chat.width>(parent.shortcut ? 1200 : 1020)*chat.u }
                TvHint { button: ui.controller==="Keyboard" ? qsTr("Hold F9") : qsTr("Hold ● Record"); action: qsTr("Dictate"); visible: parent.typing && chat.width>810*chat.u }
                Item { Layout.fillWidth: true }
                TvHint { button: ui.controller==="Keyboard" ? "Esc" : qsTr("Back"); action: parent.typing ? qsTr("Messages") : client.rootId ? qsTr("Channel") : qsTr("Home") }
            }
        }
    }
    Connections {
        target: client.qubes
        function onConfirmFile(title, message) {
            qubeConfirm.title=title
            qubeConfirm.message=message
            qubeConfirm.open()
        }
    }
    ConfirmAction {
        id: qubeConfirm
        objectName: "confirmQubeFile"
        action: qsTr("Open copy")
        message: ""
        onAccepted: client.qubes.accept()
        onClosed: {
            client.qubes.cancel()
            message=""
            if (chat.tv && chat.visible) chat.focusMessages()
        }
    }
    function questions(post) {
        return [].concat(...Array.from(post?.attachments || [],a=>Array.from(a.actions || []))).filter(a=>!!a.id && !a.disabled)
    }
    // One of several, for an integration.
    WorkspaceMenu {
        id: answers
        objectName: "messageAnswers"
        property string postId: ""
        property var field: ({})
        readonly property string source: field.data_source || ""
        // As text, which only changes with what is in it. The rows stay while other things of the server arrive.
        readonly property string offered: JSON.stringify(field.options?.length ? field.options : extras.state.options[client.teamId+":"+source] ?? [])
        readonly property var options: JSON.parse(offered)
        function show(id,question) {
            postId=id
            field=question
            if (source && !field.options?.length) extras.loadOptions(source)
            // The menu that asked for it is still closing, and hands the focus back then.
            Qt.callLater(()=>popup(C.Overlay.overlay))
        }
        function settle() {
            x=Math.round((parent.width-width)/2)
            y=Math.max(8,Math.round((parent.height-height)/2))
            currentIndex=-1
            calm.restart()
        }
        // Each row acts at once. A second OK that was meant for the menu before finds none of them.
        Timer {
            id: calm
            interval: 700
            onTriggered: {
                if (!answers.opened || answers.currentIndex>=0) return
                answers.currentIndex=0
                answers.itemAt(0)?.forceActiveFocus(Qt.TabFocusReason)
            }
        }
        onOpened: settle()
        onOptionsChanged: if (opened) Qt.callLater(settle)
        onClosed: {
            postId=""
            field=({})
            if (chat.tv && chat.visible) chat.focusMessages()
        }
        Repeater {
            model: answers.options
            WorkspaceAction {
                required property var modelData
                text: ui.plain(modelData.text || "")
                icon.name: "checkmark"
                onTriggered: extras.action(answers.postId,answers.field.id,String(modelData.value),true)
            }
        }
    }
    WorkspaceMenu {
        id: qubeFiles
        objectName: "qubeFiles"
        property var post: ({})
        onOpened: {
            x=Math.round((parent.width-width)/2)
            y=Math.max(8,Math.round((parent.height-height)/2))
            currentIndex=0
            itemAt(0)?.forceActiveFocus(Qt.TabFocusReason)
        }
        onClosed: {
            post={}
            if (chat.tv && chat.visible && !qubeConfirm.visible) chat.focusMessages()
        }
        Repeater {
            model: qubeFiles.post.files || []
            WorkspaceAction {
                required property var modelData
                text: ui.plain(modelData.name || qsTr("Attachment"))
                icon.name: "document-open"
                onTriggered: client.qubes.ask(qubeFiles.post.id,modelData.id)
            }
        }
    }
    component LinkAppAction: WorkspaceAction {
        required property string app
        required property bool wanted
        text: app==="Browser" ? qsTr("Open in the browser") : qsTr("Open in %1").arg(ui.plain(app))
        icon.name: app==="Browser" ? "internet-web-browser" : "media-playback-start"
        visible: wanted && chat.linkApps.includes(app)
        height: visible ? implicitHeight : 0
        enabled: visible
        onTriggered: {
            actions.chosenApp=app
            actions.openChosen()
        }
    }
    // Which apps there are takes a moment to find out. A menu that opens later has them at once.
    Timer {
        interval: 4000
        running: chat.visible && client.signedIn && !client.isDemo
        onTriggered: client.checkPlayers()
    }
    WorkspaceMenu {
        id: actions
        objectName: "messageActions"
        // Open it once the menu is gone. A closing menu hands focus back to the
        // messages, which would take it from the question about the link.
        // The same goes for a stream, which may ask as well.
        property string chosenApp: ""
        property var chosenStream: null
        function openChosen() {
            if (visible) return
            const app=chosenApp, stream=chosenStream
            chosenApp=""
            chosenStream=null
            if (app) client.openLinkIn(chat.appLink,app)
            else if (stream) ui.watchStream(stream)
        }
        onOpened: {
            chosenApp=""
            chosenStream=null
            if (chat.tv) {
                x=Math.round((parent.width-width)/2)
                y=Math.max(8,Math.round((parent.height-height)/2))
                for (let i=0; i<count; ++i) {
                    if (itemAt(i)?.visible && itemAt(i).enabled) {
                        currentIndex=i
                        itemAt(i).forceActiveFocus(Qt.TabFocusReason)
                        break
                    }
                }
            }
        }
        onClosed: {
            if (chat.tv && client.signedIn && chat.visible && !chat.activeFocus && !galleryView.visible &&
                !remove.visible && !expressions.visible && !reactions.visible && !links.visible && !qubeFiles.visible && !answers.visible && !qubeConfirm.visible && !planPage.item?.visible) chat.focusMessages()
            openChosen()
        }
        WorkspaceAction {
            objectName: "openTargetLink"
            text: qsTr("Open link")
            icon.name: "document-open"
            visible: !!chat.targetLink
            height: visible ? implicitHeight : 0
            enabled: visible
            onTriggered: client.openPostLink(chat.targetLink)
        }
        LinkAppAction { app: "VacuumTube"; wanted: !!chat.targetLink }
        LinkAppAction { app: "OpenTubeX"; wanted: !!chat.targetLink }
        LinkAppAction { app: "FreeTube"; wanted: !!chat.targetLink }
        LinkAppAction { app: "Spotify"; wanted: !!chat.targetLink }
        LinkAppAction { app: "Browser"; wanted: !!chat.targetLink }
        WorkspaceAction {
            objectName: "copyTargetLink"
            text: qsTr("Copy link")
            icon.name: "edit-copy"
            visible: !!chat.targetLink
            height: visible ? implicitHeight : 0
            enabled: visible
            onTriggered: client.copyLink(chat.targetLink)
        }
        C.MenuSeparator {
            visible: !!chat.targetLink
            height: visible ? implicitHeight : 0
        }
        SharedPostAction {
            post: chat.target
            does: "watch"
            onStreamChosen: stream=>{
                actions.chosenStream=stream
                actions.openChosen()
            }
        }
        SharedPostAction { post: chat.target }
        SharedPostAction { post: chat.target; does: "change" }
        WorkspaceAction {
            text: qsTr("Open in another qube")
            icon.name: "document-open"
            visible: chat.routeFiles && !!chat.target.files?.length
            height: visible ? implicitHeight : 0
            enabled: visible
            onTriggered: chat.chooseAttachment(chat.target)
        }
        WorkspaceAction {
            text: qsTr("View photos and videos")
            icon.name: "view-preview"
            visible: chat.targetMedia.length>0
            height: visible ? implicitHeight : 0
            enabled: visible
            onTriggered: galleryView.present(chat.targetMedia, 0,chat.target.id)
        }
        WorkspaceAction { text: qsTr("Reply in thread"); icon.name: chat.tv ? "mail-reply-sender" : "view-conversation-balloon"; onTriggered: client.thread(chat.target.root_id || chat.target.id) }
        WorkspaceAction { id: reactTo; text: chat.target.reacts?.length ? qsTr("Reactions") : qsTr("React"); icon.name: "smiley-add"; onTriggered: reactions.show(chat.target.id) }
        // What an integration put below its message. A remote never stops inside a message. Not first
        // in this menu: a second OK that comes late would land on it. Their names are anybody's, so
        // each says where it is from, and no message fills the menu with them.
        Instantiator {
            model: chat.tv && !client.isDemo ? chat.questions(chat.target).slice(0,10) : []
            onObjectAdded: (index,item)=>{
                let place=0
                while (place<actions.count && actions.itemAt(place)!==reactTo) ++place
                actions.insertItem(place+1+index,item)
            }
            onObjectRemoved: (index,item)=>actions.removeItem(item)
            delegate: WorkspaceAction {
                required property var modelData
                objectName: "messageAnswer"
                text: qsTr("In this message: %1").arg(modelData.name ? ui.plain(modelData.name) : qsTr("Run"))
                icon.name: modelData.type==="select" ? "application-menu" : "media-playback-start"
                onTriggered: modelData.type==="select" ? answers.show(chat.target.id,modelData)
                                                       : extras.action(chat.target.id,modelData.id,"",false)
            }
        }
        WorkspaceAction {
            objectName: "showMessageLinks"
            text: qsTr("Links and hashtags")
            icon.name: "insert-link"
            visible: !!chat.target.links?.length
            height: visible ? implicitHeight : 0
            enabled: visible
            onTriggered: links.show(chat.target.id)
        }
        LinkAppAction { app: "VacuumTube"; wanted: !chat.targetLink }
        LinkAppAction { app: "OpenTubeX"; wanted: !chat.targetLink }
        LinkAppAction { app: "FreeTube"; wanted: !chat.targetLink }
        LinkAppAction { app: "Spotify"; wanted: !chat.targetLink }
        LinkAppAction { app: "Browser"; wanted: !chat.targetLink }
        WorkspaceAction { text: qsTr("Quote"); icon.name: chat.tv ? "format-text-blockquote" : ""; onTriggered: chat.quote(chat.target.message) }
        WorkspaceAction { text: chat.target.saved ? qsTr("Unsave") : qsTr("Save"); icon.name: chat.tv ? "bookmarks" : ""; onTriggered: client.postAction(chat.target.id,"save") }
        WorkspaceAction { text: chat.target.is_pinned ? qsTr("Unpin") : qsTr("Pin"); icon.name: chat.tv ? "pin" : ""; onTriggered: client.postAction(chat.target.id,"pin") }
        WorkspaceAction { text: qsTr("Mark unread"); icon.name: chat.tv ? "mail-mark-unread" : ""; onTriggered: client.postAction(chat.target.id,"unread") }
        WorkspaceAction { text: qsTr("Copy text"); icon.name: chat.tv ? "edit-copy" : ""; onTriggered: client.postAction(chat.target.id,"copy") }
        WorkspaceAction { objectName: "copyMessageLink"; text: qsTr("Copy link to message"); icon.name: chat.tv ? "insert-link" : ""; enabled: !client.isDemo; onTriggered: client.postAction(chat.target.id,"link") }
        WorkspaceAction {
            text: chat.editReason && chat.target.user_id===client.myId ? qsTr("Edit window closed") : qsTr("Edit")
            icon.name: chat.tv ? "document-edit" : ""
            enabled: !chat.editReason
            C.ToolTip.visible: hovered && !!chat.editReason
            C.ToolTip.text: chat.editReason
             onTriggered: { chat.editing=chat.target.id; compose.text=chat.target.message; compose.forceActiveFocus() } }
        WorkspaceAction {
            objectName: "deleteMessageAction"
            text: qsTr("Delete")
            icon.name: "edit-delete"
            enabled: chat.target.user_id===client.myId
            onTriggered: remove.ask(chat.target)
        }
    }
    DeleteMessage { id: remove }
    Reactions {
        id: reactions
        onMore: postId=>expressions.pick(postId)
        onClosed: if (chat.tv && !expressions.visible && chat.visible) chat.focusMessages()
    }
    MessageLinks {
        id: links
        onClosed: if (chat.tv && chat.visible && !ui.popupFocused) chat.focusMessages()
    }
    C.Popup {
        id: delivery
        objectName: "failedDelivery"
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(480*chat.u,ui.width-32)
        modal: true
        focus: true
        closePolicy: C.Popup.CloseOnEscape
        padding: 20*chat.u
        background: Rectangle { radius: 14*chat.u; color: ui.bg; border.color: ui.line }
        onOpened: retryPost.takeFocus()
        onClosed: if (chat.tv && chat.visible) chat.focusMessages()
        contentItem: ColumnLayout {
            spacing: 14*chat.u
            ExtraText { text: qsTr("Message not sent"); font.weight: Font.DemiBold; font.pixelSize: 22*chat.u }
            ExtraText { text: chat.target.sendError || ""; font.pixelSize: 16*chat.u; maximumLineCount: 4; elide: Text.ElideRight }
            ExtraText { text: qsTr("Retry sends the same message and attachments. Discard removes the local copy."); color: ui.muted; font.pixelSize: 15*chat.u }
            RowLayout {
                Layout.fillWidth: true
                AdaptiveButton {
                    id: retryPost
                    objectName: "retryPost"
                    title: qsTr("Retry")
                    primary: true
                    tvRight: discardPost.item
                    onTriggered: { delivery.close(); client.resolvePost(chat.target.id,true) }
                }
                AdaptiveButton {
                    id: discardPost
                    objectName: "discardPost"
                    title: qsTr("Discard")
                    tvLeft: retryPost.item
                    tvRight: keepPost.item
                    onTriggered: { delivery.close(); client.resolvePost(chat.target.id,false) }
                }
                Item { Layout.fillWidth: true }
                AdaptiveButton {
                    id: keepPost
                    title: qsTr("Cancel")
                    tvLeft: discardPost.item
                    onTriggered: delivery.close()
                }
            }
        }
    }
    ExpressionPicker {
        id: expressions
        objectName: "chatExpressions"
        messageBar: editorBox
        sendImmediately: !chat.editing && !client.composerBusy && client.settings.sendGifsImmediately
        onInsert: value=>chat.append(value,quick)
        onBackToMessage: if (client.signedIn && chat.visible && client.channelId) compose.forceActiveFocus()
    }
    Shortcut {
        sequence: "Ctrl+E"
        // Whoever writes in the chat of a stream picks for that one.
        enabled: chat.visible && !!client.channelId && !streamChat.inUse && !ui.popupFocused && !chat.menuOpen && !chat.galleryOpen && !chat.pasteOpen
        onActivated: expressions.forMessage(emotes)
    }
    ExtraSheet {
        id: pasteDialog
        objectName: "pasteConfirmation"
        property var review: ({})
        readonly property string conversation: client.channelId+"/"+client.rootId
        onConversationChanged: if (visible) close()
        title: review.names?.length>1 ? qsTr("Upload files?") : qsTr("Upload file?")
        primary: qsTr("Upload")
        canSubmit: !!review.names && !client.composerBusy && !chat.editing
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
    Connections {
        target: client
        function onAttachmentsChosen() {
            if (chat.tv && chat.visible && attachButton.enabled) attachButton.forceActiveFocus(Qt.TabFocusReason)
        }
    }
    Loader {
        id: planPage
        active: chat.tv
        sourceComponent: TvPlan {
            onClosed: chat.leavePlan(post)
        }
    }
    Gallery {
        id: galleryView
        workspace: client.signedIn ? client.site : ""
        onSwitchRequested: Qt.callLater(()=>sidebar.switchServer())
        onSaveRequested: file=>chat.saveAttachment(file)
        onClosed: Qt.callLater(()=>{
            if (client.bigscreen && client.signedIn && chat.visible && !galleryView.visible)
                messages.forceActiveFocus(Qt.TabFocusReason)
        })
    }
}
