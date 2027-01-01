pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import QtQuick.Templates as T

// Somebody's account on a television, as a system admin changes it. Like Settings it fills the
// screen: the pages are on the left, and what can be done stands beside them in wide rows.
C.Dialog {
    id: page
    objectName: "tvAccount"
    // ExtraAdmin.qml, which reads the account and asks before anything is done to it.
    required property var manager
    readonly property var info: manager.info
    readonly property var user: manager.user
    readonly property bool ready: !!user.id
    readonly property bool inside: ready && holds(sheet, ui.activeFocusItem)
    // Whoever opened this knew the name before the server says the rest.
    property var known: ({})
    readonly property var person: ready ? user : known
    // Not to be left before it is known what became of a change.
    readonly property bool saving: !!info.saving
    readonly property bool busy: saving || !!info.refreshing
    // A refused change is told where it was asked for, and not beside the other pages.
    readonly property string failure: !ready || section === asked ? refusal : ""
    property string asked: ""
    readonly property string refusal: info.error || ""
    onRefusalChanged: Qt.callLater(tell)
    property string deed: ""
    // Every change of the account's state sends all of it again. Rows are only made anew when
    // theirs is different, or each of them would take the remote's focus away.
    readonly property string deviceRows: JSON.stringify(info.sessions ?? null)
    readonly property string teamRows: JSON.stringify(info.teams ?? null)
    readonly property var devices: JSON.parse(deviceRows)
    readonly property var teams: JSON.parse(teamRows)
    readonly property bool locked: busy && deed === "password"
    readonly property int signedIn: (devices || []).filter(d => !d.pat).length
    readonly property alias password: secret
    readonly property alias signOut: everywhere
    property string section: "account"
    // The remote's row on the page beside, for when that row goes, and the device or team it is about.
    property int spot: 0
    property string held: ""
    property bool fresh: false
    property double clock: 0
    readonly property real u: ui.scale
    readonly property real edge: Math.min(ui.tvSafe, ui.height*.056)
    readonly property color danger: ui.dark ? "#ff96ac" : "#b82448"
    readonly property var order: ["account", "password", "devices", "teams"]
    readonly property var titles: ({account: qsTr("Account"), password: qsTr("Password"),
                                    devices: qsTr("Devices"), teams: qsTr("Teams")})

    function inspect(somebody) {
        known = somebody || {}
        section = "account"
        asked = ""
        spot = 0
        held = ""
        fresh = true
        clock = Date.now()
        open()
    }
    function forget() {
        manager.wipe(secret)
        shown.checked = false
        Qt.callLater(settle)
    }
    function ask(action, ref="", what="") {
        if (busy) return
        deed = action
        manager.ask(action, ref, what)
    }
    function holds(area, item) {
        while (item && item !== area) item = item.parent
        return !!item
    }
    function choose(name) {
        section = name
        spot = 0
        held = ""
        sheet.contentY = 0
        tabs.itemAt(page.order.indexOf(name)).forceActiveFocus(Qt.TabFocusReason)
    }
    // The page beside, or one row of it. False where it has none.
    function visit(index=0) {
        const rows = keys.controls(body)
        rows[Math.min(index, rows.length - 1)]?.forceActiveFocus(Qt.TabFocusReason)
        return rows.length > 0
    }
    function take(event) {
        const from = ui.activeFocusItem, key = event.key
        if ([Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space].includes(key)) {
            if (!event.isAutoRepeat) from.click()
        } else if ([Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right].includes(key)) step(key)
        else return
        event.accepted = true
    }
    function step(key) {
        const next = keys.neighbour(ui.activeFocusItem, key)
        if (next && holds(sheet, next)) next.forceActiveFocus(Qt.TabFocusReason)
        else if (key === Qt.Key_Left && ready) choose(section)
        else if (key === Qt.Key_Up) dismiss.takeFocus()
        else if (key === Qt.Key_Down) sheet.contentY = Math.max(0, sheet.contentHeight - sheet.height)
    }
    // A refusal is no less important when the remote has moved on to another section.
    function say(message) {
        news.text = message
        news.Accessible.announce(message)
        quiet.restart()
    }
    function tell() {
        if (opened && ready && refusal && !failure) say(titles[asked] + ": " + refusal)
    }
    // Once the account is there the remote goes to its first page. A row that is made anew takes
    // it back, and one that went leaves it to the one that took its place.
    function settle() {
        if (!opened || !activeFocus) return
        const at = ui.activeFocusItem, rows = keys.controls(body)
        if (fresh && (ready || failure)) {
            fresh = false
            if (ready) choose("account")
            else visit()
        } else if (at !== dismiss.item && !(ready && holds(pages, at)) && !rows.includes(at)) {
            const same = rows.findIndex(row => held && row.modelData?.id === held)
            // Not to the one that would turn the account off, though.
            const next = same < 0 && spot && rows[spot]?.dangerous ? spot - 1 : same < 0 ? spot : same
            if (!visit(next)) ready ? choose(section) : dismiss.takeFocus()
        } else reveal()
    }
    function reveal() {
        const item = ui.activeFocusItem
        if (!opened || !holds(sheet, item)) return
        const y = item.mapToItem(body, 0, 0).y, margin = 10*u
        const top = item === keys.controls(body)[0] ? 0 : y - margin
        const last = Math.max(0, sheet.contentHeight - sheet.height)
        sheet.contentY = Math.max(0, Math.min(last, top, Math.max(sheet.contentY, y + item.height + margin - sheet.height)))
    }

    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: ui.width
    height: ui.height
    padding: edge
    header: null
    footer: null
    modal: true
    focus: true
    // For when nothing in here has the focus.
    closePolicy: inside || saving ? C.Popup.NoAutoClose : C.Popup.CloseOnEscape
    enter: Transition {}
    exit: Transition {}
    background: Rectangle { color: ui.bg }
    // KDE's style keeps dialogs away from the edges of the window.
    Binding { target: page; property: "margins"; value: 0 }
    onOpened: {
        dismiss.takeFocus()
        settle()
    }
    onClosed: {
        forget()
        everywhere.checked = false
        news.text = ""
    }
    onActiveFocusChanged: if (activeFocus) Qt.callLater(settle)
    onFailureChanged: if (opened && failure) problem.Accessible.announce(failure)
    Connections {
        target: extras
        function onAdminChanged() { Qt.callLater(page.settle) }
        // The window's own notices are behind this page.
        function onNotice(message) { if (page.visible) page.say(message) }
    }
    Timer { id: quiet; interval: 6000; onTriggered: news.text = "" }
    Connections {
        target: ui
        enabled: page.visible
        function onActiveFocusItemChanged() {
            const at = keys.controls(body).indexOf(ui.activeFocusItem)
            if (at < 0) return
            page.spot = at
            page.held = ui.activeFocusItem.modelData?.id ?? ""
            Qt.callLater(page.reveal)
        }
    }
    Timer { interval: 30000; repeat: true; running: page.visible; onTriggered: page.clock = Date.now() }
    FormKeys { id: keys; area: body }

    component Words: C.Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        textFormat: Text.PlainText
        color: ui.fg
        elide: Text.ElideRight
        font.pixelSize: Math.round(17*page.u)
    }
    component Quiet: Words {
        color: ui.muted
        font.pixelSize: Math.round(15*page.u)
    }
    component Heading: Words {
        font.pixelSize: Math.round(23*page.u)
        font.weight: Font.Bold
        Layout.bottomMargin: 4*page.u
    }
    component Page: ColumnLayout {
        required property string name
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        visible: page.ready && page.section === name
        spacing: 8*page.u
    }
    component Act: TvRow {
        nativeKeys: true
        Keys.onPressed: event => page.take(event)
    }
    component Switch: AdaptiveCheckBox {
        id: option
        readonly property bool nativeKeys: true
        Keys.onPressed: event => page.take(event)
        onToggled: ui.playCue(checked ? "on" : "off")
    }
    component Waiting: Item {
        Layout.fillWidth: true
        implicitHeight: 170*page.u
        SpinningMark {
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom }
            width: 56*page.u
            height: width
        }
    }
    // In place of a list that is on its way, or did not arrive.
    component Unread: ColumnLayout {
        id: unread
        property string text
        property string problem
        Layout.fillWidth: true
        spacing: 8*page.u
        Waiting { visible: !unread.problem }
        Quiet { visible: !!unread.problem; text: unread.text }
        Act {
            objectName: "tvAccountReadAgain"
            visible: !!unread.problem
            glyph: "view-refresh"
            text: qsTr("Try again")
            about: unread.problem
            onClicked: extras.readAgain()
        }
    }
    // What is so about the account. Nothing to select.
    component Fact: RowLayout {
        id: fact
        property string glyph
        property string text
        property color ink: ui.muted
        visible: page.ready && !!text
        spacing: 11*page.u
        MediaGlyph {
            tv: true
            glyph: fact.glyph
            ink: fact.ink
            Layout.preferredWidth: 20*page.u
            Layout.preferredHeight: Layout.preferredWidth
        }
        Quiet { text: fact.text; color: fact.ink }
    }

    contentItem: ColumnLayout {
        spacing: 16*page.u
        // From a row, Back leads to the sections first. A long press goes no further than that.
        Keys.onShortcutOverride: event => { if (event.key === Qt.Key_Escape) event.accepted = true }
        Keys.onEscapePressed: event => {
            if (event.isAutoRepeat) return
            if (page.inside) page.choose(page.section)
            else if (!page.saving) page.close()
        }
        RowLayout {
            spacing: 16*page.u
            Avatar {
                user: page.person
                presence: false
                size: Math.round(66*page.u)
            }
            ColumnLayout {
                spacing: 0
                Quiet { text: [qsTr("Manage account"), ui.serverName].filter(Boolean).join("  ·  ") }
                Words {
                    objectName: "tvAccountName"
                    text: page.person.id ? ui.fullname(page.person) : ""
                    font.pixelSize: Math.round(28*page.u)
                    font.weight: Font.DemiBold
                }
                Quiet {
                    text: [page.person.username ? "@" + page.person.username : "", page.user.email || ""].filter(Boolean).join("  ·  ")
                }
            }
            SpinningMark {
                visible: page.busy
                Layout.preferredWidth: 34*page.u
                Layout.preferredHeight: Layout.preferredWidth
            }
            AdaptiveButton {
                id: dismiss
                objectName: "tvAccountClose"
                Layout.alignment: Qt.AlignTop
                title: qsTr("Close")
                glyph: "dialog-close"
                tvUp: item
                tvRight: item
                tvLeft: page.ready && tabs.count ? tabs.itemAt(page.order.indexOf(page.section)) : item
                tvDown: page.ready ? tvLeft : retry.visible ? retry : item
                onTriggered: if (!page.saving) page.close()
            }
        }
        RowLayout {
            spacing: 30*page.u
            ColumnLayout {
                id: pages
                Layout.fillHeight: true
                Layout.fillWidth: false
                Layout.preferredWidth: Math.min(270*page.u, ui.width*.3)
                Layout.minimumWidth: 0
                spacing: 4*page.u
                visible: page.ready
                Repeater {
                    id: tabs
                    model: page.order
                    delegate: T.Button {
                        id: tab
                        required property string modelData
                        readonly property bool nativeKeys: true
                        readonly property bool chosen: page.section === modelData
                        readonly property color ink: activeFocus ? (ui.onDark(ui.accent) ? "white" : "#111723") : chosen ? ui.accent : ui.fg
                        // Once it is known. A page that shows how many saves a look inside.
                        readonly property string count: modelData === "devices" && page.devices ? page.signedIn
                                                      : modelData === "teams" && page.teams ? page.teams.length : ""
                        objectName: "tvAccount-" + modelData
                        text: page.titles[modelData]
                        visible: modelData !== "password" || !!page.user.local
                        Layout.fillWidth: true
                        Layout.preferredHeight: 48*page.u
                        leftPadding: 13*page.u
                        rightPadding: leftPadding
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.name: [text, count].filter(Boolean).join(", ")
                        onClicked: {
                            page.choose(modelData)
                            page.visit()
                        }
                        Keys.onPressed: event => {
                            if ([Qt.Key_Up, Qt.Key_Down].includes(event.key)) {
                                const all = page.order.filter(m => m !== "password" || page.user.local)
                                const next = all[all.indexOf(modelData) + (event.key === Qt.Key_Up ? -1 : 1)]
                                if (next) page.choose(next)
                                else if (event.key === Qt.Key_Up) dismiss.takeFocus()
                            } else if ([Qt.Key_Right, Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space].includes(event.key)) {
                                if (!event.isAutoRepeat) page.visit()
                            } else return
                            event.accepted = true
                        }
                        background: Rectangle {
                            radius: 9*page.u
                            color: tab.activeFocus ? ui.accent : tab.chosen ? ui.tint : tab.hovered ? ui.panel : "transparent"
                            border.color: tab.activeFocus ? ui.fg : "transparent"
                            border.width: Math.ceil(2*page.u)
                        }
                        contentItem: RowLayout {
                            spacing: 12*page.u
                            MediaGlyph {
                                tv: true
                                glyph: ({account: "user", password: "dialog-password", devices: "video-display", teams: "group"})[tab.modelData]
                                ink: tab.ink
                                Layout.preferredWidth: 24*page.u
                                Layout.preferredHeight: Layout.preferredWidth
                            }
                            Words { text: tab.text; color: tab.ink; font.weight: tab.chosen ? Font.DemiBold : Font.Normal }
                            Words { Layout.fillWidth: false; text: tab.count; color: tab.activeFocus ? tab.ink : ui.muted }
                        }
                    }
                }
                Item { Layout.fillHeight: true }
                Fact {
                    objectName: "tvAccountState"
                    glyph: page.user.delete_at ? "action-unavailable" : "checkmark"
                    text: page.user.delete_at ? qsTr("Deactivated") : qsTr("Active")
                    ink: page.user.delete_at ? page.danger : ui.dark ? "#3fc48c" : "#127a52"
                }
                Fact { glyph: "security-high"; text: page.user.admin ? qsTr("System admin") : page.user.guest ? qsTr("Guest") : "" }
                Fact { glyph: "dialog-password"; text: page.user.signIn || "" }
                Fact { glyph: "security-medium"; text: page.user.mfa_active ? qsTr("Two-factor on") : qsTr("Two-factor off") }
            }
            ColumnLayout {
                spacing: 10*page.u
                Flickable {
                    id: sheet
                    objectName: "tvAccountPage"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumWidth: 0
                    clip: true
                    contentWidth: width
                    contentHeight: body.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    onHeightChanged: Qt.callLater(page.reveal)
                    onContentHeightChanged: Qt.callLater(page.reveal)
                    WheelScroll { view: sheet }

                    ColumnLayout {
                        id: body
                        width: sheet.width
                        spacing: 0
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: !page.ready
                            spacing: 14*page.u
                            Waiting { visible: !!page.info.loading }
                            Act {
                                id: retry
                                objectName: "tvAccountRetry"
                                visible: !!page.failure
                                glyph: "view-refresh"
                                text: qsTr("Try again")
                                onClicked: {
                                    page.fresh = true
                                    extras.manage(page.person.id)
                                }
                            }
                        }
                        Page {
                            name: "account"
                            Heading { text: page.titles.account }
                            Act {
                                objectName: "tvAccountAdmin"
                                visible: !page.user.guest && !!page.user.roles
                                glyph: "security-high"
                                text: page.user.admin ? qsTr("Remove system admin") : qsTr("Make system admin")
                                about: page.user.admin ? qsTr("They keep their account, their teams and other roles")
                                                       : qsTr("Full control of every account, team and setting on this server")
                                verb: page.user.admin ? qsTr("Remove") : qsTr("Make admin")
                                onClicked: page.ask(page.user.admin ? "demote" : "promote")
                            }
                            Act {
                                objectName: "tvAccountFactor"
                                visible: !!page.user.mfa_active
                                glyph: "unlock"
                                text: qsTr("Turn off two-factor")
                                about: qsTr("For somebody who lost the device with their codes")
                                verb: qsTr("Turn off")
                                onClicked: page.ask("mfa")
                            }
                            Act {
                                objectName: "tvAccountActive"
                                readonly property bool off: !!page.user.delete_at
                                dangerous: !off
                                glyph: off ? "checkmark" : "action-unavailable"
                                text: off ? qsTr("Reactivate account") : qsTr("Deactivate account")
                                about: off ? qsTr("They can sign in again") : qsTr("Signs them out everywhere. You can reactivate it later.")
                                verb: off ? qsTr("Reactivate") : qsTr("Deactivate")
                                onClicked: page.ask(off ? "activate" : "deactivate")
                            }
                        }
                        Page {
                            name: "password"
                            Heading { text: page.titles.password }
                            Act {
                                objectName: "tvAccountReset"
                                visible: !!page.user.email
                                glyph: "internet-mail"
                                text: qsTr("Send reset email")
                                about: qsTr("A link for a new password goes to %1").arg(page.user.email || "")
                                verb: qsTr("Send")
                                onClicked: page.ask("reset")
                            }
                            C.TextField {
                                id: secret
                                objectName: "tvAccountPassword"
                                RemoteEntry { field: secret }
                                readonly property Item tvUp: page.holds(sheet, keys.neighbour(secret, Qt.Key_Up)) ? null : dismiss.item
                                // The keyboard on the screen shows what is typed as well.
                                readonly property bool legible: shown.checked
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                Layout.preferredHeight: 54*page.u
                                leftPadding: 16*page.u
                                rightPadding: type.width + 2*leftPadding
                                verticalAlignment: TextInput.AlignVCenter
                                color: ui.fg
                                font.pixelSize: Math.round(20*page.u)
                                font.family: shown.checked && text ? "monospace" : Qt.application.font.family
                                placeholderText: qsTr("New password")
                                placeholderTextColor: ui.muted
                                maximumLength: 72
                                // The one that is being set is the one to read.
                                readOnly: page.locked
                                echoMode: shown.checked ? TextInput.Normal : TextInput.Password
                                inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                                Accessible.name: placeholderText
                                background: Rectangle {
                                    radius: 11*page.u
                                    color: ui.panel
                                    border.color: secret.activeFocus ? ui.accent : ui.line
                                    border.width: secret.activeFocus ? Math.ceil(2*page.u) : 1
                                }
                                // OK can arrive as Enter, which opens the keyboard only while nothing is typed.
                                onAccepted: ui.controller === "Keyboard" ? change.forceActiveFocus(Qt.TabFocusReason) : client.tvKeyboard(secret)
                                Keys.onLeftPressed: event => {
                                    if (cursorPosition > 0 || selectedText) event.accepted = false
                                    else page.choose(page.section)
                                }
                                TvHint {
                                    id: type
                                    visible: secret.activeFocus
                                    anchors { right: parent.right; rightMargin: secret.leftPadding; verticalCenter: parent.verticalCenter }
                                    button: qsTr("OK")
                                    action: qsTr("Type")
                                }
                            }
                            RowLayout {
                                spacing: 8*page.u
                                uniformCellSizes: true
                                Act {
                                    objectName: "tvAccountGenerate"
                                    glyph: "view-refresh"
                                    text: qsTr("Generate and show")
                                    // Nobody could pass on one that was never on screen.
                                    onClicked: {
                                        if (page.locked) return
                                        secret.text = extras.makePassword()
                                        shown.checked = true
                                    }
                                }
                                Switch { id: shown; objectName: "tvAccountShow"; text: qsTr("Show password") }
                            }
                            Switch { id: everywhere; objectName: "tvAccountEverywhere"; text: qsTr("Also sign out all devices") }
                            Act {
                                id: change
                                objectName: "tvAccountSet"
                                enabled: !!secret.text
                                leading: true
                                glyph: "checkmark"
                                text: qsTr("Set password")
                                about: qsTr("Note it down first. It isn't shown again.")
                                verb: qsTr("Set")
                                onClicked: page.ask("password")
                            }
                        }
                        Page {
                            name: "devices"
                            Heading { text: page.titles.devices }
                            Act {
                                objectName: "tvAccountSignOut"
                                visible: !page.devices || page.signedIn > 0
                                glyph: "system-log-out"
                                text: qsTr("Sign out all devices")
                                about: qsTr("Personal access tokens stay valid")
                                verb: qsTr("Sign out")
                                onClicked: page.ask("revokeAll")
                            }
                            Repeater {
                                model: page.devices
                                delegate: Act {
                                    required property var modelData
                                    required property int index
                                    objectName: "tvAccountDevice" + index
                                    glyph: modelData.pat ? "dialog-password" : modelData.phone ? "smartphone" : "video-display"
                                    text: modelData.device
                                    about: [modelData.at ? qsTr("Last active %1").arg(extras.lastOnline(modelData.at, page.clock)) : "",
                                            modelData.pat ? qsTr("Managed in the System Console") : ""].filter(Boolean).join("  ·  ")
                                    verb: modelData.pat ? "" : qsTr("Sign out")
                                    onClicked: if (!modelData.pat) page.ask("revoke", modelData.id, [text, about].filter(Boolean).join("  ·  "))
                                }
                            }
                            Unread {
                                objectName: "tvAccountDevicesUnread"
                                visible: !page.devices
                                text: qsTr("The devices could not be read.")
                                problem: page.info.sessionsError || ""
                            }
                            Quiet {
                                visible: !!page.devices && !page.devices.length
                                text: qsTr("Not signed in anywhere.")
                            }
                        }
                        Page {
                            name: "teams"
                            Heading { text: page.titles.teams }
                            Repeater {
                                model: page.teams
                                delegate: Act {
                                    required property var modelData
                                    required property int index
                                    objectName: "tvAccountTeam" + index
                                    glyph: "group"
                                    text: modelData.name
                                    verb: qsTr("Remove")
                                    onClicked: page.ask("remove", modelData.id, modelData.name)
                                }
                            }
                            Unread {
                                objectName: "tvAccountTeamsUnread"
                                visible: !page.teams
                                text: qsTr("The teams could not be read.")
                                problem: page.info.teamsError || ""
                            }
                            Quiet {
                                visible: !!page.teams && !page.teams.length
                                text: qsTr("In no team.")
                            }
                        }
                    }
                }
                Rectangle {
                    id: problem
                    objectName: "tvAccountProblem"
                    visible: !!page.failure
                    Layout.fillWidth: true
                    implicitHeight: reason.implicitHeight + 20*page.u
                    radius: 11*page.u
                    color: Qt.alpha(page.danger, .14)
                    border.color: Qt.alpha(page.danger, .5)
                    Words {
                        id: reason
                        anchors { left: parent.left; right: parent.right; margins: 16*page.u; verticalCenter: parent.verticalCenter }
                        text: page.failure
                        color: page.danger
                        wrapMode: Text.Wrap
                        maximumLineCount: 3
                    }
                }
            }
        }
        RowLayout {
            spacing: 12*page.u
            TvHint { button: "← ↑ ↓ →"; action: qsTr("Move") }
            TvHint { button: qsTr("OK"); action: qsTr("Select") }
            Item { Layout.fillWidth: true }
            Rectangle {
                visible: !!news.text
                Layout.minimumWidth: 0
                Layout.preferredWidth: news.implicitWidth + 28*page.u
                Layout.topMargin: -8*page.u
                Layout.bottomMargin: Layout.topMargin
                implicitHeight: news.implicitHeight + 16*page.u
                radius: 9*page.u
                color: ui.fg
                Words {
                    id: news
                    objectName: "tvAccountNews"
                    anchors { left: parent.left; right: parent.right; margins: 14*page.u; verticalCenter: parent.verticalCenter }
                    color: ui.bg
                }
            }
            Item { Layout.fillWidth: true }
            TvHint { visible: page.inside || !page.saving; button: qsTr("Back"); action: page.inside ? qsTr("Sections") : qsTr("Close") }
        }
    }
}
