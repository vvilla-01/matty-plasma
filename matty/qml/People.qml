import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

Rectangle {
    id: people
    color: compact ? "transparent" : ui.panel
    readonly property real u: ui.scale
    property bool compact: false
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
        } else search.forceActiveFocus(Qt.TabFocusReason)
    }
    ColumnLayout {
        anchors.fill: parent; spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.preferredHeight: 62*people.u; Layout.leftMargin: 16; Layout.rightMargin: 8
            C.Label {
                textFormat: Text.PlainText
                Layout.fillWidth: true; font.weight: Font.DemiBold; font.pixelSize: 16*people.u; color: ui.fg
                text: qsTr("Members") + "  " + people.users.length
            }
            ActionIcon {
                id: search
                objectName: "memberSearch"
                readonly property Item tvDown: roster.count ? roster : closeButton
                glyph: "search"; tip: qsTr("Find people")
                onClicked: { people.dismiss(); ui.search("people") }
            }
            ActionIcon {
                id: closeButton
                readonly property Item tvDown: roster.count ? roster : search
                visible: people.compact
                glyph: "window-close"; tip: qsTr("Close")
                onClicked: people.dismiss()
            }
        }
        Rectangle { Layout.fillWidth: true; color: ui.line; implicitHeight: 1 }
        ListView {
            id: roster
            objectName: people.compact ? "channelRoster" : "memberSidebar"
            readonly property bool nativeKeys: client.bigscreen
            Layout.fillHeight: true; Layout.fillWidth: true; clip: true; Layout.margins: 8*people.u
            model: people.users
            onActiveFocusChanged: if (activeFocus && count && currentIndex < 0) currentIndex = 0
            Keys.onPressed: event => {
                if (!client.bigscreen) return
                if ([Qt.Key_Return,Qt.Key_Enter,Qt.Key_Select].includes(event.key)) {
                    if (currentItem) currentItem.openProfile()
                } else if (event.key === Qt.Key_Left) people.dismiss()
                else if (event.key === Qt.Key_Up && currentIndex > 0) decrementCurrentIndex()
                else if (event.key === Qt.Key_Down && currentIndex < count - 1) incrementCurrentIndex()
                else if ([Qt.Key_Up,Qt.Key_Down,Qt.Key_Right].includes(event.key)) search.forceActiveFocus(Qt.TabFocusReason)
                else return
                event.accepted = true
            }
            C.ScrollBar.vertical: C.ScrollBar {}
            WheelScroll { view: roster }
            delegate: Column {
                id: entry
                readonly property bool nativeKeys: client.bigscreen
                objectName: "memberEntry-" + modelData.id
                required property int index
                required property var modelData
                readonly property string group: people.group(modelData)
                readonly property var detail: face.extra
                readonly property var custom: {
                    const clock = extraUI.clock
                    return detail.badge === "live" ? ({}) : extras.customStatus(modelData)
                }
                readonly property bool inGame: !!custom.text && !!detail.activity
                readonly property string summary: {
                    const words = custom.text || detail.activity || (detail.live ? qsTr("Live now") : "")
                    return [custom.glyph, words].filter(Boolean).join(" ") || face.voiceLabel
                }
                readonly property bool selected: ListView.isCurrentItem && roster.activeFocus
                readonly property var look: ui.lookOf(modelData.id)
                readonly property bool dressed: !!look.text
                readonly property color surface: dressed ? look.background || "#000000" : ui.panel
                readonly property int level: ui.levelOf(modelData)
                function openProfile() { ui.profile(modelData) }
                width: ListView.view.width
                C.Label {
                    textFormat: Text.PlainText
                    visible: entry.index === 0 || people.group(people.users[entry.index - 1]) !== entry.group
                    text: ({online:qsTr("Online"),away:qsTr("Away"),dnd:qsTr("Do not disturb"),offline:qsTr("Offline")})[entry.group]
                        + "  " + people.totals[entry.group]
                    font.pixelSize: 13*people.u; font.weight: Font.DemiBold; color: ui.muted
                    topPadding: 14*people.u; bottomPadding: 6*people.u; leftPadding: 8
                }
                C.ItemDelegate {
                    id: member
                    objectName: "channelMember-" + entry.modelData.id
                    readonly property bool nativeKeys: client.bigscreen
                    activeFocusOnTab: !client.bigscreen
                    background: Rectangle {
                        radius: 8*people.u
                        color: member.activeFocus || entry.selected ? ui.tint : member.hovered ? Qt.alpha(ui.fg,.065) : "transparent"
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
                    height: (client.bigscreen ? 58 : 51)*people.u
                    Accessible.name: [ui.fullname(entry.modelData), entry.modelData.is_bot ? qsTr("Bot") : "",
                                      entry.level >= 0 ? qsTr("Level %1").arg(entry.level) : "",
                                      face.presenceLabel, entry.summary, entry.inGame ? entry.detail.activity : "",
                                      face.voiceLabel !== entry.summary ? face.voiceLabel : ""].filter(Boolean).join(", ")
                    onClicked: { roster.currentIndex = entry.index; entry.openProfile() }
                    contentItem: RowLayout {
                        spacing: 10*people.u
                        Avatar {
                            id: face
                            user: entry.modelData; status: entry.group; size: 33*people.u
                            // Initials are tinted for the plain panel. Keep that behind them on a look.
                            Rectangle { z: -1; anchors.fill: parent; radius: width/2; color: ui.panel; visible: entry.dressed }
                        }
                        ColumnLayout {
                            spacing: 2
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            RowLayout {
                                Layout.fillWidth: true; spacing: 4
                                C.Label {
                                    objectName: "memberName"
                                    Layout.fillWidth: true; elide: Text.ElideRight
                                    color: ui.nameColor(entry.modelData.id, entry.surface, entry.look.text || ui.fg)
                                    font.pixelSize: (client.bigscreen ? 16 : 14)*people.u
                                    text: ui.fullname(entry.modelData); textFormat: Text.PlainText
                                }
                                C.Label {
                                    textFormat: Text.PlainText
                                    objectName: "memberLevel"
                                    visible: entry.level >= 0; color: entry.look.text || ui.muted
                                    text: qsTr("Lv %1").arg(entry.level)
                                    font.weight: Font.DemiBold; font.pixelSize: (client.bigscreen ? 13 : 11)*people.u
                                }
                                C.Label {
                                    visible: !!entry.modelData.is_bot; color: entry.look.text || ui.muted; text: qsTr("BOT")
                                    font.bold: true; font.pixelSize: 10*people.u
                                }
                                C.Label {
                                    visible: !!entry.detail.live; color: "white"; text: qsTr("LIVE")
                                    font.bold: true; font.pixelSize: 10*people.u
                                    topPadding: 2*people.u; bottomPadding: topPadding; leftPadding: 4*people.u; rightPadding: leftPadding
                                    background: Rectangle { radius: 4; color: "#bc2745" }
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true; spacing: 4; visible: !!entry.summary
                                C.Label {
                                    Layout.fillWidth: true; elide: Text.ElideRight; color: entry.look.text || ui.muted
                                    font.pixelSize: (client.bigscreen ? 14 : 12)*people.u; textFormat: Text.PlainText
                                    text: entry.summary
                                }
                                K.Icon {
                                    visible: entry.inGame
                                    implicitWidth: 15*people.u; implicitHeight: implicitWidth
                                    source: entry.detail.kind === "streaming" ? "video-television" : "applications-games"
                                    color: entry.look.text || ui.muted; isMask: true
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
