import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import QtQuick.Window
import org.kde.kirigami as K

C.ApplicationWindow {
    id: ui
    objectName: "mainWindow"
    readonly property string unreadTitle: client.unreadRows.length ?
        "(" + (client.unreadMentions ? "@ " + client.unreadMentions + " · " : "") +
        qsTr("%1 unread").arg(client.unreadRows.length) + ") " : ""
    title: client.template ? qsTr("Matty • Template settings") : client.signedIn
           ? ui.unreadTitle + [client.channel.display_name,ui.serverName,"Matty"].filter(Boolean).join(" — ") : "Matty"
    width: Math.min(1250, Screen.width * 0.94)
    height: Math.min(830, Screen.height * 0.92)
    minimumWidth: 560
    minimumHeight: 450
    property bool startMinimized: false
    property bool launching: false
    readonly property bool launchTransition: splash.visible
    function finishLaunch() {
        if (!launching) return
        launching = false
        restore.sync()
        if (!restore.visible) Qt.callLater(restoreWorkspaceFocus)
    }
    visibility: startMinimized ? Window.Minimized : client.bigscreen ? Window.FullScreen : Window.Windowed
    property bool canHide: false
    readonly property var call: routing.call
    readonly property bool inCall: !!call?.active
    readonly property bool attachmentActive: !!chat.viewer?.movie
    // One that failed has no sound to mute.
    readonly property bool attachmentMuted: attachmentActive && (chat.viewer.audio.muted || !!chat.viewer.problem)
    readonly property bool windowAudioActive: inCall || !!client.playback?.active || attachmentActive
    readonly property bool audioActive: windowAudioActive || !!client.twitch?.active
    onAudioActiveChanged: audioRoutes.watch(audioActive)
    function protectAttachment() { return chat.viewer.protectOutput() }
    function stopAttachment() { chat.viewer.reset() }
    readonly property bool awayFromCall: inCall && (!client.signedIn || routing.callSite!==client.site)
    readonly property string callName: routing.callName
    readonly property bool hasPlayback: playback.visible || twitchPlayback.visible || attachmentPlayback.visible
    readonly property bool hasActivity: inCall || hasPlayback
    // Also the server's own bar, which stands above all of them.
    readonly property bool hasBars: hasActivity || systemWideBar.visible
    readonly property string attachmentSite: chat.viewer.movie ? chat.viewer.ownerSite : ""
    property Item activityOrigin: null
    readonly property Item focusedBar: {
        if (quitting) return null
        for (let item = activeFocusItem; item; item = item.parent) {
            if (item===streamDock || item===streamTop) return playback
            if ([systemWideBar,callBar,playback,twitchPlayback,attachmentPlayback].includes(item)) return item
        }
        return null
    }
    readonly property bool focusInActivity: !!focusedBar
    // A disconnected call or a stopped stream can leave focus on a hidden
    // button. Only move it when that bar actually owned the remote.
    function leaveHiddenBar() {
        if (focusedBar && !focusedBar.visible && !chat.viewer.visible && !playback.expanded)
            returnFromActivity()
    }
    Connections {
        target: ui.focusedBar
        function onVisibleChanged() { ui.leaveHiddenBar() }
    }
    // The bar can also go while another window has the keyboard, such as the
    // Twitch player that was opened from it. Focus then comes back to it later.
    onFocusedBarChanged: Qt.callLater(leaveHiddenBar)
    function rememberActivityOrigin() {
        if (!focusInActivity && !popupFocused)
            activityOrigin=activeFocusItem===contentItem ? null : activeFocusItem
    }
    function focusActivity() {
        if (!hasBars) return
        rememberActivityOrigin()
        if (attachmentPlayback.visible) attachmentPlayback.focusControls()
        else aboveAttachment()
    }
    function readSystemWide() { systemWideBar.showWhole() }
    // Top to bottom: the server's notification, the call, one live player, a chat video.
    readonly property Item liveBar: playback.visible ? playback : twitchPlayback.visible ? twitchPlayback : null
    function showSounds(item) { soundboard.openFrom(item) }
    function aboveCall() { if (systemWideBar.visible) systemWideBar.focusControls() }
    function aboveLive() {
        if (inCall) callBar.enter()
        else aboveCall()
    }
    function aboveAttachment() {
        if (liveBar) liveBar.focusControls()
        else aboveLive()
    }
    function belowSystemWide() {
        if (inCall) callBar.enter()
        else belowCall()
    }
    function belowCall() {
        if (liveBar) liveBar.focusControls()
        else belowPlayback()
    }
    function belowPlayback() {
        if (attachmentPlayback.visible) attachmentPlayback.focusControls()
        else returnFromActivity()
    }
    function returnFromActivity() {
        if (quitting) return
        const origin=activityOrigin
        activityOrigin=null
        if (origin && origin.visible && origin.enabled && origin.Window.window===ui)
            origin.forceActiveFocus(Qt.TabFocusReason)
        else if (!client.signedIn) setup.initialFocus()
        else if (home.visible) home.enter()
        else if (pluginPanel.visible) pluginPanel.restoreActivityFocus()
        else if (chat.visible) chat.focusMessages()
        else if (sidebar.visible) sidebar.focusActive()
    }
    component CallButton: C.ToolButton {
        id: action
        readonly property bool nativeKeys: client.bigscreen
        font.pixelSize: Math.round((client.bigscreen ? 15 : 13)*ui.scale)
        Layout.minimumHeight: client.bigscreen ? 46*ui.scale : 32
        Binding { target: action; property: "icon.width"; value: Math.round(26*ui.scale); when: ui.tv }
        Binding { target: action; property: "icon.height"; value: Math.round(26*ui.scale); when: ui.tv }
        display: callBar.compact ? C.AbstractButton.IconOnly : C.AbstractButton.TextBesideIcon
        Accessible.name: text
        C.ToolTip.visible: callBar.compact && (hovered || activeFocus)
        C.ToolTip.text: text
        Keys.onShortcutOverride: event=>{ if (event.key===Qt.Key_Escape) event.accepted=true }
        Keys.onPressed: event=>{
            if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(event.key)) click()
            else if ([Qt.Key_Left,Qt.Key_Right].includes(event.key)) callBar.step(action,event.key===Qt.Key_Right)
            else if (event.key===Qt.Key_Down) ui.belowCall()
            else if (event.key===Qt.Key_Up) ui.aboveCall()
            else if ([Qt.Key_Escape,Qt.Key_Close,Qt.Key_Back].includes(event.key)) ui.returnFromActivity()
            else return
            event.accepted=true
        }
        Rectangle {
            visible: parent.activeFocus && client.bigscreen
            anchors.fill: parent; radius: 6
            color: "transparent"; border.color: ui.accent; border.width: Math.ceil(2*ui.scale)
        }
    }
    property bool quitting: false
    onQuittingChanged: if (quitting) activityOrigin=null
    function quitMatty() {
        if (quitting) return
        quitting=true
        Qt.quit()
    }
    onClosing: event => {
        if (quitting) return
        // Bigscreen Tasks sends a real close. Home and minimize only
        // change visibility and should leave the live session alone.
        if (tv) quitMatty()
        else if (canHide) {
            event.accepted=false
            hide()
        }
    }
    readonly property bool tv: client.bigscreen
    readonly property string controller: client.settings.controller==="Auto"
        ? (tv ? "HP MCE" : "Keyboard") : client.settings.controller
    readonly property bool remoteDigits: controller==="HP MCE" && client.settings.tvKeypad!=="Off"
    // They write letters where the focus is, and not only the digits of a password or a code.
    readonly property bool padWrites: !!remoteTyping.field && !remoteTyping.inKeyboard && !remoteTyping.literal
    readonly property string menuKey: controller==="HP MCE" ? qsTr("DVD") :
                                        controller==="Keyboard" ? "F6" : qsTr("Menu")
    readonly property string toolsKey: controller==="TV remote" ? qsTr("Hold →") : menuKey
    readonly property bool mediaSurface: chat.galleryOpen || playback.expanded
    readonly property bool watching: playback.watching || chat.viewer.watching
    readonly property Item moving: playback.moving
    // Anywhere in the window, also small in a bar at the bottom.
    readonly property bool playing: playback.playing || chat.viewer.playing || twitchPlayback.visible
    NavigationFeedback {
        id: feedback
        enabled: ui.tv && ui.active && client.settings.navigationSounds &&
                 !client.template && !(ui.inCall && ui.call.deafened)
        page: setup.visible ? setup.stage : home.visible ? "home" : sidebar.visible ? "channels"
              : pluginPanel.visible ? "panel"+pluginPanel.section : "conversation"
        channel: client.channelId+"/"+client.rootId
        popup: ui.popupFocused
        viewer: ui.mediaSurface
    }
    function navigationKey(key, repeat) { feedback.begin(key,repeat) }
    function playCue(sound) { feedback.play(sound) }
    readonly property real scale: tv ? Math.max(.85, Math.min(4.5, width / 1024, height / 570)) : 1
    readonly property real tvSafe: tv ? Math.round(32*scale) : 0
    readonly property string theme: preferences.themePreview || client.settings.theme
    readonly property bool night: tv && theme!=="Light"
    // KDE has a colour for each place: what is read, what stands around it, and the strip that goes
    // on from the title bar. Taking them as they are makes Matty look like the windows beside it.
    readonly property bool plasma: !tv && theme==="System"
    // Kirigami reads no colours for an item that is hidden. This one draws nothing.
    component KdeColors: Item {
        K.Theme.inherit: false
        readonly property color back: K.Theme.backgroundColor
        readonly property color other: K.Theme.alternateBackgroundColor
        // Between two parts of a window, as strong as KDE's settings say. Kirigami's own mixture
        // goes through other hues than the one of KDE's widgets.
        readonly property color line: Qt.tint(back,Qt.alpha(K.Theme.textColor,K.Theme.frameContrast))
    }
    KdeColors { id: viewColors; K.Theme.colorSet: K.Theme.View }
    KdeColors { id: windowColors; K.Theme.colorSet: K.Theme.Window }
    KdeColors { id: headerColors; K.Theme.colorSet: K.Theme.Header; onLineChanged: Qt.callLater(ui.keepHead) }
    // Matty writes with one ink. A scheme with light text here and dark text there gets one surface.
    readonly property bool sameInk: onDark(viewColors.back)===onDark(windowColors.back)
    readonly property bool dark: night || theme === "OLED" || theme === "Dim" || (theme === "System" && bg.hslLightness < .5)
    readonly property color bg: theme === "OLED" ? "#000000" : theme === "Dim" ? "#191d24" : theme === "Light" ? "#ffffff" : night ? "#0c1527" : sameInk ? viewColors.back : windowColors.back
    readonly property color panel: plasma ? windowColors.back : night && theme==="System" ? "#15233a" : dark ? Qt.lighter(bg,1.12) : Qt.darker(bg,1.028)
    readonly property color subtle: plasma ? windowColors.other : night && theme==="System" ? "#203450" : dark ? (theme === "OLED" ? "#15161b" : Qt.lighter(bg,1.26)) : Qt.darker(bg,1.065)
    readonly property color head: plasma && onDark(headerColors.back)===onDark(windowColors.back) ? headerColors.back : panel
    // An OLED panel wears where a picture stays bright. Lower everything that never moves.
    readonly property bool sparePanel: theme==="OLED" && !!client.settings.burnInProtection
    readonly property bool resting: guard.resting
    readonly property color fg: sparePanel ? "#ccd2db" : night ? "#f4f8ff" : theme === "System" ? K.Theme.textColor : dark ? "#f1f3f8" : "#1d2735"
    readonly property color muted: plasma ? K.ColorUtils.linearInterpolation(panel,fg,.66) : night ? "#adbed4" : dark ? "#a4afbd" : "#5c6978"
    readonly property color accent: client.settings.accent === "Red" ? (dark ? "#ff8588" : "#bf3541") :
                                client.settings.accent === "Blue" ? (dark ? "#77baff" : "#1666c7") : night ? "#72def5" : tv ? "#00647e" : theme==="System" ? K.Theme.highlightColor : colorScheme.accent
    readonly property color tint: Qt.alpha(accent,plasma ? .25 : dark ? .22 : .15)
    readonly property color line: Qt.alpha(fg,plasma ? .2 : .12)
    // Beside a column, and below the tops. KDE has one color for each, whatever lies next to them.
    readonly property color edge: plasma ? windowColors.line : Qt.tint(panel,line)
    readonly property color headEdge: !plasma || !Qt.colorEqual(head,headerColors.back) ? edge : litHead
    // The tops change while another window is in use. KDE leaves the line below them as it was.
    property color litHead: headerColors.line
    property color litFor: panel
    function keepHead() {
        if (!active && Qt.colorEqual(litFor,panel)) return
        litHead=headerColors.line
        litFor=panel
    }
    // Every other row of a list, as in KDE's file manager.
    readonly property color stripe: plasma && sameInk ? viewColors.other : Qt.tint(bg,Qt.alpha(fg,dark ? .06 : .04))
    readonly property color rail: !tv ? panel : dark ? Qt.darker(bg,1.28) : "#e5eaf0"
    // KDE's sizes for an icon beside words, and for one that stands alone in a bar.
    readonly property int smallIcon: K.Units.iconSizes.small
    readonly property int barIcon: K.Units.iconSizes.smallMedium
    readonly property int headHeight: tv ? Math.round(62*scale) : desktopToolbar.height
    // Behind a dialog. In a window as KDE does it.
    readonly property color dim: tv ? "#99040b16" : "#4d000000"
    color: bg
    // Buttons, fields, menus and the title bar are KDE's. A theme of Matty's own lends them its colours.
    readonly property var lentColors: tv || theme==="System" ? null : ({bg:bg,panel:panel,subtle:subtle,fg:fg,muted:muted,accent:accent})
    onLentColorsChanged: Qt.callLater(lendColors)
    function lendColors() { colorScheme.lend(lentColors) }
    Palette {
        id: tvPalette
        window: ui.panel; windowText: ui.fg; text: ui.fg
        base: ui.bg; alternateBase: ui.subtle; placeholderText: ui.muted
        button: ui.subtle; buttonText: ui.fg; highlight: ui.accent
        highlightedText: ui.dark ? "#081427" : "#ffffff"
        link: ui.accent; light: ui.muted; mid: ui.line; dark: ui.rail
        toolTipBase: ui.subtle; toolTipText: ui.fg
    }
    Binding { target: ui; property: "palette"; value: tvPalette; when: ui.tv }
    property bool showingPlugin: false
    property bool tvLanding: false
    property bool firstWorkspace: true
    property bool panelFromHome: false
    property bool channelsFromHome: false
    function openHome() {
        if (!tv || !client.signedIn) return
        tvLanding=true
        showingPlugin=false
        Qt.callLater(home.enter)
    }
    function resumeChat() {
        tvLanding=false
        showingPlugin=false
        showNav=!narrow
        // The channel is already loaded. A deferred focus change can run
        // after the next key and steal it from the composer.
        chat.focusMessages()
    }
    // For what somebody is about to write, whatever they were looking at.
    function showChat() {
        showingPlugin=false
        if (!client.channelId) return
        tvLanding=false
        showNav=!narrow
    }
    function openChannels() {
        channelsFromHome=tvLanding
        showNav=true
        showingPlugin=false
        tvLanding=false
        Qt.callLater(sidebar.focusActive)
    }
    function leaveHome() {
        if (tv && !quitTv.visible) quitTv.open()
    }
    onTvChanged: if (!tv) { tvLanding=false; showNav=!narrow }
    property bool membersVisible: client.settings.members
    property bool narrow: tv || width < 890 * scale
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
    readonly property bool roomBeside: !client.bigscreen && width >= 1080 * scale
    // A live stream plays beside the chat, or above it in a narrow window.
    readonly property bool streamBeside: playback.open && playback.dock===streamDock
    readonly property real belowStream: columns.height-playback.heightFor(streamWidth,columns.height)
    readonly property bool peopleFit: roomBeside && !streamChatBeside && (!streamBeside || belowStream>=170*scale)
    // Its chat is below the picture, in place of the members. In a narrow window it takes the place
    // of the conversation, and only when somebody asks for it.
    readonly property bool streamChatBeside: streamBeside && client.streamChat.offered &&
        !!client.settings.streamChat && belowStream>=220*scale
    property bool streamChatAsked: false
    readonly property bool streamChatBelow: playback.open && !streamBeside && !showingPlugin &&
        streamChatAsked && client.streamChat.offered
    function showStreamChat(on) {
        if (streamBeside) client.setting("streamChat",on)
        else {
            if (on) showingPlugin=false
            streamChatAsked=on
        }
    }
    onStreamBesideChanged: streamChatAsked=false
    readonly property bool showPeople: peopleFit && membersVisible && !showingPlugin
    // The chat keeps a readable width.
    readonly property real streamRoom: width - sidebar.width
    property int pulledShare: 0
    readonly property int streamShare: pulledShare || client.settings.streamShare || 450
    readonly property int streamWidth: Math.round(Math.max(320,Math.min(streamRoom*streamShare/1000,streamRoom-400)))
    function pullStream(width) {
        pulledShare=Math.round(1000*Math.max(320,Math.min(width,streamRoom-400))/streamRoom)
    }
    property var swatches: dark ? ["#94cfff","#b3a5ff","#ff9c93","#67dbc2","#f6c484","#f7a4d6"] :
                                ["#1967a7","#7245b4","#b23c3e","#007768","#925100","#ad3772"]
    function personColor(key) {
        let v = 0
        for (const c of String(key)) v = (v * 31 + c.charCodeAt(0)) % 997
        return swatches[v % swatches.length]
    }
    // Relative luminance (WCAG 2.1). The server gives a colour for each side of 0.18.
    function onDark(surface) {
        const part = v => v <= .04045 ? v/12.92 : Math.pow((v + .055)/1.055, 2.4)
        return .2126*part(surface.r) + .7152*part(surface.g) + .0722*part(surface.b) < .18
    }
    function lookOf(uid) {
        const revision = plugin.peopleRevision
        return uid ? plugin.look(uid) : ({})
    }
    function nameColor(uid, surface, plain) {
        if (!client.settings.colorNames) return plain
        const look = lookOf(uid)
        return (onDark(surface) ? look.nameOnDark : look.nameOnLight) || plain
    }
    function levelOf(user) {
        const revision = plugin.peopleRevision
        if (!user?.id) return -1
        const guest = (user.roles || "").split(" ").includes("system_guest")
        return plugin.level(user.id, !user.is_bot && !guest && !user.delete_at)
    }
    function fullname(u) { return u?.nickname || [u?.first_name,u?.last_name].filter(Boolean).join(" ") || u?.username || "…" }
    // For native controls that would read a name as markup.
    function plain(text) { return String(text).replace(/</g,"‹") }
    // concat, slice and the like ask Python for the whole list again with each row of it that they read.
    function copied(list) {
        const rows=[]
        for (let i=0;i<list.length;++i) rows.push(list[i])
        return rows
    }
    // A page that fills the television has this behind it, and tells it itself.
    signal toasted(string message)
    function toast(s) { if (s) { alertLabel.text = s; alert.open(); hideToast.restart(); toasted(s) } }
    property int voiceSelection: -1
    signal focusRoom(int number)
    function panelVoice(number=-1) {
        showPlugin()
        plugin.selectSection(3)
        voiceSelection=number
        Qt.callLater(()=>ui.focusRoom(number))
    }
    function directVoice() {
        if (ui.inCall && !mumble.active) {
            client.returnToCall(routing.callSite)
            return
        }
        directPane.returnTo=ui.activeFocusItem
        directPane.open()
    }
    function showVerification() {
        preferences.openVerification()
    }
    function settings() {
        if (!preferences.visible && !reactionDefaults.visible) preferences.open()
    }
    function restoreWorkspaceFocus() {
        if (!tv || popupFocused || preferences.visible || finder.visible || keyboard.visible ||
                sidebar.menuOpen || chat.menuOpen || playback.expanded) return
        if (!client.signedIn) setup.initialFocus()
        else if (home.visible) home.enter()
        else if (sidebar.visible) sidebar.focusActive()
        else if (pluginPanel.visible) pluginPanel.firstFocus()
        else if (chat.visible) chat.focusMessages()
    }
    // Whether the profile on the screen is from the chat of a stream. A mention goes where its name was pressed.
    property bool profileAside: false
    property string profileStream: ""
    function profile(user, aside=false) {
        client.stayHere()
        profileAside=aside
        profileStream=aside ? client.streamChat.handle : ""
        extraUI.profile(user)
    }
    function watchers(handle, under=0, then=null) { extraUI.watchers(handle, under, then) }
    function dockStream() { playback.minimize() }
    function connectedAccounts() { extraUI.connections() }
    function search(mode,query="") { finder.find(mode,query) }
    function showPlugin(kind="", key="") {
        if (!showingPlugin) panelFromHome=tvLanding
        voiceSelection=-1
        showingPlugin = true
        tvLanding=false
        showNav = !narrow
        if (kind) plugin.showPost(kind,key)
    }
    // On a television a plan has a page of its own, over the chat that it was posted in.
    function planDetails(post) { return chat.showPlan(post) }
    function canWatch(stream) {
        return stream.source!=="twitch" || /^[a-z0-9_]{1,25}$/.test(stream.twitchLogin || "")
    }
    function watchStream(stream) {
        const handle=stream.handle
        if (stream.source==="twitch") client.twitch.watch(stream.twitchLogin || "")
        // On the desktop it plays beside whatever is open.
        else if (!client.bigscreen) plugin.watch(handle)
        else {
            showPlugin()
            plugin.selectSection(0)
            // The page takes the focus a moment after it is shown, and would take it from the player.
            Qt.callLater(()=>plugin.watch(handle))
        }
    }
    function back() {
        if (ui.launching) { finishLaunch(); return }
        if (tv && tvLanding) { leaveHome(); return }
        if (showingPlugin) {
            if (tv && panelFromHome) { openHome(); return }
            showNav = true
            showingPlugin = false
            // Wait for hidden TV channel delegates to regain their geometry.
            Qt.callLater(()=>{ if (showNav && !showingPlugin && client.signedIn) sidebar.focusActive() })
            return
        }
        if (tv && client.signedIn) {
            if (chat.handleBack()) return
            if (sidebar.visible) {
                if (channelsFromHome || !sidebar.handleBack()) openHome()
                return
            }
        }
        if (streamChatBelow) { streamChatAsked=false; return }
        if (client.rootId) { client.thread(""); return }
        if (tv && client.signedIn) { openHome(); return }
        if (client.signedIn) { showNav = true; sidebar.focusActive(); return }
        if (setup.list && !client.busy && setup.canReturn) {
            client.returnToServer()
            return
        }
        if (client.bigscreen && setup.list && !client.busy && !client.template) {
            leaveHome()
            return
        }
        setup.back()
    }
    function tvEditing(field) { return keyboard.visible && keyboard.field===field }
    function tvKey(action: string, repeat: bool): bool { return remoteTyping.handle(action,repeat) }
    // Where an arrow key leads on a page that knows its own order. False where the order of focus does.
    function tvStep(key: int): bool {
        for (let item = activeFocusItem; item; item = item.parent) if (item.tvStep) return item.tvStep(key)
        return false
    }
    function dictationKey(action: string): bool { return chat.dictationKey(action) }
    onActiveChanged: if (active && !quitting) {
        if (startMinimized) startMinimized=false
    }
    onNarrowChanged: showNav = !narrow || !client.channelId
    Shortcut { sequence: "Ctrl+,"; enabled: !ui.launching && !ui.popupFocused; onActivated: ui.settings() }
    Shortcut {
        sequence: "Ctrl+U"
        enabled: !ui.launching && client.signedIn && !ui.popupFocused && !ui.mediaSurface
        onActivated: ui.search("unread")
    }
    Shortcut { sequence: "Ctrl+K"; enabled: !ui.launching && client.signedIn; onActivated: ui.search("channels") }
    Shortcut { sequence: "Ctrl+F"; enabled: !ui.launching && client.signedIn; onActivated: ui.search("search") }
    Shortcut {
        sequence: "F6"
        enabled: !ui.tv && client.signedIn && chat.visible && !ui.popupFocused && !ui.mediaSurface
        onActivated: chat.remoteInfo()
    }
    Shortcut { sequence: "Ctrl+L"; enabled: !ui.launching && client.signedIn; onActivated: ui.showPlugin() }
    Shortcut {
        sequence: "Ctrl+Shift+S"
        enabled: !ui.launching && client.signedIn && !client.isDemo && !ui.popupFocused
        onActivated: sidebar.switchServer()
    }
    Shortcut { sequence: "Ctrl+Q"; onActivated: ui.quitMatty() }
    readonly property bool popupFocused: {
        if (quitting) return false
        const overlay = C.Overlay.overlay
        for (let item = activeFocusItem; item; item = item.parent)
            if (item === overlay) return true
        return false
    }
    Shortcut {
        sequence: "Escape"
        // In the TV workspace the focused surface owns Back, including modal popups.
        enabled: !ui.popupFocused && !ui.focusInActivity && !(client.bigscreen && client.signedIn) && !setup.confirming && !quitTv.visible
                 && !keyboard.visible && !chat.menuOpen && !sidebar.menuOpen && !restore.visible
                 && !preferences.visible && !finder.visible && !directPane.visible && !openLink.visible && !streamChat.menuOpen
                 && !voiceLogin.visible && !playback.expanded && !chat.galleryOpen && !chat.pasteOpen
        onActivated: ui.back()
    }
    Connections {
        target: client
        function onTvKeyboard(field) { if (client.bigscreen) keyboard.typeIn(field) }
        function onFeedback(text) { ui.toast(text) }
        function onShowProfile(user,aside) { ui.profile(user,aside) }
        function onSearchHashtag(tag) { ui.search("search",tag) }
        function onShowPanel(kind,key) { ui.showPlugin(kind,key) }
        function onStartupFallback() { ui.finishLaunch() }
        function onOpenChat() {
            // Changing the thread layout reloads the same channel in the
            // background. Leave the TV home, guide and settings stack intact.
            if (preferences.visible && preferences.channel && preferences.channel===client.channelId) {
                Qt.callLater(chat.enter)
                return
            }
            ui.channelsFromHome=false
            ui.showingPlugin = false
            ui.streamChatAsked=false
            ui.showNav = !ui.narrow
            ui.tvLanding = ui.tv && ui.firstWorkspace && !client.rootId && !ui.hasActivity
            ui.firstWorkspace=false
            ui.finishLaunch()
            if (ui.tvLanding) {
                client.visibleState(false,false)
                Qt.callLater(home.enter)
            }
            Qt.callLater(chat.enter)
        }
        function onSessionEnded() {
            ui.activityOrigin=null
            ui.tvLanding=false
            ui.panelFromHome=false
            ui.channelsFromHome=false
            if (!client.accounts.length) ui.firstWorkspace=true
            playback.workspaceChanged()
            keyboard.field = null
            ui.dismissForSwitch(keyboard)
            hideToast.stop()
            alert.close()
            alertLabel.text = ""
            ui.voiceSelection = -1
            ui.showNav = true
            ui.showingPlugin = false
            sidebar.endSession()
            finder.clearSession()
            preferences.restoreItem = null
            directPane.returnTo = null
            for (const popup of [preferences,directPane,voiceLogin,quitTv,restore,openLink,soundboard])
                ui.dismissForSwitch(popup)
            openLink.message = ""
            setup.reset()
        }
        function onLinkRequest(url) { openLink.ask(url,"") }
        function onLinkChoice(url,app) { openLink.ask(url,app) }
    }
    Soundboard { id: soundboard }
    TvQuit { id: quitTv }
    TvKeyboard { id: keyboard }
    TvKeypad { id: remoteTyping }
    Notices {}
    UnreadNotice {}
    BurnInGuard { id: guard; microphone: callBar.micStatus }
    LaunchSplash {
        id: splash
        anchors.fill: parent
        z: 50
        waiting: ui.launching
        onSkip: ui.finishLaunch()
    }
    // Behind the call and the connection bar, which have no colour of their own.
    Rectangle {
        visible: !ui.tv && !ui.launching && barsEnd.visible
        y: callBar.visible ? callBar.y-callBar.Layout.topMargin : connectionBar.y
        width: ui.width; height: barsEnd.y-y
        color: ui.head
    }
    ColumnLayout {
        visible: !ui.launching
        anchors.fill: parent
        spacing: 0
        SystemWideBar { id: systemWideBar; Layout.fillWidth: true }
        ShareBar { Layout.fillWidth: true }
        RowLayout {
            id: callBar
            objectName: "callBar"
            visible: ui.inCall
            Layout.fillWidth: true
            Layout.leftMargin: ui.tv ? ui.tvSafe : 12*ui.scale
            Layout.rightMargin: ui.tv ? ui.tvSafe : 10*ui.scale
            Layout.topMargin: 4*ui.scale
            Layout.bottomMargin: 4*ui.scale
            spacing: 6*ui.scale
            readonly property bool compact: ui.width<790*ui.scale
            readonly property bool micOn: ui.inCall && !ui.call.muted
            readonly property string micStatus: !ui.inCall ? "" : micOn ? qsTr("Mic on") : ui.call.deafened ? qsTr("Deafened") :
                mumble.active && mumble.holdMode ? qsTr("Hold F8 to talk") : qsTr("Mic off")
            function controls() {
                return [callOwner,channels,sounds,microphone,leave].filter(item=>item.visible && item.enabled)
            }
            function enter() {
                const first=controls()[0]
                if (first) first.forceActiveFocus(Qt.TabFocusReason)
            }
            function step(item,forward) {
                const list=controls()
                const next=(list.indexOf(item)+(forward ? 1 : -1)+list.length)%list.length
                if (list[next]) list[next].forceActiveFocus(Qt.TabFocusReason)
            }
            K.Icon {
                source: callBar.micOn ? "microphone-sensitivity-high" : "microphone-sensitivity-muted"
                isMask: true
                color: callBar.micOn ? ui.accent : ui.muted
                implicitWidth: (ui.tv ? 27 : 22)*ui.scale; implicitHeight: implicitWidth
            }
            ColumnLayout {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                spacing: 1
                C.Label {
                    id: callState
                    objectName: "callState"
                    Layout.fillWidth: true
                    font.pixelSize: Math.round((client.bigscreen ? 15 : 13)*ui.scale)
                    font.weight: Font.DemiBold
                    color: ui.fg; textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: !ui.inCall ? "" : [callBar.micStatus, ui.callName, ui.call.label].filter(Boolean).join("  ·  ")
                }
                C.Label {
                    Layout.fillWidth: true
                    font.pixelSize: Math.round((client.bigscreen ? 14 : 12)*ui.scale)
                    color: ui.muted; textFormat: Text.PlainText; elide: Text.ElideRight
                    text: !ui.inCall ? "" : ui.call.status || (ui.call.restricted ? qsTr("Server muted") : "")
                    visible: !!text
                }
            }
            CallButton {
                id: callOwner
                objectName: "callOwner"
                visible: ui.awayFromCall && !!routing.callSite
                text: qsTr("Return to server")
                icon.name: "go-previous"
                onClicked: client.activateServer(routing.callSite)
            }
            CallButton {
                id: channels
                objectName: "callChannels"
                text: qsTr("Channels")
                icon.name: "audio-headphones"
                onClicked: ui.directVoice()
            }
            CallButton {
                id: sounds
                objectName: "callSounds"
                visible: !ui.awayFromCall && plugin.soundboard.offered
                text: qsTr("Soundboard")
                icon.name: "music-note-16th"
                onClicked: ui.showSounds(sounds)
            }
            CallButton {
                id: microphone
                objectName: "callMute"
                visible: !!ui.call?.connected && !(mumble.active && mumble.holdMode)
                enabled: ui.inCall && !ui.call.busy && !ui.call.restricted && !ui.call.deafened
                text: callBar.micOn ? qsTr("Mute") : qsTr("Unmute")
                icon.name: callBar.micOn ? "microphone-sensitivity-muted" : "microphone-sensitivity-high"
                onClicked: ui.call.toggleMute()
            }
            CallButton {
                id: leave
                objectName: "callLeave"
                text: qsTr("Leave")
                icon.name: "call-stop"
                onClicked: {
                    if (activeFocus) ui.returnFromActivity()
                    ui.call.leave()
                }
            }
        }
        RowLayout {
            id: connectionBar
            visible: client.signedIn && !home.visible && (client.isDemo ? !ui.tv : !client.online)
            Layout.fillWidth: true
            Layout.leftMargin: 14
            Layout.rightMargin: 10
            C.Label {
                Layout.fillWidth: true
                color: ui.muted
                text: client.isDemo ? qsTr("Local demo  ·  Messages stay in memory") : qsTr("Reconnecting to live updates…")
                textFormat: Text.PlainText
                font.pixelSize: (client.bigscreen ? 15 : 13) * ui.scale
                elide: Text.ElideRight
            }
            C.ToolButton {
                font.pixelSize: Math.round((client.bigscreen ? 15 : 13)*ui.scale)
                Layout.minimumHeight: client.bigscreen ? 34*ui.scale : implicitHeight
                text: client.isDemo ? qsTr("Exit demo") : qsTr("Retry")
                onClicked: client.isDemo ? client.disconnectServer() : client.refresh()
            }
        }
        Rectangle { id: barsEnd; Layout.fillWidth: true; implicitHeight: 1; color: ui.line; visible: connectionBar.visible || ui.inCall }
        PluginPlayer {
            id: playback
            objectName: "pluginPlayback"
            Layout.fillWidth: true
            player: client.playback
            ownerName: client.playbackName
            callStatus: callState.text
            awayFromOwner: !!client.playbackSite && (!client.signedIn || client.site!==client.playbackSite)
            attachmentActive: chat.viewer.movie
            listing: extraUI.watchersOpen
            onWatchersRequested: under=>ui.watchers(client.playback.streamHandle,under,playback.leaveWatchers)
            canShare: !!client.channelId && client.signedIn
            // The list of channels needs its whole height. In a window with one column the
            // stream is a bar while that list is open.
            dock: !client.signedIn || ui.narrow && ui.showNav ? null : ui.roomBeside ? streamDock : streamTop
            roomy: ui.roomBeside || ui.height>=560
            onStayed: if (ui.narrow && client.channelId) ui.showNav=false
            chatHidden: client.streamChat.offered && !(ui.streamChatBeside || ui.streamChatBelow) &&
                (!ui.streamBeside || ui.belowStream>=220*ui.scale)
            onChatRequested: {
                ui.showStreamChat(true)
                Qt.callLater(streamChat.write)
            }
            onShareRequested: info=>pluginPanel.requestShare("clip",info)
            onSaveRequested: key=>pluginPanel.saveVideo(key)
            onClipClosed: key=>{
                if (pluginPanel.visible && pluginPanel.section===1) pluginPanel.restoreActivityFocus(key)
                else if (chat.visible && ui.tv) chat.focusMessages()
            }
            onReturnRequested: client.returnToPlayback()
            onSwitchRequested: sidebar.switchServer()
            onRememberFocusRequested: ui.rememberActivityOrigin()
            onUpRequested: ui.aboveLive()
            onDownRequested: ui.belowPlayback()
            onBackRequested: ui.returnFromActivity()
        }
        TwitchPlayer {
            id: twitchPlayback
            objectName: "twitchPlayback"
            Layout.fillWidth: true
            attachmentActive: chat.viewer.movie
        }
        AttachmentPlayer { id: attachmentPlayback; Layout.fillWidth: true; viewer: chat.viewer }
        TvHome {
            id: home
            transform: ViewMotion { page: home; backwards: true }
            objectName: "tvHome"
            Layout.fillWidth: true; Layout.fillHeight: true
            visible: ui.tv && client.signedIn && ui.tvLanding
        }
        Setup {
            id: setup
            transform: ViewMotion { page: setup; backwards: true }
            Layout.fillWidth: true; Layout.fillHeight: true; visible: !client.signedIn
        }
        RowLayout {
            id: columns
            visible: client.signedIn && !home.visible
            Layout.fillHeight: true
            Layout.fillWidth: true
            spacing: 0
            Sidebar {
                id: sidebar
                transform: ViewMotion { page: sidebar; backwards: true }
                Layout.fillHeight: true
                Layout.preferredWidth: ui.narrow ? ui.width : Math.round(300 * ui.scale)
                visible: !ui.narrow || ui.showNav
            }
            Rectangle {
                Layout.fillHeight: true; implicitWidth: 1; color: ui.tv ? ui.line : ui.edge; visible: !ui.narrow
                HeadStrip { visible: !ui.tv && !streamTop.visible }
            }
            ColumnLayout {
                id: page
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !ui.narrow || !ui.showNav
                spacing: 0
                Item {
                    id: streamTop
                    objectName: "streamTop"
                    visible: playback.open && !ui.streamBeside
                    Layout.fillWidth: true
                    Layout.preferredHeight: playback.heightFor(page.width,page.height*.45)
                }
                Chat {
                    id: chat
                    transform: ViewMotion { id: chatMotion; page: chat; scene: ui.tv ? client.channelId+"/"+client.rootId : "" }
                    Layout.fillHeight: true; Layout.fillWidth: true; visible: !ui.showingPlugin && !ui.streamChatBelow
                }
                Item {
                    id: chatBelow
                    visible: ui.streamChatBelow
                    Layout.fillWidth: true; Layout.fillHeight: true
                }
                PluginPanel {
                    id: pluginPanel
                    transform: ViewMotion { page: pluginPanel }
                    Layout.fillWidth: true; Layout.fillHeight: true; visible: ui.showingPlugin
                    covered: playback.expanded
                    onCloseRequested: ui.back()
                }
            }
            Rectangle {
                Layout.fillHeight: true
                implicitWidth: 1
                color: streamEdge.containsMouse || streamEdge.pressed ? ui.accent : ui.tv ? ui.line : ui.edge
                visible: beside.visible
                z: 1
                HeadStrip { visible: !ui.tv && !ui.streamBeside }
                MouseArea {
                    id: streamEdge
                    objectName: "streamEdge"
                    visible: ui.streamBeside
                    // Only on the stream's side. The chat's scroll bar ends at the line.
                    width: 9
                    height: parent.height
                    hoverEnabled: true
                    preventStealing: true
                    cursorShape: Qt.SplitHCursor
                    // A hand that trembles during a double-click must not pull at once again.
                    property bool settled: false
                    property real grip: 0
                    onPressed: mouse => { settled=false; grip=mouse.x }
                    onPositionChanged: mouse => {
                        if (pressed && !settled)
                            ui.pullStream(beside.mapToItem(null,beside.width,0).x-mapToItem(null,mouse.x-grip,0).x)
                    }
                    onReleased: {
                        if (ui.pulledShare) client.setting("streamShare",ui.pulledShare)
                        ui.pulledShare=0
                    }
                    onCanceled: ui.pulledShare=0
                    onDoubleClicked: { settled=true; client.setting("streamShare",0) }
                }
            }
            ColumnLayout {
                id: beside
                visible: ui.streamBeside || ui.showPeople
                Layout.fillHeight: true
                Layout.preferredWidth: ui.streamBeside ? ui.streamWidth : 276*ui.scale
                Layout.maximumWidth: Layout.preferredWidth
                spacing: 0
                Item {
                    id: streamDock
                    objectName: "streamDock"
                    visible: ui.streamBeside
                    Layout.fillWidth: true
                    Layout.preferredHeight: playback.heightFor(ui.streamWidth,beside.height)
                }
                Item {
                    id: chatBeside
                    visible: ui.streamChatBeside
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                }
                People {
                    id: roster
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: ui.showPeople
                }
                Rectangle { Layout.fillWidth: true; Layout.fillHeight: true; color: ui.panel; visible: ui.streamBeside && !roster.visible && !ui.streamChatBeside }
            }
        }
    }
    StreamChat {
        id: streamChat
        parent: ui.streamBeside ? chatBeside : chatBelow
        anchors.fill: parent
        visible: ui.streamChatBeside || ui.streamChatBelow
        onDismissed: {
            const held=activeFocus
            ui.showStreamChat(false)
            if (held && chat.visible) chat.remoteWrite()
        }
    }
    Extras { id: extraUI; anchors.fill: parent }
    Preferences { id: preferences }
    // KDE's Dialog style gives Settings a higher z than an ordinary Popup.
    ReactionDefaults { id: reactionDefaults; z: preferences.z+2 }
    DirectMumble { id: directPane }
    VoiceLogin { id: voiceLogin }
    Item {
        id: tips
        // The style's shared tooltip may read its text as markup, and much of it is names.
        function plain(item) {
            if (item.textFormat !== undefined) item.textFormat = Text.PlainText
            for (const child of item.children) plain(child)
        }
        Component.onCompleted: plain(C.ToolTip.toolTip.contentItem)
    }
    C.Dialog {
        id: restore
        objectName: "restoreSession"
        title: client.retrying ? qsTr("Waiting for the server") : qsTr("Restoring session")
        modal: true
        focus: true
        anchors.centerIn: parent
        width: Math.min(ui.width-48,(ui.tv ? 540 : 460)*ui.scale)
        padding: (ui.tv ? 24 : 16)*ui.scale
        font.pixelSize: (ui.tv ? 18 : 14)*ui.scale
        background: Rectangle { radius: (ui.tv ? 16 : 12)*ui.scale; color: ui.tv ? ui.panel : ui.bg; border.color: ui.line }
        header: C.Label {
            textFormat: Text.PlainText
            color: ui.tv ? ui.fg : restore.palette.windowText
            text: restore.title
            leftPadding: restore.padding; topPadding: restore.padding
            font.pixelSize: (ui.tv ? 25 : 19)*ui.scale; font.weight: Font.DemiBold
        }
        onOpened: if (ui.tv) cancelRestore.takeFocus()
        closePolicy: C.Popup.CloseOnEscape
        onRejected: setup.back()
        function sync() {
            if (ui.launching) return
            if (client.restoring && !restore.visible) restore.open()
            else if (!client.restoring && restore.visible) ui.dismissForSwitch(restore)
        }
        Connections {
            target: client
            function onChanged() {
                if (client.retrying || (!client.signedIn && !client.busy && client.error))
                    ui.finishLaunch()
                restore.sync()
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
            SpinningMark {
                visible: restore.visible && !client.retrying
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredHeight: 52*ui.scale
                Layout.preferredWidth: Layout.preferredHeight
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                Layout.fillWidth: ui.tv
                AdaptiveButton {
                    id: cancelRestore
                    Layout.fillWidth: ui.tv
                    title: qsTr("Cancel")
                    tvRight: retryRestore.visible ? retryRestore.item : null
                    onTriggered: setup.back()
                }
                AdaptiveButton {
                    id: retryRestore
                    Layout.fillWidth: ui.tv
                    primary: true
                    visible: client.retrying
                    title: qsTr("Retry now")
                    tvLeft: cancelRestore.item
                    onTriggered: { cancelRestore.takeFocus(); client.retryNow() }
                }
            }
        }
    }
    Finder { id: finder }
    ConfirmAction {
        id: openLink
        objectName: "confirmLink"
        // The app that was picked for this link. Empty takes the usual one.
        property string app: ""
        readonly property string player: client.playerStatus ? app || client.linkApp(message) || "Browser" : ""
        function ask(url, picked) {
            if (visible) return
            app=picked
            message=url
            open()
        }
        title: client.settings.disposableLinks ? client.qubes.linkTitle(message) :
               player==="Browser" ? qsTr("Open in the browser?") : qsTr("Open in %1?").arg(player)
        message: ""
        action: qsTr("Open")
        onAccepted: client.launch(message,player)
        onClosed: { message=""; app="" }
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
