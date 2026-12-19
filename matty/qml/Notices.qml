import QtQuick
import org.kde.notification as KN
Item {
    id: notices
    property int generation: 0
    property var pending: []
    Connections {
        target: client
        function onNotification(title,body,channel,thread,post,team,shownAt) {
            let item = factory.createObject(notices,{title:title,text:body,channel:channel,thread:thread,post:post,team:team,shownAt:shownAt,serial:notices.generation})
            if (item) { notices.pending.push(item); item.sendEvent() }
        }
        function onSessionEnded() {
            notices.generation++
            for (const n of notices.pending.slice()) if (n) n.close()
            notices.pending=[]
        }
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
            required property int serial
            componentName: "matty-plasma"
            eventId: "message"
            iconName: "ceo.villa.MattyPlasma"
            autoDelete: false
            function act(kind,value="") {
                if (serial!==notices.generation) return
                if (kind==="open") {
                    ui.show()
                    ui.raise()
                    ui.requestActivate()
                }
                client.notificationAction(kind,channel,thread,post,value,team,shownAt)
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
