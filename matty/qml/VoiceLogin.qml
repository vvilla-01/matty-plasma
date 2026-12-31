import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

C.Dialog {
    id: login
    objectName: "voiceLogin"
    anchors.centerIn: parent
    readonly property bool tv: ui.tv
    width: Math.min(ui.width-48, (tv ? 532 : 448)*ui.scale)
    padding: (tv ? 20 : 16)*ui.scale
    background: Rectangle { radius: (login.tv ? 16 : 12)*ui.scale; color: login.tv ? ui.panel : ui.bg; border.color: ui.line }
    header: C.Label {
        textFormat: Text.PlainText
        color: login.tv ? ui.fg : login.palette.windowText
        text: login.title
        leftPadding: login.padding; topPadding: login.padding
        font.pixelSize: (login.tv ? 24 : 19)*ui.scale; font.weight: Font.DemiBold
    }
    title: qsTr("Mumble sign-in")
    modal: true
    focus: true
    property string room
    font.pixelSize: (tv ? 17 : 14)*ui.scale
    standardButtons: tv ? C.Dialog.NoButton : C.Dialog.Ok | C.Dialog.Cancel
    function send() {
        if (!user.text.trim()) { user.forceActiveFocus(); return }
        routing.authenticate(user.text,secret.text)
        secret.clear()
    }
    onOpened: {
        if (!tv) {
            standardButton(C.Dialog.Ok).text = qsTr("Join muted")
            standardButton(C.Dialog.Ok).enabled = Qt.binding(()=>user.text.trim().length>0)
        }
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
        C.TextField {
            id: user
            objectName: "voiceUser"
            Layout.fillWidth: true
            Layout.minimumHeight: login.tv ? 42*ui.scale : implicitHeight
            maximumLength: 128
            readonly property Item tvDown: secret
            onAccepted: secret.forceActiveFocus()
        }
        C.Label { text: qsTr("Mumble password") }
        C.TextField {
            id: secret
            Layout.minimumHeight: login.tv ? 42*ui.scale : implicitHeight
            readonly property Item tvUp: user
            readonly property Item tvDown: join.enabled ? join.item : cancel.item
            objectName: "voicePassword"
            echoMode: TextInput.Password
            Layout.fillWidth: true
            onAccepted: if (user.text.trim()) login.accept()
        }
        C.Label {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: qsTr("Use the credentials for this voice server. Matty won’t save the password.")
        }

        RowLayout {
            visible: login.tv
            uniformCellSizes: true
            Layout.fillWidth: true
            AdaptiveButton {
                id: cancel
                title: qsTr("Cancel")
                Layout.fillWidth: true
                tvUp: secret
                tvRight: join.enabled ? join.item : null
                onTriggered: login.reject()
            }
            AdaptiveButton {
                id: join
                title: qsTr("Join muted")
                Layout.fillWidth: true
                enabled: !!user.text.trim()
                tvLeft: cancel.item
                tvUp: secret
                onTriggered: login.accept()
            }
        }
    }
}
