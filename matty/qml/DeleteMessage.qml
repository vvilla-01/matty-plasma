import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

Item {
    id: request
    visible: desktop.visible || television.visible
    property var pending: null

    // The menu's target can change during an incoming update or account switch.
    // Accept only the original, still-present message in this conversation.
    function ask(post) {
        if (visible || !post?.id || post.localOnly || post.channel_id!==client.channelId ||
                !client.myId || post.user_id!==client.myId) return
        pending={id:post.id, author:post.user_id, edit:post.edit_at, site:client.site,
                 channel:client.channelId, thread:client.rootId}
        if (!valid()) { pending=null; return }
        if (chat.tv) television.open()
        else desktop.open()
    }
    function valid() {
        const p=pending
        return !!p && chat.visible && client.signedIn && client.site===p.site &&
            client.channelId===p.channel && client.rootId===p.thread && client.myId===p.author &&
            client.posts.some(row=>row.id===p.id && row.channel_id===p.channel &&
                row.user_id===p.author && row.edit_at===p.edit && !row.localOnly && !row.delete_at)
    }
    function close() {
        pending=null
        desktop.close()
        television.close()
    }
    function confirm() {
        if (!valid()) return
        const id=pending.id
        pending=null
        client.postAction(id,"delete")
    }

    C.Dialog {
        id: desktop
        objectName: "desktopDelete"
        parent: chat
        title: qsTr("Delete this message?")
        anchors.centerIn: parent
        modal: true
        standardButtons: C.Dialog.Yes|C.Dialog.Cancel
        onAccepted: request.confirm()
        onRejected: request.pending=null
    }

    C.Dialog {
        id: television
        objectName: "tvDelete"
        readonly property real u: ui.scale
        readonly property color warning: ui.dark ? "#ff9aaa" : "#a72d4b"
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(496*u,ui.width-2*ui.tvSafe)
        padding: Math.round(25*u)
        modal: true
        focus: true
        title: desktop.title
        header: null
        footer: null
        closePolicy: C.Popup.CloseOnEscape
        exit: Transition {}
        C.Overlay.modal: Rectangle { color: "#99040b16" }
        background: Rectangle {
            color: ui.panel
            radius: Math.round(20*television.u)
            border.color: ui.line
            border.width: Math.ceil(television.u)
        }
        onOpened: cancel.forceActiveFocus(Qt.TabFocusReason)
        onAccepted: request.confirm()
        onRejected: request.pending=null
        onClosed: if (chat.visible && client.signedIn && !ui.popupFocused) chat.focusMessages()

        contentItem: ColumnLayout {
            id: content
            spacing: 20*television.u
            // Forward first so even an auto-repeated Return is consumed before
            // the standard button can handle it. Require a fresh OK to delete.
            Keys.onPressed: event=>{
                const key=event.key
                if ([Qt.Key_Left,Qt.Key_Up].includes(key)) cancel.forceActiveFocus(Qt.TabFocusReason)
                else if ([Qt.Key_Right,Qt.Key_Down].includes(key)) erase.forceActiveFocus(Qt.TabFocusReason)
                else if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return,Qt.Key_Space].includes(key)) {
                    if (!event.isAutoRepeat && television.opened) {
                        if (erase.activeFocus) television.accept()
                        else television.reject()
                    }
                } else return
                event.accepted=true
            }
            RowLayout {
                spacing: 15*television.u
                Rectangle {
                    Layout.preferredHeight: 52*television.u
                    Layout.preferredWidth: Layout.preferredHeight
                    radius: height/2
                    color: Qt.alpha(television.warning,.14)
                    K.Icon {
                        anchors.centerIn: parent
                        width: 29*television.u
                        height: width
                        source: "edit-delete"
                        isMask: true
                        color: television.warning
                    }
                }
                ColumnLayout {
                    spacing: 4*television.u
                    C.Label {
                        textFormat: Text.PlainText
                        Layout.fillWidth: true
                        text: television.title
                        color: ui.fg
                        font.pixelSize: Math.round(26*television.u)
                        font.weight: Font.DemiBold
                        wrapMode: Text.Wrap
                    }
                    C.Label {
                        Layout.fillWidth: true
                        text: qsTr("This removes it for everyone in the conversation.")
                        color: ui.muted
                        font.pixelSize: Math.round(17*television.u)
                        wrapMode: Text.Wrap
                    }
                }
            }
            RowLayout {
                spacing: 12*television.u
                uniformCellSizes: true
                PanelButton {
                    id: cancel
                    objectName: "tvCancelDelete"
                    Layout.fillWidth: true
                    text: qsTr("Cancel")
                    icon.name: "go-previous"
                    Keys.forwardTo: [content]
                    onClicked: television.reject()
                }
                PanelButton {
                    id: erase
                    objectName: "tvConfirmDelete"
                    Layout.fillWidth: true
                    text: qsTr("Delete")
                    icon.name: "edit-delete"
                    Keys.forwardTo: [content]
                    onClicked: television.accept()
                }
            }
        }
    }
}
