import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

C.Popup {
    id: sheet
    objectName: "postReactions"
    signal more(string postId)
    property string postId
    property var choices: []
    readonly property var post: visible && postId ? client.posts.find(p=>p.id===postId) : null
    readonly property var groups: post?.reacts || []
    readonly property real u: ui.scale
    function show(id) {
        postId=id
        choices=client.quickReactions()
        open()
    }
    function react(name) {
        const id=postId
        close()
        if (name) client.react(id,name)
        else more(id)
    }
    onPostChanged: if (visible && !post) close()
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(510*u, (parent?.width || 800)-32)
    height: Math.min((parent?.height || 700)-32, (names.count ? 177+Math.min(names.count,5)*51 : 132)*u)
    padding: 18*u
    background: Rectangle { radius: 16*sheet.u; color: ui.bg; border.color: ui.line }
    modal: true
    focus: true
    onOpened: {
        names.currentIndex=0
        faces.itemAt(0)?.forceActiveFocus(Qt.TabFocusReason)
    }
    onClosed: { postId=""; choices=[] }
    component Face: Item {
        required property var entry
        Picture {
            anchors.fill: parent
            visible: !!parent.entry.image
            path: visible ? "emoji/"+parent.entry.image+"/image" : ""
        }
        C.Label {
            visible: !parent.entry.image
            anchors.centerIn: parent
            text: parent.entry.symbol || parent.entry.emoji || "+"
            textFormat: Text.PlainText
            font.pixelSize: Math.round(25*sheet.u)
            font.family: parent.entry.name ? "Noto Color Emoji" : ui.font.family
            color: parent.parent.activeFocus ? ui.dark ? "#07182a" : "white" : ui.fg
            width: parent.width+4*sheet.u
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
        }
    }
    contentItem: ColumnLayout {
        spacing: 10*sheet.u
        RowLayout {
            Layout.fillWidth: true
            C.Label {
                text: sheet.groups.length ? qsTr("Reactions") : qsTr("React")
                font.pixelSize: Math.round(21*sheet.u)
                font.weight: Font.DemiBold
                color: ui.fg
                Layout.fillWidth: true
            }
            TvHint { visible: client.bigscreen; button: qsTr("Back"); action: qsTr("Close") }
            ActionIcon { visible: !client.bigscreen; glyph: "dialog-close"; tip: qsTr("Close"); onClicked: sheet.close() }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6*sheet.u
            Repeater {
                id: faces
                model: sheet.choices.concat([{}])
                C.AbstractButton {
                    id: faceButton
                    required property int index
                    required property var modelData
                    readonly property bool nativeKeys: true
                    readonly property bool handlesDpad: true
                    objectName: "quickReaction"+index
                    readonly property bool mine: sheet.groups.some(g=>g.name===modelData.name && g.ids.includes(client.myId))
                    text: modelData.name || qsTr("More emoji")
                    Accessible.name: mine ? qsTr("Remove %1").arg(text) : text
                    C.ToolTip.visible: hovered
                    C.ToolTip.text: text
                    Layout.fillWidth: true
                    Layout.preferredWidth: 54*sheet.u
                    Layout.preferredHeight: 52*sheet.u
                    Layout.minimumWidth: 0
                    background: Rectangle {
                        radius: 12*sheet.u
                        color: faceButton.activeFocus ? ui.accent : faceButton.hovered || faceButton.mine ? ui.tint : ui.panel
                        border.color: faceButton.mine ? ui.accent : faceButton.activeFocus ? ui.fg : ui.line
                        border.width: Math.ceil(sheet.u)
                    }
                    Face { anchors.centerIn: parent; entry: faceButton.modelData; height: 29*sheet.u; width: Math.min(parent.width,height) }
                    onClicked: sheet.react(modelData.name || "")
                    Keys.onPressed: event=>{
                        if (event.key===Qt.Key_Left || event.key===Qt.Key_Right)
                            faces.itemAt((index+faces.count+(event.key===Qt.Key_Left ? -1 : 1))%faces.count)?.forceActiveFocus(Qt.TabFocusReason)
                        else if (event.key===Qt.Key_Down && names.count) names.forceActiveFocus(Qt.TabFocusReason)
                        else if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(event.key)) click()
                        else return
                        event.accepted=true
                    }
                }
            }
        }
        C.Label {
            visible: names.count>0
            text: qsTr("Who reacted")
            font.pixelSize: Math.round(16*sheet.u)
            color: ui.muted
        }
        ListView {
            id: names
            objectName: "reactionNames"
            readonly property bool nativeKeys: true
            readonly property bool handlesDpad: true
            visible: count>0
            Layout.fillHeight: true
            Layout.fillWidth: true
            clip: true
            model: {
                let people=[]
                for (const group of sheet.groups)
                    for (let i=0;i<group.ids.length;++i)
                        people.push({id:group.ids[i], name:group.users[i], group:group})
                return people
            }
            spacing: 4*sheet.u
            highlightMoveDuration: 0
            Keys.onPressed: event=>{
                if (event.key===Qt.Key_Up && currentIndex<=0) faces.itemAt(0)?.forceActiveFocus(Qt.TabFocusReason)
                else if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(event.key)) currentItem?.click()
                else return
                event.accepted=true
            }
            C.ScrollBar.vertical: C.ScrollBar {}
            delegate: C.AbstractButton {
                id: who
                objectName: "reactionUser"
                readonly property bool nativeKeys: true
                readonly property bool handlesDpad: true
                required property var modelData
                text: modelData.name || modelData.id
                width: names.width
                height: 47*sheet.u
                readonly property bool lit: ListView.isCurrentItem && names.activeFocus
                background: Rectangle { color: who.lit ? ui.tint : who.hovered ? ui.subtle : ui.panel; border.color: who.lit ? ui.accent : "transparent"; radius: 8*sheet.u }
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 7*sheet.u
                    spacing: 12*sheet.u
                    Face { entry: who.modelData.group; Layout.preferredWidth: 30*sheet.u; Layout.preferredHeight: 30*sheet.u }
                    C.Label {
                        Layout.fillWidth: true
                        text: who.text
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                        color: ui.fg
                        font.pixelSize: Math.round(17*sheet.u)
                    }
                    C.Label { text: "›"; color: ui.muted; font.pixelSize: Math.round(22*sheet.u) }
                }
                onClicked: {
                    const user=client.memberRows().find(person=>person.id===modelData.id) || {id:modelData.id, username:text}
                    sheet.close()
                    ui.profile(user)
                }
            }
        }
    }
}
