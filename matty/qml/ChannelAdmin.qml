pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

C.Popup {
    id: sheet
    objectName: "channelAdmin"
    readonly property var service: client.channelAdmin
    readonly property var rights: service.rights
    readonly property var person: service.target
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property bool people: page==="add" || page==="members"
    readonly property bool editing: ["display_name","name","purpose","header"].includes(page)
    readonly property int limit: page==="header" ? 1024 : page==="purpose" ? 250 : 64
    readonly property bool isPrivate: client.channel.type==="P"
    readonly property string channel: client.channel.display_name || ""
    readonly property var titles: ({
        menu: qsTr("Manage channel"), display_name: qsTr("Channel name"), purpose: qsTr("Purpose"),
        header: qsTr("Header"), add: qsTr("Add people"), members: qsTr("Manage members"),
        member: qsTr("Channel member"), archive: qsTr("Archive channel"),
        name: qsTr("Channel URL"), privacy: isPrivate ? qsTr("Make public") : qsTr("Make private")
    })
    property string page: "menu"
    property Item origin
    property string result: ""
    property int position: 0
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(ui.width-32,560*u)
    height: Math.min(ui.height-32,380*u)
    padding: 17*u
    modal: true
    focus: true
    closePolicy: C.Popup.NoAutoClose
    enter: Transition {}
    exit: Transition {}
    C.Overlay.modal: Rectangle { color: ui.dim }
    background: Surface { radius: sheet.tv ? 0 : 12*sheet.u; border.width: sheet.tv ? 0 : 1 }
    PageFrame { popup: sheet }
    component Surface: Rectangle {
        radius: (sheet.tv ? 18 : 12)*sheet.u; color: ui.bg; border.color: ui.line
    }
    component Label: C.Label {
        Layout.fillWidth: true; Layout.minimumWidth: 0
        textFormat: Text.PlainText
        color: ui.fg; elide: Text.ElideRight
        font.pixelSize: (sheet.tv ? 17 : 14)*sheet.u
    }
    component Control: PanelButton {
        id: action
        mediaAction: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Keys.onPressed: event=>{
            if (![Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key)) return
            if (!event.isAutoRepeat) action.click()
            event.accepted=true
        }
    }
    component Choice: Control {
        id: tile
        required property string targetPage
        objectName: "manage-"+targetPage
        row: true
        text: sheet.titles[targetPage]
        visible: sheet.rights.edit===true
        Layout.preferredHeight: (sheet.tv ? 54 : 42)*sheet.u
        onClicked: sheet.choose(tile)
        Keys.onPressed: event=>{
            const key=event.key
            if ([Qt.Key_Left,Qt.Key_Right,Qt.Key_Up,Qt.Key_Down].includes(key)) {
                const at=sheet.tiles.indexOf(tile)
                const next=at+(key===Qt.Key_Left ? -1 : key===Qt.Key_Right ? 1 : key===Qt.Key_Up ? -2 : 2)
                sheet.focusButton(sheet.tiles[next])
            } else if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(key)) {
                if (!event.isAutoRepeat) tile.click()
            } else return
            event.accepted=true
        }
    }
    readonly property var tiles: [nameButton, purposeButton, headerButton, addButton,
                                  membersButton, urlButton, privacyButton, archiveButton].filter(b=>b.visible)
    function focusButton(button) {
        (button?.visible && button.enabled ? button : back).forceActiveFocus(Qt.TabFocusReason)
    }
    function inspect(id) {
        origin=null
        result=""
        page="menu"
        open()
        focusButton(back)
        service.begin(id)
    }
    function choose(tile) {
        if (service.pending || client.channelBusy) return
        origin=tile
        result=""
        if (tile===archiveButton) {
            confirmation.ask("archive",tile)
            return
        }
        if (tile===privacyButton) {
            confirmation.ask(isPrivate ? "public" : "private",tile)
            return
        }
        page=tile.targetPage
        if (editing) {
            editor.text=client.channel[page] || ""
            editor.cursorPosition=0
            focusButton(editor)
        } else {
            position=0
            query.clear()
            focusButton(back)
            service.people(page==="add","",false)
        }
    }
    function focusList() {
        if (!people || !list.count) return focusButton(query)
        list.currentIndex=Math.min(position,list.count-1)
        list.positionViewAtIndex(list.currentIndex,ListView.Contain)
        focusButton(list)
    }
    function goBack() {
        if (page==="menu" || client.channelBusy) { close(); return }
        if (page==="member") {
            page="members"
            focusList()
            return
        }
        goToMenu()
    }
    function findPeople() {
        searchDelay.stop()
        if (!people || !visible) return
        position=0
        service.people(page==="add",query.text,false)
    }
    function selectPerson(index) {
        if (searchDelay.running || !people || service.pending || index<0 || index>=list.count) return
        position=index
        service.select(service.rows[index].id)
    }
    onClosed: {
        searchDelay.stop()
        confirmation.close()
        service.end()
        editor.clear()
        query.clear()
        page="menu"
        origin=null
        result=""
    }
    Connections {
        target: sheet.service
        function onInvalidated() { sheet.close() }
        function onReady() {
            if (sheet.visible && back.activeFocus && ![archiveButton,privacyButton].includes(sheet.tiles[0]))
                sheet.focusButton(sheet.tiles[0])
        }
        function onSelected() {
            if (!sheet.visible || !sheet.people) return
            if (sheet.page==="add") confirmation.ask("add",list)
            else {
                sheet.page="member"
                sheet.focusButton(back)
            }
        }
        function onCompleted(action) {
            if (!sheet.visible) return
            sheet.result=({edit:qsTr("Channel updated"), add:qsTr("Member added"),
                           remove:qsTr("Member removed"), promote:qsTr("Channel admin added"),
                           demote:qsTr("Admin role removed")})[action] || ""
            sheet.goToMenu()
        }
    }
    function goToMenu() {
        searchDelay.stop()
        page="menu"
        service.resetPeople()
        editor.clear()
        query.clear()
        focusButton(origin)
    }
    Timer { id: searchDelay; interval: 300; onTriggered: sheet.findPeople() }
    contentItem: ColumnLayout {
        spacing: (sheet.tv ? 16 : 12)*sheet.u
        Keys.onShortcutOverride: event=>{ if (event.key===Qt.Key_Escape) event.accepted=true }
        Keys.onEscapePressed: event=>{ if (!event.isAutoRepeat) sheet.goBack(); event.accepted=true }
        RowLayout {
            Layout.fillWidth: true
            PageTop {
                visible: sheet.tv
                Layout.fillWidth: true
                glyph: sheet.page==="menu" ? "configure" : ({add:"list-add",members:"group",member:"user",
                    name:"insert-link"})[sheet.page] || "document-edit"
                over: (sheet.isPrivate ? qsTr("Private") : qsTr("Public"))+"  ·  "+sheet.channel
                title: sheet.titles[sheet.page] || ""
                leave: ""
            }
            ColumnLayout {
                visible: !sheet.tv
                Layout.fillWidth: true; Layout.minimumWidth: 0
                spacing: 3*sheet.u
                Label {
                    textFormat: Text.PlainText
                    text: sheet.titles[sheet.page] || ""
                    font.weight: Font.DemiBold; font.pixelSize: 19*sheet.u
                }
                Label {
                    textFormat: Text.PlainText
                    text: (sheet.isPrivate ? qsTr("Private") : qsTr("Public"))+"  ·  "+sheet.channel
                    color: ui.muted
                }
            }
            Control {
                id: back
                objectName: "manageBack"
                readonly property bool cross: sheet.page==="menu" && !sheet.tv
                flat: cross
                text: cross ? "" : sheet.page==="menu" ? qsTr("Close") : qsTr("Back")
                Accessible.name: cross ? qsTr("Close") : text
                icon.name: sheet.page==="menu" ? "window-close" : "go-previous"
                Layout.fillWidth: false
                onClicked: sheet.goBack()
                KeyNavigation.up: sheet.editing ? save : sheet.people ? query :
                    sheet.page==="member" ? (remove.visible ? remove : role.visible ? role : null) :
                    sheet.tiles[sheet.tiles.length-1] || null
                KeyNavigation.down: sheet.editing ? editor : sheet.people ? (list.count ? list : query) :
                    sheet.page==="member" ? (role.visible ? role : remove.visible ? remove : null) :
                    sheet.tiles[0] || null
                KeyNavigation.left: sheet.people ? query : null
            }
        }
        GridLayout {
            visible: sheet.page==="menu"
            Layout.fillWidth: true; Layout.fillHeight: !sheet.tv
            columns: 2; columnSpacing: 12*sheet.u; rowSpacing: 10*sheet.u
            uniformCellWidths: true
            Choice { id: nameButton; targetPage: "display_name"; icon.name: "edit-rename" }
            Choice { id: purposeButton; targetPage: "purpose"; icon.name: "document-edit" }
            Choice { id: headerButton; targetPage: "header"; icon.name: "format-text-bold" }
            Choice {
                id: addButton
                targetPage: "add"; icon.name: "list-add"
                visible: sheet.rights.members===true
            }
            Choice {
                id: membersButton
                targetPage: "members"; icon.name: "group"
                visible: !!(sheet.rights.members || sheet.rights.roles)
            }
            Choice {
                id: urlButton
                targetPage: "name"; icon.name: "insert-link"
                visible: sheet.rights.url===true
            }
            Choice {
                id: privacyButton
                targetPage: "privacy"
                icon.name: sheet.isPrivate ? "object-unlocked" : "object-locked"
                visible: sheet.rights.convert===true
            }
            Choice {
                id: archiveButton
                targetPage: "archive"; icon.name: "archive-insert"
                visible: sheet.rights.archive===true
            }
        }
        ColumnLayout {
            visible: sheet.editing
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 10*sheet.u
            Label {
                visible: sheet.page==="name"
                text: qsTr("Enter the last part of the link after /channels/")
                color: ui.muted
            }
            C.ScrollView {
                id: editorFrame
                // What can't be long is no taller than any other field.
                readonly property bool short: sheet.tv && sheet.limit===64
                Layout.fillWidth: true; Layout.fillHeight: !short
                Layout.minimumHeight: 55*sheet.u
                Layout.maximumHeight: short ? 55*sheet.u : sheet.tv ? 190*sheet.u : Infinity
                clip: true
                C.TextArea {
                    K.SpellCheck.enabled: false
                    id: editor
                    objectName: "channelAdminEdit"
                    readonly property Item tvUp: back
                    readonly property Item tvDown: save
                    readonly property bool prose: sheet.page!=="name"
                    EntryFace { id: editorFace; field: editor; tall: true }
                    Keys.onRightPressed: event=>{
                        event.accepted=sheet.tv && cursorPosition===length && !selectedText
                        if (event.accepted) editorFace.keyboardButton.forceActiveFocus(Qt.TabFocusReason)
                    }
                    textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap
                    font.pixelSize: 15*sheet.u
                    color: ui.fg; padding: 12*sheet.u
                    background: Rectangle {
                        color: ui.panel; border.color: editor.activeFocus ? ui.accent : ui.line
                        border.width: editor.activeFocus ? 2 : 1; radius: 10*sheet.u
                    }
                }
                WheelScroll { area: editorFrame }
            }
            RowLayout {
                Layout.fillWidth: true
                Label {
                    textFormat: Text.PlainText
                    color: ui.muted
                    text: qsTr("%1 / %2").arg(Array.from(editor.text).length).arg(sheet.limit)
                }
                Control {
                    id: save
                    objectName: "manageSave"
                    Layout.fillWidth: false
                    text: sheet.page==="name" ? qsTr("Review") : qsTr("Save")
                    icon.name: sheet.page==="name" ? "go-next" : "document-save"
                    KeyNavigation.up: editor
                    KeyNavigation.down: back
                    onClicked: if (sheet.service.save(sheet.page,editor.text)) confirmation.ask("url",save)
                }
            }
        }
        ColumnLayout {
            visible: sheet.people
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 10*sheet.u
            EntryField {
                id: query
                objectName: "channelAdminQuery"
                readonly property Item tvUp: back
                readonly property Item tvDown: list.count ? list : back
                Layout.fillWidth: true; Layout.minimumWidth: 0
                font.pixelSize: 14*sheet.u
                color: ui.fg; padding: 11*sheet.u
                placeholderText: qsTr("Search by name or username")
                placeholderTextColor: ui.muted
                maximumLength: 128
                background: Rectangle {
                    color: ui.panel; border.color: query.activeFocus ? ui.accent : ui.line
                    border.width: query.activeFocus ? 2 : 1; radius: 10*sheet.u
                }
                onTextEdited: {
                    if (sheet.people && !client.channelBusy) {
                        sheet.service.resetPeople()
                        searchDelay.restart()
                    }
                }
                onAccepted: sheet.findPeople()
            }
            ListView {
                id: list
                objectName: "managePeople"
                readonly property bool nativeKeys: true
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true; reuseItems: true
                spacing: 4*sheet.u
                highlightMoveDuration: 0
                activeFocusOnTab: true
                keyNavigationEnabled: false
                boundsBehavior: Flickable.StopAtBounds
                model: sheet.service.rows
                C.ScrollBar.vertical: C.ScrollBar { policy: sheet.tv ? C.ScrollBar.AlwaysOff : C.ScrollBar.AsNeeded }
                SlimBar { parent: list; flick: list; visible: sheet.tv && list.contentHeight > list.height + 1; anchors { top: parent.top; bottom: parent.bottom; right: parent.right } }
                WheelScroll { view: list }
                onCountChanged: {
                    if (count && currentIndex<0) currentIndex=0
                    if (count && sheet.people && back.activeFocus) sheet.focusList()
                }
                Keys.onPressed: event=>{
                    const key=event.key
                    if (key===Qt.Key_Up && currentIndex<=0) sheet.focusButton(query)
                    else if (key===Qt.Key_Down && currentIndex>=count-1) sheet.focusButton(next)
                    else if (key===Qt.Key_Up) decrementCurrentIndex()
                    else if (key===Qt.Key_Down) incrementCurrentIndex()
                    else if (key===Qt.Key_PageUp || key===Qt.Key_PageDown)
                        currentIndex=Math.max(0,Math.min(count-1,currentIndex+(key===Qt.Key_PageUp ? -5 : 5)))
                    else if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(key)) {
                        if (!event.isAutoRepeat) sheet.selectPerson(currentIndex)
                    } else return
                    event.accepted=true
                }
                delegate: C.ItemDelegate {
                    id: personRow
                    required property var modelData
                    required property int index
                    objectName: "managePerson"+index
                    readonly property bool nativeKeys: true
                    readonly property bool chosen: list.activeFocus && ListView.isCurrentItem
                    width: list.width-12*sheet.u; height: (sheet.tv ? 54 : 40)*sheet.u
                    text: ui.plain(modelData.handle)
                    Binding { target: personRow; property: "leftInset"; value: 0; when: sheet.tv }
                    Binding { target: personRow; property: "rightInset"; value: 0; when: sheet.tv }
                    focusPolicy: Qt.NoFocus
                    Keys.onPressed: event=>{
                        if (![Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key)) return
                        if (!event.isAutoRepeat) sheet.selectPerson(index)
                        event.accepted=true
                    }
                    onClicked: {
                        list.currentIndex=index
                        sheet.focusButton(list)
                        sheet.selectPerson(index)
                    }
                    contentItem: C.Label {
                        text: personRow.modelData.handle
                        leftPadding: 10*sheet.u
                        color: sheet.tv && personRow.chosen ? (ui.onDark(ui.accent) ? "white" : "#111723") : ui.fg; textFormat: Text.PlainText; elide: Text.ElideRight
                        verticalAlignment: Text.AlignVCenter
                        font.pixelSize: (sheet.tv ? 18 : 15)*sheet.u
                    }
                    background: Rectangle {
                        radius: 9*sheet.u
                        color: !personRow.chosen ? ui.panel : sheet.tv ? ui.accent : ui.subtle
                        border.width: personRow.chosen ? Math.ceil(2*sheet.u) : 1
                        border.color: !personRow.chosen ? ui.line : sheet.tv ? ui.fg : ui.accent
                    }
                }
            }
            Control {
                id: next
                visible: sheet.service.more
                text: qsTr("Load more")
                KeyNavigation.up: list
                KeyNavigation.down: back
                onClicked: {
                    sheet.position=list.count
                    sheet.focusButton(back)
                    sheet.service.people(sheet.page==="add",query.text,true)
                }
            }
        }
        ColumnLayout {
            visible: sheet.page==="member"
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 12*sheet.u
            Label {
                textFormat: Text.PlainText
                text: sheet.person.handle || ""
                font.pixelSize: 22*sheet.u; font.weight: Font.DemiBold
            }
            Label {
                textFormat: Text.PlainText
                text: sheet.person.admin ? qsTr("Channel admin") : qsTr("Channel member")
                color: ui.muted
            }
            Control {
                id: role
                objectName: "manageRole"
                row: true
                visible: sheet.person.change===true
                icon.name: "user-identity"
                text: sheet.person.admin ? qsTr("Remove admin role") : qsTr("Make channel admin")
                KeyNavigation.up: back
                KeyNavigation.down: remove.visible ? remove : back
                onClicked: confirmation.ask(sheet.person.admin ? "demote" : "promote",role)
            }
            Control {
                id: remove
                objectName: "manageRemove"
                row: true
                visible: sheet.person.remove===true
                icon.name: "list-remove"; text: qsTr("Remove from channel")
                KeyNavigation.up: role.visible ? role : back
                KeyNavigation.down: back
                onClicked: confirmation.ask("remove",remove)
            }
        }
        Label {
            textFormat: Text.PlainText
            visible: !!text
            text: sheet.service.message || sheet.result ||
                  (sheet.page==="member" && !role.visible && !remove.visible ?
                   qsTr("No changes are available for this member.") : "")
            color: ui.muted
            maximumLineCount: 2; wrapMode: Text.Wrap
        }
        Item { visible: sheet.tv && !sheet.people; Layout.fillHeight: true }
        PageFoot {
            visible: sheet.tv
            Layout.fillWidth: true
            leave: sheet.page==="menu" ? qsTr("Close") : qsTr("Back")
        }
    }
    C.Popup {
        id: confirmation
        z: sheet.z+1
        objectName: "manageConfirm"
        property string action
        property Item origin
        readonly property string handle: sheet.person.handle || ""
        readonly property var captions: ({
            add: qsTr("Add"), remove: qsTr("Remove"), archive: qsTr("Archive"),
            "public": qsTr("Make public"), "private": qsTr("Make private"), url: qsTr("Change URL"),
            promote: qsTr("Make admin"), demote: qsTr("Remove role")
        })
        readonly property var questions: ({
            "public": qsTr("Make this private channel public? Other team members may be able to read past messages and files and join without an invitation."),
            "private": qsTr("Make this public channel private? Current members keep access. Other team members may need an invitation. Copies already shared remain visible."),
            url: qsTr("Change /channels/%1 to /channels/%2? Old links and channel mentions may stop working.").arg(client.channel.name || "").arg(editor.text),
            add: qsTr("Add %1 to this channel?").arg(handle),
            remove: qsTr("Remove %1 from this channel?").arg(handle),
            promote: qsTr("Make %1 a channel admin?").arg(handle),
            demote: qsTr("Remove the channel admin role from %1?").arg(handle),
            archive: qsTr("Archive this channel for everyone? Matty will clear its local messages and drafts.")
        })
        function ask(key,button) {
            action=key
            origin=button
            open()
            sheet.focusButton(cancel)
        }
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(ui.width-52*sheet.u,(sheet.tv ? 630 : 540)*sheet.u)
        padding: 22*sheet.u
        focus: true; modal: true
        enter: Transition {}
        exit: Transition {}
        background: Surface {}
        C.Overlay.modal: Rectangle { color: ui.tv ? "#ad040b16" : ui.dim }
        onClosed: {
            if (sheet.visible) sheet.focusButton(origin)
            origin=null
        }
        contentItem: ColumnLayout {
            spacing: 15*sheet.u
            Label {
                textFormat: Text.PlainText
                font.pixelSize: 22*sheet.u; font.weight: Font.DemiBold
                text: [sheet.channel,ui.serverName].filter(Boolean).join("  ·  ")
            }
            Label {
                textFormat: Text.PlainText
                text: "#"+(client.channel.name || "")
                color: ui.muted
                wrapMode: Text.Wrap
            }
            Label {
                textFormat: Text.PlainText
                text: confirmation.questions[confirmation.action] || ""
                wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true
                uniformCellSizes: true
                Control {
                    id: cancel
                    objectName: "manageCancel"
                    text: qsTr("Cancel")
                    KeyNavigation.right: accept
                    onClicked: confirmation.close()
                }
                Control {
                    id: accept
                    objectName: "manageAccept"
                    text: confirmation.captions[confirmation.action] || ""
                    KeyNavigation.left: cancel
                    onClicked: {
                        confirmation.close()
                        sheet.service.apply(confirmation.action)
                    }
                }
            }
        }
    }
}
