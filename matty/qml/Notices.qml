import QtQuick
import QtQuick.Window
import org.kde.notification as KN
Item {
    id: notices
    property var pending: []
    // KDE can close a notification only once Plasma has answered for it, which takes a while when it is
    // busy. Ask again until it is closed, and let go of one that nothing on the desktop ever took.
    function drop(note) {
        note.close()
        if (!pending.includes(note)) return
        if (note.tries++<5) note.retry.restart()
        else note.forget()
    }
    Connections {
        target: client
        function onServerNotification(session,title,body,channel,thread,post,team,shownAt) {
            let item = factory.createObject(notices,{title:title,text:body,channel:channel,thread:thread,post:post,team:team,shownAt:shownAt,serial:session})
            if (item) { notices.pending.push(item); item.sendEvent() }
        }
        function onIncoming(important) {
            const chosen=client.settings.messageSounds
            if (!client.settings.notifications || chosen==="Off" || ui.quitting || ui.launching) return
            // As with the banner, only something for you interrupts a full-window video.
            if (!important && (chosen!=="All" || ui.mediaSurface)) return
            if (dictation.capturing || (ui.inCall && ui.call.deafened)) return
            // Plasma is also quiet behind a full-screen window, which can be Matty itself.
            messageSound.play(!(ui.active && ui.visibility===Window.FullScreen))
        }
        function onAccountEnded(session) {
            for (const n of notices.pending.slice()) if (n && n.serial===session) notices.drop(n)
        }
        function onDismissAlert(session,post) {
            for (const n of notices.pending.slice()) if (n && n.serial===session && n.post===post) notices.drop(n)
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
            required property string serial
            property int tries: 0
            readonly property Timer retry: Timer { interval: 1000; onTriggered: notices.drop(note) }
            function forget() {
                notices.pending=notices.pending.filter(n=>n!==note)
                destroy()
            }
            componentName: "matty-plasma"
            eventId: "message"
            iconName: "ceo.villa.MattyPlasma"
            autoDelete: false
            function act(kind,value="") {
                if (kind==="open") {
                    burnIn.wake()
                    ui.show()
                    ui.raise()
                    ui.requestActivate()
                }
                client.serverAction(serial,kind,channel,thread,post,value,team,shownAt)
            }
            defaultAction: KN.NotificationAction { label: qsTr("Open"); onActivated: note.act("open") }
            actions: [KN.NotificationAction { label: qsTr("Mark as read"); onActivated: note.act("read") }]
            replyAction.label: qsTr("Reply")
            replyAction.placeholderText: qsTr("Write a reply…")
            replyAction.onReplied: text=>note.act("reply",text)
            onClosed: forget()
        }
    }
}
