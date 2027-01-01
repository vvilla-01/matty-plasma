import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

// Every direct and group message, the latest first, in place of a team's channels.
ColumnLayout {
    id: inbox
    readonly property real u: ui.scale
    readonly property string term: query.text.trim().toLowerCase()
    // Presence, unread counts and new posts change rows many times a minute. The list holds keys only,
    // so those changes reach the row they concern and leave the others, and the scroll position, alone.
    property var rows: ({})
    property var keys: []
    property int conversations: 0
    signal organize(var row)
    spacing: 0
    function matches(row) {
        const person = row.person || {}
        return [row.display_name, person.username, person.nickname, person.first_name, person.last_name]
            .some(name => String(name || "").toLowerCase().includes(term))
    }
    function refresh() {
        if (!visible) return
        const all = client.directRows
        const next = [], found = {}
        let favorites = false
        for (const row of all) {
            if (term && !matches(row)) continue
            if (row.favorite && !favorites) next.push("favorites")
            else if (!row.favorite && favorites) next.push("others")
            favorites = row.favorite
            next.push(row.id)
            found[row.id] = row
        }
        conversations = all.length
        rows = found
        if (next.length === keys.length && next.every((key, i) => keys[i] === key)) return
        const chosen = keys[list.currentIndex], scroll = list.contentY - list.originY
        keys = next
        list.currentIndex = Math.max(0, next.indexOf(chosen))
        list.forceLayout()
        list.contentY = list.originY + Math.max(0, Math.min(scroll, list.contentHeight - list.height))
    }
    function open(key) { if (rows[key]) client.selectChannel(key) }
    function move(step) {
        let index = list.currentIndex + step
        while (index >= 0 && index < list.count && !rows[keys[index]]) index += step
        if (index < 0) query.forceActiveFocus(Qt.TabFocusReason)
        else if (index < list.count) list.currentIndex = index
        else start.forceActiveFocus(Qt.TabFocusReason)
    }
    function focusActive() {
        const index = keys.findIndex(key => key === client.channelId)
        list.currentIndex = index >= 0 ? index : keys.findIndex(key => !!rows[key])
        if (list.currentIndex < 0) query.forceActiveFocus(Qt.TabFocusReason)
        else {
            list.positionViewAtIndex(list.currentIndex, ListView.Contain)
            list.forceActiveFocus(Qt.TabFocusReason)
        }
    }
    function reset() {
        query.clear()
        list.positionViewAtBeginning()
    }
    onVisibleChanged: refresh()
    onTermChanged: refresh()
    Component.onCompleted: refresh()
    Connections {
        target: client
        function onNavigation() { if (inbox.visible) Qt.callLater(inbox.refresh) }
    }
    C.TextField {
        id: query
        objectName: "directFilter"
        RemoteEntry { field: query }
        Layout.fillWidth: true
        Layout.margins: 8*inbox.u
        leftPadding: 32*inbox.u
        rightPadding: 10*inbox.u
        color: ui.fg
        placeholderText: qsTr("Find a conversation")
        placeholderTextColor: ui.muted
        font.pixelSize: 14*inbox.u
        maximumLength: 64
        background: Rectangle {
            implicitHeight: 34*inbox.u
            radius: 7*inbox.u
            color: ui.bg
            border.color: query.activeFocus ? ui.accent : ui.line
            border.width: query.activeFocus ? 2 : 1
            K.Icon {
                x: 9*inbox.u
                anchors.verticalCenter: parent.verticalCenter
                implicitWidth: 16*inbox.u; implicitHeight: implicitWidth
                source: "search"; isMask: true; color: ui.muted
            }
        }
        onAccepted: inbox.open(inbox.keys.find(key => !!inbox.rows[key]))
        Keys.onDownPressed: inbox.focusActive()
        // Escape is also the window's Back.
        Keys.onShortcutOverride: event => { if (event.key === Qt.Key_Escape && text) event.accepted = true }
        Keys.onEscapePressed: event => {
            event.accepted = !!text
            clear()
        }
    }
    ListView {
        id: list
        objectName: "directList"
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Direct messages")
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.leftMargin: 8*inbox.u
        // The scroll bar has the gap beside the rows.
        readonly property int gap: Math.round(8*inbox.u)
        clip: true
        spacing: 2
        model: inbox.keys
        keyNavigationEnabled: false
        highlightFollowsCurrentItem: false
        activeFocusOnTab: count > 0
        WheelScroll { view: list }
        onCurrentIndexChanged: if (activeFocus) positionViewAtIndex(currentIndex, ListView.Contain)
        onActiveFocusChanged: if (activeFocus && !inbox.rows[inbox.keys[currentIndex]]) inbox.move(1)
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Up) inbox.move(-1)
            else if (event.key === Qt.Key_Down) inbox.move(1)
            else if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space].includes(event.key)) inbox.open(inbox.keys[currentIndex])
            else if (event.key === Qt.Key_Menu) inbox.organize(inbox.rows[inbox.keys[currentIndex]])
            else return
            event.accepted = true
        }
        C.Label {
            objectName: "directEmpty"
            visible: !list.count && !!client.channelId
            width: parent.width
            padding: 8*inbox.u
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: ui.muted
            font.pixelSize: 14*inbox.u
            text: inbox.conversations ? qsTr("No conversation matches. Use New message to start one.")
                                      : qsTr("No conversations yet. Use New message to start one.")
        }
        delegate: Column {
            id: entry
            required property int index
            required property string modelData
            readonly property var row: inbox.rows[modelData]
            readonly property bool heading: !row
            readonly property bool group: row?.type === "G"
            readonly property bool muted: !!row?.muted
            readonly property bool unread: !!row?.unread && !muted
            readonly property int mentions: row?.mentions || 0
            readonly property int count: !group && unread ? Math.max(1, mentions) : mentions
            readonly property bool chosen: !heading && client.channelId === modelData && !ui.showingPlugin
            width: ListView.view.width - list.gap
            C.Label {
                visible: entry.heading
                textFormat: Text.PlainText
                text: entry.modelData === "favorites" ? qsTr("Favorites") : qsTr("Other conversations")
                font.pixelSize: 12*inbox.u; font.weight: Font.DemiBold; font.capitalization: Font.AllUppercase
                color: ui.muted
                leftPadding: 8*inbox.u; topPadding: (entry.index ? 12 : 4)*inbox.u; bottomPadding: 5*inbox.u
            }
            C.ItemDelegate {
                id: conversation
                objectName: "direct-" + entry.modelData
                visible: !entry.heading
                width: parent.width
                height: 52*inbox.u
                leftPadding: 8*inbox.u
                rightPadding: 9*inbox.u
                focusPolicy: Qt.NoFocus
                Accessible.name: [entry.row?.display_name, entry.group ? members.text : face.presenceLabel, said.text,
                                  entry.muted ? qsTr("Muted") : "",
                                  entry.count ? qsTr("%1 unread").arg(entry.count) : entry.unread ? qsTr("Unread") : ""
                                 ].filter(Boolean).join(", ")
                onClicked: { list.currentIndex = entry.index; inbox.open(entry.modelData) }
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    onTapped: inbox.organize(entry.row)
                }
                background: Rectangle {
                    radius: 7
                    color: entry.chosen ? ui.tint : conversation.hovered || conversation.down ? Qt.alpha(ui.fg,.065) : "transparent"
                    border.width: list.activeFocus && entry.ListView.isCurrentItem ? 2 : 0
                    border.color: ui.accent
                }
                contentItem: RowLayout {
                    spacing: 10*inbox.u
                    Avatar {
                        id: face
                        visible: !entry.group
                        user: entry.row?.person || ({})
                        status: user.status || "offline"
                        size: 36*inbox.u
                    }
                    Rectangle {
                        visible: entry.group
                        implicitWidth: 36*inbox.u; implicitHeight: implicitWidth; radius: width/2
                        color: Qt.alpha(ui.fg,.09)
                        K.Icon {
                            anchors.centerIn: parent
                            implicitWidth: ui.barIcon; implicitHeight: implicitWidth
                            source: "group"; isMask: true; color: ui.muted
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 1
                        C.Label {
                            objectName: "directName"
                            Layout.fillWidth: true
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            text: entry.row?.display_name || ""
                            color: entry.unread || entry.chosen ? ui.fg : ui.muted
                            font.pixelSize: 14*inbox.u
                            font.weight: entry.unread || entry.chosen ? Font.DemiBold : Font.Medium
                        }
                        // A group has nobody to say it about.
                        StatusLine {
                            id: said
                            Layout.fillWidth: true
                            user: entry.row?.person || ({})
                            extra: entry.group ? ({}) : face.extra
                        }
                        C.Label {
                            id: members
                            objectName: "directNote"
                            visible: !!text && !said.visible
                            Layout.fillWidth: true
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            text: entry.group ? qsTr("%1 members").arg(entry.row.display_name.split(",").length) :
                                  entry.row?.person?.is_bot ? qsTr("Bot") : ""
                            color: ui.muted
                            font.pixelSize: 12*inbox.u
                        }
                    }
                    K.Icon {
                        visible: entry.muted
                        implicitWidth: ui.smallIcon; implicitHeight: implicitWidth
                        source: "notifications-disabled"; isMask: true; color: ui.muted
                    }
                    Rectangle {
                        objectName: "directCount"
                        visible: entry.count > 0
                        implicitWidth: Math.max(19*inbox.u, number.implicitWidth + 10); implicitHeight: 19*inbox.u
                        radius: height/2; color: "#c02749"
                        C.Label {
                            id: number
                            anchors.centerIn: parent
                            textFormat: Text.PlainText
                            text: entry.count > 99 ? "99+" : entry.count
                            color: "white"; font.pixelSize: 12*inbox.u; font.bold: true
                        }
                    }
                    Rectangle {
                        visible: entry.unread && !entry.count
                        implicitWidth: 8*inbox.u; implicitHeight: implicitWidth; radius: height/2; color: ui.accent
                    }
                }
            }
        }
    }
    C.ItemDelegate {
        id: start
        objectName: "directNew"
        Layout.fillWidth: true
        Layout.margins: 8*inbox.u
        implicitHeight: 36*inbox.u
        leftPadding: 10*inbox.u
        Accessible.name: qsTr("New message")
        Keys.onUpPressed: inbox.focusActive()
        onClicked: ui.search("people", query.text.trim())
        background: Rectangle {
            radius: 7
            color: start.hovered || start.down ? Qt.alpha(ui.fg,.065) : "transparent"
            border.width: start.visualFocus ? 2 : 0
            border.color: ui.accent
        }
        contentItem: RowLayout {
            spacing: 10*inbox.u
            K.Icon { source: "document-edit"; isMask: true; color: ui.muted; implicitWidth: ui.smallIcon; implicitHeight: implicitWidth }
            C.Label { Layout.fillWidth: true; textFormat: Text.PlainText; text: start.Accessible.name; color: ui.fg; font.pixelSize: 14*inbox.u; elide: Text.ElideRight }
        }
    }
}
