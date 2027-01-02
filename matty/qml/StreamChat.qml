import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

// The chat of the live stream that plays, below its picture. Everybody who watches writes here,
// and the server deletes all of it when the stream is over, or every day where a stream never is.
// matty/stream_chat.py reads and sends.
FocusScope {
    id: box
    objectName: "streamChat"
    readonly property var room: client.streamChat
    readonly property real u: ui.scale
    property string editing: ""
    // Somebody else can delete a message while it is being changed. Its new words stay for whoever wrote them.
    readonly property bool orphaned: !!editing && !room.posts.some(post=>post.id===editing)
    onEditingChanged: room.draft(compose.text || editing)
    // The new message that was begun before. It comes back after the change.
    property string begun: ""
    // What the message said when it was opened to be changed, while nothing else is in the field.
    property string before: ""
    property var target: ({})
    property string targetLink: ""
    property var options: []
    // The latest message stays in view until the reader scrolls up, and again once they are back.
    property bool following: true
    property int unread: 0
    // Whether the cursor is here. A box that is gone can still have it.
    readonly property bool inUse: visible && room.on && activeFocus
    readonly property bool menuOpen: menu.visible || remove.visible || expressions.visible || reactions.visible
    signal dismissed()

    readonly property bool inView: visible && ui.visible && ui.visibility!==Window.Minimized
    Binding { target: box.room; property: "looking"; value: box.inView }

    function write() { compose.forceActiveFocus(Qt.TabFocusReason) }
    function append(text, keepPicker=false) {
        compose.insert(compose.cursorPosition,text)
        if (!keepPicker) compose.forceActiveFocus()
    }
    function edit(id) {
        if (!editing) begun=streamEmoji.message()
        editing=id
        const now=room.source(id)
        compose.text=room.words(id)
        before=compose.text===now ? streamEmoji.message() : ""
        compose.cursorPosition=compose.length
    }
    function endEdit() {
        const back=begun
        begun=editing=before=""
        // Unlike clear(), this leaves nothing for Ctrl+Z to bring back. An empty text that is set to
        // be empty keeps what it had, so it gets one first.
        compose.text=" "
        compose.text=back
        compose.cursorPosition=compose.length
    }
    // A change was sent and the words that were begun before it are back. The second press of a
    // double click was for the change.
    Timer { id: back; objectName: "streamWordsBack"; interval: Qt.styleHints.mouseDoubleClickInterval }
    function submit() {
        // Keep intentional whitespace, as the other composer does.
        const text=streamEmoji.message()
        if (back.running) return
        // Who only opened a message and closes it again has nothing to save, whatever it says by now.
        if (!(before && !orphaned && text===before) && !room.send(text,editing)) return
        if (begun) back.restart()
        endEdit()
    }
    // Where the list above the text field was closed with Escape. It stays away from that word.
    property int declined: -1
    function suggest() {
        const value=compose.text.slice(0,compose.cursorPosition)
        const m=compose.activeFocus ? value.match(/(?:^|\s)([@:])([\w.\-]*)$/) : null
        const from=m ? value.length-m[2].length-1 : -1
        if (from!==declined) declined=-1
        options=!m || declined>=0 ? [] : room.matches(m[1],m[2]).map(row=>{
            const token=m[1]+row.name+(m[1]===":" ? ":" : "")
            return Object.assign({from:from,insert:token+" ",hint:m[1]===":" ? "" : token},row)
        })
    }
    function take(row) {
        compose.remove(row.from,compose.cursorPosition)
        compose.insert(row.from,row.insert)
        compose.cursorPosition=row.from+row.insert.length
        compose.forceActiveFocus()
        options=[]
    }
    function toEnd() {
        if (!following || !list.count || list.height<=0) return
        unread=0
        list.positionViewAtEnd()
        list.forceLayout()
        const last=list.itemAtIndex(list.count-1)
        if (last) list.contentY=wheel.bounded(last.y+last.height+list.bottomMargin-list.height)
    }
    // Where the last message ends in the window.
    function lastPlace() {
        const last=list.itemAtIndex(list.count-1)
        return last ? last.mapToItem(null,0,last.height) : Qt.point(-1,-1)
    }
    function follow() { if (following) Qt.callLater(box.toEnd) }
    function latest() {
        wheel.stop()
        following=true
        toEnd()
    }
    function open(post,item,at=null,link="") {
        target=post
        targetLink=link
        if (post.localOnly && !post.sendError) return
        const overlay=C.Overlay.overlay
        const place=item.mapToItem(overlay,at || Qt.point(0,item.height))
        menu.popup(overlay,place.x,place.y)
    }
    onVisibleChanged: if (visible) latest()
    Connections {
        target: box.room
        function onArrived(mine) {
            if (mine) box.latest()
            else if (!box.following) ++box.unread
        }
        function onRestored(text) {
            if (compose.length || box.editing) return
            compose.text=text
            compose.cursorPosition=compose.length
        }
        function onReopened(id) { if (!compose.length && !box.editing) box.edit(id) }
        // What is open about a message goes with it. What is being written stays where it is.
        function onEmptied() {
            if (!menu.failed) menu.close()
            remove.close()
            if (expressions.postId) expressions.close()
            box.latest()
        }
        function onClosed() {
            menu.close()
            remove.close()
            expressions.close()
            reactions.close()
            box.target={}
            box.options=[]
            box.begun=""
            box.endEdit()
            box.latest()
        }
    }
    Rectangle { anchors.fill: parent; color: ui.bg }
    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 42*box.u
            Layout.leftMargin: 12*box.u
            Layout.rightMargin: 8*box.u
            spacing: 6*box.u
            C.Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: qsTr("Stream chat")
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: ui.fg
                font.pixelSize: 15*box.u
                font.weight: Font.DemiBold
            }
            C.Switch {
                id: power
                objectName: "streamChatSwitch"
                visible: box.room.own
                enabled: !box.room.switching
                checked: box.room.wanted
                text: checked ? qsTr("On") : qsTr("Off")
                font.pixelSize: 13*box.u
                Accessible.name: qsTr("Chat with your streams")
                C.ToolTip.visible: hovered
                C.ToolTip.delay: 450
                C.ToolTip.text: checked ? qsTr("Turn the chat off for your streams") : qsTr("Turn the chat on for your streams")
                onToggled: {
                    box.room.turn(checked)
                    // It shows what the server has, also after a refusal.
                    checked=Qt.binding(()=>box.room.wanted)
                }
            }
            ActionIcon {
                objectName: "streamChatHide"
                glyph: "window-close"
                tip: qsTr("Hide the chat")
                onClicked: box.dismissed()
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: ui.line }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ListView {
                id: list
                objectName: "streamChatTimeline"
                anchors.fill: parent
                clip: true
                model: box.room.model
                topMargin: 6*box.u
                bottomMargin: 4*box.u
                cacheBuffer: visible ? Math.round(height*.5) : 0
                onHeightChanged: box.follow()
                onWidthChanged: box.follow()
                onContentHeightChanged: box.follow()
                onCountChanged: box.follow()
                // Only the reader's own movement decides, never that of a picture that arrives.
                readonly property bool moved: moving || wheel.coasting || wheel.gesture || !!wheel.bar?.pressed
                onContentYChanged: {
                    if (!moved) return
                    box.following=contentY>=wheel.bounded(1e9)-20*box.u
                    if (box.following) box.unread=0
                }
                Keys.onPressed: event=>{
                    const page=[Qt.Key_PageUp,Qt.Key_PageDown].includes(event.key)
                    if (!page && ![Qt.Key_Up,Qt.Key_Down,Qt.Key_End].includes(event.key)) return
                    event.accepted=true
                    if (event.key===Qt.Key_End) return box.latest()
                    const down=[Qt.Key_Down,Qt.Key_PageDown].includes(event.key)
                    contentY=wheel.bounded(contentY+(down ? 1 : -1)*(page ? height*.85 : 60*box.u))
                    box.following=contentY>=wheel.bounded(1e9)-20*box.u
                    if (box.following) box.unread=0
                }
                activeFocusOnTab: true
                WheelScroll { id: wheel; view: list }
                delegate: Post {
                    required property var entry
                    readonly property var modelData: entry
                    width: list.width
                    room: box.room
                    post: entry
                    onHeightChanged: box.follow()
                    onMenuRequested: button=>box.open(entry,button)
                    onContextRequested: (at,link)=>box.open(entry,this,at,link)
                    onReactionRequested: reactions.show(entry.id)
                    onViewRequested: (files,position)=>chat.viewer.present(files,position,entry.id,false)
                }
            }
            K.PlaceholderMessage {
                objectName: "streamChatEmpty"
                anchors.centerIn: parent
                width: parent.width-40*box.u
                visible: !list.count && !box.room.loading
                icon.name: box.room.on ? "view-conversation-balloon" : ""
                text: !box.room.on ? qsTr("The chat is off for your streams") : box.room.problem ? ui.plain(box.room.problem) : qsTr("Say hello")
                explanation: !box.room.on ? qsTr("Nobody sees it or can write until you turn it on.") :
                             box.room.problem ? "" :
                             box.room.daily ? qsTr("Everybody who watches can read and write here. It’s deleted every day at %1.").arg(box.room.daily) :
                             qsTr("Everybody who watches can read and write here. It’s deleted when the stream ends.")
            }
            C.BusyIndicator { anchors.centerIn: parent; running: visible; visible: box.room.loading }
            PanelButton {
                objectName: "streamChatLatest"
                anchors { bottom: parent.bottom; bottomMargin: 7*box.u; horizontalCenter: parent.horizontalCenter }
                visible: !box.following && !!list.count
                drawn: true
                text: box.unread===0 ? qsTr("Jump to present") : box.unread===1 ? qsTr("1 new message") :
                      qsTr("%1 new messages").arg(box.unread>99 ? "99+" : box.unread)
                icon.name: "go-down"
                onClicked: box.latest()
            }
        }
        ColumnLayout {
            visible: box.room.on
            Layout.fillWidth: true
            Layout.margins: 8*box.u
            Layout.topMargin: 4*box.u
            spacing: 4
            RowLayout {
                visible: !!box.editing
                C.Label {
                    Layout.fillWidth: true
                    text: box.orphaned ? qsTr("This message was deleted") : qsTr("Editing message")
                    textFormat: Text.PlainText
                    color: ui.muted
                }
                C.ToolButton { text: qsTr("Cancel"); onClicked: box.endEdit() }
            }
            Rectangle {
                id: messageBox
                Layout.fillWidth: true
                implicitHeight: inputRow.implicitHeight+10
                radius: 11*box.u
                color: ui.panel
                border.color: compose.activeFocus ? ui.accent : ui.line
                CompletionList {
                    id: completions
                    objectName: "streamCompletions"
                    visible: compose.activeFocus && rows.length>0
                    anchors { bottom: parent.top; bottomMargin: 6 }
                    // Above the word that it completes.
                    x: {
                        if (!visible) return 0
                        const at=compose.positionToRectangle(rows[0].from)
                        return Math.max(0,Math.min(parent.width-width,compose.mapToItem(parent,at.x,0).x-9))
                    }
                    rows: box.options
                    room: list.height
                    widest: parent.width
                    onChosen: row=>box.take(row)
                }
                RowLayout {
                    id: inputRow
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 4; rightMargin: 6 }
                    spacing: 2
                    C.ScrollView {
                        id: frame
                        Layout.fillWidth: true
                        Layout.preferredWidth: 0
                        Layout.preferredHeight: Math.min(120*box.u,Math.max(36*box.u,compose.implicitHeight))
                        contentWidth: availableWidth
                        clip: true
                        C.TextArea {
                            id: compose
                            objectName: "streamComposer"
                            implicitWidth: 1
                            K.SpellCheck.enabled: false
                            RemoteEntry { field: compose }
                            wrapMode: TextEdit.Wrap
                            textFormat: TextEdit.PlainText
                            verticalAlignment: TextEdit.AlignVCenter
                            color: ui.fg
                            font.pixelSize: 15*box.u
                            background: Item {}
                            placeholderText: qsTr("Chat with the stream")
                            placeholderTextColor: ui.muted
                            Component.onCompleted: streamEmoji.attach(textDocument,Math.round(20*box.u))
                            onTextChanged: {
                                streamEmoji.schedule()
                                box.room.draft(text || box.editing)
                                Qt.callLater(box.suggest)
                            }
                            onActiveFocusChanged: if (!activeFocus) Qt.callLater(box.suggest)
                            // The list stays with the word at the cursor.
                            onCursorPositionChanged: if (completions.visible) Qt.callLater(box.suggest)
                            function steer(event) {
                                if (!completions.visible || event.modifiers & ~Qt.KeypadModifier) return false
                                if (event.key===Qt.Key_Escape) {
                                    box.declined=box.options[0].from
                                    box.options=[]
                                } else if (event.key===Qt.Key_Up || event.key===Qt.Key_Down) completions.move(event.key===Qt.Key_Up ? -1 : 1)
                                else if (event.key===Qt.Key_Tab) box.take(box.options[Math.max(0,completions.current)])
                                else if ([Qt.Key_Return,Qt.Key_Enter].includes(event.key) && completions.current>=0)
                                    box.take(box.options[completions.current])
                                else return false
                                return true
                            }
                            Keys.onShortcutOverride: event=>{
                                if (event.key===Qt.Key_Escape && (box.editing || completions.visible)) event.accepted=true
                            }
                            Keys.onPressed: event=>{
                                if (steer(event)) {
                                    // Its list takes them.
                                } else if (event.key===Qt.Key_Escape && box.editing) box.endEdit()
                                else if ((event.matches(StandardKey.Copy) || event.matches(StandardKey.Cut)) && selectedText.length) {
                                    streamEmoji.copy(selectionStart,selectionEnd)
                                    if (event.matches(StandardKey.Cut)) remove(selectionStart,selectionEnd)
                                } else if ([Qt.Key_Return,Qt.Key_Enter].includes(event.key) && !(event.modifiers & Qt.ShiftModifier) &&
                                         (client.settings.enterToSend || (event.modifiers & Qt.ControlModifier))) {
                                    if (!event.isAutoRepeat) box.submit()
                                } else return
                                event.accepted=true
                            }
                        }
                        WheelScroll { area: frame }
                    }
                    ActionIcon {
                        id: emotes
                        objectName: "streamEmotes"
                        glyph: "smiley-add"
                        tip: qsTr("Emoji and GIFs (Ctrl+E)")
                        onClicked: expressions.forMessage(emotes)
                    }
                    ActionIcon {
                        objectName: "streamSend"
                        glyph: "mail-send"
                        tip: qsTr("Send")
                        selected: true
                        enabled: !!compose.text.trim()
                        opacity: enabled ? 1 : .55
                        // As in Chat.qml: the cursor stays in the text, and a word that is still being composed goes along.
                        focusPolicy: Qt.TabFocus
                        onClicked: {
                            Qt.inputMethod.commit()
                            box.submit()
                        }
                    }
                }
            }
        }
    }
    component Action: WorkspaceAction {
        property bool offered: true
        visible: offered
        height: visible ? implicitHeight : 0
        enabled: offered
    }
    WorkspaceMenu {
        id: menu
        objectName: "streamChatActions"
        readonly property bool failed: !!box.target.localOnly
        readonly property bool mine: box.target.user_id===client.myId
        Action { text: qsTr("Open link"); icon.name: "document-open"; offered: !!box.targetLink; onTriggered: client.openPostLink(box.targetLink,true) }
        Action { text: qsTr("Copy link"); icon.name: "edit-copy"; offered: !!box.targetLink; onTriggered: client.copyLink(box.targetLink) }
        C.MenuSeparator { visible: !!box.targetLink; height: visible ? implicitHeight : 0 }
        Action { text: qsTr("Retry"); icon.name: "view-refresh"; offered: menu.failed; onTriggered: box.room.resolvePost(box.target.id,true) }
        Action { text: qsTr("Discard"); icon.name: "edit-delete"; offered: menu.failed; onTriggered: box.room.resolvePost(box.target.id,false) }
        Action {
            text: box.target.reacts?.length ? qsTr("Reactions") : qsTr("React")
            icon.name: "smiley-add"
            offered: !menu.failed
            onTriggered: reactions.show(box.target.id)
        }
        Action { text: qsTr("Copy text"); icon.name: "edit-copy"; offered: !menu.failed; onTriggered: box.room.copy(box.target.id) }
        Action {
            objectName: "streamChatEdit"
            text: qsTr("Edit")
            icon.name: "document-edit"
            offered: menu.mine && !menu.failed
            onTriggered: {
                box.edit(box.target.id)
                box.write()
            }
        }
        Action {
            objectName: "streamChatDelete"
            text: qsTr("Delete")
            icon.name: "edit-delete"
            offered: !menu.failed && (menu.mine || box.room.moderate)
            onTriggered: remove.ask(box.target.id)
        }
    }
    C.Dialog {
        id: remove
        objectName: "streamChatDeleteQuestion"
        property string postId
        function ask(id) {
            postId=id
            open()
        }
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        title: qsTr("Delete this message?")
        modal: true
        standardButtons: C.Dialog.Yes|C.Dialog.Cancel
        onAccepted: box.room.remove(postId)
        onClosed: postId=""
    }
    Reactions {
        id: reactions
        objectName: "streamChatReactions"
        room: box.room
        onMore: postId=>expressions.pick(postId)
    }
    ExpressionPicker {
        id: expressions
        objectName: "streamChatExpressions"
        room: box.room
        messageBar: messageBox
        sendImmediately: !box.editing && client.settings.sendGifsImmediately
        onInsert: value=>box.append(value,quick)
        onBackToMessage: if (box.visible) box.write()
    }
    Shortcut {
        sequence: "Ctrl+E"
        enabled: box.inUse && !ui.popupFocused && !box.menuOpen
        onActivated: expressions.forMessage(emotes)
    }
}
