import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts
import QtQuick.Templates as T
import org.kde.kirigami as Kirigami

// Somebody's profile, or the reader's own: the banner from edge to edge, who they are, what can be
// done, their level, what they are up to, and their awards.
ExtraSheet {
    id: sheet
    // Extras.qml, which knows the person and has the dialogs this opens.
    required property var owner
    readonly property bool mine: owner.mine
    readonly property var person: owner.person
    readonly property var activity: owner.activity
    readonly property var about: owner.state
    readonly property bool signedIn: !client.isDemo
    readonly property real gutter: Math.round(20 * ui.scale)
    readonly property color cardFace: ui.night && ui.theme === "System" ? ui.panel : ui.subtle
    readonly property int small: Math.round((client.bigscreen ? 15 : 13) * ui.scale)
    signal bannerRemoval()
    signal lookRemoval()
    signal lookEditing()
    signal accountsWanted()
    // Something of the owner's is over this sheet, so the banner holds still.
    property bool covered: false
    // Counts the interface pictures that came in.
    property int pictures: 0
    Connections {
        target: plugin
        enabled: sheet.visible
        function onImagesChanged() { ++sheet.pictures }
    }
    // While the server makes a new conversation the profile stays in front. Otherwise the cursor would
    // be back in some text field by then, and the first words of a private message with it.
    property bool opening: false
    // The name was pressed in the chat of a stream that is no longer there to be written in.
    property bool chatOver: false
    Connections {
        target: client
        enabled: sheet.opening
        function onDirectAnswered(opens) {
            sheet.opening = false
            if (opens) sheet.owner.returnToChat()
        }
    }
    onAboutToHide: {
        if (opening) client.stayHere()
        opening = false
    }

    function begin() {
        opening = chatOver = false
        body.column = 0
        biography.expanded = false
        bubble.expanded = false
        ranks.chosen = ""
    }
    // Two colours mixed, [part] of the second.
    function mixed(a: color, b: color, part: real): color {
        return Qt.rgba(a.r + (b.r - a.r) * part, a.g + (b.g - a.g) * part, a.b + (b.b - a.b) * part, 1)
    }

    objectName: "profileSheet"
    title: mine ? qsTr("Your profile") : qsTr("Profile")
    bare: true
    // Without a shader the banner keeps its corners, so the sheet does too.
    squareTop: header.hasBanner && GraphicsInfo.api === GraphicsInfo.Software
    initialFocus: mine ? null : messageButton
    preferred: client.bigscreen ? 540 : 440
    width: Math.min(preferred * ui.scale, (parent?.width || 1000) - 30)
    onActiveFocusChanged: if (activeFocus && client.bigscreen) Qt.callLater(body.reveal)
    tvClose: PanelButton {
        id: closeProfile
        objectName: "profileClose"
        mediaAction: true
        text: qsTr("Close")
        icon.name: "window-close"
        Keys.onPressed: event => body.navigate(closeProfile, event)
        onClicked: sheet.reject()
    }

    component Tile: ProfileTile {
        id: tile
        onVisibleChanged: if (client.bigscreen && sheet.opened) Qt.callLater(body.reveal)
        onEnabledChanged: if (client.bigscreen && sheet.opened) Qt.callLater(body.reveal)
        Keys.onPressed: event => body.navigate(tile, event)
    }
    component Card: Rectangle {
        x: sheet.gutter
        width: body.width - 2 * sheet.gutter
        radius: Math.round(14 * ui.scale)
        color: sheet.cardFace
    }
    // A small pill inside a card: Watch, or a page to open.
    component Pill: T.Button {
        id: pill
        property color face: Qt.alpha(ui.fg, .1)
        property color ink: ui.fg
        readonly property bool mediaFace: client.bigscreen
        readonly property bool nativeKeys: true
        readonly property bool lit: client.bigscreen && (activeFocus || down)
        readonly property color shownInk: lit ? (ui.onDark(ui.accent) ? "white" : "#111723") : ink
        implicitHeight: Math.round((client.bigscreen ? 46 : 34) * ui.scale)
        implicitWidth: Math.max(implicitHeight, marks.width + (word.visible ? Math.round((client.bigscreen ? 34 : 28) * ui.scale) : 0))
        height: implicitHeight
        width: implicitWidth
        hoverEnabled: !client.bigscreen
        focusPolicy: Qt.StrongFocus
        ToolTip.visible: !text && hovered && !client.bigscreen
        ToolTip.delay: 450
        ToolTip.text: Accessible.name
        Keys.onPressed: event => body.navigate(pill, event)
        Keys.onReturnPressed: event => { if (!event.isAutoRepeat) click() }
        Keys.onEnterPressed: event => { if (!event.isAutoRepeat) click() }
        onVisibleChanged: if (client.bigscreen && sheet.opened) Qt.callLater(body.reveal)
        background: Rectangle {
            radius: height / 2
            color: pill.lit ? ui.accent : pill.down ? Qt.darker(pill.face, 1.2) : pill.hovered ? Qt.tint(pill.face, "#1fffffff") : pill.face
            border.width: pill.lit || pill.visualFocus ? Math.ceil(2 * ui.scale) : 0
            border.color: pill.lit ? ui.fg : ui.accent
        }
        contentItem: Item {
            Row {
                id: marks
                anchors.centerIn: parent
                spacing: Math.round(7 * ui.scale)
                MediaGlyph {
                    visible: !!glyph
                    glyph: pill.icon.name
                    ink: pill.shownInk
                    width: Math.round((client.bigscreen ? 22 : 16) * ui.scale)
                    height: width
                    anchors.verticalCenter: parent.verticalCenter
                }
                Label {
                    id: word
                    visible: !!text
                    text: pill.text
                    textFormat: Text.PlainText
                    color: pill.shownInk
                    font.pixelSize: Math.round((client.bigscreen ? 17 : 14) * ui.scale)
                    font.weight: Font.DemiBold
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
    }

    // The profile is one stable child of the sheet. Use an ordinary
    // positioner for changing profile data, with one-way width -> height
    // sizing for the banner, wrapped text and the cards.
    Column {
        id: body
        objectName: "profileBody"
        Layout.preferredWidth: sheet.bodyWidth
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredHeight: implicitHeight
        bottomPadding: client.bigscreen ? Math.round(6 * ui.scale) : sheet.gutter
        spacing: Math.round(10 * ui.scale)
        property int column: 0

        // What the remote can reach, line by line from the top. What shows varies with
        // rights, live activity and whether this is the reader's own.
        function groups() {
            const lines = [[camera, bannerButton], [statusButton], [...links.icons, level], [bioToggle],
                           [messageButton, mentionButton, manageButton], [presenceButton],
                           [editButton], [lookButton], [accountsButton], [pluginsButton], [adminButton], [watchButton]]
            for (let i = 0; i < ranks.rows.count; ++i) {
                if (i % ranks.across === 0) lines.push([])
                lines[lines.length - 1].push(ranks.rows.itemAt(i))
            }
            lines.push([sheet.tvCloseButton])
            return lines.map(line => line.filter(item => item?.visible && item.enabled)).filter(line => line.length)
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
                sheet.tvCloseButton?.forceActiveFocus(Qt.TabFocusReason)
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
            // A full-width button or a short row shouldn't forget the
            // preferred column when the next row has several actions.
            if (row.length > 1) column = j
            const dir = key === Qt.Key_Down ? 1 : -1
            if (rows.length === 1) {
                sheet.flick.contentY = Math.max(0, Math.min(sheet.flick.contentHeight - sheet.flick.height,
                                                            sheet.flick.contentY + dir * sheet.flick.height * .8))
                return
            }
            const next = rows[(i + dir + rows.length) % rows.length]
            // Close is beside the page, not on it. On the way there comes what no stop brings into
            // view: the top above the first one, or what they're up to below the last.
            if (next.includes(sheet.tvCloseButton))
                sheet.flick.contentY = dir < 0 ? 0 : Math.max(0, sheet.flick.contentHeight - sheet.flick.height)
            next[Math.min(column, next.length-1)]?.forceActiveFocus(Qt.TabFocusReason)
        }
        function reveal() {
            if (!client.bigscreen || !sheet.opened || !sheet.activeFocus) return
            const item = ui.activeFocusItem
            if (item === sheet.tvCloseButton) return
            // A live update can move an action below the fold, hide it
            // or take the award the remote was on.
            if (!groups().some(row => row.includes(item))) sheet.tvCloseButton?.forceActiveFocus(Qt.TabFocusReason)
            else if (item.award) showAward(item)
            else sheet.reveal(item)
        }
        // With what it is for, which stands under them all.
        function showAward(square) {
            if (!sheet.opened || !square) return
            sheet.reveal(awardsEnd)
            sheet.reveal(square)
        }
        onPositioningComplete: if (client.bigscreen && sheet.opened) Qt.callLater(reveal)

        Item {
            id: header
            objectName: "profileHeader"
            width: body.width
            readonly property bool hasBanner: !!banner.picture && !banner.failed
            readonly property real band: Math.round(width / 3)
            readonly property real corner: Math.round(16 * ui.scale)
            // The band stays round at the top of the sheet while it scrolls away under it.
            readonly property real gone: Math.max(0, Math.min(band - corner, sheet.flick?.contentY || 0))
            height: Math.max(avatar.y + avatar.height, bubble.visible ? bubble.y + bubble.height : 0) + Math.round(2 * ui.scale)

            // Without a banner: their own colour, deep on a dark theme and soft on a light one.
            Rectangle {
                id: plainBand
                objectName: "profileBand"
                readonly property color base: (ui.dark ? sheet.owner.look.accentOnDark : sheet.owner.look.accentOnLight) || ui.personColor(sheet.person.id)
                y: header.gone
                width: parent.width
                height: header.band - header.gone
                topLeftRadius: header.corner
                topRightRadius: header.corner
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: ui.dark ? sheet.mixed(plainBand.base, "black", .38) : sheet.mixed(plainBand.base, "white", .08) }
                    GradientStop { position: 1; color: ui.dark ? sheet.mixed(plainBand.base, "black", .68) : sheet.mixed(plainBand.base, "white", .42) }
                }
            }
            BannerPicture {
                id: banner
                objectName: "profileBanner"
                width: parent.width
                height: header.band
                visible: header.hasBanner
                playing: sheet.visible && client.settings.autoplayGifs
                covered: !ui.visible || ui.visibility === Window.Minimized || !sheet.activeFocus
                         || client.choosing || sheet.covered || (sheet.flick?.contentY || 0) >= height
                picture: sheet.visible ? (sheet.activity.banner || "") : ""
                crop: sheet.activity.bannerCrop || []
                layer.enabled: ready && GraphicsInfo.api !== GraphicsInfo.Software
                layer.effect: MultiEffect {
                    maskEnabled: true
                    maskSource: bandShape
                    maskThresholdMin: .5
                    maskSpreadAtMin: 1
                }
            }
            Item {
                id: bandShape
                anchors.fill: banner
                layer.enabled: true
                visible: false
                Rectangle {
                    y: header.gone
                    width: parent.width
                    height: parent.height - y
                    topLeftRadius: header.corner
                    topRightRadius: header.corner
                }
            }
            ActionIcon {
                id: bannerButton
                objectName: "profileBannerMenu"
                readonly property bool nativeKeys: client.bigscreen
                readonly property bool own: sheet.owner.canSetBanner || (sheet.mine && !!sheet.activity.hasBanner)
                readonly property bool theirs: !sheet.mine && sheet.owner.isAdmin && (!!sheet.activity.hasBanner || Object.keys(sheet.owner.look).length > 0)
                mediaAction: true
                overPicture: true
                visible: sheet.signedIn && (own || theirs)
                enabled: !sheet.about.saving
                anchors.top: parent.top
                anchors.right: parent.right
                anchors.topMargin: Math.round(12 * ui.scale)
                // Left of the sheet's own Close.
                anchors.rightMargin: client.bigscreen ? anchors.topMargin : Math.round(54 * ui.scale)
                glyph: own ? "document-edit" : "overflow-menu"
                tip: own ? qsTr("Banner") : [sheet.activity.hasBanner ? qsTr("Remove banner") : "", Object.keys(sheet.owner.look).length > 0 ? qsTr("Remove look") : ""].filter(Boolean).join(" · ")
                ToolTip.visible: !bannerMenu.visible && (tvFocus || (hovered && !client.bigscreen))
                // It goes with the last thing it could do, and takes the remote's focus along.
                onVisibleChanged: if (client.bigscreen && sheet.opened) Qt.callLater(body.reveal)
                Keys.onPressed: event => body.navigate(bannerButton, event)
                onClicked: {
                    if (!bannerMenu.choices) return
                    if (!client.bigscreen) { bannerMenu.popup(bannerButton, 0, bannerButton.height + 4); return }
                    const overlay = Overlay.overlay
                    bannerMenu.popup(overlay, (overlay.width - bannerMenu.width) / 2, (overlay.height - bannerMenu.height) / 2)
                }
            }

            Rectangle {
                anchors.fill: avatar
                anchors.margins: -Math.round(4 * ui.scale)
                radius: width / 2
                color: ui.bg
            }
            Avatar {
                id: avatar
                objectName: "profileAvatar"
                x: sheet.gutter
                y: header.band - Math.round(size * .5)
                size: Math.round((client.bigscreen ? 100 : 88) * ui.scale)
                ground: ui.bg
                user: sheet.person
                status: sheet.about.presence || ""
                extra: sheet.activity
                TapHandler {
                    gesturePolicy: TapHandler.ReleaseWithinBounds
                    enabled: camera.visible && camera.enabled
                    onTapped: camera.click()
                }
            }
            ActionIcon {
                id: camera
                objectName: "changeProfilePicture"
                mediaAction: true
                readonly property bool nativeKeys: client.bigscreen
                Keys.onPressed: event => body.navigate(camera, event)
                anchors.top: avatar.top
                anchors.right: avatar.right
                anchors.rightMargin: -Math.round(4 * ui.scale)
                visible: sheet.mine && sheet.signedIn
                enabled: !sheet.about.saving
                width: Math.round((client.bigscreen ? 40 : 30) * ui.scale)
                height: width
                padding: Math.round(7 * ui.scale)
                glyph: "camera-photo"
                tip: qsTr("Change picture")
                overPicture: true
                background: Rectangle {
                    radius: width / 2
                    color: camera.tvFocus ? ui.accent : camera.hovered ? "#4a505b" : "#30353e"
                    border.width: Math.round(2 * ui.scale)
                    border.color: camera.tvFocus ? ui.fg : camera.visualFocus ? ui.accent : ui.bg
                }
                onClicked: extras.chooseAvatar()
            }

            // What they say of themselves just now, beside their picture as if they said it.
            Rectangle {
                id: bubble
                objectName: "profileStatusBubble"
                property bool expanded: false
                readonly property string said: sheet.activity.badge === "live" ? "" :
                    [sheet.about.custom.glyph, sheet.about.custom.text].filter(Boolean).join(" ")
                    || (sheet.activity.badge === "birthday" ? "🎂 " + qsTr("Birthday") : "")
                readonly property real inset: Math.round((client.bigscreen ? 14 : 12) * ui.scale)
                // Your own is there to be set. The button in it can't be asked, it hides with it.
                readonly property bool editable: sheet.mine && sheet.signedIn
                visible: !!said || editable
                x: avatar.x + avatar.width + Math.round(10 * ui.scale)
                y: header.band + Math.round(9 * ui.scale)
                width: Math.min(header.width - x - sheet.gutter, words.implicitWidth + 2 * inset)
                height: words.height + Math.round((client.bigscreen ? 18 : 14) * ui.scale)
                radius: Math.round(15 * ui.scale)
                topLeftRadius: Math.round(4 * ui.scale)
                color: statusButton.tvLit ? ui.accent : statusButton.hovered ? Qt.tint(sheet.cardFace, Qt.alpha(ui.fg, .07)) : sheet.cardFace
                border.width: statusButton.tvLit || statusButton.visualFocus ? Math.ceil(2 * ui.scale) : 0
                border.color: statusButton.tvLit ? ui.fg : ui.accent
                ExtraText {
                    id: words
                    objectName: "profileCustomStatus"
                    x: bubble.inset
                    width: bubble.width - 2 * bubble.inset
                    anchors.verticalCenter: parent.verticalCenter
                    text: bubble.said || qsTr("Set a status")
                    color: statusButton.tvLit ? (ui.onDark(ui.accent) ? "white" : "#111723") : bubble.said ? ui.fg : ui.muted
                    // The remote can't ask for the rest, and a press on your own changes it.
                    maximumLineCount: bubble.expanded || bubble.editable || client.bigscreen ? 40 : 2
                    elide: Text.ElideRight
                }
                TapHandler {
                    gesturePolicy: TapHandler.ReleaseWithinBounds
                    enabled: !bubble.editable && (bubble.expanded || words.truncated)
                    onTapped: bubble.expanded = !bubble.expanded
                }
                T.Button {
                    id: statusButton
                    objectName: "profileStatus"
                    readonly property bool mediaFace: client.bigscreen
                    readonly property bool nativeKeys: true
                    readonly property bool tvLit: client.bigscreen && (activeFocus || down)
                    anchors.fill: parent
                    visible: bubble.editable
                    enabled: !sheet.about.saving
                    hoverEnabled: !client.bigscreen
                    focusPolicy: Qt.StrongFocus
                    Accessible.name: bubble.said ? qsTr("Change status · %1").arg(bubble.said) : qsTr("Set a status")
                    ToolTip.visible: hovered && !!bubble.said
                    ToolTip.delay: 450
                    ToolTip.text: qsTr("Change status")
                    Keys.onPressed: event => body.navigate(statusButton, event)
                    onClicked: sheet.owner.editStatus()
                }
            }
        }

        Item {
            id: identity
            readonly property bool passed: (sheet.flick?.contentY || 0) > y + height / 2
            x: sheet.gutter
            width: body.width - 2 * sheet.gutter
            height: Math.max(who.height, level.visible ? level.height : 0)
            Column {
                id: who
                width: parent.width - (level.visible ? level.width - level.room + Math.round(10 * ui.scale) : 0)
                spacing: Math.round(3 * ui.scale)
                Item {
                    width: parent.width
                    height: name.height
                    ExtraText {
                        id: name
                        objectName: "profileName"
                        width: Math.min(implicitWidth, parent.width - (awards.awards.length ? Math.min(parent.width * .4, awards.awards.length * (awards.size + awards.spacing)) + 8 * ui.scale : 0))
                        color: ui.nameColor(sheet.person.id, ui.bg, ui.fg)
                        text: sheet.owner.name
                        font.pixelSize: Math.round((client.bigscreen ? 26 : 22) * ui.scale)
                        font.weight: Font.DemiBold
                    }
                    AwardBadges {
                        id: awards
                        objectName: "profileBadges"
                        x: name.width + Math.round(8 * ui.scale)
                        y: Math.round((Math.min(name.height, name.font.pixelSize * 1.36) - height) / 2)
                        awards: sheet.activity.badges || []
                        size: Math.round((client.bigscreen ? 22 : 19) * ui.scale)
                        room: parent.width - x
                    }
                }
                Flow {
                    width: parent.width
                    spacing: Math.round(2 * ui.scale)
                    component Fact: ExtraText {
                        width: Math.min(implicitWidth, parent.width)
                        height: Math.max(implicitHeight, links.visible ? links.height : 0)
                        verticalAlignment: Text.AlignVCenter
                        rightPadding: Math.round(10 * ui.scale)
                        visible: !!text
                        color: ui.muted
                    }
                    Fact {
                        objectName: "profileHandle"
                        rightPadding: links.visible ? Math.round(4 * ui.scale) : Math.round(10 * ui.scale)
                        text: sheet.person.username ? "@" + sheet.person.username : ""
                    }
                    // The services they connected, right after it.
                    Row {
                        id: links
                        objectName: "profileLinks"
                        readonly property var held: sheet.activity.links || []
                        readonly property var icons: [steamLink, twitchLink, hytaleLink]
                        visible: held.length > 0
                        rightPadding: Math.round(8 * ui.scale)
                        component Link: ServiceLink {
                            id: link
                            objectName: "profileLink-" + service
                            link: links.held.find(l => l.service === service)
                            away: identity.passed
                            onVisibleChanged: if (client.bigscreen && sheet.opened) Qt.callLater(body.reveal)
                            Keys.onPressed: event => body.navigate(link, event)
                        }
                        Link { id: steamLink; service: "steam" }
                        Link { id: twitchLink; service: "twitch" }
                        Link { id: hytaleLink; service: "hytale" }
                    }
                    Fact {
                        objectName: "profilePresenceWord"
                        text: [sheet.owner.words[sheet.owner.presence.indexOf(sheet.about.presence)],
                               sheet.person.is_bot ? qsTr("Bot") : ""].filter(Boolean).join(" · ")
                    }
                    Fact {
                        objectName: "profileClock"
                        text: sheet.mine ? "" : sheet.about.localTime || ""
                    }
                    Fact {
                        objectName: "profileLastSeen"
                        readonly property double lastSeen: Math.max(sheet.about.last || 0, sheet.activity.seen || 0)
                        readonly property string when: lastSeen > 0 ? extras.lastOnline(lastSeen, sheet.owner.clock) : ""
                        visible: sheet.about.presence === "offline" && !sheet.mine && !sheet.person.is_bot && !!when
                        text: qsTr("Last online %1").arg(when)
                    }
                }
            }
            ProfileLevel {
                id: level
                objectName: "profileLevel"
                anchors.right: parent.right
                // Its ring ends where the cards do. What lights up around it reaches into the margin.
                anchors.rightMargin: -room
                rank: sheet.owner.rank
                ink: sheet.owner.accent
                away: identity.passed
                Keys.onPressed: event => body.navigate(level, event)
            }
        }
        ExtraText {
            id: biography
            property bool expanded: false
            x: sheet.gutter
            width: body.width - 2 * sheet.gutter
            visible: !!text
            maximumLineCount: expanded ? 2147483647 : 4
            elide: expanded ? Text.ElideNone : Text.ElideRight
            text: [sheet.person.position, sheet.person.is_bot ? sheet.person.bot_description : ""].filter(Boolean).join("\n")
            TapHandler {
                gesturePolicy: TapHandler.ReleaseWithinBounds
                enabled: bioToggle.visible
                onTapped: biography.expanded = !biography.expanded
            }
        }
        Pill {
            id: bioToggle
            objectName: "expandProfileBio"
            x: sheet.gutter
            visible: biography.visible && (biography.expanded || biography.truncated)
            text: biography.expanded ? qsTr("Show less") : qsTr("Show more")
            onClicked: biography.expanded = !biography.expanded
        }

        Row {
            id: guestActions
            readonly property int count: 2 + (manageButton.visible ? 1 : 0)
            readonly property real each: Math.floor((width - (count - 1) * spacing) / count)
            x: sheet.gutter
            visible: !sheet.mine
            width: body.width - 2 * sheet.gutter
            topPadding: Math.round(4 * ui.scale)
            spacing: Math.round(8 * ui.scale)
            Tile {
                id: messageButton
                objectName: "profileMessage"
                width: guestActions.each
                primary: sheet.owner.accent
                text: sheet.opening ? qsTr("Opening…") : qsTr("Message")
                icon.name: "mail-message"
                onClicked: {
                    if (sheet.opening) return
                    sheet.opening = true
                    client.direct(sheet.person.id)
                }
            }
            Tile {
                id: mentionButton
                objectName: "profileMention"
                width: guestActions.each
                // Somebody whom only the plugin has named so far.
                enabled: !!sheet.person.username
                text: qsTr("Mention")
                icon.name: "mail-flag"
                drawn: true
                onClicked: {
                    // It was meant for those who watch that stream, and so is the rest of the sentence. The
                    // profile stays in front, or that would go to whatever field had the cursor before.
                    if (ui.profileAside && !chat.asideOpen()) {
                        sheet.chatOver = true
                        return
                    }
                    const name = sheet.person.username
                    sheet.owner.returnToChat()
                    client.mention(name)
                }
            }
            Tile {
                id: manageButton
                objectName: "profileManage"
                width: guestActions.each
                visible: sheet.owner.isAdmin && !sheet.person.is_bot && sheet.signedIn
                text: qsTr("Manage")
                icon.name: "configure"
                onClicked: extras.openAdmin(sheet.person.id)
            }
        }

        // The reader's own: how they show, and the pages about them.
        Flow {
            id: presenceChips
            objectName: "profilePresenceChips"
            visible: sheet.mine && sheet.signedIn && !client.bigscreen
            enabled: !sheet.about.saving
            x: sheet.gutter
            width: body.width - 2 * sheet.gutter
            topPadding: Math.round(4 * ui.scale)
            spacing: Math.round(6 * ui.scale)
            Repeater {
                model: 4
                T.Button {
                    id: chip
                    required property int index
                    readonly property bool current: sheet.owner.presence[index] === sheet.about.presence
                    implicitHeight: Math.round(30 * ui.scale)
                    implicitWidth: dot.width + chipWord.implicitWidth + Math.round(28 * ui.scale)
                    hoverEnabled: true
                    focusPolicy: Qt.StrongFocus
                    checkable: false
                    Accessible.role: Accessible.RadioButton
                    Accessible.checked: current
                    Accessible.name: chipWord.text
                    // Chosen again it is still a choice: an Away the server set stays.
                    onClicked: extras.setPresence(sheet.owner.presence[index])
                    background: Rectangle {
                        radius: height / 2
                        color: chip.current ? Qt.alpha(ui.fg, .16) : Qt.alpha(ui.fg, chip.hovered ? .1 : .05)
                        border.width: chip.visualFocus ? 2 : 0
                        border.color: ui.accent
                    }
                    contentItem: Item {
                        Rectangle {
                            id: dot
                            x: Math.round(11 * ui.scale)
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.round(9 * ui.scale)
                            height: width
                            radius: width / 2
                            color: ["#169866", "#dc971f", "#d64550", "#758198"][chip.index]
                        }
                        Label {
                            id: chipWord
                            x: dot.x + dot.width + Math.round(6 * ui.scale)
                            anchors.verticalCenter: parent.verticalCenter
                            text: sheet.owner.words[chip.index]
                            textFormat: Text.PlainText
                            color: chip.current ? ui.fg : ui.muted
                            font.pixelSize: sheet.small
                            font.weight: chip.current ? Font.DemiBold : Font.Normal
                        }
                    }
                }
            }
        }
        Card {
            visible: sheet.mine && sheet.signedIn
            enabled: !sheet.about.saving
            height: pages.height + Math.round(8 * ui.scale)
            Column {
                id: pages
                x: Math.round(4 * ui.scale)
                y: x
                width: parent.width - 2 * x
                spacing: client.bigscreen ? Math.round(3 * ui.scale) : 0
                Tile {
                    id: presenceButton
                    objectName: "profilePresence"
                    row: true
                    width: pages.width
                    visible: client.bigscreen
                    text: sheet.owner.words[sheet.owner.presence.indexOf(sheet.about.presence)] || qsTr("Set presence")
                    Accessible.name: qsTr("Presence · %1").arg(text)
                    icon.name: "checkmark"
                    onClicked: {
                        const overlay = Overlay.overlay
                        presenceMenu.popup(overlay, (overlay.width - presenceMenu.width) / 2, (overlay.height - presenceMenu.height) / 2)
                    }
                }
                Tile { id: editButton; objectName: "profileEdit"; row: true; width: pages.width; icon.name: "document-edit"; text: qsTr("Edit profile"); onClicked: sheet.owner.editProfile() }
                Tile {
                    id: lookButton
                    objectName: "profileLook"
                    row: true
                    width: pages.width
                    visible: sheet.owner.canSetBanner && plugin.looksOn
                    text: qsTr("Your look")
                    icon.name: "preferences-desktop-theme"
                    onClicked: sheet.lookEditing()
                }
                Tile {
                    id: accountsButton
                    objectName: "profileAccounts"
                    row: true
                    width: pages.width
                    visible: plugin.accountsOffered
                    text: qsTr("Connected accounts")
                    icon.name: "insert-link"
                    onClicked: sheet.accountsWanted()
                }
                Tile { id: pluginsButton; objectName: "profilePlugins"; row: true; width: pages.width; text: qsTr("Plugins"); icon.name: "plugins"; onClicked: sheet.owner.plugins() }
                Tile { id: adminButton; objectName: "profileAdmin"; row: true; width: pages.width; visible: sheet.owner.isAdmin; text: qsTr("Server admin"); icon.name: "security-high"; onClicked: sheet.owner.admin() }
            }
        }
        ExtraText {
            x: sheet.gutter
            width: body.width - 2 * sheet.gutter
            visible: sheet.mine && !sheet.signedIn
            color: ui.muted
            text: qsTr("Sign in to change your picture, profile or status.")
        }

        // On the air: what it looks like just now, and the way to watch.
        Card {
            id: liveCard
            objectName: "profileLive"
            readonly property bool twitch: sheet.owner.twitch
            readonly property var stream: sheet.owner.stream
            readonly property int viewers: stream ? plugin.audience(stream.handle).count : 0
            readonly property bool pictured: picture.visible
            readonly property bool paused: !!stream?.paused
            visible: !!sheet.activity.live
            color: Qt.tint(sheet.cardFace, Qt.alpha("#ff3b47", ui.dark ? .16 : .13))
            height: (pictured ? picture.height : 0) + liveLine.height
            Item {
                id: picture
                objectName: "profileLivePicture"
                // A new one is taken every so often. The last stays until it is in, and when it fails.
                property var last: ({})
                readonly property string held: last.handle === sheet.activity.handle && still.status !== Image.Error ? last.source || "" : ""
                readonly property string state: {
                    const told = [plugin.revision, sheet.pictures]
                    return sheet.visible && sheet.activity.handle ? plugin.livePicture(sheet.activity.handle) : ""
                }
                readonly property string next: {
                    const told = [plugin.revision, sheet.pictures]
                    return state ? plugin.preview("live", sheet.activity.handle) : ""
                }
                onNextChanged: if (next) last = {handle: sheet.activity.handle, source: next}
                // Its room is there before it is, so that nothing moves away under the pointer.
                visible: state === "due" || (state === "failed" && !!held)
                width: parent.width
                height: Math.round(width * 9 / 16)
                layer.enabled: visible && GraphicsInfo.api !== GraphicsInfo.Software
                layer.effect: MultiEffect {
                    maskEnabled: true
                    maskSource: pictureShape
                    maskThresholdMin: .5
                    maskSpreadAtMin: 1
                }
                Image {
                    id: still
                    anchors.fill: parent
                    source: picture.state && picture.last.handle === sheet.activity.handle ? picture.last.source : ""
                    fillMode: Image.PreserveAspectCrop
                    clip: true
                    cache: false
                    retainWhileLoading: true
                }
                LiveMark {
                    objectName: "profilePictureMark"
                    paused: liveCard.paused
                    x: Math.round(10 * ui.scale)
                    y: x
                }
                HoverHandler { enabled: watchButton.visible && !client.bigscreen; cursorShape: Qt.PointingHandCursor }
                TapHandler { gesturePolicy: TapHandler.ReleaseWithinBounds; enabled: watchButton.visible; onTapped: watchButton.click() }
            }
            Item {
                id: pictureShape
                anchors.fill: picture
                layer.enabled: true
                visible: false
                Rectangle { anchors.fill: parent; topLeftRadius: liveCard.radius; topRightRadius: liveCard.radius }
            }
            Item {
                id: liveLine
                width: parent.width
                height: Math.max(liveWords.height, watchButton.visible ? watchButton.height : 0) + Math.round(26 * ui.scale)
                anchors.bottom: parent.bottom
                Column {
                    id: liveWords
                    x: Math.round(14 * ui.scale)
                    width: (watchButton.visible ? watchButton.x : parent.width) - 2 * x
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Math.round((liveCard.pictured ? 2 : 4) * ui.scale)
                    Row {
                        width: parent.width
                        spacing: Math.round(8 * ui.scale)
                        LiveMark {
                            id: liveMark
                            paused: liveCard.paused
                            visible: !liveCard.pictured
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        ExtraText {
                            width: parent.width - (liveMark.visible ? liveMark.width + parent.spacing : 0)
                            anchors.verticalCenter: parent.verticalCenter
                            text: liveCard.twitch ? qsTr("Live on Twitch") : qsTr("Live on %1").arg(plugin.name)
                            font.weight: Font.DemiBold
                        }
                    }
                    ExtraText {
                        objectName: "profileLiveLine"
                        width: parent.width
                        visible: !!text
                        color: ui.muted
                        font.pixelSize: sheet.small
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        text: [sheet.activity.kind === "streaming" ? sheet.activity.activity : liveCard.stream?.nowPlaying?.title || "",
                               liveCard.viewers > 0 ? qsTr("%n watching", "", liveCard.viewers) : ""].filter(Boolean).join(" · ")
                    }
                }
                Pill {
                    id: watchButton
                    objectName: "watchProfile"
                    readonly property bool playing: liveCard.twitch && client.twitch.site === client.site
                                                    && client.twitch.login === liveCard.stream.twitchLogin
                    visible: liveCard.visible && !!liveCard.stream && sheet.signedIn && ui.canWatch(liveCard.stream)
                    anchors.right: parent.right
                    anchors.rightMargin: Math.round(14 * ui.scale)
                    anchors.verticalCenter: parent.verticalCenter
                    face: "#c8102e"
                    ink: "white"
                    text: playing ? (client.twitch.waiting ? qsTr("Cancel") : qsTr("Return")) : qsTr("Watch")
                    Accessible.name: !liveCard.twitch ? qsTr("Open live stream") :
                        playing ? (client.twitch.waiting ? qsTr("Cancel") : qsTr("Return to Twitch")) : qsTr("Open Twitch")
                    icon.name: playing && client.twitch.waiting ? "process-stop" : "media-playback-start"
                    onClicked: {
                        const stream = liveCard.stream
                        if (!stream) return
                        sheet.owner.returnToChat()
                        ui.watchStream(stream)
                    }
                }
            }
        }

        // Where they are just now: in voice, and in a game.
        Card {
            objectName: "profileNow"
            visible: voiceLine.wanted || gameLine.wanted || steamLine.wanted
            height: now.height + Math.round(8 * ui.scale)
            Column {
                id: now
                y: Math.round(4 * ui.scale)
                width: parent.width
                ProfileLine {
                    id: voiceLine
                    objectName: "profileVoice"
                    width: now.width
                    readonly property bool wanted: !!title
                    visible: wanted
                    title: !sheet.activity.voice ? "" : sheet.activity.deafened ? qsTr("In voice, deafened") :
                           sheet.activity.muted ? qsTr("In voice, muted") : qsTr("In voice")
                    glyph: sheet.activity.deafened ? "audio-volume-muted" : sheet.activity.muted ? "microphone-sensitivity-muted" : "audio-headphones"
                    ink: sheet.activity.muted || sheet.activity.deafened ? ui.muted : ui.dark ? "#3fc48c" : "#127a52"
                }
                ProfileLine {
                    id: gameLine
                    objectName: "profileGame"
                    readonly property bool streaming: sheet.activity.kind === "streaming"
                    width: now.width
                    // Said by the live card, or by the line of Steam's own.
                    readonly property bool wanted: !!sheet.activity.kind && !(streaming && sheet.activity.live)
                             && !(sheet.activity.steamGame && (sheet.activity.steamGame === sheet.activity.game || !sheet.activity.game))
                    visible: wanted
                    title: sheet.activity.game || qsTr("In a game")
                    detail: streaming ? qsTr("Streaming") : sheet.activity.game ? qsTr("Playing") : ""
                    glyph: "input-gaming"
                }
                ProfileLine {
                    id: steamLine
                    objectName: "profileSteamGame"
                    width: now.width
                    readonly property bool wanted: !!sheet.activity.steamGame
                    visible: wanted
                    title: sheet.activity.steamGame || ""
                    detail: qsTr("Playing on Steam")
                    glyph: "input-gaming"
                    ink: ui.dark ? "#3fc48c" : "#127a52"
                }
            }
        }

        Card {
            id: awardsCard
            visible: ranks.records.length > 0
            height: awardsBody.height + Math.round(26 * ui.scale)
            Column {
                id: awardsBody
                x: Math.round(14 * ui.scale)
                y: Math.round(12 * ui.scale)
                width: parent.width - 2 * x
                spacing: Math.round(10 * ui.scale)
                ExtraText {
                    width: parent.width
                    text: qsTr("%1 awards").arg(plugin.name)
                    font.weight: Font.DemiBold
                }
                ProfileAwards {
                    id: ranks
                    objectName: "profileRanks"
                    width: parent.width
                    records: plugin.profileAwards
                    ground: sheet.cardFace
                    navigation: client.bigscreen ? body : null
                    onReading: square => Qt.callLater(body.showAward, square)
                    onRecordsChanged: if (client.bigscreen && sheet.opened) Qt.callLater(body.reveal)
                }
            }
            Item { id: awardsEnd; anchors.bottom: parent.bottom }
        }
    }

    WorkspaceMenu {
        id: bannerMenu
        objectName: "profileBannerActions"
        z: sheet.z + 1
        // The click that puts it away isn't one beside the profile.
        modal: true
        dim: client.bigscreen
        onOpened: if (client.bigscreen) itemAt(0)?.forceActiveFocus(Qt.TabFocusReason)
        // Unless what was chosen has just opened over the profile.
        onClosed: if (client.bigscreen && sheet.opened && !sheet.covered && bannerButton.visible && bannerButton.enabled) bannerButton.forceActiveFocus(Qt.TabFocusReason)
        // Only what there is to do. A menu measures itself wrongly around entries that hide.
        readonly property string choices: [
            sheet.owner.canSetBanner ? "SetBanner" : "",
            sheet.owner.canSetBanner && sheet.activity.bannerType === "image/gif" ? "AdjustBanner" : "",
            sheet.activity.hasBanner ? "RemoveBanner" : "",
            !sheet.mine && Object.keys(sheet.owner.look).length > 0 ? "RemoveGuestLook" : ""].filter(Boolean).join(" ")
        Instantiator {
            model: bannerMenu.choices ? bannerMenu.choices.split(" ") : []
            delegate: WorkspaceAction {
                required property string modelData
                objectName: "profile" + modelData
                enabled: modelData !== "AdjustBanner" || !!sheet.activity.banner
                text: ui.plain(({SetBanner: sheet.activity.hasBanner ? qsTr("Change banner") : qsTr("Choose a banner"), AdjustBanner: qsTr("Adjust banner"),
                                 RemoveBanner: qsTr("Remove banner"), RemoveGuestLook: qsTr("Remove look")})[modelData])
                icon.name: ({SetBanner: "image-x-generic", AdjustBanner: "transform-crop"})[modelData] || "edit-delete"
                onTriggered: {
                    if (modelData === "SetBanner") plugin.bannerEditor.choose()
                    else if (modelData === "AdjustBanner") plugin.bannerEditor.adjust()
                    else if (modelData === "RemoveBanner") sheet.bannerRemoval()
                    else sheet.lookRemoval()
                }
            }
            onObjectAdded: (index, entry) => bannerMenu.insertItem(index, entry)
            onObjectRemoved: (index, entry) => bannerMenu.removeItem(entry)
        }
    }
    WorkspaceMenu {
        id: presenceMenu
        objectName: "profilePresenceMenu"
        z: sheet.z + 1
        onOpened: {
            currentIndex = Math.max(0, sheet.owner.presence.indexOf(sheet.about.presence))
            itemAt(currentIndex)?.forceActiveFocus(Qt.TabFocusReason)
        }
        onClosed: if (sheet.opened && presenceButton.visible && presenceButton.enabled)
            presenceButton.forceActiveFocus(Qt.TabFocusReason)
        component PresenceOption: WorkspaceAction {
            required property int choice
            text: ui.plain(sheet.owner.words[choice])
            icon.name: sheet.about.presence === sheet.owner.presence[choice] ? "checkmark" : "user"
            onTriggered: extras.setPresence(sheet.owner.presence[choice])
        }
        PresenceOption { choice: 0 }
        PresenceOption { choice: 1 }
        PresenceOption { choice: 2 }
        PresenceOption { choice: 3 }
    }
    readonly property list<Menu> menus: [bannerMenu, presenceMenu]
}
