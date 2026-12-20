import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import QtQuick.Dialogs as Native
import org.kde.kirigami as K

Rectangle {
    id: setup
    color: ui.panel
    readonly property bool tv: client.bigscreen
    readonly property bool confirming: remove.visible || signOut.visible
    readonly property bool hasSessions: !client.template && client.accounts.length>0
    readonly property bool canReturn: hasSessions && client.accounts.some(a=>!a.retrying)
    readonly property bool welcome: tv && list && client.servers.length === 0
    property string stage: tv || client.servers.length ? "servers" : "edit"
    property string old: ""
    property string selected: client.defaultServer
    readonly property bool edit: stage === "edit"
    readonly property bool auth: stage === "auth"
    readonly property bool list: stage === "servers"
    readonly property bool wide: width >= 820 * ui.scale
    function reset() {
        files.close()
        ui.dismissForSwitch(remove)
        ui.dismissForSwitch(signOut)
        ui.dismissForSwitch(kind.popup)
        stage = tv || client.servers.length ? "servers" : "edit"
        old = ""
        address.clear(); nickname.clear(); voiceAddress.clear(); voicePin.clear(); advanced.checked=false; secret.clear(); user.clear(); mfa.clear()
        selected = client.defaultServer
        Qt.callLater(initialFocus)
    }
    function back() {
        if (remove.visible) { remove.reject(); return }
        if (signOut.visible) { signOut.reject(); return }
        const previous = auth ? selected : old
        client.cancel()
        reset()
        if (previous) selected = previous
    }
    function login(site) {
        if (ui.accountFor(site)) {
            client.activateServer(site)
            return
        }
        selected = site
        stage = "auth"
        secret.clear(); mfa.clear()
        Qt.callLater(initialFocus)
    }
    function submit(andConnect) {
        if (advanced.checked && !voiceAddress.text.trim()) {
            voiceAddress.forceActiveFocus()
            ui.toast(qsTr("Enter a Mumble address or switch off direct Mumble."))
            return
        }
        let site = client.saveServer(nickname.text,address.text,old,advanced.checked ? voiceAddress.text : "",advanced.checked ? voicePin.text : "")
        if (!site) return
        reset()
        if (andConnect) login(site)
    }
    function markDefault(url) {
        selected = url
        client.setDefault(url)
        Qt.callLater(initialFocus)
    }
    function signIn() {
        client.login(selected,["password","token","gitlab","wallet"][kind.currentIndex],user.text,secret.text,mfa.text)
    }
    function initialFocus() {
        if (!visible || confirming || client.retrying) return
        scroll.contentItem.contentY = 0
        if (edit) address.forceActiveFocus(Qt.TabFocusReason)
        else if (auth) (tv || kind.currentIndex !== 0 ? kind : user).forceActiveFocus(Qt.TabFocusReason)
        else if (serverList.count) {
            let at = client.servers.findIndex(s => s.url === selected)
            serverList.itemAt(Math.max(0, at))?.forceActiveFocus(Qt.TabFocusReason)
        } else mainAction.takeFocus()
        Qt.callLater(reveal)
    }
    function reveal() {
        if (!visible || !scroll.contentItem) return
        let item = ui.activeFocusItem
        for (let p = item; p; p = p.parent) {
            if (p !== form) continue
            const y = item.mapToItem(form, 0, 0).y
            const view = scroll.contentItem
            const above = Math.max(0, y - 28 * ui.scale)
            const below = Math.min(Math.max(0, form.implicitHeight - scroll.availableHeight),
                                   y + item.height + 8 * ui.scale - scroll.availableHeight)
            if (above < view.contentY) view.contentY = above
            else if (below > view.contentY) view.contentY = below
            return
        }
    }
    Connections {
        target: ui
        function onActiveFocusItemChanged() { if (setup.visible) Qt.callLater(setup.reveal) }
    }
    onVisibleChanged: if (!visible) { secret.clear(); mfa.clear() } else Qt.callLater(initialFocus)
    onStageChanged: Qt.callLater(initialFocus)
    onTvChanged: if (!tv && list && !client.servers.length) stage = "edit"
    Component.onCompleted: Qt.callLater(initialFocus)
    component Field: C.TextField {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        implicitHeight: setup.tv ? Math.round(42*ui.scale) : Math.max(32,contentHeight+10)
        font.pixelSize: Math.round((setup.tv ? 17 : 15) * ui.scale)
        Rectangle {
            anchors.fill: parent
            visible: setup.tv && parent.activeFocus
            color: "transparent"; radius: 5
            border.width: Math.ceil(2 * ui.scale); border.color: ui.accent
        }
    }
    component Toggle: C.CheckBox {
        id: toggle
        Binding { target: toggle.contentItem; property: "visible"; value: false; when: client.bigscreen }
        Binding { target: toggle.indicator; property: "visible"; value: false; when: client.bigscreen }
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.minimumHeight: setup.tv ? 38 * ui.scale : 0
        font.pixelSize: Math.round((setup.tv ? 16 : 14) * ui.scale)
        Rectangle {
            z: 10
            visible: client.bigscreen
            anchors.fill: parent
            color: ui.bg
            radius: 5 * ui.scale
            border.color: toggle.activeFocus ? ui.accent : "transparent"
            border.width: Math.ceil(2 * ui.scale)
            RowLayout {
                anchors.fill: parent
                anchors.margins: 7 * ui.scale
                spacing: 10 * ui.scale
                Rectangle {
                    Layout.preferredHeight: 20 * ui.scale
                    Layout.preferredWidth: Layout.preferredHeight
                    radius: 3 * ui.scale
                    border.color: toggle.checked ? ui.accent : ui.fg
                    border.width: Math.ceil(ui.scale)
                    color: toggle.checked ? ui.accent : "transparent"
                    K.Icon {
                        anchors.fill: parent
                        visible: toggle.checked
                        isMask: true
                        color: ui.accent.hslLightness > 0.55 ? "#15191d" : "white"
                        source: "checkmark"
                    }
                }
                C.Label {
                    text: toggle.text
                    color: ui.fg
                    opacity: toggle.enabled ? 1 : 0.55
                    font.pixelSize: Math.round(16 * ui.scale)
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    wrapMode: Text.Wrap
                }
            }
        }
    }
    RowLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width-36, (setup.wide ? 902 : 540)*ui.scale)
        height: Math.min(parent.height-40, (setup.welcome ? 380 : setup.auth ? 607 : 548)*ui.scale)
        spacing: 0
        Landscape {
            visible: setup.wide
            Layout.preferredWidth: parent.width*.414
            Layout.fillHeight: true
            Column {
                anchors { left: parent.left; top: parent.top; margins: 38*ui.scale }
                spacing: 9*ui.scale
                Image { source: "../matty.svg"; width: 65*ui.scale; height: width; sourceSize.width: 160 }
                C.Label { text: "Matty"; font.pixelSize: 44*ui.scale; font.weight: Font.Bold; color: "#fafcff" }
                C.Label { text: qsTr("Mattermost for Plasma"); font.pixelSize: 17*ui.scale; color: "#c5dafa" }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: ui.bg
            border.color: ui.line
            C.ScrollView {
                id: scroll
                anchors.fill: parent
                anchors.margins: Math.round(Math.min((setup.tv ? 25 : 42)*ui.scale,parent.width*.07))
                contentWidth: availableWidth
                contentHeight: form.implicitHeight
                clip: true
                C.ScrollBar.horizontal.policy: C.ScrollBar.AlwaysOff
                onAvailableHeightChanged: Qt.callLater(setup.reveal)
                ColumnLayout {
                    id: form
                    width: scroll.availableWidth - Math.max(0, scroll.effectiveScrollBarWidth)
                    spacing: (setup.tv ? 10 : 13)*ui.scale
                    RowLayout {
                        Layout.fillWidth: true
                        Image { visible: !setup.wide; source: "../matty.svg"; Layout.preferredHeight: 40; Layout.preferredWidth: 40 }
                        C.Label { Layout.fillWidth: true; color: ui.fg; font.pixelSize: 26*ui.scale; font.weight: Font.DemiBold
                            wrapMode: Text.Wrap
                            text: setup.auth ? qsTr("Sign in") : setup.welcome ? (client.template ? qsTr("Template defaults") : qsTr("Welcome to Matty")) : setup.list ? (client.template ? qsTr("Template defaults") : qsTr("Your servers")) :
                                 setup.old ? qsTr("Edit server") : client.template ? qsTr("Add a default server") : qsTr("Add a server") }
                        ActionIcon { visible: !setup.tv || !setup.list; glyph: "configure"; tip: qsTr("Settings"); onClicked: ui.settings() }
                    }
                    C.Label {
                        Layout.fillWidth: true
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        color: ui.muted
                        font.pixelSize: 14*ui.scale
                        text: setup.auth ? setup.selected :
                             client.template ? qsTr("Offline editor. Export these settings for your TemplateVM. No passwords or tokens are included.") :
                             setup.welcome ? qsTr("Connect to your Mattermost server or explore a local demo.") :
                             setup.list && setup.hasSessions ? qsTr("Select a server or add another. Connected servers keep receiving notifications.") :
                             setup.list ? qsTr("Choose a Mattermost server to sign in.") :
                             setup.old && ui.accountFor(setup.old) ? qsTr("Changing the server address disconnects this account and clears its saved session.") :
                             qsTr("Enter your Mattermost address. You can save it offline and sign in later.")
                    }
                    Repeater {
                        id: serverList
                        model: setup.list ? client.servers : []
                        delegate: C.ItemDelegate {
                            id: entry
                            required property var modelData
                            required property int index
                            objectName: "server" + index
                            readonly property var session: ui.accountFor(modelData.url)
                            readonly property bool nativeKeys: setup.tv && index===0 && ui.hasActivity
                            Keys.onPressed: event=>{
                                if (!nativeKeys) return
                                if (event.key===Qt.Key_Up) ui.focusActivity()
                                else if (event.key===Qt.Key_Down) tvDown.forceActiveFocus(Qt.TabFocusReason)
                                else if (event.key===Qt.Key_Right) tvRight.forceActiveFocus(Qt.TabFocusReason)
                                else if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(event.key)) click()
                                else return
                                event.accepted=true
                            }
                            readonly property Item tvUp: index ? serverList.itemAt(index-1) : settingsButton.item
                            readonly property Item tvDown: index+1 < serverList.count ? serverList.itemAt(index+1) : mainAction.item
                            readonly property Item tvRight: leave.visible ? leave : favorite
                            property bool chosen: client.defaultServer===modelData.url
                            Accessible.name: [modelData.name,modelData.url,ui.accountStatus(session)].filter(Boolean).join(" · ")
                            Layout.fillWidth: true
                            onClicked: client.template ? setup.markDefault(modelData.url) : setup.login(modelData.url)
                            Rectangle {
                                anchors.fill: parent
                                visible: setup.tv && entry.activeFocus
                                color: "transparent"; radius: 6
                                border.width: Math.ceil(2*ui.scale); border.color: ui.accent
                            }
                            contentItem: RowLayout {
                                spacing: 6
                                ColumnLayout {
                                    Layout.fillWidth: true; Layout.minimumWidth: 0
                                    C.Label { Layout.fillWidth: true; textFormat: Text.PlainText; text: entry.modelData.name; elide: Text.ElideRight; color: ui.fg; font.bold: true; font.pixelSize: 15*ui.scale }
                                    C.Label { Layout.fillWidth: true; textFormat: Text.PlainText; text: entry.modelData.url; elide: Text.ElideMiddle; color: ui.muted; font.pixelSize: 13*ui.scale }
                                    C.Label {
                                        visible: !!entry.session
                                        Layout.fillWidth: true; textFormat: Text.PlainText; elide: Text.ElideRight
                                        color: entry.session?.online ? ui.fg : ui.muted
                                        font.pixelSize: (setup.tv ? 14 : 13)*ui.scale
                                        text: ui.accountStatus(entry.session)
                                    }
                                    C.Label {
                                        visible: !!entry.modelData.mumble
                                        Layout.fillWidth: true; textFormat: Text.PlainText
                                        text: qsTr("Mumble · %1").arg(entry.modelData.mumble || "")
                                        elide: Text.ElideMiddle; color: ui.muted; font.pixelSize: 12*ui.scale
                                    }
                                }
                                Rectangle {
                                    visible: !!entry.session?.alerts
                                    implicitHeight: 20*ui.scale; implicitWidth: Math.max(implicitHeight,alerts.implicitWidth+10)
                                    radius: height/2; color: "#b42444"
                                    C.Label {
                                        id: alerts
                                        anchors.centerIn: parent; color: "white"; font.bold: true; font.pixelSize: 13*ui.scale
                                        text: entry.session?.alerts>99 ? "99+" : entry.session?.alerts || 0
                                    }
                                }
                                ActionIcon {
                                    id: leave
                                    objectName: "signOutServer"+entry.index
                                    readonly property Item tvLeft: entry
                                    readonly property Item tvRight: favorite
                                    visible: !!entry.session
                                    glyph: "system-log-out"; tip: qsTr("Sign out of this server")
                                    onClicked: {
                                        setup.selected=entry.modelData.url
                                        signOut.open()
                                    }
                                }
                                ActionIcon { id: favorite; readonly property Item tvLeft: leave.visible ? leave : entry; readonly property Item tvRight: change; glyph: entry.chosen ? "favorite-favorited" : "favorite"; selected: entry.chosen; tip: entry.chosen ? qsTr("Default server") : qsTr("Make default"); onClicked: setup.markDefault(entry.modelData.url) }
                                ActionIcon { id: change; readonly property Item tvLeft: favorite; readonly property Item tvRight: trash; glyph: "document-edit"; tip: qsTr("Edit"); onClicked: {
                                    setup.old = address.text = entry.modelData.url
                                    nickname.text = entry.modelData.name
                                    voiceAddress.text = entry.modelData.mumble || ""
                                    voicePin.text = entry.modelData.sha256 || ""
                                    advanced.checked = !!voiceAddress.text
                                    setup.stage = "edit"; address.forceActiveFocus()
                                } }
                                ActionIcon { id: trash; readonly property Item tvLeft: change; glyph: "edit-delete"; tip: qsTr("Remove"); onClicked: { setup.selected = entry.modelData.url; remove.open() } }
                            }
                        }
                    }
                    C.Label { visible: setup.edit; text: qsTr("Server address"); color: ui.fg; font.pixelSize: 14*ui.scale; Layout.topMargin: 7 }
                    Field {
                        id: address; objectName: "address"
                        Layout.fillWidth: true; visible: setup.edit
                        implicitHeight: 40*ui.scale; font.pixelSize: 15*ui.scale
                        placeholderText: "https://chat.example.org"
                        onAccepted: nickname.forceActiveFocus()
                    }
                    C.Label { visible: setup.edit; text: qsTr("Display name (optional)"); color: ui.fg; font.pixelSize: 14*ui.scale }
                    Field {
                        id: nickname; objectName: "serverName"
                        Layout.fillWidth: true; visible: setup.edit
                        implicitHeight: 40*ui.scale; font.pixelSize: 15*ui.scale
                        placeholderText: qsTr("My community")
                        maximumLength: 80
                        onAccepted: advanced.checked ? voiceAddress.forceActiveFocus() : setup.submit(false)
                    }
                    Toggle { id: advanced; objectName: "useDirectVoice"; visible: setup.edit; text: qsTr("Use direct Mumble for plugin voice channels") }
                    Field { id: voiceAddress; objectName: "voiceAddress"; visible: setup.edit && advanced.checked; Layout.fillWidth: true; placeholderText: qsTr("Mumble address, e.g. voice.example.org:64738") }
                    Field { id: voicePin; objectName: "voicePin"; visible: setup.edit && advanced.checked; Layout.fillWidth: true; placeholderText: qsTr("Server certificate SHA-256 (optional)") }
                    C.ComboBox {
                        id: kind; objectName: "loginMethod"; Layout.fillWidth: true; visible: setup.auth
                        Layout.minimumHeight: setup.tv ? 43 * ui.scale : 0
                        font.pixelSize: Math.round((setup.tv ? 17 : 14) * ui.scale)
                        readonly property bool handlesDpad: setup.tv
                        Keys.onPressed: event => {
                            if (!setup.tv || popup.visible) return
                            if (event.key === Qt.Key_Up || event.key === Qt.Key_Down)
                                nextItemInFocusChain(event.key === Qt.Key_Down).forceActiveFocus(Qt.TabFocusReason)
                            else if ([Qt.Key_Left,Qt.Key_Right,Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key)) {
                                currentIndex = (currentIndex + (event.key === Qt.Key_Left ? count - 1 : 1)) % count
                                activated(currentIndex)
                            } else return
                            event.accepted = true
                        }
                        Rectangle {
                            anchors.fill: parent
                            visible: client.bigscreen
                            color: K.Theme.backgroundColor
                            radius: 5 * ui.scale
                            border.color: kind.activeFocus ? ui.accent : K.Theme.disabledTextColor
                            border.width: kind.activeFocus ? Math.ceil(2 * ui.scale) : 1
                            RowLayout {
                                anchors.fill: parent
                                anchors.margins: 7 * ui.scale
                                K.Icon { source: "go-previous"; implicitWidth: 18 * ui.scale; implicitHeight: implicitWidth }
                                C.Label {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    text: kind.currentText
                                    horizontalAlignment: Text.AlignHCenter
                                    elide: Text.ElideRight
                                    font.pixelSize: Math.round(17 * ui.scale)
                                }
                                K.Icon { source: "go-next"; implicitWidth: 18 * ui.scale; implicitHeight: implicitWidth }
                            }
                        }
                        model: [qsTr("Password"),qsTr("Personal access token"),qsTr("GitLab single sign-on"),qsTr("Saved desktop session")]
                        onActivated: { secret.clear(); mfa.clear() }
                    }
                    Field { id: user; objectName: "username"; visible: setup.auth && kind.currentIndex===0; Layout.fillWidth: true; placeholderText: qsTr("Username or email"); onAccepted: secret.forceActiveFocus() }
                    Field { id: secret; objectName: "loginSecret"; visible: setup.auth && kind.currentIndex<2; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: kind.currentIndex===0 ? qsTr("Password") : qsTr("Access token"); onAccepted: setup.signIn() }
                    Field { id: mfa; objectName: "loginMfa"; visible: setup.auth && kind.currentIndex===0; Layout.fillWidth: true; placeholderText: qsTr("Two-factor code, if enabled"); onAccepted: setup.signIn() }
                    Toggle { visible: setup.auth; text: qsTr("Save sessions in the desktop wallet for all servers"); checked: client.settings.remember; onToggled: client.setting("remember",checked) }
                    C.Label { visible: !!client.error; color: K.Theme.negativeTextColor; Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: client.error }
                    RowLayout {
                        Layout.topMargin: 7
                        Layout.fillWidth: true
                        AdaptiveButton {
                            id: mainAction
                            objectName: "mainAction"
                            Layout.fillWidth: setup.tv
                            tvUp: setup.list && serverList.count ? serverList.itemAt(serverList.count-1) : null
                            title: setup.auth ? (client.busy ? qsTr("Signing in…") : qsTr("Sign in")) : setup.list ? qsTr("Add server") : qsTr("Save server")
                            glyph: setup.auth ? "go-next" : setup.list ? "list-add" : "document-save"
                            enabled: !client.busy && (!setup.edit || address.text.trim()!=="")
                            primary: true
                            onTriggered: {
                                if (setup.auth) setup.signIn()
                                else if (setup.list) { setup.stage="edit"; address.forceActiveFocus() }
                                else setup.submit(false)
                            }
                        }
                        AdaptiveButton { visible: setup.edit && !client.template && !setup.old; title: qsTr("Sign in…"); glyph: "go-next"; enabled: !!address.text.trim(); onTriggered: setup.submit(true) }
                        AdaptiveButton { visible: setup.auth || (setup.edit && (setup.tv || client.servers.length>0)); title: qsTr("Cancel"); onTriggered: setup.back() }
                        AdaptiveButton {
                            objectName: "backToChat"
                            visible: setup.list && setup.canReturn
                            title: qsTr("Back to chat"); glyph: "go-previous"
                            onTriggered: client.returnToServer()
                        }
                    }
                    C.Label { visible: client.template && !setup.list; color: ui.muted; text: qsTr("Changes stay in memory until export.") }
                    AdaptiveButton {
                        objectName: "demo"
                        visible: setup.list && setup.tv && !client.template && !setup.hasSessions
                        Layout.fillWidth: true
                        title: qsTr("Explore demo")
                        glyph: "view-preview"
                        onTriggered: client.demo()
                    }
                    AdaptiveButton {
                        id: settingsButton
                        objectName: "settings"
                        visible: setup.list && setup.tv
                        Layout.fillWidth: true
                        title: qsTr("Settings")
                        glyph: "configure"
                        onTriggered: ui.settings()
                    }
                    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: ui.line; Layout.topMargin: 7; visible: !setup.auth && (!setup.tv || setup.list) }
                    RowLayout {
                        visible: setup.tv && setup.list
                        Layout.fillWidth: true
                        spacing: 10*ui.scale
                        AdaptiveButton { Layout.fillWidth: true; title: qsTr("Import"); glyph: "document-import"; onTriggered: { files.fileMode=Native.FileDialog.OpenFile; files.open() } }
                        AdaptiveButton { Layout.fillWidth: true; title: qsTr("Export"); glyph: "document-export"; onTriggered: { files.fileMode=Native.FileDialog.SaveFile; files.open() } }
                    }
                    Flow {
                        visible: !setup.tv
                        Layout.fillWidth: true
                        spacing: 6
                        C.ToolButton { visible: !client.template && !setup.auth && !setup.hasSessions; text: qsTr("Explore demo"); icon.name: "view-preview"; onClicked: client.demo() }
                        C.ToolButton { visible: !setup.auth; text: qsTr("Import"); icon.name: "document-import"; onClicked: { files.fileMode=Native.FileDialog.OpenFile; files.open() } }
                        C.ToolButton { visible: !setup.auth; text: qsTr("Export"); icon.name: "document-export"; onClicked: { files.fileMode=Native.FileDialog.SaveFile; files.open() } }
                    }
                }
            }
        }
    }
    Native.FileDialog {
        id: files
        nameFilters: [qsTr("Server settings (*.json)")]
        defaultSuffix: "json"
        onAccepted: { client.configFile(selectedFile,fileMode===Native.FileDialog.SaveFile); setup.reset() }
    }
    C.Dialog {
        id: signOut
        objectName: "confirmServerSignOut"
        anchors.centerIn: parent
        width: Math.min(440*ui.scale,ui.width-44)
        modal: true; focus: true
        title: qsTr("Sign out of this server?")
        font.pixelSize: Math.round((setup.tv ? 17 : 14)*ui.scale)
        standardButtons: C.Dialog.Cancel | C.Dialog.Ok
        onOpened: {
            standardButton(C.Dialog.Ok).text=qsTr("Sign out")
            standardButton(C.Dialog.Cancel).forceActiveFocus(Qt.TabFocusReason)
        }
        onAccepted: client.signOutServer(setup.selected)
        onClosed: Qt.callLater(setup.initialFocus)
        contentItem: C.Label {
            textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
            text: qsTr("Notifications from %1 will stop. Other servers stay connected.").arg(setup.selected)
        }
    }
    C.Dialog {
        id: remove
        anchors.centerIn: parent; modal: true
        title: qsTr("Remove server?")
        standardButtons: C.Dialog.Yes|C.Dialog.Cancel
        onAccepted: { client.removeServer(setup.selected); setup.reset() }
        C.Label { textFormat: Text.PlainText; text: setup.selected; elide: Text.ElideMiddle; width: Math.min(350,ui.width-80) }
    }
}
