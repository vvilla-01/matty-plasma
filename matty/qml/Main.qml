import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import QtQuick.Window
import org.kde.kirigami as K

C.ApplicationWindow {
    id: ui
    objectName: "mainWindow"
    title: client.template ? qsTr("Matty • Template settings") : client.signedIn
           ? [client.channel.display_name,ui.serverName,"Matty"].filter(Boolean).join(" — ") : "Matty"
    width: Math.min(1250, Screen.width * 0.94)
    height: Math.min(830, Screen.height * 0.92)
    minimumWidth: 560
    minimumHeight: 450
    visibility: client.bigscreen ? Window.FullScreen : Window.Windowed
    property bool canHide: false
    component CallButton: C.ToolButton {
        font.pixelSize: Math.round((client.bigscreen ? 15 : 13)*ui.scale)
        Layout.minimumHeight: client.bigscreen ? 34*ui.scale : implicitHeight
    }
    onClosing: event => { if (canHide) { event.accepted = false; hide() } }
    readonly property real scale: client.bigscreen ? Math.max(1.25, Math.min(3.75, width / 1024, height / 570)) : 1
    readonly property string theme: client.settings.theme
    readonly property bool dark: theme === "OLED" || theme === "Dim" || (theme === "System" && K.Theme.backgroundColor.hslLightness < .5)
    readonly property color bg: theme === "OLED" ? "#000000" : theme === "Dim" ? "#191d24" : theme === "Light" ? "#ffffff" : K.Theme.backgroundColor
    readonly property color panel: dark ? Qt.lighter(bg,1.12) : Qt.darker(bg,1.028)
    readonly property color subtle: dark ? (theme === "OLED" ? "#15161b" : Qt.lighter(bg,1.26)) : Qt.darker(bg,1.065)
    readonly property color fg: theme === "System" ? K.Theme.textColor : dark ? "#f1f3f8" : "#1d2735"
    readonly property color muted: dark ? "#a4afbd" : "#5c6978"
    readonly property color accent: client.settings.accent === "Red" ? (dark ? "#ff8588" : "#bf3541") :
        client.settings.accent === "Blue" ? (dark ? "#77baff" : "#1666c7") : K.Theme.highlightColor
    readonly property color tint: Qt.alpha(accent,dark ? .22 : .15)
    readonly property color line: Qt.alpha(fg,.12)
    readonly property color rail: dark ? Qt.darker(bg,1.28) : "#e5eaf0"
    color: bg
    property bool showingPlugin: false
    property bool membersVisible: client.settings.members
    property bool narrow: width < 890 * scale
    property bool showNav: true
    readonly property string serverName: {
        if (client.isDemo || !client.signedIn) return ""
        const name=accountFor(client.site)?.name
        // Server names are user editable and need not be unique.
        return name && !client.accounts.some(a=>a.url!==client.site && a.name===name) ? name : client.site
    }
    function accountFor(url) { return client.accounts.find(a=>a.url===url) }
    // A closing popup can return focus to a hidden row after the server changes.
    // Finish the exit synchronously when discarding the previous workspace.
    function dismissForSwitch(popup) {
        if (!popup.visible) return
        const transition=popup.exit
        if (transition) popup.exit=null
        popup.close()
        if (transition) popup.exit=transition
    }
    function accountStatus(account) {
        if (!account) return ""
        if (account.retrying) return qsTr("Waiting for server · Select to retry")
        return [account.username ? "@"+account.username : "",account.online ? qsTr("Connected") : qsTr("Reconnecting")].filter(Boolean).join(" · ")
    }
    readonly property bool showPeople: !client.bigscreen && membersVisible && !showingPlugin && width >= 1080 * scale
    property var swatches: dark ? ["#94cfff","#b3a5ff","#ff9c93","#67dbc2","#f6c484","#f7a4d6"] :
                                ["#1967a7","#7245b4","#b23c3e","#007768","#925100","#ad3772"]
    function personColor(key) {
        let v = 0
        for (const c of String(key)) v = (v * 31 + c.charCodeAt(0)) % 997
        return swatches[v % swatches.length]
    }
    function fullname(u) { return u?.nickname || [u?.first_name,u?.last_name].filter(Boolean).join(" ") || u?.username || "…" }
    function toast(s) { if (s) { alertLabel.text = s; alert.open(); hideToast.restart() } }
    property int voiceSelection: -1
    signal focusRoom(int number)
    function panelVoice(number=-1) {
        showPlugin()
        plugin.selectSection(3)
        voiceSelection=number
        Qt.callLater(()=>ui.focusRoom(number))
    }
    function directVoice() { directPane.returnTo=ui.activeFocusItem; directPane.open() }
    function settings() { preferences.open() }
    function profile(user) { extraUI.profile(user) }
    function search(mode,query="") { finder.find(mode,query) }
    function showPlugin(kind="", key="") {
        voiceSelection=-1
        showingPlugin = true
        showNav = !narrow
        if (kind) plugin.showPost(kind,key)
    }
    function back() {
        if (showingPlugin) { showingPlugin = false; showNav = true; sidebar.focusActive(); return }
        if (client.bigscreen && client.signedIn && (chat.handleBack() || sidebar.handleBack())) return
        if (client.rootId) { client.thread(""); return }
        if (client.signedIn) { showNav = true; sidebar.focusActive(); return }
        if (setup.list && !client.busy && setup.canReturn) {
            client.returnToServer()
            return
        }
        if (client.bigscreen && setup.list && !client.busy && !client.template) {
            quitTv.open()
            return
        }
        setup.back()
    }
    function tvEditing(field) { return keyboard.visible && keyboard.field===field }
    onActiveChanged: if (active) client.markViewed()
    onNarrowChanged: showNav = !narrow || !client.channelId
    Shortcut { sequence: "Ctrl+,"; onActivated: ui.settings() }
    Shortcut { sequence: "Ctrl+K"; enabled: client.signedIn; onActivated: ui.search("channels") }
    Shortcut { sequence: "Ctrl+F"; enabled: client.signedIn; onActivated: ui.search("search") }
    Shortcut { sequence: "Ctrl+L"; enabled: client.signedIn; onActivated: ui.showPlugin() }
    Shortcut { sequence: "Ctrl+Shift+S"; enabled: client.signedIn && !client.isDemo && !ui.popupFocused; onActivated: sidebar.switchServer() }
    Shortcut { sequence: "Ctrl+Q"; onActivated: Qt.quit() }
    readonly property bool popupFocused: {
        const overlay = C.Overlay.overlay
        for (let item = activeFocusItem; item; item = item.parent)
            if (item === overlay) return true
        return false
    }
    Shortcut {
        sequence: "Escape"
        // In the TV workspace the focused surface owns Back, including modal popups.
        enabled: !ui.popupFocused && !(client.bigscreen && client.signedIn) && !setup.confirming && !quitTv.visible
                 && !keyboard.visible && !chat.menuOpen && !sidebar.menuOpen && !restore.visible
                 && !preferences.visible && !finder.visible && !directPane.visible && !openLink.visible
                 && !voiceLogin.visible && !playback.expanded && !chat.galleryOpen && !chat.pasteOpen
        onActivated: ui.back()
    }
    Connections {
        target: client
        function onTvKeyboard(field) { if (client.bigscreen) keyboard.typeIn(field) }
        function onFeedback(text) { ui.toast(text) }
        function onShowProfile(user) { ui.profile(user) }
        function onShowPanel(kind,key) { ui.showPlugin(kind,key) }
        function onOpenChat() {
            ui.showingPlugin = false
            ui.showNav = !ui.narrow
            Qt.callLater(chat.enter)
        }
        function onSessionEnded() {
            keyboard.field = null
            ui.dismissForSwitch(keyboard)
            hideToast.stop()
            alert.close()
            alertLabel.text = ""
            ui.voiceSelection = -1
            ui.showNav = true
            ui.showingPlugin = false
            sidebar.closeMenus()
            finder.clearSession()
            preferences.restoreItem = null
            directPane.returnTo = null
            for (const popup of [preferences,directPane,voiceLogin,quitTv,restore,openLink])
                ui.dismissForSwitch(popup)
            linkLabel.text = ""
            setup.reset()
        }
        function onLinkRequest(url) { linkLabel.text = url; openLink.open() }
    }
    C.Dialog {
        id: quitTv
        anchors.centerIn: parent
        modal: true
        focus: true
        title: qsTr("Quit Matty?")
        width: Math.min(370*ui.scale,ui.width-56)
        font.pixelSize: 17*ui.scale
        standardButtons: C.Dialog.Cancel | C.Dialog.Ok
        onOpened: {
            standardButton(C.Dialog.Ok).text = qsTr("Quit")
            standardButton(C.Dialog.Cancel).forceActiveFocus(Qt.TabFocusReason)
        }
        onAccepted: Qt.quit()
        onRejected: Qt.callLater(setup.initialFocus)
    }
    TvKeyboard { id: keyboard }
    Notices {}
    Setup { id: setup; anchors.fill: parent; visible: !client.signedIn }
    ColumnLayout {
        anchors.fill: parent
        visible: client.signedIn
        spacing: 0
        RowLayout {
            visible: client.isDemo || !client.online || voice.active || mumble.active
            Layout.fillWidth: true
            Layout.leftMargin: 14
            Layout.rightMargin: 10
            C.Label {
                Layout.fillWidth: true
                color: (voice.active || mumble.active) ? "#27ae87" : ui.muted
                text: mumble.active ? ("Mumble  ·  "+(mumble.busy ? mumble.status : mumble.label)+(!mumble.muted ? qsTr("  ·  Microphone on") : mumble.holdMode ? qsTr("  ·  Hold F8 to talk") : "")) : voice.active ? voice.label : client.isDemo ? qsTr("Local demo  ·  Messages stay in memory") : qsTr("Reconnecting to live updates…")
                textFormat: Text.PlainText
                font.pixelSize: (client.bigscreen ? 15 : 13) * ui.scale
                elide: Text.ElideRight
            }
            CallButton { visible: mumble.active; text: qsTr("Channels"); onClicked: ui.directVoice() }
            CallButton { visible: mumble.connected && !mumble.holdMode; enabled: !mumble.busy && !mumble.restricted && !mumble.deafened; text: mumble.muted ? qsTr("Unmute") : qsTr("Mute"); onClicked: mumble.toggleMute() }
            CallButton { visible: mumble.active; text: qsTr("Leave"); onClicked: mumble.leave() }
            CallButton { visible: voice.active; text: voice.muted ? qsTr("Unmute") : qsTr("Mute"); onClicked: voice.toggleMute() }
            CallButton { visible: voice.active; text: qsTr("Leave"); onClicked: voice.leave() }
            CallButton {
                visible: client.isDemo || !client.online
                text: client.isDemo ? qsTr("Exit demo") : qsTr("Retry")
                onClicked: client.isDemo ? client.disconnectServer() : client.refresh()
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: ui.line; visible: client.isDemo || !client.online || voice.active || mumble.active }
        PluginPlayer { id: playback; Layout.fillWidth: true }
        RowLayout {
            Layout.fillHeight: true
            Layout.fillWidth: true
            spacing: 0
            Sidebar {
                id: sidebar
                Layout.fillHeight: true
                Layout.preferredWidth: ui.narrow ? ui.width : Math.round(300 * ui.scale)
                visible: !ui.narrow || ui.showNav
            }
            Rectangle { Layout.fillHeight: true; implicitWidth: 1; color: ui.line; visible: !ui.narrow }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !ui.narrow || !ui.showNav
                spacing: 0
                Chat { id: chat; Layout.fillHeight: true; Layout.fillWidth: true; visible: !ui.showingPlugin }
                PluginPanel { Layout.fillWidth: true; Layout.fillHeight: true; visible: ui.showingPlugin; onCloseRequested: ui.back() }
            }
            Rectangle { Layout.fillHeight: true; implicitWidth: 1; color: ui.line; visible: ui.showPeople }
            People { Layout.preferredWidth: 228*ui.scale; Layout.fillHeight: true; visible: ui.showPeople }
        }
        }
    Extras { id: extraUI; anchors.fill: parent }
    Preferences { id: preferences }
    DirectMumble { id: directPane }
    VoiceLogin { id: voiceLogin }
    C.Dialog {
        id: restore
        objectName: "restoreSession"
        title: client.retrying ? qsTr("Waiting for the server") : qsTr("Restoring session")
        modal: true
        focus: true
        anchors.centerIn: parent
        width: Math.min(ui.width-48,460*ui.scale)
        closePolicy: C.Popup.CloseOnEscape
        onRejected: setup.back()
        Connections {
            target: client
            function onChanged() {
                if (client.restoring && !restore.visible) restore.open()
                else if (!client.restoring && restore.visible) restore.close()
            }
        }
        contentItem: ColumnLayout {
            spacing: 12*ui.scale
            C.Label { Layout.fillWidth: true; text: client.site; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere; font.bold: true }
            C.Label {
                visible: client.retrying
                Layout.fillWidth: true
                text: client.error + "\n" + qsTr("Matty will try again automatically.")
                wrapMode: Text.WrapAnywhere
                textFormat: Text.PlainText
            }
            C.BusyIndicator { Layout.alignment: Qt.AlignHCenter; running: restore.visible && !client.retrying; visible: running }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                C.Button { text: qsTr("Cancel"); onClicked: setup.back() }
                C.Button { highlighted: true; visible: client.retrying; text: qsTr("Retry now"); onClicked: client.retryNow() }
            }
        }
    }
    Finder { id: finder }
    C.Dialog {
        id: openLink
        title: client.settings.disposableLinks ? qsTr("Open in a disposable qube?") : qsTr("Open in the browser?")
        anchors.centerIn: parent
        width: Math.min(480,ui.width-32)
        modal: true
        standardButtons: C.Dialog.Open | C.Dialog.Cancel
        onAccepted: client.launch(linkLabel.text)
        C.Label { id: linkLabel; width: parent.width; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText }
    }
    C.Popup {
        id: alert
        parent: C.Overlay.overlay
        x: (parent.width-width)/2
        y: parent.height-height-40
        width: Math.min(parent.width-40,alertLabel.implicitWidth+40)
        padding: 14
        background: Rectangle { radius: 8; color: ui.fg }
        contentItem: C.Label { id: alertLabel; color: ui.bg; wrapMode: Text.Wrap; textFormat: Text.PlainText; maximumLineCount: 6; elide: Text.ElideRight }
        Timer { id: hideToast; interval: 4500; onTriggered: alert.close() }
    }
}
