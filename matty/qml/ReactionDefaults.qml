pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

C.Popup {
    id: editor
    objectName: "reactionDefaults"
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property var selected: entries[position] || ({})
    property var entries: []
    property int position: 0
    property bool scoped: false
    property Item origin
    property string account: ""
    property string site: ""
    signal finished(int index)
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(532*u, (parent?.width || 800)-32)
    height: implicitHeight  // Said, so that PageFrame can give it back.
    padding: Math.round(18*u)
    modal: true
    focus: true
    enter: Transition {}
    exit: Transition {}
    C.Overlay.modal: Rectangle { color: ui.dim }
    background: Rectangle { radius: editor.tv ? 0 : 12*editor.u; color: ui.bg; border.color: ui.line; border.width: editor.tv ? 0 : 1 }
    PageFrame { popup: editor }
    function edit(button, index) {
        if (visible) return
        origin=button
        position=index
        site=client.site
        account=client.myId
        scoped=client.signedIn
        refresh()
        open()
    }
    function refresh() {
        entries=client.reactionDefaults(scoped)
    }
    function focusSlot(index) {
        if (visible) slots.itemAt(index)?.forceActiveFocus(Qt.TabFocusReason)
    }
    function update(name) {
        if (!visible || site!==client.site || account!==client.myId) return
        client.pinReaction(scoped, position, name)
        refresh()
    }
    onOpened: focusSlot(position)
    onClosed: {
        if (origin?.visible && origin.enabled) origin.forceActiveFocus(Qt.TabFocusReason)
        origin=null
        entries=[]
        site=""
        account=""
        finished(position)
    }
    Connections {
        target: client
        function onEmojiChanged() { if (editor.visible && editor.scoped) editor.refresh() }
        function onSessionEnded() {
            editor.origin=null
            ui.dismissForSwitch(picker)
            ui.dismissForSwitch(editor)
        }
    }
    ExpressionPicker {
        id: picker
        objectName: "quickReactionPicker"
        emojiOnly: true
        rememberChoice: false
        builtInOnly: !editor.scoped
        // A delayed close can steal focus from the next account.
        exit: Transition {}
        z: editor.z+1
        onInsert: value=>editor.update(value.trim().replace(/:/g,""))
        onClosed: editor.focusSlot(editor.position)
    }
    component Control: PanelButton {
        id: control
        readonly property bool handlesDpad: true
        required property int columnIndex
        mediaAction: true
        property bool scopeControl: false
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Keys.onPressed: event=>{
            if (event.key===Qt.Key_Up || event.key===Qt.Key_Down)
                editor.focusSlot(editor.position)
            else if (event.key===Qt.Key_Left || event.key===Qt.Key_Right) {
                const other = scopeControl ? (columnIndex ? mine : global) : (columnIndex ? reset : done)
                if (other.enabled) other.forceActiveFocus(Qt.TabFocusReason)
            } else if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter,Qt.Key_Space].includes(event.key)) {
                if (!event.isAutoRepeat) click()
            } else return
            event.accepted=true
        }
    }
    contentItem: ColumnLayout {
        spacing: Math.round((editor.tv ? 15 : 10)*editor.u)
        PageTop {
            visible: editor.tv
            Layout.fillWidth: true
            Layout.bottomMargin: 6*editor.u
            glyph: "smiley-add"
            over: qsTr("Settings")
            title: qsTr("Quick reactions")
            leave: ""
        }
        C.Label {
            visible: !editor.tv
            Layout.fillWidth: true
            text: qsTr("Quick reactions")
            font.pixelSize: Math.round(21*editor.u)
            font.weight: Font.DemiBold
            color: ui.fg
        }
        RowLayout {
            visible: client.signedIn
            spacing: 10*editor.u
            Layout.fillWidth: true
            uniformCellSizes: true
            Control {
                id: mine
                columnIndex: 0
                scopeControl: true
                objectName: "reactionsThisAccount"
                text: qsTr("This account")
                icon.name: editor.scoped ? "emblem-checked" : "user-identity"
                highlighted: editor.scoped
                Accessible.selected: editor.scoped
                onClicked: { editor.scoped=true; editor.refresh(); editor.focusSlot(editor.position) }
            }
            Control {
                id: global
                columnIndex: 1
                scopeControl: true
                objectName: "reactionsAllServers"
                text: qsTr("All servers")
                icon.name: !editor.scoped ? "emblem-checked" : "network-server"
                highlighted: !editor.scoped
                Accessible.selected: !editor.scoped
                onClicked: { editor.scoped=false; editor.refresh(); editor.focusSlot(editor.position) }
            }
        }
        C.Label {
            Layout.fillWidth: true
            color: ui.muted
            font.pixelSize: Math.round((editor.tv ? 17 : 14)*editor.u)
            textFormat: Text.PlainText
            elide: Text.ElideRight
            text: editor.scoped ? qsTr("Personal choices for %1").arg(ui.serverName || qsTr("this demo")) :
                                  qsTr("Built-in emoji for all servers and offline defaults")
        }
        RowLayout {
            spacing: Math.round(8*editor.u)
            Layout.fillWidth: true
            uniformCellSizes: true
            Repeater {
                id: slots
                model: 6
                C.AbstractButton {
                    id: tile
                    required property int index
                    readonly property var entry: editor.entries[index] || ({})
                    readonly property bool nativeKeys: true
                    readonly property bool handlesDpad: true
                    objectName: "reactionSlot"+index
                    text: qsTr("Change reaction %1, %2").arg(index+1).arg(entry.name || "")
                    Accessible.name: text
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.preferredHeight: Math.round((editor.tv ? 85 : 65)*editor.u)
                    background: Rectangle {
                        radius: 13*editor.u
                        color: tile.activeFocus || tile.hovered ? ui.tint : ui.panel
                        border.color: tile.activeFocus ? ui.accent : editor.position===tile.index ? ui.muted : ui.line
                        border.width: tile.activeFocus ? Math.ceil(3*editor.u) : 1
                    }
                    contentItem: Item {
                        Picture {
                            id: picture
                            visible: !!tile.entry.image
                            anchors.centerIn: parent
                            width: Math.min(parent.width-6, (editor.tv ? 42 : 33)*editor.u)
                            height: width
                            path: visible && editor.visible ? "emoji/"+tile.entry.image+"/image" : ""
                        }
                        C.Label {
                            anchors.centerIn: parent
                            visible: !tile.entry.image || picture.status!==Image.Ready
                            text: tile.entry.image ? (tile.entry.name || "").slice(0,2) : tile.entry.symbol || ""
                            textFormat: Text.PlainText
                            color: ui.fg
                            font.pixelSize: Math.round((tile.entry.image ? 18 : editor.tv ? 37 : 29)*editor.u)
                            font.family: tile.entry.image ? ui.font.family : "Noto Color Emoji"
                        }
                        K.Icon {
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.margins: Math.ceil(6*editor.u)
                            visible: !!tile.entry.pinned
                            width: editor.tv ? 15*editor.u : ui.smallIcon; height: width
                            source: "pin"
                            isMask: true
                            color: ui.accent
                        }
                    }
                    onActiveFocusChanged: if (activeFocus && editor.opened) editor.position=index
                    onClicked: { editor.position=index; picker.pick() }
                    Keys.onPressed: event=>{
                        if (event.key===Qt.Key_Left || event.key===Qt.Key_Right)
                            editor.focusSlot((index+slots.count+(event.key===Qt.Key_Left ? -1 : 1))%slots.count)
                        else if (event.key===Qt.Key_Up && client.signedIn)
                            (editor.scoped ? mine : global).forceActiveFocus(Qt.TabFocusReason)
                        else if (event.key===Qt.Key_Down || event.key===Qt.Key_Up)
                            (reset.enabled ? reset : done).forceActiveFocus(Qt.TabFocusReason)
                        else if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter,Qt.Key_Space].includes(event.key)) {
                            if (!event.isAutoRepeat) click()
                        } else return
                        event.accepted=true
                    }
                }
            }
        }
        RowLayout {
            C.Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                textFormat: Text.PlainText
                elide: Text.ElideRight
                text: qsTr("%1 of 6").arg(editor.position+1)+"    :"+(editor.selected.name || "")+":"
                font.pixelSize: Math.round((editor.tv ? 17 : 14)*editor.u)
                color: ui.fg
            }
            C.Label {
                textFormat: Text.PlainText
                color: ui.accent
                font.pixelSize: Math.round((editor.tv ? 16 : 14)*editor.u)
                text: editor.selected.missing ? qsTr("Pin unavailable") : editor.selected.pinned ? qsTr("Pinned") :
                      editor.selected.inherited ? qsTr("All servers") : qsTr("Automatic")
            }
        }
        RowLayout {
            Layout.fillWidth: true
            uniformCellSizes: true
            spacing: 10*editor.u
            Control {
                id: reset
                columnIndex: 0
                objectName: "unpinReaction"
                text: qsTr("Unpin")
                enabled: !!editor.selected.pinned
                icon.name: "edit-undo"
                onClicked: { editor.update(""); editor.focusSlot(editor.position) }
            }
            Control {
                id: done
                columnIndex: 1
                objectName: "finishReactions"
                text: qsTr("Done")
                icon.name: editor.tv ? "checkmark" : "dialog-ok-apply"
                onClicked: editor.close()
            }
        }
        Item { visible: editor.tv; Layout.fillHeight: true }
        PageFoot { visible: editor.tv; Layout.fillWidth: true; select: qsTr("Change") }
    }
}
