import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as C

FocusScope {
    id: root
    objectName: "controllerPanel"
    required property bool editing
    signal settingKey(var event)
    signal changeEditing(bool active)
    implicitHeight: content.implicitHeight
    readonly property real u: ui.scale
    readonly property var profiles: ["Auto", "HP MCE", "TV remote", "Keyboard"]
    readonly property var labels: [qsTr("Auto"), qsTr("HP MCE"), qsTr("TV remote"), qsTr("Keyboard")]
    readonly property int selected: Math.max(0, profiles.indexOf(client.settings.controller))
    property int cursor: 0
    readonly property int preview: activeFocus ? cursor : selected
    readonly property string device: preview===0 ? (ui.tv ? "HP MCE" : "Keyboard") : profiles[preview]
    readonly property bool keyboard: device==="Keyboard"
    readonly property bool hp: device==="HP MCE"
    readonly property color ink: ui.tv ? ui.fg : palette.windowText
    readonly property color highlight: ui.tv ? ui.accent : palette.highlight
    readonly property color inverse: ui.tv ? (ui.accent.hslLightness>.56 ? "#09172a" : "white") : palette.highlightedText
    readonly property string modelName: hp ? qsTr("HP MCE 438584-001") : keyboard ? qsTr("Keyboard") : qsTr("TV remote")
    readonly property var bindings: (hp ? [
        [qsTr("DVD Menu"), qsTr("Channel tools / viewer controls")],
        [qsTr("Guide"), qsTr("Channels / twice for Unread")],
        [qsTr("Live TV"), qsTr("Jump to latest")],
        [qsTr("Recorded TV"), qsTr("Search messages")],
        [qsTr("CH + / −"), qsTr("Previous / next channel")],
        [qsTr("Hold →"), qsTr("Channel tools")],
        ["2–9   *   #", qsTr("Type / alternatives / mode")]
    ] : keyboard && client.settings.vimKeys ? [
        ["j / k", qsTr("Next / previous message")],
        ["h", qsTr("Channels")],
        ["i   l", qsTr("Write a message")],
        ["/", qsTr("Search messages")],
        ["g g", qsTr("First loaded message")],
        ["Shift + G", qsTr("Jump to latest")],
        ["Esc", qsTr("Return to messages")]
    ] : keyboard ? [
        ["F6", qsTr("Channel tools")],
        ["Ctrl + K / U", qsTr("Channels / Unread")],
        ["Ctrl + F", qsTr("Search messages")],
        ["Ctrl + E", qsTr("Emoji picker")],
        ["End", qsTr("Jump to latest")],
        ["Ctrl + ,", qsTr("Settings")],
        ["Esc", qsTr("Go back")]
    ] : [
        [qsTr("Hold →"), qsTr("Channel tools")],
        ["← / →", qsTr("Channels / write")],
        ["↑ / ↓", qsTr("Read messages")],
        ["OK", qsTr("Open selection")],
        [qsTr("Hold OK"), qsTr("Message actions")],
        ["OK ×2", qsTr("Quick reaction")],
        [qsTr("Back"), qsTr("Return to chat or home")]
    ]).concat([[keyboard ? qsTr("Hold F9") : qsTr("Hold ● Record"), qsTr("Dictate a chat draft")]])
    SystemPalette { id: palette }
    onActiveFocusChanged: if (!activeFocus) {
        if (editing) changeEditing(false)
        cursor=selected
    }
    onEditingChanged: if (!editing && activeFocus) move(selected)
    onVisibleChanged: if (visible) cursor=selected
    Component.onCompleted: cursor=selected
    function adjust(dir) { move((cursor+dir+profiles.length)%profiles.length) }
    function click() {
        if (editing && cursor!==selected) client.setting("controller",profiles[cursor])
        changeEditing(!editing)
    }
    function move(index) {
        if (index<0 || index>=profiles.length) return
        cursor=index
        choices.itemAt(index)?.forceActiveFocus(Qt.TabFocusReason)
    }
    ColumnLayout {
        id: content
        width: parent.width
        spacing: 10*root.u
        RowLayout {
            Layout.fillWidth: true
            spacing: 7*root.u
            Repeater {
                id: choices
                model: root.labels
                delegate: C.ItemDelegate {
                    id: option
                    required property int index
                    required property string modelData
                    readonly property bool handlesDpad: true
                    readonly property bool nativeKeys: true
                    readonly property bool selected: root.selected===index
                    readonly property bool current: activeFocus
                    objectName: "controllerChoice"+index
                    text: ui.plain(modelData)
                    Accessible.checkable: true
                    Accessible.checked: selected
                    focus: root.cursor===index
                    Layout.preferredWidth: 1
                    Layout.minimumWidth: 0
                    Layout.fillWidth: true
                    Layout.preferredHeight: (ui.tv ? 44 : 39)*root.u
                    padding: 3*root.u
                    onActiveFocusChanged: if (activeFocus) root.cursor=index
                    onClicked: {
                        root.move(index)
                        if (!selected) client.setting("controller",root.profiles[index])
                        if (root.editing) root.changeEditing(false)
                    }
                    Keys.onPressed: event=>{
                        if (ui.tv) {
                            root.settingKey(event)
                            return
                        }
                        if (event.key===Qt.Key_Left || event.key===Qt.Key_Right)
                            root.move(index+(event.key===Qt.Key_Right ? 1 : -1))
                        else if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return,Qt.Key_Space].includes(event.key)) {
                            if (!event.isAutoRepeat) click()
                        } else return
                        event.accepted=true
                    }
                    background: Rectangle {
                        radius: 8*root.u
                        color: option.current ? root.highlight : option.selected || option.hovered
                               ? Qt.alpha(root.highlight,.15) : Qt.alpha(root.ink,.055)
                        border.width: option.selected ? Math.ceil(2*root.u) : 1
                        border.color: option.current ? root.ink : option.selected ? root.highlight : Qt.alpha(root.ink,.18)
                    }
                    contentItem: C.Label {
                        textFormat: Text.PlainText
                        text: root.editing && option.current ? "‹  "+option.modelData+"  ›" : (option.selected ? "✓ " : "")+option.modelData
                        color: option.current ? root.inverse : root.ink
                        font.pixelSize: (ui.tv ? 16 : 14)*root.u
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 17*root.u
            Rectangle {
                Layout.preferredWidth: root.width*.29
                Layout.fillHeight: true
                Layout.minimumHeight: (ui.tv ? 233 : 225)*root.u
                radius: 12*root.u
                color: Qt.alpha(root.highlight,.055)
                border.color: Qt.alpha(root.highlight,.22)
                ControllerArt {
                    anchors.fill: parent
                    anchors.margins: 7*root.u
                    device: root.device
                    ink: root.ink
                    accent: root.highlight
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 4*root.u
                C.Label {
                    textFormat: Text.PlainText
                    objectName: "controllerName"
                    text: root.modelName
                    font.pixelSize: (ui.tv ? 20 : 16)*root.u
                    font.weight: Font.DemiBold
                    color: root.ink
                    Layout.bottomMargin: 3*root.u
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                }
                Repeater {
                    model: root.bindings
                    delegate: RowLayout {
                        id: binding
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 10*root.u
                        Rectangle {
                            Layout.preferredWidth: Math.min(root.width*.24,124*root.u)
                            implicitHeight: (ui.tv ? 25 : 23)*root.u
                            radius: 5*root.u
                            color: Qt.alpha(root.ink,.06)
                            border.color: Qt.alpha(root.ink,.23)
                            C.Label {
                                textFormat: Text.PlainText
                                anchors.centerIn: parent
                                text: binding.modelData[0]
                                font.pixelSize: (ui.tv ? 14 : 13)*root.u
                                font.weight: Font.DemiBold
                                color: root.ink
                            }
                        }
                        C.Label {
                            textFormat: Text.PlainText
                            text: binding.modelData[1]
                            font.pixelSize: (ui.tv ? 16 : 14)*root.u
                            color: root.ink
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            wrapMode: Text.Wrap
                        }
                    }
                }
            }
        }
        C.Label {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: root.keyboard && client.settings.vimKeys ? qsTr("Vim shortcuts work in the message list. Type normally in text fields.")
                : root.preview===0 ? qsTr("Auto uses HP MCE on Bigscreen and Keyboard on desktop.")
                : root.hp ? qsTr("Use DVD Menu in chat or hold Right on a post. The ⓘ button stays with Plasma.")
                : root.keyboard ? qsTr("Press Right in chat to write. Enable Vim shortcuts below for j, k, gg and more.")
                : qsTr("Tap Right to write. Hold Right on a message for Pins, Search, Members and Channel info.")
            color: ui.tv ? ui.muted : palette.windowText
            font.pixelSize: (ui.tv ? 15 : 13)*root.u
            wrapMode: Text.Wrap
        }
    }
}
