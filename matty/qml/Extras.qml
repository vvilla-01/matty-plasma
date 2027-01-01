pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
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
    readonly property var rank: {
        const revision = plugin.peopleRevision
        if (!person.id) return {}
        const card = plugin.rankCard(person.id)
        if (card.level !== undefined) return card
        const listed = ui.levelOf(person)
        return listed < 0 ? {} : {level: listed}
    }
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
    // Mattermost has no word for a status that stays, and refuses one it doesn't know. The empty one is taken.
    readonly property var durations: ["thirty_minutes", "one_hour", "four_hours", "today", "this_week", ""]
    function profile(user) {
        if (!user?.id) return
        clock = Date.now()
        profileSheet.begin()
        plugin.profile(user.id)
        extras.profile(user)
        profileSheet.open()
    }
    function members() { memberPane.open() }
    function connections() { accounts.show() }
    readonly property bool watchersOpen: watcherList.visible
    function watchers(handle, under, then) { watcherList.show(handle, under, then) }
    function returnToChat() {
        watcherList.gone = false
        // Each gives the remote back to what was below it. On a television that happens at once: after
        // they have faded it would be taken from the chat or the player that has it by then. So does a
        // profile beside the chat of a stream: the rest of a mention would go to the other field.
        for (const popup of [profileSheet, watcherList, memberPane]) {
            if (client.bigscreen || client.streamChat.on || ui.profileAside) ui.dismissForSwitch(popup)
            else popup.close()
        }
        // A stream that fills the screen is in front of every page. It goes on in its bar.
        ui.dockStream()
    }
    function admin() { extras.openAdmin("") }
    function plugins() {
        extras.loadPlugins()
        extensions.open()
    }
    function editStatus() {
        const now = state.custom
        emoji.text = now.emoji || "speech_balloon"
        activityText.text = now.text || ""
        // Today for a new one, and for one set elsewhere until a date, which can't be chosen here.
        const until = durations.indexOf(now.emoji || now.text ? now.duration : "today")
        expire.currentIndex = until < 0 ? durations.indexOf("today") : until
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
            for (const field of [nick, first, last, bio, activityText, emoji]) field.clear()
            plugin.bannerEditor.cancel()
            plugin.rowEditor.cancel()
            watcherList.after = null
            for (const popup of [watcherList, integration, commandLink, extensions, ...profileSheet.menus, profileSheet, editSheet, statusSheet, removeBanner,
                                  memberPane, statusEmoji, lookEditor, removeLook, accounts])
                ui.dismissForSwitch(popup)
        }
        function onAdminReady(uid) {
            // On a television the account is a page over the profile, and Back leads to it again.
            const over = uid && client.bigscreen
            if (over && !(profileSheet.visible && hub.person.id === uid)) return
            extensions.close()
            if (!over) profileSheet.close()
            manager.show(uid)
        }
    }

    ExtraAdmin { id: manager }
    ExtraForm { id: integration }
    WatcherList { id: watcherList }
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
        background: Rectangle {
            color: client.bigscreen ? ui.bg : ui.panel
            border.color: ui.line
            border.width: client.bigscreen ? 0 : 1
            radius: client.bigscreen ? 0 : 12*ui.scale
        }
        PageFrame { popup: memberPane }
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
        objectName: "serverPlugins"
        title: qsTr("Server plugins")
        page: true
        glyph: "plugins"
        casual: true
        preferred: 500
        ExtraText {
            text: qsTr("Use slash commands, message actions and forms in chat. The Matty Plugin also has its own panel.")
            color: ui.muted
        }
        PanelButton {
            mediaAction: true; slim: true
            visible: hub.isAdmin && !client.isDemo
            text: qsTr("Manage Matty Plugin")
            icon.name: "configure"
            onClicked: hub.admin()
        }
        ExtraText { visible: !!text; text: hub.state.pluginNote || "" }
        Repeater {
            model: hub.state.installed
            delegate: ColumnLayout {
                id: listed
                required property var modelData
                // Listed under its own name. The one the server gives it is on its panel.
                readonly property bool matty: modelData.id === "ceo.villa.matty"
                Layout.fillWidth: true
                spacing: Math.round(10 * ui.scale)
                Kirigami.Separator { Layout.fillWidth: true }
                RowLayout {
                    spacing: Math.round(12 * ui.scale)
                    Item {
                        Layout.preferredWidth: Math.round(40 * ui.scale)
                        Layout.preferredHeight: Layout.preferredWidth
                        Image {
                            objectName: "pluginIcon"
                            anchors.fill: parent
                            visible: listed.matty
                            source: listed.matty ? "../matty.svg" : ""
                            sourceSize.width: 160
                            mipmap: true
                        }
                        MediaGlyph {
                            anchors.centerIn: parent
                            width: Math.round(24 * ui.scale)
                            height: width
                            glyph: listed.matty ? "" : "plugins"
                            ink: ui.muted
                        }
                    }
                    ColumnLayout {
                        spacing: Math.round(3 * ui.scale)
                        RowLayout {
                            spacing: Math.round(7 * ui.scale)
                            ExtraText {
                                objectName: "pluginName"
                                Layout.maximumWidth: Math.ceil(implicitWidth)
                                text: listed.matty ? qsTr("Matty Plugin") : listed.modelData.id
                                font.weight: Font.DemiBold
                            }
                            ExtraText {
                                objectName: "pluginVersion"
                                Layout.fillWidth: false
                                Layout.minimumWidth: implicitWidth
                                text: listed.modelData.version
                                color: ui.muted
                                font.pixelSize: Math.round((client.bigscreen ? 15 : 12) * ui.scale)
                            }
                            Item { Layout.fillWidth: true }
                            Label {
                                id: native
                                objectName: "pluginNative"
                                visible: listed.matty
                                text: qsTr("Native")
                                textFormat: Text.PlainText
                                color: ui.dark ? "#7ce6bc" : "#006644"
                                font.pixelSize: Math.round((client.bigscreen ? 15 : 12) * ui.scale)
                                font.weight: Font.DemiBold
                                topPadding: Math.round(3 * ui.scale)
                                bottomPadding: topPadding
                                leftPadding: Math.round(26 * ui.scale)
                                rightPadding: Math.round(10 * ui.scale)
                                background: Rectangle {
                                    radius: height / 2
                                    color: Qt.alpha(native.color, ui.dark ? .12 : .09)
                                    MediaGlyph {
                                        x: Math.round(8 * ui.scale)
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: client.bigscreen ? Math.round(14 * ui.scale) : ui.smallIcon
                                        height: width
                                        glyph: "checkmark"
                                        ink: native.color
                                    }
                                }
                            }
                        }
                        ExtraText {
                            objectName: "pluginAbout"
                            color: ui.muted
                            text: listed.matty ? qsTr("Matty’s companion on your server: live streams, clips, plans, voice channels and awards.")
                                               : qsTr("Standard integrations")
                        }
                    }
                }
            }
        }
    }

    component ProfileButton: PanelButton { mediaAction: true; slim: true }
    ProfileSheet {
        id: profileSheet
        owner: hub
        error: hub.state.profileError || (chatOver && !chat.asideOpen() ? qsTr("That chat is over.") : "")
        covered: bannerEditor.visible || lookEditor.visible || removeBanner.visible || removeLook.visible || accounts.visible
        onClosed: { extras.closeProfile(); plugin.closeProfile() }
        onBannerRemoval: removeBanner.open()
        onLookRemoval: removeLook.open()
        onLookEditing: lookEditor.edit()
        onAccountsWanted: accounts.show()
    }

    ConnectedAccounts { id: accounts }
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
        onPictureRequested: plugin.rowEditor.choose()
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
        objectName: "editSheet"
        title: qsTr("Edit profile")
        page: true
        glyph: "document-edit"
        busy: !!hub.state.saving
        error: hub.state.profileError || ""
        primary: qsTr("Save")
        onSubmitted: extras.updateProfile({nickname: nick.text, first_name: first.text, last_name: last.text, position: bio.text})
        ExtraText { text: qsTr("Display name") }
        EntryField { id: nick; objectName: "profileNickname"; placeholderText: qsTr("Nickname"); maximumLength: 64 }
        RowLayout {
            Layout.fillWidth: true
            spacing: (client.bigscreen ? 10 : 5) * ui.scale
            EntryField { id: first; objectName: "profileFirstName"; placeholderText: qsTr("First name"); maximumLength: 64 }
            EntryField { id: last; objectName: "profileLastName"; placeholderText: qsTr("Last name"); maximumLength: 64 }
        }
        ExtraText { text: qsTr("About me") }
        EntryField { id: bio; objectName: "profileAbout"; prose: true; placeholderText: qsTr("A short introduction"); maximumLength: 128 }
    }
    ExtraSheet {
        id: statusSheet
        objectName: "statusSheet"
        title: qsTr("Custom status")
        page: true
        glyph: "smiley-add"
        initialFocus: client.bigscreen ? activityText : null
        busy: !!hub.state.saving
        error: hub.state.profileError || ""
        primary: qsTr("Save")
        canSubmit: !!(activityText.text.trim() || emoji.text.trim())
        onSubmitted: extras.setStatus(emoji.text, activityText.text, hub.durations[expire.currentIndex])
        Flow {
            Layout.fillWidth: true
            spacing: (client.bigscreen ? 8 : 6) * ui.scale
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
        // On a television the picture is enough, and its button stands before the words.
        ExtraText { visible: !statusSheet.tvPage; text: qsTr("Emoji name") }
        RowLayout {
            visible: !statusSheet.tvPage
            Layout.fillWidth: true
            EntryField {
                id: emoji
                objectName: "statusEmojiName"
                placeholderText: "speech_balloon"; maximumLength: 64
            }
            ProfileButton {
                objectName: "chooseStatusEmoji"
                visible: !statusSheet.tvPage
                text: extras.emojiVariant(emoji.text.trim().replace(/:/g, ""), "").symbol || qsTr("Choose")
                Accessible.name: qsTr("Choose an emoji")
                icon.name: "face-smile"
                onClicked: statusEmoji.pick()
            }
        }
        ExtraText { text: qsTr("Status") }
        RowLayout {
            Layout.fillWidth: true
            spacing: (statusSheet.tvPage ? 10 : 0)*ui.scale
            ProfileButton {
                objectName: "statusEmojiButton"
                readonly property string symbol: extras.emojiVariant(emoji.text.trim().replace(/:/g, ""), "").symbol || ""
                visible: statusSheet.tvPage
                Layout.preferredWidth: symbol || !emoji.text ? 64*ui.scale : Math.min(implicitWidth, 190*ui.scale)
                Layout.preferredHeight: 54*ui.scale
                // One of the server's own goes by its name.
                text: symbol || emoji.text
                font.family: symbol ? "Noto Color Emoji" : ui.font.family
                Accessible.name: qsTr("Choose an emoji")
                icon.name: emoji.text ? "" : "smiley-add"
                onClicked: statusEmoji.pick()
            }
            ProfileButton {
                objectName: "statusNoEmoji"
                visible: statusSheet.tvPage && !!emoji.text
                Layout.preferredWidth: 54*ui.scale
                Layout.preferredHeight: 54*ui.scale
                Accessible.name: qsTr("No emoji")
                icon.name: "window-close"
                onClicked: emoji.clear()
            }
            EntryField { id: activityText; objectName: "statusText"; prose: true; placeholderText: qsTr("What are you doing?"); maximumLength: 100 }
        }
        ExtraText { text: qsTr("Clear after") }
        EntryChoice {
            id: expire
            objectName: "statusExpiry"
            Accessible.name: qsTr("Clear after")
            enabled: !statusSheet.busy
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
