import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

ExtraSheet {
    id: login
    objectName: "voiceLogin"
    property string room
    title: qsTr("Mumble sign-in")
    under: qsTr("Join %1 on %2").arg(room).arg(routing.host)
    page: true
    glyph: "audio-headphones"
    preferred: 448
    primary: qsTr("Join muted")
    submitGlyph: "audio-headphones"
    canSubmit: !!user.text.trim()
    initialFocus: user.text.trim() ? secret : user
    onSubmitted: {
        routing.authenticate(user.text, secret.text)
        secret.clear()
        close()
    }
    onRejected: routing.cancel()
    onClosed: secret.clear()
    Connections {
        target: routing
        function onPrompt(name, username) {
            login.room = name
            user.text = username
            secret.clear()
            login.open()
        }
        function onDismiss() { login.close() }
    }
    ExtraText {
        visible: !login.tvPage
        wrapMode: Text.WrapAnywhere
        text: login.under
        font.weight: Font.DemiBold
    }
    ExtraText { text: qsTr("Mumble username") }
    EntryField {
        id: user
        objectName: "voiceUser"
        maximumLength: 128
        Accessible.name: qsTr("Mumble username")
        onAccepted: if (!login.tvPage) secret.forceActiveFocus(Qt.TabFocusReason)
    }
    ExtraText { text: qsTr("Mumble password") }
    EntryField {
        id: secret
        objectName: "voicePassword"
        echoMode: TextInput.Password
        Accessible.name: qsTr("Mumble password")
        onAccepted: if (login.canSubmit) login.submitted()
    }
    ExtraText {
        text: qsTr("Use the credentials for this voice server. Matty won’t save the password.")
        color: ui.muted
    }
}
