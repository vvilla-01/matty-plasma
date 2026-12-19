import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
Rectangle {
    id: people
    color: ui.panel
    readonly property real u: ui.scale
    ColumnLayout {
        anchors.fill: parent; spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.preferredHeight: 62*people.u; Layout.leftMargin: 16; Layout.rightMargin: 8
            C.Label { Layout.fillWidth: true; font.weight: Font.DemiBold; font.pixelSize: 16*people.u; color: ui.fg; text: qsTr("Members") + "  " + client.members.length }
            ActionIcon { id: search; glyph: "search"; tip: qsTr("Find people"); onClicked: ui.search("people") }
        }
        Rectangle { Layout.fillWidth: true; color: ui.line; implicitHeight: 1 }
        ListView {
            id: roster
            Layout.fillHeight: true; Layout.fillWidth: true; clip: true; Layout.margins: 8*people.u
            model: client.members
            C.ScrollBar.vertical: C.ScrollBar {}
            delegate: Column {
                id: entry
                function focusMember() { member.forceActiveFocus(Qt.TabFocusReason) }
                required property int index
                required property var modelData
                readonly property var detail: { let rev=plugin.revision; return plugin.person(modelData.id) }
                width: ListView.view.width
                C.Label {
                    visible: entry.index===0 || client.members[entry.index-1]?.status!==entry.modelData.status
                    text: ({online:qsTr("Online"),away:qsTr("Away"),dnd:qsTr("Do not disturb")})[entry.modelData.status] || qsTr("Offline")
                    font.pixelSize: 13*people.u; font.weight: Font.DemiBold; color: ui.muted
                    topPadding: 14*people.u; bottomPadding: 6*people.u; leftPadding: 8
                }
                C.ItemDelegate {
                    id: member
                    readonly property bool nativeKeys: client.bigscreen
                    Keys.onPressed: event=>{
                        if (!client.bigscreen) return
                        if ([Qt.Key_Return,Qt.Key_Enter,Qt.Key_Select].includes(event.key)) click()
                        else if (event.key===Qt.Key_Left) chat.focusMessages()
                        else if (event.key===Qt.Key_Up || event.key===Qt.Key_Down) {
                            const i=entry.index+(event.key===Qt.Key_Up ? -1 : 1)
                            if (i<0) search.forceActiveFocus(Qt.TabFocusReason)
                            else if (i<roster.count) {
                                roster.positionViewAtIndex(i,ListView.Contain)
                                roster.forceLayout()
                                roster.itemAtIndex(i)?.focusMember()
                            }
                        } else return
                        event.accepted=true
                    }
                    background: Rectangle {
                        radius: 8*people.u
                        color: member.activeFocus ? ui.tint : member.hovered ? Qt.alpha(ui.fg,.065) : "transparent"
                        border.color: ui.accent
                        border.width: member.activeFocus ? Math.ceil(2*people.u) : 0
                    }
                    width: parent.width
                    height: 51*people.u
                    Accessible.name: ui.fullname(entry.modelData)
                    onClicked: ui.profile(entry.modelData)
                    contentItem: RowLayout {
                        spacing: 10*people.u
                        Avatar { user: entry.modelData; size: 33*people.u }
                        ColumnLayout {
                            spacing: 2
                            Layout.fillWidth: true
                            C.Label { Layout.fillWidth: true; elide: Text.ElideRight; color: ui.fg; font.pixelSize: (client.bigscreen ? 16 : 14)*people.u; text: ui.fullname(entry.modelData); textFormat: Text.PlainText }
                            C.Label { Layout.fillWidth: true; elide: Text.ElideRight; color: ui.muted; font.pixelSize: (client.bigscreen ? 14 : 12)*people.u; visible: !!text; textFormat: Text.PlainText
                                text: entry.detail.activity || entry.modelData.subtitle || (entry.detail.voice ? qsTr("In voice") : "") }
                        }
                        Rectangle {
                            visible: !!entry.detail.live; color: "#d93552"; radius: 4; implicitWidth: 34*people.u; implicitHeight: 17*people.u
                            C.Label { anchors.centerIn: parent; color: "white"; text: "LIVE"; font.bold: true; font.pixelSize: 10*people.u }
                        }
                    }
                }
            }
        }
    }
}
