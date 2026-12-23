pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Native
import org.kde.kirigami as Kirigami

Item {
    id: hub
    readonly property var state: extras.state
    readonly property var person: state.user
    readonly property bool mine: !!person.id && client.myId === person.id
    readonly property bool isAdmin: (client.me?.roles || "").split(" ").includes("system_admin")
    readonly property var look: ui.lookOf(person.id)
    readonly property color accent: {
        const chosen = ui.onDark(ui.bg) ? look.accentOnDark : look.accentOnLight
        return chosen || ui.accent
    }
    readonly property var rank: { const revision = plugin.peopleRevision; return person.id ? plugin.rankCard(person.id) : ({}) }
    readonly property bool canSetBanner: mine && plugin.bannersAvailable && !client.me?.is_bot
                                           && !(client.me?.roles || "").split(" ").includes("system_guest")
    readonly property var activity: {
        const revision = plugin.revision
        return person.id ? plugin.person(person.id) : ({})
    }
    readonly property var stream: activity.handle ? plugin.streams.find(s => s.handle === activity.handle) : null
    readonly property bool twitch: stream?.source === "twitch"
    property double clock: Date.now()
    Timer {
        running: ui.visible && client.signedIn && (profileSheet.visible || memberPane.visible || ui.showPeople)
        repeat: true
        interval: 60000 - hub.clock % 60000
        onRunningChanged: if (running) { hub.clock = Date.now(); extras.refreshProfileClock() }
        onTriggered: { hub.clock = Date.now(); extras.refreshProfileClock() }
    }
    readonly property var presence: ["online", "away", "dnd", "offline"]
    readonly property var words: [qsTr("Online"), qsTr("Away"), qsTr("Do not disturb"),
                                  mine ? qsTr("Invisible") : qsTr("Offline")]
    readonly property string name: person.nickname || [person.first_name, person.last_name].filter(Boolean).join(" ") || person.username || ""
    readonly property var durations: ["thirty_minutes", "one_hour", "four_hours", "today", "this_week", "dont_clear"]
    function profile(user) {
        if (!user?.id) return
        clock = Date.now()
        profileBody.column = 0
        biography.expanded = false
        plugin.profile(user.id)
        extras.profile(user)
        profileSheet.open()
    }
    function members() { memberPane.open() }
    function returnToChat() { profileSheet.close(); memberPane.close() }
    function admin() { extras.openAdmin("") }
    function plugins() {
        extras.loadPlugins()
        extensions.open()
    }
    function editStatus() {
        emoji.text = state.custom.emoji || "speech_balloon"
        activityText.text = state.custom.text || ""
        expire.currentIndex = Math.max(0, durations.indexOf(state.custom.duration || "today"))
        statusSheet.open()
    }
    function editProfile() {
        nick.text = person.nickname || ""
        first.text = person.first_name || ""
        last.text = person.last_name || ""
        bio.text = person.position || ""
        editSheet.open()
    }

    Connections {
        target: extras
        function onLastSeenRequested(uid) { plugin.lastSeen(uid) }
        function onNotice(message) { ui.toast(message) }
        function onCommandLink(link) { commandLink.url = link; commandLink.open() }
        function onRefreshRequested() { client.refreshMe() }
        function onProfileSaved() { editSheet.close(); statusSheet.close() }
        function onFormOpened(form) { integration.form = form; integration.open() }
        function onFormClosed() { integration.close(); integration.form = ({}) }
        function onCloseViews() {
            integration.form = ({})
            commandLink.url = ""
            imageFile.close()
            for (const field of [nick, first, last, bio, activityText, emoji]) field.clear()
            plugin.bannerEditor.cancel()
            plugin.rowEditor.cancel()
            for (const popup of [integration, commandLink, extensions, presenceMenu, profileSheet, editSheet, statusSheet, removeBanner,
                                  memberPane, statusEmoji, lookEditor, removeLook])
                ui.dismissForSwitch(popup)
        }
        function onAdminReady(uid) {
            extensions.close()
            profileSheet.close()
            manager.show(uid)
        }
    }

    ExtraAdmin { id: manager }
    ExtraForm { id: integration }
    Dialog {
        id: memberPane
        objectName: "memberPane"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(420*ui.scale, ui.width-40)
        height: Math.min(630*ui.scale, ui.height-40)
        padding: 1
        modal: true
        focus: true
        onOpened: Qt.callLater(memberList.focusFirst)
        background: Rectangle { color: ui.panel; border.color: ui.line; radius: 12*ui.scale }
        contentItem: People { id: memberList; compact: true; onDismiss: memberPane.close() }
    }
    ExtraSheet {
        id: commandLink
        property string url
        title: qsTr("Open command result?")
        primary: qsTr("Open")
        onSubmitted: { close(); client.openLink(url) }
        ExtraText { text: commandLink.url }
    }

    ExtraSheet {
        id: extensions
        title: qsTr("Server plugins")
        preferred: 500
        ExtraText {
            text: qsTr("Use slash commands, message actions and forms in chat. The Matty Plugin also has its own panel.")
            color: ui.muted
        }
        Button {
            visible: hub.isAdmin && !client.isDemo
            text: qsTr("Manage Matty Plugin")
            icon.name: "configure"
            onClicked: hub.admin()
        }
        ExtraText { visible: !!text; text: hub.state.pluginNote || "" }
        Repeater {
            model: hub.state.installed
            delegate: ColumnLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 3
                Kirigami.Separator { Layout.fillWidth: true }
                ExtraText {
                    text: parent.modelData.id === "ceo.villa.matty" ? plugin.name : parent.modelData.id
                    font.weight: Font.DemiBold
                }
                ExtraText {
                    color: ui.muted
                    text: [parent.modelData.version, parent.modelData.id === "ceo.villa.matty" ?
                           qsTr("Native panel") : qsTr("Standard integrations")].filter(Boolean).join(" · ")
                }
            }
        }
    }

    component ProfileButton: Button {
        font.pixelSize: Math.round(14 * ui.scale)
        height: client.bigscreen ? Math.max(implicitHeight, 34 * ui.scale) : implicitHeight
    }
    component ProfileAction: PanelButton {
        id: action
        mediaAction: true
        font.pixelSize: Math.round((client.bigscreen ? 18 : 14) * ui.scale)
        width: client.bigscreen ? Math.max(profileBody.half, implicitWidth) : implicitWidth
        height: client.bigscreen ? implicitHeight : Math.max(implicitBackgroundHeight + topInset + bottomInset,
                                                           implicitContentHeight + topPadding + bottomPadding)
        onVisibleChanged: if (client.bigscreen && profileSheet.opened) Qt.callLater(profileBody.reveal)
        onEnabledChanged: if (client.bigscreen && profileSheet.opened) Qt.callLater(profileBody.reveal)
        Keys.onPressed: event => profileBody.navigate(action, event)
    }
    ExtraSheet {
        id: profileSheet
        objectName: "profileSheet"
        initialFocus: hub.mine ? null : messageButton
        title: hub.mine ? qsTr("Your profile") : qsTr("Profile")
        tvClose: PanelButton {
            id: closeProfile
            objectName: "profileClose"
            mediaAction: true
            text: qsTr("Close")
            icon.name: "window-close"
            Keys.onPressed: event => profileBody.navigate(closeProfile, event)
            onClicked: profileSheet.reject()
        }
        onActiveFocusChanged: if (activeFocus && client.bigscreen) Qt.callLater(profileBody.reveal)
        onClosed: { extras.closeProfile(); plugin.closeProfile() }
        error: hub.state.profileError || ""
        preferred: 456
        // The profile is one stable child of the sheet. Use an ordinary
        // positioner for changing profile data, with one-way width -> height
        // sizing for the banner, wrapped text, and multi-line button rows.
        Column {
            id: profileBody
            objectName: "profileBody"
            Layout.preferredWidth: profileSheet.bodyWidth
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: implicitHeight
            spacing: Math.round(10 * ui.scale)
            readonly property int gap: client.bigscreen ? spacing : 6
            readonly property real half: Math.floor((width - gap) / 2)
            property int column: 0

            // Read the rows actually laid out by Flow. Visible controls vary
            // with permissions, live activity and whether this is our profile.
            function groups() {
                const rows = []
                if (camera.visible && camera.enabled) rows.push([camera])
                if (bioToggle.visible) rows.push([bioToggle])
                for (const area of [activityActions, guestActions, statusActions, ownActions]) {
                    if (!area.visible || !area.enabled) continue
                    let y = null
                    for (let n = 0; n < area.children.length; ++n) {
                        const button = area.children[n]
                        if (!button.visible || !button.enabled) continue
                        if (button.y !== y) rows.push([])
                        y = button.y
                        rows[rows.length-1].push(button)
                    }
                }
                for (let i = 0; i < ranks.rows.count; ++i) {
                    const row = ranks.rows.itemAt(i)
                    if (row?.visible) rows.push([row])
                }
                rows.push([profileSheet.tvCloseButton])
                return rows
            }
            function navigate(item, event) {
                if (!client.bigscreen) return
                const key = event.key
                if (key === Qt.Key_Select || key === Qt.Key_Return || key === Qt.Key_Enter) {
                    event.accepted = true
                    if (!event.isAutoRepeat) item.click()
                    return
                }
                if (![Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down].includes(key)) return
                event.accepted = true
                const rows = groups()
                const i = rows.findIndex(row => row.includes(item))
                if (i < 0) {
                    profileSheet.tvCloseButton?.forceActiveFocus(Qt.TabFocusReason)
                    return
                }
                const row = rows[i]
                const j = row.indexOf(item)
                if (key === Qt.Key_Left || key === Qt.Key_Right) {
                    const step = Qt.application.layoutDirection === Qt.RightToLeft ? -1 : 1
                    const next = j + (key === Qt.Key_Left ? -step : step)
                    if (row[next]) {
                        column = next
                        row[next].forceActiveFocus(Qt.TabFocusReason)
                    }
                    return
                }
                // A full-width award or a short row shouldn't forget the
                // preferred column when the next row has several actions.
                if (row.length > 1) column = j
                const dir = key === Qt.Key_Down ? 1 : -1
                const view = profileSheet.contentItem.contentItem
                if (rows.length === 1) {
                    view.contentY = Math.max(0, Math.min(view.contentHeight - view.height,
                                                         view.contentY + dir * view.height * .8))
                    return
                }
                const next = rows[(i + dir + rows.length) % rows.length]
                if (!i && dir < 0) view.contentY = 0
                next[Math.min(column, next.length-1)]?.forceActiveFocus(Qt.TabFocusReason)
            }
            function reveal() {
                if (!client.bigscreen || !profileSheet.opened || !profileSheet.activeFocus) return
                const item = ui.activeFocusItem
                if (item === profileSheet.tvCloseButton) return
                // A live update can move an action below the fold, hide it
                // or replace the focused award delegate altogether.
                if (groups().some(row => row.includes(item))) profileSheet.reveal(item)
                else profileSheet.tvCloseButton?.forceActiveFocus(Qt.TabFocusReason)
            }
            onPositioningComplete: if (client.bigscreen && profileSheet.opened) Qt.callLater(reveal)
            Item {
                id: header
                objectName: "profileHeader"
                width: profileBody.width
                readonly property bool hasBanner: !!banner.picture && !banner.failed
                readonly property int inset: Math.round((hasBanner ? 14 : 2) * ui.scale)
                readonly property real infoHeight: Math.max(avatar.height, names.implicitHeight)
                readonly property real infoTop: height - inset - infoHeight
                height: Math.max(hasBanner ? Math.round(width / 3) : 0, infoHeight + 2 * inset)

                BannerPicture {
                    id: banner
                    objectName: "profileBanner"
                    anchors.fill: parent
                    visible: header.hasBanner
                    playing: profileSheet.visible && client.settings.autoplayGifs
                    covered: !ui.visible || ui.visibility === Window.Minimized || !profileSheet.activeFocus
                             || imageFile.visible || bannerEditor.visible || lookEditor.visible
                             || (profileSheet.contentItem?.contentItem?.contentY || 0) >= height
                    picture: profileSheet.visible ? (hub.activity.banner || "") : ""
                    crop: hub.activity.bannerCrop || []
                }
                // Follow the text block when names wrap. Keep the top of
                // the chosen crop clear and use the same fade for each GIF frame.
                Rectangle {
                    objectName: "profileFade"
                    visible: header.hasBanner
                    anchors.fill: parent
                    gradient: Gradient {
                        GradientStop { position: 0; color: "#00060b14" }
                        GradientStop {
                            position: Math.max(0, header.infoTop - 52 * ui.scale) / header.height
                            color: "#00060b14"
                        }
                        GradientStop { position: header.infoTop / header.height; color: "#9e060b14" }
                        GradientStop { position: 1; color: "#d4060b14" }
                    }
                }
                Rectangle {
                    visible: header.hasBanner
                    anchors.fill: avatar
                    anchors.margins: -2
                    radius: width / 2
                    color: ui.panel
                    border.color: "#baffffff"
                    border.width: 2
                }
                Avatar {
                    id: avatar
                    objectName: "profileAvatar"
                    x: header.inset
                    y: header.infoTop + (header.infoHeight - height) / 2
                    size: Math.round(64 * ui.scale)
                    user: hub.person
                    status: hub.state.presence || ""
                    extra: hub.activity
                    TapHandler {
                        enabled: camera.visible && camera.enabled
                        onTapped: camera.click()
                    }
                }
                ActionIcon {
                    id: camera
                    objectName: "changeProfilePicture"
                    mediaAction: true
                    readonly property bool nativeKeys: client.bigscreen
                    Keys.onPressed: event => profileBody.navigate(camera, event)
                    anchors.top: avatar.top
                    anchors.right: avatar.right
                    anchors.rightMargin: -Math.round(5 * ui.scale)
                    visible: hub.mine && !client.isDemo
                    enabled: !hub.state.saving
                    width: Math.round((client.bigscreen ? 39 : 29) * ui.scale)
                    height: width
                    padding: Math.round(6 * ui.scale)
                    glyph: "camera-photo"
                    tip: qsTr("Change picture")
                    background: Rectangle {
                        radius: width / 2
                        color: camera.tvFocus ? ui.accent : ui.panel
                        border.color: camera.hovered || camera.activeFocus ? ui.accent : ui.line
                    }
                    onClicked: { imageFile.target = ""; imageFile.open() }
                }
                Column {
                    id: names
                    x: avatar.x + avatar.width + Math.round(14 * ui.scale)
                    width: Math.max(0, parent.width - x - header.inset)
                    y: header.infoTop + (header.infoHeight - height) / 2
                    spacing: 2
                    ExtraText {
                        width: parent.width
                        objectName: "profileName"
                        color: header.hasBanner ? "white" : ui.nameColor(hub.person.id, ui.bg, ui.fg)
                        text: hub.name
                        font.pixelSize: Math.round(21 * ui.scale)
                        font.weight: Font.DemiBold
                    }
                    ExtraText {
                        width: parent.width
                        color: header.hasBanner ? "#edf2fa" : ui.muted
                        objectName: "profileHandle"
                        text: ["@" + (hub.person.username || ""), hub.words[hub.presence.indexOf(hub.state.presence)],
                               hub.person.is_bot ? qsTr("Bot") : ""].filter(Boolean).join(" · ")
                    }
                    ExtraText {
                        width: parent.width
                        visible: !!text
                        objectName: "profileClock"
                        text: hub.mine ? "" : hub.state.localTime || ""
                        color: header.hasBanner ? "#edf2fa" : ui.muted
                    }
                }
            }
            ExtraText {
                id: biography
                property bool expanded: false
                width: profileBody.width
                visible: !!text
                maximumLineCount: expanded ? 2147483647 : 4
                elide: expanded ? Text.ElideNone : Text.ElideRight
                text: [hub.person.position, hub.person.is_bot ? hub.person.bot_description : ""].filter(Boolean).join("\n")
                TapHandler {
                    enabled: bioToggle.visible
                    onTapped: biography.expanded = !biography.expanded
                }
            }
            ProfileAction {
                id: bioToggle
                objectName: "expandProfileBio"
                visible: biography.visible && (biography.expanded || biography.truncated)
                text: biography.expanded ? qsTr("Show less") : qsTr("Show more")
                flat: true
                onClicked: biography.expanded = !biography.expanded
            }
            ExtraText {
                width: profileBody.width
                visible: !!text
                text: hub.activity.badge === "live" ? "" : [hub.state.custom.glyph, hub.state.custom.text].filter(Boolean).join(" ")
            }
            ExtraText {
                width: profileBody.width
                readonly property double lastSeen: Math.max(hub.state.last || 0, hub.activity.seen || 0)
                objectName: "profileLastSeen"
                readonly property string when: lastSeen > 0 ? extras.lastOnline(lastSeen, hub.clock) : ""
                visible: hub.state.presence === "offline" && !hub.mine && !hub.person.is_bot && !!when
                text: qsTr("Last online %1").arg(when)
                color: ui.muted
            }
            ExtraText {
                width: profileBody.width
                visible: !!text
                color: ui.fg
                font.weight: Font.DemiBold
                objectName: "profileActivity"
                text: [hub.activity.live ? qsTr("Live") : "", avatar.voiceLabel, hub.activity.activity,
                       hub.activity.badge === "birthday" && !hub.state.custom.text ? qsTr("Birthday") : ""]
                      .filter(Boolean).join(" · ")
            }
            ExtraText {
                width: profileBody.width
                color: ui.muted
                visible: !!text
                text: hub.activity.steamGame ? [qsTr("Steam"), hub.activity.steamName,
                         hub.activity.steamGame !== hub.activity.game && hub.activity.steamGame !== hub.activity.activity
                         ? hub.activity.steamGame : ""].filter(Boolean).join(" · ") : ""
            }
            Flow {
                id: activityActions
                width: profileBody.width
                spacing: profileBody.gap
                readonly property bool watch: !!hub.stream && !client.isDemo &&
                    (!hub.twitch || /^[a-z0-9_]{1,25}$/.test(hub.stream.twitchLogin || ""))
                readonly property bool steam: !!hub.activity.steamUrl && !client.isDemo
                visible: watch || steam
                ProfileAction {
                    id: watchButton
                    objectName: "watchProfile"
                    visible: activityActions.watch
                    readonly property bool playing: hub.twitch && client.twitch.site===client.site &&
                        client.twitch.login===hub.stream.twitchLogin
                    readonly property string actionName: !hub.twitch ? qsTr("Open live stream") :
                        playing ? (client.twitch.waiting ? qsTr("Cancel") : qsTr("Return to Twitch")) : qsTr("Open Twitch")
                    Accessible.name: actionName
                    text: client.bigscreen ? "" : actionName
                    icon.name: client.bigscreen && playing && client.twitch.waiting ? "process-stop" : "media-playback-start"
                    width: client.bigscreen ? (activityActions.steam ? profileBody.half : 56*ui.scale) : implicitWidth
                    onClicked: {
                        const stream = hub.stream
                        if (!stream) return
                        hub.returnToChat()
                        if (stream.source === "twitch") client.twitch.watch(stream.twitchLogin || "")
                        else { plugin.watch(stream.handle); ui.showPlugin(); plugin.selectSection(0) }
                    }
                }
                ProfileAction {
                    id: steamButton
                    objectName: "profileSteam"
                    visible: activityActions.steam
                    text: qsTr("Steam profile")
                    icon.name: "internet-web-browser"
                    onClicked: client.openLink(hub.activity.steamUrl)
                }
            }
            Rectangle {
                id: rankCard
                objectName: "profileRankCard"
                visible: hub.rank.level !== undefined
                width: profileBody.width
                height: rankWords.height + Math.round(20 * ui.scale)
                radius: Math.round(9 * ui.scale)
                color: Qt.alpha(hub.accent, .1)
                border.color: Qt.alpha(hub.accent, .35)
                Column {
                    id: rankWords
                    x: Math.round(12 * ui.scale)
                    y: Math.round(10 * ui.scale)
                    width: parent.width - 2 * x
                    spacing: Math.round(6 * ui.scale)
                    ExtraText {
                        width: parent.width
                        objectName: "profileLevel"
                        text: [qsTr("Level %1").arg(hub.rank.level || 0),
                               hub.rank.place ? qsTr("Rank %1").arg(hub.rank.place) : qsTr("Not ranked yet")].join("  ·  ")
                        font.weight: Font.DemiBold
                    }
                    Rectangle {
                        width: parent.width
                        height: Math.round(7 * ui.scale)
                        radius: height / 2
                        color: Qt.alpha(ui.fg, .14)
                        Rectangle {
                            height: parent.height
                            width: hub.rank.progress ? Math.max(height, parent.width * hub.rank.progress) : 0
                            radius: height / 2
                            color: hub.accent
                        }
                    }
                    ExtraText {
                        width: parent.width
                        color: ui.muted
                        text: [qsTr("%1 of %2 XP to level %3").arg(hub.rank.xp || 0).arg(hub.rank.needed || 0).arg((hub.rank.level || 0) + 1),
                               hub.rank.messages === 1 ? qsTr("1 message counted") : qsTr("%1 messages counted").arg(hub.rank.messages || 0)].join("  ·  ")
                    }
                }
            }
            Kirigami.Separator { width: profileBody.width; visible: !client.bigscreen }
            Rectangle { width: profileBody.width; height: 1; color: ui.line; visible: client.bigscreen }
            Flow {
                id: guestActions
                visible: !hub.mine
                width: profileBody.width
                spacing: profileBody.gap
                ProfileAction {
                    id: messageButton
                    objectName: "profileMessage"
                    text: qsTr("Message")
                    icon.name: client.bigscreen ? "mail-message" : "mail-message-new"
                    highlighted: !client.bigscreen
                    onClicked: { const uid = hub.person.id; hub.returnToChat(); client.direct(uid) }
                }
                ProfileAction {
                    objectName: "profileMention"
                    text: qsTr("Mention")
                    icon.name: "mail-flag"
                    onClicked: { const name = hub.person.username; hub.returnToChat(); client.mention(name) }
                }
                ProfileAction {
                    objectName: "profileManage"
                    visible: hub.isAdmin && !hub.person.is_bot && !client.isDemo
                    text: qsTr("Manage")
                    icon.name: "configure"
                    onClicked: extras.openAdmin(hub.person.id)
                }
                ProfileAction {
                    objectName: "profileRemoveGuestBanner"
                    visible: hub.isAdmin && !!hub.activity.hasBanner && !client.isDemo
                    text: qsTr("Remove banner")
                    icon.name: client.bigscreen ? "window-close" : ""
                    onClicked: removeBanner.open()
                }
                ProfileAction {
                    objectName: "profileRemoveGuestLook"
                    visible: hub.isAdmin && Object.keys(hub.look).length > 0 && !client.isDemo
                    text: qsTr("Remove look")
                    icon.name: client.bigscreen ? "window-close" : ""
                    onClicked: removeLook.open()
                }
            }
            Flow {
                id: statusActions
                spacing: client.bigscreen ? profileBody.gap : Math.round(8*ui.scale)
                visible: hub.mine && !client.isDemo
                width: profileBody.width
                enabled: !hub.state.saving
                ComboBox {
                    visible: !client.bigscreen
                    Accessible.name: qsTr("Presence")
                    font.pixelSize: Math.round(14 * ui.scale)
                    height: statusButton.height
                    width: statusActions.width >= statusButton.implicitWidth + 128*ui.scale
                        ? statusActions.width - statusButton.implicitWidth - statusActions.spacing : statusActions.width
                    model: hub.words
                    currentIndex: hub.presence.indexOf(hub.state.presence)
                    displayText: currentIndex < 0 ? qsTr("Set presence") : currentText
                    onActivated: extras.setPresence(hub.presence[currentIndex])
                }
                ProfileAction {
                    id: presenceButton
                    objectName: "profilePresence"
                    visible: client.bigscreen
                    text: hub.words[hub.presence.indexOf(hub.state.presence)] || qsTr("Set presence")
                    Accessible.name: qsTr("Presence · %1").arg(text)
                    icon.name: "go-down"
                    onClicked: {
                        const overlay = Overlay.overlay
                        presenceMenu.popup(overlay, (overlay.width-presenceMenu.width)/2, (overlay.height-presenceMenu.height)/2)
                    }
                }
                ProfileAction {
                    id: statusButton
                    objectName: "profileStatus"
                    icon.name: client.bigscreen ? "smiley-add" : "face-smile"
                    text: qsTr("Set status")
                    onClicked: hub.editStatus()
                }
            }
            Flow {
                id: ownActions
                visible: hub.mine && !client.isDemo
                width: profileBody.width
                spacing: profileBody.gap
                enabled: !hub.state.saving
                ProfileAction { objectName: "profileEdit"; icon.name: "document-edit"; text: qsTr("Edit profile"); onClicked: hub.editProfile() }
                ProfileAction {
                    objectName: "profileSetBanner"
                    visible: hub.canSetBanner
                    text: hub.activity.hasBanner ? qsTr("Change banner") : qsTr("Banner")
                    icon.name: "image-x-generic"
                    onClicked: { imageFile.target = "banner"; imageFile.open() }
                }
                ProfileAction {
                    objectName: "profileAdjustBanner"
                    visible: hub.canSetBanner && hub.activity.bannerType === "image/gif"
                    enabled: !!hub.activity.banner
                    text: qsTr("Adjust banner")
                    icon.name: "transform-crop"
                    onClicked: plugin.bannerEditor.adjust()
                }
                ProfileAction {
                    objectName: "profileRemoveBanner"
                    visible: !!hub.activity.hasBanner
                    icon.name: client.bigscreen ? "window-close" : ""
                    text: qsTr("Remove banner")
                    onClicked: removeBanner.open()
                }
                ProfileAction {
                    objectName: "profileLook"
                    visible: hub.canSetBanner && plugin.looksOn
                    text: qsTr("Your look")
                    icon.name: "preferences-desktop-theme"
                    onClicked: lookEditor.edit()
                }
                ProfileAction { objectName: "profilePlugins"; text: qsTr("Plugins"); icon.name: "plugins"; onClicked: hub.plugins() }
                ProfileAction { objectName: "profileAdmin"; visible: hub.isAdmin; text: qsTr("Server admin"); icon.name: "configure"; onClicked: hub.admin() }
            }
            ExtraText {
                width: profileBody.width
                visible: hub.mine && client.isDemo
                color: ui.muted
                text: qsTr("Sign in to change your picture, profile or status.")
            }
            ExtraText {
                width: profileBody.width
                visible: ranks.visible
                text: qsTr("%1 awards").arg(plugin.name)
                font.weight: Font.DemiBold
            }
            ProfileAwards {
                id: ranks
                objectName: "profileRanks"
                width: profileBody.width
                records: plugin.profileAwards
                navigation: client.bigscreen ? profileBody : null
                onRecordsChanged: if (client.bigscreen && profileSheet.opened) Qt.callLater(profileBody.reveal)
            }
        }
    }
    WorkspaceMenu {
        id: presenceMenu
        objectName: "profilePresenceMenu"
        z: profileSheet.z + 1
        onOpened: {
            currentIndex = Math.max(0, hub.presence.indexOf(hub.state.presence))
            itemAt(currentIndex)?.forceActiveFocus(Qt.TabFocusReason)
        }
        onClosed: if (profileSheet.opened && presenceButton.visible && presenceButton.enabled)
            presenceButton.forceActiveFocus(Qt.TabFocusReason)
        component PresenceOption: WorkspaceAction {
            required property int choice
            text: hub.words[choice]
            icon.name: hub.state.presence === hub.presence[choice] ? "checkmark" : "user"
            onTriggered: extras.setPresence(hub.presence[choice])
        }
        PresenceOption { choice: 0 }
        PresenceOption { choice: 1 }
        PresenceOption { choice: 2 }
        PresenceOption { choice: 3 }
    }

    BannerEditor { id: bannerEditor }
    BannerEditor {
        id: rowEditor
        objectName: "rowEditor"
        editor: plugin.rowEditor
        aspect: 6
        subject: qsTr("picture")
        z: lookEditor.z + 1
    }
    LookEditor {
        id: lookEditor
        onPictureRequested: { imageFile.target = "row"; imageFile.open() }
    }
    ExtraSheet {
        id: removeLook
        property string userId
        title: qsTr("Remove %1’s look?").arg(hub.name)
        primary: qsTr("Remove")
        onAboutToShow: userId = hub.person.id
        onSubmitted: { close(); plugin.removeLook(userId) }
        ExtraText { text: qsTr("This removes their colors and the picture behind their name for everyone.") }
    }
    Native.FileDialog {
        id: imageFile
        // "" for the profile picture, "banner", or "row" for the picture behind a name.
        property string target
        readonly property bool previewed: target !== ""
        title: target === "row" ? qsTr("Choose a picture behind your name") :
               target === "banner" ? qsTr("Choose a profile banner") : qsTr("Upload profile picture")
        nameFilters: [qsTr("Images (*.jpg *.jpeg *.png *.gif)")]
        acceptLabel: previewed ? qsTr("Preview") : qsTr("Upload")
        onAccepted: {
            if (target === "row") plugin.rowEditor.choose(selectedFile.toString())
            else if (target === "banner") plugin.bannerEditor.choose(selectedFile.toString())
            else extras.avatar(selectedFile.toString())
        }
    }
    ExtraSheet {
        id: removeBanner
        property string userId
        title: hub.mine ? qsTr("Remove your banner?") : qsTr("Remove %1’s banner?").arg(hub.name)
        primary: qsTr("Remove")
        onAboutToShow: userId = hub.person.id
        onSubmitted: { close(); plugin.clearBanner(userId) }
        ExtraText { text: qsTr("This removes the banner from the server for everyone.") }
    }
    ExtraSheet {
        id: editSheet
        title: qsTr("Edit profile")
        busy: !!hub.state.saving
        error: hub.state.profileError || ""
        primary: qsTr("Save")
        onSubmitted: extras.updateProfile({nickname: nick.text, first_name: first.text, last_name: last.text, position: bio.text})
        ExtraText { text: qsTr("Display name") }
        TextField { id: nick; Layout.fillWidth: true; placeholderText: qsTr("Nickname"); maximumLength: 64 }
        RowLayout {
            Layout.fillWidth: true
            TextField { id: first; Layout.fillWidth: true; Layout.minimumWidth: 0; placeholderText: qsTr("First name"); maximumLength: 64 }
            TextField { id: last; Layout.fillWidth: true; Layout.minimumWidth: 0; placeholderText: qsTr("Last name"); maximumLength: 64 }
        }
        ExtraText { text: qsTr("About me") }
        TextField { id: bio; Layout.fillWidth: true; placeholderText: qsTr("A short introduction"); maximumLength: 128 }
    }
    ExtraSheet {
        id: statusSheet
        objectName: "statusSheet"
        title: qsTr("Custom status")
        busy: !!hub.state.saving
        error: hub.state.profileError || ""
        primary: qsTr("Save")
        canSubmit: !!(activityText.text.trim() || emoji.text.trim())
        onSubmitted: extras.setStatus(emoji.text, activityText.text, hub.durations[expire.currentIndex])
        Flow {
            Layout.fillWidth: true
            spacing: 6
            Repeater {
                model: [["calendar", qsTr("In a meeting"), 1], ["hamburger", qsTr("Out for lunch"), 0],
                        ["video_game", qsTr("Gaming"), 2], ["movie_camera", qsTr("Streaming"), 2],
                        ["palm_tree", qsTr("On vacation"), 4], ["face_with_thermometer", qsTr("Out sick"), 3]]
                delegate: ProfileButton {
                    required property var modelData
                    text: modelData[1]
                    onClicked: {
                        emoji.text = modelData[0]
                        activityText.text = modelData[1]
                        expire.currentIndex = modelData[2]
                    }
                }
            }
        }
        ExtraText { text: qsTr("Emoji name") }
        RowLayout {
            Layout.fillWidth: true
            TextField {
                id: emoji
                objectName: "statusEmojiName"
                Layout.fillWidth: true; Layout.minimumWidth: 0
                placeholderText: "speech_balloon"; maximumLength: 64
            }
            ProfileButton {
                objectName: "chooseStatusEmoji"
                text: extras.emojiVariant(emoji.text.trim().replace(/:/g, ""), "").symbol || qsTr("Choose")
                Accessible.name: qsTr("Choose an emoji")
                icon.name: "face-smile"
                onClicked: statusEmoji.pick()
            }
        }
        ExtraText { text: qsTr("Status") }
        TextField { id: activityText; Layout.fillWidth: true; placeholderText: qsTr("What are you doing?"); maximumLength: 100 }
        ExtraText { text: qsTr("Clear after") }
        ComboBox {
            id: expire
            Layout.fillWidth: true
            model: [qsTr("30 minutes"), qsTr("1 hour"), qsTr("4 hours"), qsTr("Today"), qsTr("This week"), qsTr("Never")]
        }
        ProfileButton {
            visible: !!(hub.state.custom.text || hub.state.custom.emoji)
            text: qsTr("Clear status now")
            enabled: !statusSheet.busy
            onClicked: extras.clearStatus()
        }
    }
    ExpressionPicker {
        id: statusEmoji
        objectName: "statusEmojiPicker"
        // KDE assigns dialogs a higher stacking order than ordinary popups.
        z: statusSheet.z + 1
        emojiOnly: true
        onInsert: value => emoji.text = value.trim().replace(/:/g, "")
    }
}
