import QtQuick
import QtQuick.Controls as C
import org.kde.notification as KN
Item {
    id: notices
    property var pending: []
    Connections {
        target: client
        function onServerNotification(session,title,body,channel,thread,post,team,shownAt) {
            let item = factory.createObject(notices,{title:title,text:body,channel:channel,thread:thread,post:post,team:team,shownAt:shownAt,serial:session})
            if (item) { notices.pending.push(item); item.sendEvent() }
        }
        function onSessionEnded() { switchCall.close() }
        function onAccountEnded(session) {
            if (switchCall.request?.serial===session) switchCall.close()
            for (const n of notices.pending.slice()) if (n && n.serial===session) n.close()
        }
        function onDismissAlert(session,post) {
            for (const n of notices.pending.slice()) if (n && n.serial===session && n.post===post) n.close()
        }
    }
    C.Dialog {
        id: switchCall
        property var request
        objectName: "switchCallForNotification"
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(460*ui.scale,ui.width-44)
        title: qsTr("Switch servers?")
        modal: true
        focus: true
        standardButtons: C.Dialog.Cancel | C.Dialog.Ok
        onOpened: {
            standardButton(C.Dialog.Ok).text=qsTr("End call and switch")
            standardButton(C.Dialog.Cancel).forceActiveFocus(Qt.TabFocusReason)
        }
        contentItem: C.Label {
            wrapMode: Text.Wrap
            text: qsTr("Opening this message will end your current call. Both servers will stay connected.")
        }
        onAccepted: {
            const r=request
            if (r) client.serverAction(r.serial,"open",r.channel,r.thread,r.post,"",r.team,r.shownAt)
        }
        onClosed: request=null
    }
    Component {
        id: factory
        KN.Notification {
            id: note
            required property string channel
            required property string thread
            required property string post
            required property string team
            required property double shownAt
            required property string serial
            componentName: "matty-plasma"
            eventId: "message"
            iconName: "ceo.villa.MattyPlasma"
            autoDelete: false
            function act(kind,value="") {
                if (kind==="open") {
                    ui.show()
                    ui.raise()
                    ui.requestActivate()
                    if ((voice.active || mumble.active) && !client.foregroundSession(serial)) {
                        switchCall.request={serial,channel,thread,post,team,shownAt}
                        switchCall.open()
                        return
                    }
                }
                client.serverAction(serial,kind,channel,thread,post,value,team,shownAt)
            }
            defaultAction: KN.NotificationAction { label: qsTr("Open"); onActivated: note.act("open") }
            actions: [KN.NotificationAction { label: qsTr("Mark as read"); onActivated: note.act("read") }]
            replyAction.label: qsTr("Reply")
            replyAction.placeholderText: qsTr("Write a reply…")
            replyAction.onReplied: text=>note.act("reply",text)
            onClosed: {
                notices.pending=notices.pending.filter(n=>n!==note)
                destroy()
            }
        }
    }
}
