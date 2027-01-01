pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

C.Popup {
    id: sheet
    objectName: "categorySheet"
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(492*u,ui.width-32)
    readonly property real rowHeight: tv ? 54 : 42
    height: Math.min((naming ? manager.error ? 269 : 238 :
                      112 + Math.max(1,Math.min(7,entries.length))*(rowHeight+5) +
                      (page==="delete" || manager.error ? 26 : 0))*u,ui.height-32)
    padding: Math.round(16*u)
    modal: true
    focus: true
    // Handle the first D-pad input even on Plasma styles with a slow fade.
    enter: Transition {}
    exit: Transition {}
    closePolicy: C.Popup.NoAutoClose
    background: Rectangle { radius: sheet.tv ? 0 : 12*sheet.u; color: ui.bg; border.color: ui.line; border.width: sheet.tv ? 0 : 1 }
    PageFrame { popup: sheet }
    C.Overlay.modal: Rectangle { color: ui.dim }
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property var manager: client.categoryEditor
    readonly property bool naming: page==="create" || page==="rename"
    readonly property var sorts: [
        {key:"",title:qsTr("Default")}, {key:"alpha",title:qsTr("Alphabetical")},
        {key:"recent",title:qsTr("Recent activity")}, {key:"manual",title:qsTr("Manual order")}
    ]
    property string ownerTeam
    property string origin
    property string page
    property string heading
    property string caption
    property var category: ({})
    property var entries: []
    property string channelId
    property bool direct
    function show(row) {
        ownerTeam=client.teamId
        origin=row ? row.type==="H" ? "category-"+row.category : "channel-"+row.id : ""
        channelId=row?.id || ""
        direct=["D","G"].includes(row?.type)
        const found=manager.rows().find(g=>g.id===row?.category)
        category=found || ({})
        caption=row?.display_name || row?.name || ""
        display(found ? "detail" : channelId ? "move" : "groups")
        open()
    }
    function display(target) {
        manager.clearError()
        page=target
        let rows=[]
        const items=manager.rows()
        const g=category
        const index=items.findIndex(i=>i.id===g.id)
        function action(id, title, icon, key="", note="") { rows.push({id,title,icon,key,note}) }
        if (target==="groups") {
            heading=qsTr("Categories")
            caption=qsTr("Organize your sidebar for this team")
            if (items.length) action("create",qsTr("New category"),"list-add")
            for (const item of items) {
                if (item.type==="managed") continue
                const mode=sorts.find(i=>i.key===item.sorting)
                action("detail",item.display_name,"folder",item.id,item.muted ? qsTr("Muted") : mode?.title || "")
            }
        } else if (target==="move") {
            heading=qsTr("Move to category")
            const current=manager.owner(channelId)
            for (const item of items) {
                if (item.id===current || item.type==="managed" || item.type===(direct ? "channels" : "direct_messages")) continue
                action("destination",item.display_name,"folder",item.id,
                       item.muted ? qsTr("Muted") : "")
            }
            action("groups",qsTr("Edit categories"),"configure")
        } else if (target==="detail") {
            heading=g.display_name
            caption=qsTr("Category settings")
            if (g.type!=="managed" && index>=0) {
                action("add",qsTr("Move a conversation here"),"list-add")
                if (g.type==="custom") action("rename",qsTr("Rename category"),"edit-rename")
                action("sort",qsTr("Sort conversations"),"view-sort-ascending")
                action("collapse",g.collapsed ? qsTr("Expand by default") : qsTr("Collapse by default"),
                       g.collapsed ? "arrow-down" : "arrow-right")
                if (index>0 && items[index-1].type!=="managed") action("up",qsTr("Move category up"),"go-up")
                if (index<items.length-1 && items[index+1].type!=="managed") action("down",qsTr("Move category down"),"go-down")
                if (g.type==="custom") action("delete",qsTr("Delete category"),"edit-delete")
            }
            action("groups",qsTr("All categories"),"folder")
        } else if (target==="add") {
            heading=qsTr("Move here")
            caption=g.display_name
            for (const item of manager.candidates(g.id))
                action("channel",item.name,["D","G"].includes(item.kind) ? "mail-message" :
                       item.kind==="P" ? "lock" : "view-conversation-balloon",item.id)
        } else if (target==="sort") {
            heading=qsTr("Sort conversations")
            caption=g.display_name
            for (const item of sorts)
                action("sorting",item.title,item.key===g.sorting ? "emblem-checked" : "view-sort-ascending",item.key)
        } else if (target==="delete") {
            heading=qsTr("Delete “%1”?").arg(g.display_name)
            caption=qsTr("Removes the category from your sidebar. All conversations stay available.")
            action("cancel",qsTr("Cancel"),"go-previous")
            action("confirm",qsTr("Delete category"),"edit-delete")
        } else if (naming) {
            heading=target==="create" ? qsTr("New category") : qsTr("Rename category")
            caption=""
            name.text=target==="rename" ? g.display_name : ""
        }
        if (!items.length && !manager.busy) {
            heading=qsTr("Categories")
            action("refresh",qsTr("Reload categories"),"view-refresh")
        }
        entries=rows
        choices.currentIndex=0
        choices.positionViewAtBeginning()
        if (visible) takeFocus()
    }
    function takeFocus() {
        const item=naming ? name : entries.length ? choices : back
        item.forceActiveFocus(Qt.TabFocusReason)
        if (naming) name.selectAll()
    }
    readonly property bool first: page==="groups" || page==="move" || (page==="detail" && origin.startsWith("category-"))
    function previous() {
        if (manager.busy || first) close()
        else display(page==="detail" || page==="create" ? "groups" : "detail")
    }
    function choose(row) {
        if (!row || manager.busy) return
        const key=category.id
        switch (row.id) {
        case "refresh": manager.refresh(); break
        case "detail":
            category=manager.rows().find(g=>g.id===row.key) || ({})
            display(category.id ? "detail" : "groups")
            break
        case "cancel": previous(); break
        case "confirm": manager.edit(key,"delete",""); break
        case "destination": manager.edit(row.key,"move",channelId); break
        case "channel": manager.edit(key,"move",row.key); break
        case "sorting": manager.edit(key,"sort",row.key); break
        case "up": case "down": case "collapse": manager.edit(key,row.id,""); break
        default: display(row.id)
        }
    }
    onOpened: takeFocus()
    onClosed: {
        name.text=""
        entries=[]
        category=({})
        channelId=""
        caption=heading=""
    }
    Connections {
        target: sheet.manager
        function onFinished() { if (sheet.visible) sheet.close() }
        function onReplaced() {
            if (sheet.visible && !sheet.manager.busy) sheet.display("groups")
        }
    }
    Connections {
        target: client
        function onSessionEnded() { sheet.close() }
        function onNavigation() {
            if (sheet.visible && (sheet.ownerTeam!==client.teamId ||
                (sheet.channelId && !client.channels.some(c=>c.id===sheet.channelId)))) sheet.close()
        }
    }
    readonly property string said: manager.busy ? qsTr("Saving…") : manager.error || caption
    contentItem: ColumnLayout {
        spacing: (sheet.tv ? 16 : 10)*sheet.u
        Keys.onShortcutOverride: event=>{
            if ([Qt.Key_Close,Qt.Key_Escape,Qt.Key_Back].includes(event.key)) event.accepted=true
        }
        Keys.onPressed: event=>{
            if ([Qt.Key_Close,Qt.Key_Escape,Qt.Key_Back].includes(event.key)) {
                if (!event.isAutoRepeat) sheet.previous()
                event.accepted=true
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: (sheet.tv ? 16 : 5)*sheet.u
            PageTop {
                visible: sheet.tv
                Layout.fillWidth: true
                glyph: "folder"
                title: sheet.heading
                leave: ""
            }
            C.Label {
                visible: !sheet.tv
                Layout.fillWidth: true; Layout.minimumWidth: 0
                text: sheet.heading; textFormat: Text.PlainText
                elide: Text.ElideRight; color: ui.fg
                font.pixelSize: 19*sheet.u; font.weight: Font.DemiBold
            }
            C.Label {
                textFormat: Text.PlainText
                visible: sheet.tv && choices.count>6
                text: qsTr("%1 of %2").arg(choices.currentIndex+1).arg(choices.count)
                color: ui.muted
                font.pixelSize: 15*sheet.u
            }
            PanelButton {
                id: back
                objectName: "categoryBack"
                mediaAction: true
                readonly property bool cross: sheet.first && !sheet.tv
                flat: cross
                text: cross ? "" : sheet.first ? qsTr("Close") : qsTr("Back"); icon.name: sheet.first ? "window-close" : "go-previous"
                Accessible.name: cross ? qsTr("Close") : text
                onClicked: sheet.previous()
                Keys.onPressed: event=>{
                    if (event.key===Qt.Key_Select) click()
                    else if ([Qt.Key_Up,Qt.Key_Down].includes(event.key)) sheet.takeFocus()
                    else return
                    event.accepted=true
                }
            }
        }
        C.Label {
            Layout.fillWidth: true; Layout.minimumWidth: 0
            text: sheet.said
            visible: !!text
            textFormat: Text.PlainText; color: ui.muted
            font.pixelSize: (sheet.tv ? 17 : 14)*sheet.u
            wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
        }
        EntryField {
            id: name
            objectName: "categoryName"
            visible: sheet.naming
            Layout.minimumHeight: (sheet.tv ? 54 : 36)*sheet.u
            letters: 15*sheet.u
            maximumLength: 64
            placeholderText: qsTr("Category name")
            property Item tvUp: back
            property Item tvDown: submit.enabled ? submit : back
            onAccepted: if (submit.enabled) submit.click()
        }
        PanelButton {
            id: submit
            objectName: "saveCategory"
            mediaAction: true
            row: true
            visible: sheet.naming
            Layout.fillWidth: true
            text: sheet.page==="create" ? qsTr("Create category") : qsTr("Save name")
            icon.name: "dialog-ok"
            enabled: !!name.text.trim() && !sheet.manager.busy
            onClicked: sheet.manager.edit(sheet.page==="create" ? "" : sheet.category.id,sheet.page,name.text)
            Keys.onPressed: event=>{
                if (event.key===Qt.Key_Select) click()
                else if (event.key===Qt.Key_Up) name.forceActiveFocus(Qt.TabFocusReason)
                else if (event.key===Qt.Key_Down) back.forceActiveFocus(Qt.TabFocusReason)
                else return
                event.accepted=true
            }
        }
        ListView {
            id: choices
            objectName: "categoryChoices"
            readonly property bool nativeKeys: true
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
            visible: !sheet.naming
            model: sheet.entries
            clip: true
            spacing: Math.round(5*sheet.u)
            highlightMoveDuration: 85
            WheelScroll { view: choices }
            SlimBar { parent: choices; flick: choices; visible: sheet.tv && choices.contentHeight > choices.height + 1; anchors { top: parent.top; bottom: parent.bottom; right: parent.right } }
            Keys.onPressed: event=>{
                if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter,Qt.Key_Space].includes(event.key)) {
                    if (!event.isAutoRepeat) sheet.choose(sheet.entries[currentIndex])
                } else if (event.key===Qt.Key_Up && currentIndex===0) back.forceActiveFocus(Qt.TabFocusReason)
                // At the first part of a page that fills the television there is nothing to go back to.
                else if (event.key===Qt.Key_Left) { if (!sheet.tv || !sheet.first) sheet.previous() }
                else return
                event.accepted=true
            }
            C.Label {
                visible: !choices.count
                anchors.centerIn: parent
                text: qsTr("No other conversations available")
                color: ui.muted
                font.pixelSize: (sheet.tv ? 17 : 14)*sheet.u
            }
            delegate: C.ItemDelegate {
                id: option
                readonly property bool nativeKeys: true
                required property var modelData
                objectName: "categoryAction-"+modelData.id+"-"+modelData.key
                readonly property bool lit: choices.activeFocus && ListView.isCurrentItem
                readonly property color ink: lit ? ui.dark ? "#07182a" : "white" : ui.fg
                width: choices.width-(sheet.tv ? 14*sheet.u : 16)
                height: sheet.rowHeight*sheet.u
                Binding { target: option; property: "leftInset"; value: 0; when: sheet.tv }
                Binding { target: option; property: "rightInset"; value: 0; when: sheet.tv }
                Binding { target: option; property: "leftPadding"; value: 16*sheet.u; when: sheet.tv }
                Binding { target: option; property: "rightPadding"; value: 16*sheet.u; when: sheet.tv }
                activeFocusOnTab: false
                Accessible.name: modelData.title
                onClicked: sheet.choose(modelData)
                background: Rectangle {
                    radius: 10*sheet.u
                    color: option.lit ? ui.accent : option.hovered ? ui.subtle : ui.panel
                    border.color: option.lit ? ui.fg : ui.line
                }
                contentItem: RowLayout {
                    spacing: 12*sheet.u
                    MediaGlyph {
                        glyph: option.modelData.icon
                        ink: option.lit ? option.ink : ui.accent
                        Layout.preferredHeight: client.bigscreen ? 26*sheet.u : ui.smallIcon; Layout.preferredWidth: Layout.preferredHeight
                    }
                    C.Label {
                        Layout.fillWidth: true; Layout.minimumWidth: 0
                        text: option.modelData.title; textFormat: Text.PlainText
                        font.pixelSize: (sheet.tv ? 18 : 15)*sheet.u
                        color: option.ink; elide: Text.ElideRight
                    }
                    C.Label {
                        text: option.modelData.note; textFormat: Text.PlainText
                        font.pixelSize: (sheet.tv ? 15 : 13)*sheet.u
                        color: option.lit ? option.ink : ui.muted
                    }
                }
            }
        }
        Item { visible: sheet.tv && sheet.naming; Layout.fillHeight: true }
        PageFoot {
            visible: sheet.tv
            Layout.fillWidth: true
            leave: sheet.first ? qsTr("Close") : qsTr("Back")
        }
    }
}
