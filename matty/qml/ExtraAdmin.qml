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
    readonly property string found: JSON.stringify(info.people)
    function show(uid) {
        if (!uid) dashboard.open()
        else if (client.bigscreen) tvAccount.inspect([extras.state.user, tvAccount.known].find(u => u?.id === uid))
        else account.open()
    }
    function confirm(action, title, explanation, ref = "", verb = "") {
        approval.action = action
        approval.userId = user.id || ""
        approval.ref = ref
        approval.title = title
        approval.reason = explanation
        approval.verb = verb
        approval.open()
    }
    // About the account that is open. [what] names the device or team that [ref] stands for.
    function ask(action, ref = "", what = "") {
        const words = ({
            activate: [qsTr("Reactivate account?"), qsTr("They can sign in again."), qsTr("Reactivate")],
            deactivate: [qsTr("Deactivate account?"), qsTr("They will be signed out and unable to sign back in until reactivated."), qsTr("Deactivate")],
            demote: [qsTr("Remove admin access?"), qsTr("They lose control of this server. Their teams and other roles stay in place."), qsTr("Remove admin")],
            promote: [qsTr("Make system admin?"), qsTr("This grants full control of all accounts, teams and settings on this server."), qsTr("Make admin")],
            mfa: [qsTr("Turn off two-factor?"), qsTr("The second sign-in factor will be disabled."), qsTr("Turn off")],
            reset: [qsTr("Send password reset?"), qsTr("A reset link will be sent to %1.").arg(user.email), qsTr("Send")],
            password: [qsTr("Replace password?"), form.signOut.checked ?
                qsTr("This changes the password and then signs out all devices. Personal access tokens remain valid.") :
                qsTr("This replaces the password and leaves existing devices signed in."), qsTr("Set password")],
            revoke: [qsTr("Sign out device?"), what, qsTr("Sign out")],
            revokeAll: [qsTr("Sign out all devices?"), qsTr("This ends all device sessions for this account. Personal access tokens remain valid."), qsTr("Sign out all")],
            remove: [qsTr("Remove from team?"), qsTr("This removes access to %1 and its channels.").arg(what), qsTr("Remove")]
        })[action]
        confirm(action, words[0], words[1], ref, words[2])
    }
    // A change makes the rows of the people found anew. The remote stays with whoever it was on.
    property string at: ""
    onFoundChanged: Qt.callLater(back)
    function back() {
        if (!client.bigscreen || !dashboard.activeFocus || ui.activeFocusItem?.activeFocusOnTab) return
        const row = person() ?? query
        row.forceActiveFocus(Qt.TabFocusReason)
    }
    function person() {
        for (let i = 0; i < rows.count; i++)
            if (rows.itemAt(i)?.modelData.id === at && rows.itemAt(i).enabled) return rows.itemAt(i)
        return null
    }
    // clear() would leave a password to Ctrl+Z.
    function wipe(field) {
        field.text = " "
        field.text = ""
    }
    // Where the new password is typed.
    readonly property var form: tvAccount.visible ? tvAccount : account

    Connections {
        target: extras
        function onCloseViews() {
            searchDelay.stop()
            query.clear()
            manager.wipe(password)
            settings.dismiss()
            streams.dismissAll()
            for (const popup of [dashboard, account, tvAccount, approval]) ui.dismissForSwitch(popup)
        }
        function onActionDone(action) {
            manager.wipe(password)
            // There something else can be typed while an earlier change is under way.
            if (action === "password") tvAccount.forget()
        }
    }

    component Heading: ExtraText {
        Layout.topMargin: 4
        font.pixelSize: Math.round((client.bigscreen ? 20 : 16) * ui.scale)
        font.weight: Font.DemiBold
    }
    component RowButton: ItemDelegate {
        id: item
        // Without it neither Tab nor a remote ever gets here.
        focusPolicy: Qt.StrongFocus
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
        casual: true
        page: true
        glyph: "security-high"
        title: qsTr("Server admin")
        whereabouts: manager.person
        onClosed: manager.at = ""
        preferred: 560
        Heading { text: qsTr("Matty Plugin") }
        AdaptiveButton {
            id: settingsOpen
            objectName: "pluginSettingsOpen"
            Layout.fillWidth: client.bigscreen
            title: qsTr("Plugin settings")
            glyph: "configure"
            enabled: !manager.info.installing
            onTriggered: extras.pluginSettings.open()
        }
        AdaptiveButton {
            objectName: "streamPeopleOpen"
            Layout.fillWidth: client.bigscreen
            title: qsTr("Streams and bearer tokens")
            glyph: "document-share"
            visible: extras.streamPeople.people.length > 0
            onTriggered: streams.start()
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
            PanelButton { mediaAction: true; slim: true; text: qsTr("Check now"); icon.name: "view-refresh"; onClicked: extras.loadUpdate(true) }
            PanelButton { mediaAction: true; slim: true; text: qsTr("Release notes"); visible: !!manager.update.link; onClicked: client.openLink(manager.update.link) }
            PanelButton {
                mediaAction: true; slim: true
                visible: !!manager.update.ready
                text: qsTr("Install")
                icon.name: "system-software-update"
                onClicked: manager.confirm("install", qsTr("Install Matty Plugin %1?").arg(manager.update.latest),
                    qsTr("This replaces the running plugin on this server with the release the server checks. Voice calls may disconnect. Users in voice on this node: %1.").arg(manager.update.inVoice || 0), manager.update.latest, qsTr("Install"))
            }
        }
        StreamingBlocks {
            Layout.fillWidth: true
            onEmptied: settingsOpen.takeFocus()
        }
        Kirigami.Separator { Layout.fillWidth: true }
        Heading { text: qsTr("People") }
        EntryField {
            id: query
            objectName: "adminQuery"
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
            id: rows
            model: JSON.parse(manager.found)
            delegate: client.bigscreen ? tvFound : desktopFound
        }
        Component {
            id: desktopFound
            RowButton {
                required property var modelData
                enabled: modelData.id !== client.myId
                label: [modelData.nickname, "@" + modelData.username, modelData.delete_at ? qsTr("Deactivated") : ""].filter(Boolean).join(" · ")
                actionText: enabled ? qsTr("Manage") : qsTr("You")
                onClicked: { extras.manage(modelData.id); account.open() }
            }
        }
        Component {
            id: tvFound
            TvRow {
                required property var modelData
                objectName: "tvFound-" + modelData.username
                enabled: modelData.id !== client.myId
                glyph: "user"
                text: ui.fullname(modelData) || modelData.username
                about: ["@" + modelData.username, enabled ? "" : qsTr("You"), modelData.delete_at ? qsTr("Deactivated") : ""].filter(Boolean).join("  ·  ")
                verb: qsTr("Manage")
                onActiveFocusChanged: if (activeFocus) manager.at = modelData.id
                // A new one has the focus before it has its place.
                onYChanged: if (activeFocus) dashboard.reveal(this)
                onClicked: { extras.manage(modelData.id); tvAccount.inspect(modelData) }
            }
        }
    }

    PluginSettings { id: settings }
    StreamPeople { id: streams }

    ExtraSheet {
        id: account
        objectName: "adminAccount"
        readonly property alias password: password
        readonly property alias signOut: signOut
        title: manager.user.username ? "@" + manager.user.username : qsTr("Manage account")
        preferred: 540
        error: manager.info.error || manager.info.sessionsError || manager.info.teamsError || ""
        busy: !!manager.info.saving
        onClosed: { manager.wipe(password); reveal.checked = false; signOut.checked = false }
        ExtraText { visible: !!manager.info.loading; text: qsTr("Loading account…") }
        ColumnLayout {
            Layout.fillWidth: true
            visible: !!manager.user.id
            enabled: !account.busy && !manager.info.refreshing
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
                    onClicked: manager.ask(manager.user.delete_at ? "activate" : "deactivate")
                }
                Button {
                    visible: !manager.user.guest && !!manager.user.roles
                    text: manager.user.admin ? qsTr("Remove admin") : qsTr("Make admin")
                    onClicked: manager.ask(manager.user.admin ? "demote" : "promote")
                }
                Button {
                    visible: !!manager.user.mfa_active
                    text: qsTr("Turn off two-factor")
                    onClicked: manager.ask("mfa")
                }
                Button {
                    visible: !!manager.user.local && !!manager.user.email
                    text: qsTr("Send reset email")
                    onClicked: manager.ask("reset")
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: !!manager.user.local
                Heading { text: qsTr("Set password") }
                RowLayout {
                    Layout.fillWidth: true
                    EntryField {
                        id: password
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
                    onClicked: manager.ask("password")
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
                    onClicked: manager.ask("revoke", modelData.id, label)
                }
            }
            Button {
                text: qsTr("Sign out all devices")
                onClicked: manager.ask("revokeAll")
            }
            Heading { text: qsTr("Teams"); visible: !!manager.info.teams?.length }
            Repeater {
                model: manager.info.teams
                delegate: RowButton {
                    required property var modelData
                    label: modelData.name
                    actionText: qsTr("Remove")
                    onClicked: manager.ask("remove", modelData.id, modelData.name)
                }
            }
        }
    }

    TvAccount {
        id: tvAccount
        manager: manager
        onClosed: Qt.callLater(manager.back)
    }

    ExtraSheet {
        id: approval
        objectName: "adminApproval"
        property string action
        property string verb
        property string ref
        property string reason
        property string userId
        primary: verb
        canSubmit: action === "install" ? ref === manager.update.latest : userId === manager.user.id
        onSubmitted: {
            close()
            if (action === "install") extras.installUpdate(ref)
            else {
                extras.applyAdmin(userId, action, ref, action === "password" ? manager.form.password.text : "", manager.form.signOut.checked)
                // Not before that has taken away what was said about the change before.
                tvAccount.asked = tvAccount.section
            }
            manager.wipe(password)
            reveal.checked = false
        }
        ExtraText { visible: approval.action !== "install"; text: "@" + (manager.user.username || ""); font.bold: true }
        ExtraText { text: approval.reason }
    }
}
