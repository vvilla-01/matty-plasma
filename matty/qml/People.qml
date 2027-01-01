import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

Rectangle {
    id: people
    color: compact ? "transparent" : ui.panel
    readonly property real u: ui.scale
    property bool compact: false
    // On a television it fills the screen.
    readonly property bool page: compact && client.bigscreen
    readonly property Item searchButton: page ? find : search
    signal dismiss()
    property var users: []
    function refresh() {
        // A presence change can move a person to a different group while
        // the remote is focused on them or their profile is open.
        const selected = roster.currentItem?.modelData.id
        const scroll = roster.contentY
        users = visible ? client.memberRows().filter(user => !user.delete_at) : []
        if (!users.length || !selected) return
        const next = users.findIndex(user => user.id === selected)
        if (next >= 0) roster.currentIndex = next
        if (compact || roster.activeFocus) roster.positionViewAtIndex(roster.currentIndex, ListView.Contain)
        else roster.contentY = Math.max(0, Math.min(scroll, roster.contentHeight - roster.height))
    }
    Component.onCompleted: refresh()
    onVisibleChanged: refresh()
    // Coalesce the member and presence pages. Avoid converting the large
    // Python-backed sequence on every indexed read from a delegate.
    Timer { id: refreshDelay; interval: 80; onTriggered: people.refresh() }
    Connections {
        target: client
        function onRoster() { if (people.visible) refreshDelay.start() }
    }
    readonly property var totals: {
        const counts = {online:0, away:0, dnd:0, offline:0}
        for (const user of users) counts[group(user)]++
        return counts
    }
    function group(user) {
        return ["online", "away", "dnd"].includes(user?.status) ? user.status : "offline"
    }
    function focusFirst() {
        if (roster.count) {
            roster.currentIndex = 0
            roster.positionViewAtBeginning()
            roster.forceActiveFocus(Qt.TabFocusReason)
        } else searchButton.forceActiveFocus(Qt.TabFocusReason)
    }
    function toSearch() { dismiss(); ui.search("people") }
    readonly property bool strip: !compact && !client.bigscreen
    HeadStrip { visible: people.strip }
    ColumnLayout {
        anchors.fill: parent; spacing: 0
        PageTop {
            id: pageHead
            visible: people.page
            Layout.fillWidth: true
            Layout.bottomMargin: 6*people.u
            glyph: "group"
            title: qsTr("Members") + " · " + people.users.length
            onDismissed: people.dismiss()
            closeButton.tvDown: roster.count ? roster : find
            closeButton.tvLeft: find
            PanelButton {
                id: find
                objectName: people.page ? "memberSearch" : ""
                readonly property Item tvDown: roster.count ? roster : null
                mediaAction: true
                text: qsTr("Find people")
                icon.name: "search"
                onClicked: people.toSearch()
                Keys.onDownPressed: roster.forceActiveFocus(Qt.TabFocusReason)
                Keys.onRightPressed: pageHead.closeButton.takeFocus()
                Keys.onPressed: event => {
                    event.accepted = event.key === Qt.Key_Select
                    if (event.accepted && !event.isAutoRepeat) click()
                }
            }
        }
        RowLayout {
            visible: !people.page
            Layout.fillWidth: true; Layout.preferredHeight: ui.headHeight; Layout.leftMargin: 16; Layout.rightMargin: 8
            C.Label {
                textFormat: Text.PlainText
                Layout.fillWidth: true; font.weight: Font.DemiBold; font.pixelSize: 16*people.u; color: ui.fg
                text: qsTr("Members") + " · " + people.users.length
            }
            ActionIcon {
                id: search
                objectName: people.page ? "" : "memberSearch"
                readonly property Item tvDown: roster.count ? roster : closeButton
                glyph: "search"; tip: qsTr("Find people")
                onClicked: people.toSearch()
            }
            ActionIcon {
                id: closeButton
                readonly property Item tvDown: roster.count ? roster : search
                visible: people.compact
                glyph: "window-close"; tip: qsTr("Close")
                onClicked: people.dismiss()
            }
        }
        Rectangle { visible: !people.strip && !people.page; Layout.fillWidth: true; color: ui.line; implicitHeight: 1 }
        ListView {
            id: roster
            objectName: people.compact ? "channelRoster" : "memberSidebar"
            readonly property bool nativeKeys: client.bigscreen
            Layout.fillHeight: true; Layout.fillWidth: true; clip: true; Layout.margins: people.page ? 0 : 8*people.u
            spacing: people.page ? 6*people.u : 0
            model: people.users
            onActiveFocusChanged: if (activeFocus && count && currentIndex < 0) currentIndex = 0
            Keys.onPressed: event => {
                if (!client.bigscreen) return
                if ([Qt.Key_Return,Qt.Key_Enter,Qt.Key_Select].includes(event.key)) {
                    if (currentItem) currentItem.openProfile()
                } else if (event.key === Qt.Key_Left) { if (!people.page) people.dismiss() }
                else if (event.key === Qt.Key_Up && currentIndex > 0) decrementCurrentIndex()
                else if (event.key === Qt.Key_Down && currentIndex < count - 1) incrementCurrentIndex()
                // Nothing is below the last one on a page of its own.
                else if (people.page && event.key === Qt.Key_Down) { event.accepted = true; return }
                else if ([Qt.Key_Up,Qt.Key_Down,Qt.Key_Right].includes(event.key)) people.searchButton.forceActiveFocus(Qt.TabFocusReason)
                else return
                event.accepted = true
            }
            C.ScrollBar.vertical: C.ScrollBar { policy: people.page ? C.ScrollBar.AlwaysOff : C.ScrollBar.AsNeeded }
            SlimBar { parent: roster; flick: roster; visible: people.page && roster.contentHeight > roster.height + 1; anchors { top: parent.top; bottom: parent.bottom; right: parent.right } }
            WheelScroll { view: roster }
            delegate: Column {
                id: entry
                readonly property bool nativeKeys: client.bigscreen
                objectName: "memberEntry-" + modelData.id
                required property int index
                required property var modelData
                readonly property string group: people.group(modelData)
                readonly property var detail: face.extra
                readonly property string summary: said.text
                readonly property bool inGame: said.busy
                readonly property bool selected: ListView.isCurrentItem && roster.activeFocus
                readonly property var look: ui.lookOf(modelData.id)
                readonly property bool dressed: !!look.text
                readonly property color surface: dressed ? look.background || "#000000" : ui.panel
                readonly property color ink: look.text || ui.muted
                readonly property int level: ui.levelOf(modelData)
                // People who are away from Mattermost step back. A row with its own background keeps
                // the contrast its words were checked at.
                readonly property real presence: group === "offline" && !selected && !member.activeFocus ? .55 : 1
                function openProfile() { ui.profile(modelData) }
                // A scroll bar must not cover the awards.
                width: roster.width - (roster.contentHeight > roster.height ? 13 : 0)
                C.Label {
                    textFormat: Text.PlainText
                    visible: entry.index === 0 || people.group(people.users[entry.index - 1]) !== entry.group
                    text: ({online:qsTr("Online"),away:qsTr("Away"),dnd:qsTr("Do not disturb"),offline:qsTr("Offline")})[entry.group]
                        + " · " + people.totals[entry.group]
                    font.pixelSize: (client.bigscreen ? 13 : 12)*people.u; font.weight: Font.DemiBold; font.capitalization: Font.AllUppercase; color: ui.muted
                    topPadding: 14*people.u; bottomPadding: 6*people.u; leftPadding: 8
                }
                C.ItemDelegate {
                    id: member
                    objectName: "channelMember-" + entry.modelData.id
                    readonly property bool nativeKeys: client.bigscreen
                    activeFocusOnTab: !client.bigscreen
                    background: Rectangle {
                        radius: 8*people.u
                        color: member.activeFocus || entry.selected ? ui.tint : member.hovered ? Qt.alpha(ui.fg,.065) : people.page ? ui.panel : "transparent"
                        LookBackdrop {
                            anchors.fill: parent
                            visible: entry.dressed
                            uid: entry.modelData.id
                            look: entry.look
                        }
                        Rectangle {
                            anchors.fill: parent
                            radius: parent.radius
                            color: "transparent"
                            border.color: ui.accent
                            border.width: member.activeFocus || entry.selected ? Math.ceil(2*people.u) : 0
                        }
                    }
                    width: parent.width
                    height: (client.bigscreen ? 58 : 52)*people.u
                    Binding { target: member; property: "leftPadding"; value: 14*people.u; when: people.page }
                    Binding { target: member; property: "leftInset"; value: 0; when: people.page }
                    Binding { target: member; property: "rightInset"; value: 0; when: people.page }
                    Accessible.name: [ui.fullname(entry.modelData), entry.modelData.is_bot ? qsTr("Bot") : "",
                                      entry.level >= 0 ? qsTr("Level %1").arg(entry.level) : "",
                                      ...(entry.detail.badges || []).map(award => award.label),
                                      face.presenceLabel, entry.summary, entry.inGame ? entry.detail.activity : "",
                                      face.voiceLabel].filter(Boolean).join(", ")
                    onClicked: { roster.currentIndex = entry.index; entry.openProfile() }
                    contentItem: RowLayout {
                        spacing: 10*people.u
                        opacity: entry.dressed ? 1 : entry.presence
                        Avatar {
                            id: face
                            user: entry.modelData; status: entry.group; size: 36*people.u
                            opacity: entry.dressed ? entry.presence : 1
                            ground: entry.surface
                            // Initials are tinted for the plain panel. Keep that behind them on a look.
                            Rectangle { z: -1; anchors.fill: parent; radius: width/2; color: ui.panel; visible: entry.dressed }
                        }
                        ColumnLayout {
                            spacing: 2
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            // The awards give way to the name, and the name to the level after it.
                            Item {
                                id: heading
                                readonly property real gap: 6*people.u
                                readonly property real fixed: (level.visible ? level.width + gap : 0) + (bot.visible ? bot.width + gap : 0)
                                Layout.fillWidth: true
                                implicitHeight: name.implicitHeight
                                C.Label {
                                    id: name
                                    objectName: "memberName"
                                    width: Math.min(Math.ceil(implicitWidth), Math.max(0, heading.width - heading.fixed - (awards.visible ? awards.width + heading.gap : 0)))
                                    elide: Text.ElideRight
                                    color: ui.nameColor(entry.modelData.id, entry.surface, entry.look.text ||
                                                        (client.settings.colorNames ? ui.personColor(entry.modelData.id) : ui.fg))
                                    font.pixelSize: (client.bigscreen ? 16 : 14)*people.u
                                    font.weight: Font.Medium
                                    text: ui.fullname(entry.modelData); textFormat: Text.PlainText
                                }
                                Row {
                                    x: name.width + heading.gap
                                    height: parent.height
                                    spacing: heading.gap
                                    C.Label {
                                        id: level
                                        objectName: "memberLevel"
                                        anchors.verticalCenter: parent.verticalCenter
                                        visible: entry.level >= 0
                                        textFormat: Text.PlainText
                                        color: entry.ink
                                        text: qsTr("Lv %1").arg(entry.level)
                                        font.weight: Font.Medium; font.pixelSize: (client.bigscreen ? 13 : 11)*people.u
                                        leftPadding: 5*people.u; rightPadding: leftPadding
                                        background: Rectangle {
                                            radius: 6*people.u
                                            color: "transparent"
                                            border.color: Qt.alpha(entry.ink, .5)
                                        }
                                    }
                                    AwardBadges {
                                        id: awards
                                        objectName: "memberAwards"
                                        anchors.verticalCenter: parent.verticalCenter
                                        awards: entry.detail.badges || []
                                        size: Math.round((client.bigscreen ? 18 : 16)*people.u)
                                        room: heading.width - heading.fixed - heading.gap - Math.min(name.implicitWidth, 96*people.u)
                                    }
                                    C.Label {
                                        id: bot
                                        anchors.verticalCenter: parent.verticalCenter
                                        visible: !!entry.modelData.is_bot
                                        textFormat: Text.PlainText
                                        color: entry.look.text || (ui.accent.hslLightness > .56 ? "#111723" : "white")
                                        text: qsTr("BOT")
                                        font.bold: true; font.pixelSize: 10*people.u
                                        leftPadding: 4*people.u; rightPadding: leftPadding
                                        background: Rectangle {
                                            radius: 4*people.u
                                            color: entry.dressed ? "transparent" : ui.accent
                                            border.color: entry.ink
                                            border.width: entry.dressed ? 1 : 0
                                        }
                                    }
                                }
                            }
                            StatusLine {
                                id: said
                                Layout.fillWidth: true
                                user: entry.modelData
                                extra: entry.detail
                                size: (client.bigscreen ? 14 : 12)*people.u
                                ink: entry.ink
                                liveInk: entry.look.text || (ui.dark ? "#ff96ac" : "#b82448")
                            }
                        }
                    }
                }
            }
        }
        PageFoot {
            visible: people.page
            Layout.fillWidth: true
            Layout.topMargin: 12*people.u
        }
    }
}
