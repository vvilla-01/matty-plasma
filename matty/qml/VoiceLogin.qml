import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

C.Dialog {
    id: login
    objectName: "voiceLogin"
    anchors.centerIn: parent
    width: Math.min(ui.width-48, 448*ui.scale)
    title: qsTr("Mumble sign-in")
    modal: true
    focus: true
    property string room
    font.pixelSize: 14*ui.scale
    standardButtons: C.Dialog.Ok | C.Dialog.Cancel
    function send() {
        if (!user.text.trim()) { user.forceActiveFocus(); return }
        routing.authenticate(user.text,secret.text)
        secret.clear()
    }
    onOpened: {
        standardButton(C.Dialog.Ok).text = qsTr("Join muted")
        standardButton(C.Dialog.Ok).enabled = Qt.binding(()=>user.text.trim().length>0)
        if (user.text.trim()) secret.forceActiveFocus(Qt.TabFocusReason)
        else user.forceActiveFocus(Qt.TabFocusReason)
    }
    onAccepted: send()
    onRejected: routing.cancel()
    onClosed: secret.clear()
    Connections {
        target: routing
        function onPrompt(name,username) {
            login.room=name
            user.text=username
            secret.clear()
            login.open()
        }
        function onDismiss() { login.close() }
    }
    contentItem: ColumnLayout {
        spacing: 12*ui.scale
        C.Label {
            Layout.fillWidth: true
            textFormat: Text.PlainText
            wrapMode: Text.WrapAnywhere
            text: qsTr("Join %1 on %2").arg(login.room).arg(routing.host)
            font.weight: Font.DemiBold
        }
        C.Label { text: qsTr("Mumble username") }
        C.TextField { id: user; objectName: "voiceUser"; Layout.fillWidth: true; maximumLength: 128; onAccepted: secret.forceActiveFocus() }
        C.Label { text: qsTr("Mumble password") }
        C.TextField {
            id: secret
            objectName: "voicePassword"
            echoMode: TextInput.Password
            Layout.fillWidth: true
            onAccepted: if (user.text.trim()) login.accept()
        }
        C.Label {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: qsTr("Use the credentials for this voice server. Matty won’t save the password.")
        }
    }
}
