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
    readonly property bool canSetBanner: mine && plugin.bannersAvailable && !client.me?.is_bot
                                           && !(client.me?.roles || "").split(" ").includes("system_guest")
    readonly property var activity: {
        const revision = plugin.revision
        return person.id ? plugin.person(person.id) : ({})
    }
    readonly property var presence: ["online", "away", "dnd", "offline"]
    readonly property var words: [qsTr("Online"), qsTr("Away"), qsTr("Do not disturb"),
                                  mine ? qsTr("Invisible") : qsTr("Offline")]
    readonly property string name: person.nickname || [person.first_name, person.last_name].filter(Boolean).join(" ") || person.username || ""
    readonly property var durations: ["thirty_minutes", "one_hour", "four_hours", "today", "this_week", "dont_clear"]
    function profile(user) {
        if (!user?.id) return
        extras.profile(user)
        plugin.profile(user.id)
        profileSheet.open()
    }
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
        function onNotice(message) { ui.toast(message) }
        function onCommandLink(link) { commandLink.url = link; commandLink.open() }
        function onRefreshRequested() { client.refreshMe() }
        function onProfileSaved() { editSheet.close(); statusSheet.close() }
        function onFormOpened(form) { integration.form = form; integration.open() }
        function onFormClosed() { integration.close(); integration.form = ({}) }
        function onCloseViews() {
            integration.form = ({})
            commandLink.url = ""
            plugin.bannerEditor.cancel()
            for (const popup of [integration, commandLink, extensions, profileSheet, editSheet, statusSheet, imageFile, removeBanner])
                popup.close()
        }
        function onAdminReady(uid) {
            extensions.close()
            profileSheet.close()
            manager.show(uid)
        }
    }

    ExtraAdmin { id: manager }
    ExtraForm { id: integration }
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

    ExtraSheet {
        id: profileSheet
        objectName: "profileSheet"
        title: hub.mine ? qsTr("Your profile") : qsTr("Profile")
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
            BannerPicture {
                objectName: "profileBanner"
                width: profileBody.width
                height: Math.round(profileSheet.bodyWidth / 3)
                visible: !!picture && !failed
                playing: profileSheet.visible && !bannerEditor.visible && client.settings.autoplayGifs
                picture: profileSheet.visible ? (hub.activity.banner || "") : ""
                crop: hub.activity.bannerCrop || []
            }
            Item {
                width: profileBody.width
                height: Math.max(avatar.height, names.implicitHeight)
                Avatar {
                    id: avatar
                    anchors.verticalCenter: parent.verticalCenter
                    size: Math.round(64 * ui.scale)
                    user: hub.person
                }
                Column {
                    id: names
                    x: avatar.width + Math.round(14 * ui.scale)
                    width: Math.max(0, parent.width - x)
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    ExtraText {
                        width: parent.width
                        text: hub.name
                        font.pixelSize: Math.round(21 * ui.scale)
                        font.weight: Font.DemiBold
                    }
                    ExtraText {
                        width: parent.width
                        color: ui.muted
                        text: ["@" + (hub.person.username || ""), hub.words[hub.presence.indexOf(hub.state.presence)],
                               hub.person.is_bot ? qsTr("Bot") : ""].filter(Boolean).join(" · ")
                    }
                }
            }
            ExtraText {
                width: profileBody.width
                visible: !!text
                text: hub.person.position || hub.person.bot_description || ""
            }
            ExtraText {
                width: profileBody.width
                visible: !!text
                text: [hub.state.custom.glyph || "", hub.state.custom.text].filter(Boolean).join(" ")
            }
            ExtraText {
                width: profileBody.width
                visible: !!text
                text: hub.state.localTime || ""
                color: ui.muted
            }
            ExtraText {
                width: profileBody.width
                readonly property double lastSeen: Math.max(hub.state.last || 0, hub.activity.seen || 0)
                visible: hub.state.presence === "offline" && !hub.mine && !hub.person.is_bot && lastSeen > 0
                text: qsTr("Last online %1").arg(extras.localDate(lastSeen))
                color: ui.muted
            }
            ExtraText {
                width: profileBody.width
                visible: !!text
                color: ui.accent
                font.weight: Font.DemiBold
                text: [hub.activity.live ? qsTr("Live") : "",
                        hub.activity.voice ? (hub.activity.muted ? qsTr("Voice muted") : qsTr("In voice")) : "",
                        hub.activity.activity || (hub.activity.game ? qsTr("Playing %1").arg(hub.activity.game) : ""),
                        hub.activity.badge].filter(Boolean).join(" · ")
            }
            Kirigami.Separator { width: profileBody.width }
            Flow {
                visible: !hub.mine
                width: profileBody.width
                spacing: 6
                Button {
                    text: qsTr("Message")
                    icon.name: "mail-message-new"
                    highlighted: true
                    onClicked: { profileSheet.close(); client.direct(hub.person.id) }
                }
                Button {
                    text: qsTr("Mention")
                    icon.name: "mail-flag"
                    onClicked: { profileSheet.close(); client.mention(hub.person.username) }
                }
                Button {
                    visible: hub.isAdmin && !hub.person.is_bot && !client.isDemo
                    text: qsTr("Manage")
                    icon.name: "configure"
                    onClicked: extras.openAdmin(hub.person.id)
                }
                Button {
                    visible: hub.isAdmin && !!hub.activity.hasBanner && !client.isDemo
                    text: qsTr("Remove banner")
                    onClicked: removeBanner.open()
                }
            }
            Flow {
                id: statusActions
                spacing: Math.round(8*ui.scale)
                visible: hub.mine && !client.isDemo
                width: profileBody.width
                enabled: !hub.state.saving
                ComboBox {
                    Accessible.name: qsTr("Presence")
                    width: statusActions.width >= statusButton.implicitWidth + 128*ui.scale
                        ? statusActions.width - statusButton.implicitWidth - statusActions.spacing : statusActions.width
                    model: hub.words
                    currentIndex: hub.presence.indexOf(hub.state.presence)
                    displayText: currentIndex < 0 ? qsTr("Set presence") : currentText
                    onActivated: extras.setPresence(hub.presence[currentIndex])
                }
                Button { id: statusButton; icon.name: "face-smile"; text: qsTr("Set status"); onClicked: hub.editStatus() }
            }
            Flow {
                visible: hub.mine && !client.isDemo
                width: profileBody.width
                spacing: 6
                enabled: !hub.state.saving
                Button { icon.name: "document-edit"; text: qsTr("Edit profile"); onClicked: hub.editProfile() }
                Button {
                    icon.name: "image-x-generic"
                    text: qsTr("Picture")
                    onClicked: { imageFile.banner = false; imageFile.open() }
                }
                Button {
                    visible: hub.canSetBanner
                    text: hub.activity.hasBanner ? qsTr("Change banner") : qsTr("Banner")
                    icon.name: "image-x-generic"
                    onClicked: { imageFile.banner = true; imageFile.open() }
                }
                Button {
                    visible: hub.canSetBanner && hub.activity.bannerType === "image/gif"
                    enabled: !!hub.activity.banner
                    text: qsTr("Adjust banner")
                    icon.name: "transform-crop"
                    onClicked: plugin.bannerEditor.adjust()
                }
                Button { visible: !!hub.activity.hasBanner; text: qsTr("Remove banner"); onClicked: removeBanner.open() }
                Button { text: qsTr("Plugins"); icon.name: "plugins"; onClicked: hub.plugins() }
                Button { visible: hub.isAdmin; text: qsTr("Server admin"); icon.name: "configure"; onClicked: hub.admin() }
            }
            ExtraText {
                width: profileBody.width
                visible: hub.mine && client.isDemo
                color: ui.muted
                text: qsTr("Sign in to change your picture, profile or status.")
            }
            ExtraText {
                width: profileBody.width
                visible: !!text
                text: (hub.activity.awards || []).join(" · ")
                font.weight: Font.DemiBold
            }
            ExtraText {
                objectName: "profileRanks"
                width: profileBody.width
                color: ui.muted
                visible: !!text
                text: (hub.activity.rows || []).map(row=>[row.title, row.board, row.rank ? "#"+row.rank : ""]
                    .filter(Boolean).join(" · ")).filter(Boolean).join("\n")
            }
        }
    }

    BannerEditor { id: bannerEditor }
    Native.FileDialog {
        id: imageFile
        property bool banner
        title: banner ? qsTr("Choose a profile banner") : qsTr("Upload profile picture")
        nameFilters: [qsTr("Images (*.jpg *.jpeg *.png *.gif)")]
        acceptLabel: banner ? qsTr("Preview") : qsTr("Upload")
        onAccepted: {
            if (banner) plugin.bannerEditor.choose(selectedFile.toString())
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
                delegate: Button {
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
        TextField { id: emoji; Layout.fillWidth: true; placeholderText: "speech_balloon"; maximumLength: 64 }
        ExtraText { text: qsTr("Status") }
        TextField { id: activityText; Layout.fillWidth: true; placeholderText: qsTr("What are you doing?"); maximumLength: 100 }
        ExtraText { text: qsTr("Clear after") }
        ComboBox {
            id: expire
            Layout.fillWidth: true
            model: [qsTr("30 minutes"), qsTr("1 hour"), qsTr("4 hours"), qsTr("Today"), qsTr("This week"), qsTr("Never")]
        }
        Button {
            visible: !!(hub.state.custom.text || hub.state.custom.emoji)
            text: qsTr("Clear status now")
            enabled: !statusSheet.busy
            onClicked: extras.clearStatus()
        }
    }
}
