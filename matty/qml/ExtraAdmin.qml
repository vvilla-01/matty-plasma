pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Item {
    id: manager
    readonly property var info: extras.adminInfo
    readonly property var user: info.user
    readonly property var update: info.update
    function show(uid) {
        if (uid) account.open()
        else dashboard.open()
    }
    function confirm(action, title, explanation, ref = "") {
        approval.action = action
        approval.userId = user.id || ""
        approval.ref = ref
        approval.title = title
        approval.reason = explanation
        approval.open()
    }

    Connections {
        target: extras
        function onCloseViews() {
            searchDelay.stop()
            query.clear()
            password.clear()
            settings.dismiss()
            for (const popup of [dashboard, account, approval]) ui.dismissForSwitch(popup)
        }
        function onActionDone() { password.clear() }
    }

    component Heading: ExtraText {
        Layout.topMargin: 4
        font.pixelSize: Math.round(16 * ui.scale)
        font.weight: Font.DemiBold
    }
    component RowButton: ItemDelegate {
        id: item
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        property string label: ""
        property string actionText: ""
        text: ui.plain(label)
        contentItem: RowLayout {
            ExtraText { text: item.label }
            Label { color: ui.accent; text: item.actionText; textFormat: Text.PlainText }
        }
    }

    ExtraSheet {
        id: dashboard
        title: qsTr("Server admin")
        preferred: 560
        Heading { text: qsTr("Matty Plugin") }
        AdaptiveButton {
            id: settingsOpen
            objectName: "pluginSettingsOpen"
            title: qsTr("Plugin settings")
            glyph: "configure"
            enabled: !manager.info.installing
            onTriggered: extras.pluginSettings.open()
        }
        ExtraText {
            visible: !!manager.update.running
            color: ui.muted
            text: [manager.update.running, manager.update.platform, manager.update.when ?
                  qsTr("Checked %1").arg(manager.update.when) : ""].filter(Boolean).join(" · ")
        }
        ExtraText {
            visible: !!text
            text: {
                const u = manager.update
                if (manager.info.installing) return manager.info.installing
                if (manager.info.looking) return qsTr("Checking update status…")
                if (!u.running) return ""
                if (!u.enabled) return qsTr("Updates are off in the System Console.")
                if (u.newer) return qsTr("Matty Plugin %1 is available.").arg(u.latest)
                return u.latest ? qsTr("Up to date") : qsTr("The server has not found a release yet.")
            }
        }
        ExtraText {
            visible: !!text
            text: manager.info.updateError || manager.update.trouble || manager.update.missing || ""
            color: Kirigami.Theme.negativeTextColor
        }
        Flow {
            Layout.fillWidth: true
            visible: !!manager.update.enabled
            enabled: !manager.info.looking && !manager.info.installing
            spacing: 6
            Button { text: qsTr("Check now"); icon.name: "view-refresh"; onClicked: extras.loadUpdate(true) }
            Button { text: qsTr("Release notes"); visible: !!manager.update.link; onClicked: client.openLink(manager.update.link) }
            Button {
                visible: !!manager.update.ready
                text: qsTr("Install")
                icon.name: "system-software-update"
                onClicked: manager.confirm("install", qsTr("Install Matty Plugin %1?").arg(manager.update.latest),
                    qsTr("This replaces the running plugin on this server with the release the server checks. Voice calls may disconnect. Users in voice on this node: %1.").arg(manager.update.inVoice || 0), manager.update.latest)
            }
        }
        StreamingBlocks {
            Layout.fillWidth: true
            onEmptied: settingsOpen.takeFocus()
        }
        Kirigami.Separator { Layout.fillWidth: true }
        Heading { text: qsTr("People") }
        TextField {
            id: query
            Layout.fillWidth: true
            placeholderText: qsTr("Name, username or email")
            onTextEdited: searchDelay.restart()
            onAccepted: { searchDelay.stop(); extras.findPeople(text) }
        }
        Timer { id: searchDelay; interval: 300; onTriggered: extras.findPeople(query.text) }
        ExtraText {
            visible: !!text
            color: ui.muted
            text: manager.info.result || (!query.text ? qsTr("Search includes deactivated accounts.") : "")
        }
        Repeater {
            model: manager.info.people
            delegate: RowButton {
                required property var modelData
                enabled: modelData.id !== client.myId
                label: [modelData.nickname, "@" + modelData.username, modelData.delete_at ? qsTr("Deactivated") : ""].filter(Boolean).join(" · ")
                actionText: enabled ? qsTr("Manage") : qsTr("You")
                onClicked: { extras.manage(modelData.id); account.open() }
            }
        }
    }

    PluginSettings { id: settings }

    ExtraSheet {
        id: account
        title: manager.user.username ? "@" + manager.user.username : qsTr("Manage account")
        preferred: 540
        error: manager.info.error || ""
        busy: !!manager.info.saving
        onClosed: { password.clear(); reveal.checked = false; signOut.checked = false }
        ExtraText { visible: !!manager.info.loading; text: qsTr("Loading account…") }
        ColumnLayout {
            Layout.fillWidth: true
            visible: !!manager.user.id
            enabled: !account.busy
            spacing: 10
            ExtraText {
                text: [manager.user.delete_at ? qsTr("Deactivated") : qsTr("Active"),
                       manager.user.auth_service || qsTr("Email and password"),
                       manager.user.mfa_active ? qsTr("Two-factor on") : qsTr("Two-factor off"),
                       manager.user.admin ? qsTr("System admin") : ""].filter(Boolean).join(" · ")
                color: ui.muted
            }
            ExtraText { text: manager.user.email || ""; visible: !!text }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Button {
                    text: manager.user.delete_at ? qsTr("Reactivate") : qsTr("Deactivate")
                    onClicked: manager.user.delete_at ?
                        manager.confirm("activate", qsTr("Reactivate account?"), qsTr("They can sign in again.")) :
                        manager.confirm("deactivate", qsTr("Deactivate account?"), qsTr("They will be signed out and unable to sign back in until reactivated."))
                }
                Button {
                    visible: !manager.user.guest && !!manager.user.roles
                    text: manager.user.admin ? qsTr("Remove admin") : qsTr("Make admin")
                    onClicked: manager.user.admin ?
                        manager.confirm("demote", qsTr("Remove admin access?"), qsTr("They lose control of this server. Their teams and other roles stay in place.")) :
                        manager.confirm("promote", qsTr("Make system admin?"), qsTr("This grants full control of all accounts, teams and settings on this server."))
                }
                Button {
                    visible: !!manager.user.mfa_active
                    text: qsTr("Turn off two-factor")
                    onClicked: manager.confirm("mfa", qsTr("Turn off two-factor?"), qsTr("The second sign-in factor will be disabled."))
                }
                Button {
                    visible: !!manager.user.local && !!manager.user.email
                    text: qsTr("Send reset email")
                    onClicked: manager.confirm("reset", qsTr("Send password reset?"), qsTr("A reset link will be sent to %1.").arg(manager.user.email))
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: !!manager.user.local
                Heading { text: qsTr("Set password") }
                RowLayout {
                    Layout.fillWidth: true
                    TextField {
                        id: password
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        echoMode: reveal.checked ? TextInput.Normal : TextInput.Password
                        placeholderText: qsTr("New password")
                        maximumLength: 72
                        inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                    }
                    ToolButton {
                        id: reveal
                        checkable: true
                        icon.name: checked ? "password-hide" : "password-show"
                        Accessible.name: qsTr("Show password")
                    }
                    Button {
                        text: qsTr("Generate")
                        onClicked: { password.text = extras.makePassword(); password.forceActiveFocus() }
                    }
                }
                CheckBox { id: signOut; text: qsTr("Also sign out all devices") }
                Button {
                    text: qsTr("Set password")
                    enabled: !!password.text
                    onClicked: manager.confirm("password", qsTr("Replace password?"),
                        signOut.checked ? qsTr("This changes the password and then signs out all devices. Personal access tokens remain valid.") :
                                          qsTr("This replaces the password and leaves existing devices signed in."))
                }
            }
            Kirigami.Separator { Layout.fillWidth: true }
            Heading { text: qsTr("Sessions") }
            ExtraText { text: qsTr("Manage personal access tokens in the System Console."); color: ui.muted }
            Repeater {
                model: manager.info.sessions
                delegate: RowButton {
                    required property var modelData
                    enabled: !modelData.pat
                    label: [modelData.device, modelData.used].filter(Boolean).join(" · ")
                    actionText: enabled ? qsTr("Sign out") : ""
                    onClicked: manager.confirm("revoke", qsTr("Sign out device?"), label, modelData.id)
                }
            }
            Button {
                text: qsTr("Sign out all devices")
                onClicked: manager.confirm("revokeAll", qsTr("Sign out all devices?"),
                    qsTr("This ends all device sessions for this account. Personal access tokens remain valid."))
            }
            Heading { text: qsTr("Teams"); visible: !!manager.info.teams?.length }
            Repeater {
                model: manager.info.teams
                delegate: RowButton {
                    required property var modelData
                    label: modelData.name
                    actionText: qsTr("Remove")
                    onClicked: manager.confirm("remove", qsTr("Remove from team?"),
                        qsTr("This removes access to %1 and its channels.").arg(modelData.name), modelData.id)
                }
            }
        }
    }

    ExtraSheet {
        id: approval
        property string action
        property string ref
        property string reason
        property string userId
        primary: action === "install" ? qsTr("Install") : qsTr("Confirm")
        canSubmit: action === "install" ? ref === manager.update.latest : userId === manager.user.id
        onSubmitted: {
            close()
            if (action === "install") extras.installUpdate(ref)
            else extras.applyAdmin(userId, action, ref, action === "password" ? password.text : "", signOut.checked)
            password.clear()
            reveal.checked = false
        }
        ExtraText { visible: approval.action !== "install"; text: "@" + (manager.user.username || ""); font.bold: true }
        ExtraText { text: approval.reason }
    }
}
