pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import QtQuick.Templates as T

// One of several. In a window it is the list of Plasma's style. A remote opens it with OK, goes
// through it with Up and Down, and chooses with OK again. Back leaves it as it was.
C.ComboBox {
    id: choice
    // What it is about, for the row on a television.
    property string caption: ""
    readonly property bool tv: client.bigscreen
    readonly property bool open: popup.visible
    // Closed, it is a row like any other, and the page moves the remote.
    readonly property bool nativeKeys: tv && open
    readonly property real u: ui.scale
    readonly property color ink: activeFocus ? (ui.onDark(ui.accent) ? "white" : "#111723") : ui.fg
    readonly property Transition still: Transition {}
    readonly property Component row: T.ItemDelegate {
        id: option
        required property int index
        width: ListView.view?.width ?? choice.width
        implicitHeight: Math.round(50*choice.u)
        highlighted: choice.highlightedIndex === index
        text: ui.plain(choice.textAt(index))
        leftPadding: 16*choice.u
        rightPadding: leftPadding
        contentItem: RowLayout {
            C.Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: choice.textAt(option.index)
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: option.highlighted ? (ui.onDark(ui.accent) ? "white" : "#111723") : ui.fg
                font.pixelSize: Math.round(18*choice.u)
                font.weight: option.highlighted ? Font.DemiBold : Font.Normal
            }
            MediaGlyph {
                visible: option.index === choice.currentIndex
                Layout.preferredWidth: 22*choice.u
                Layout.preferredHeight: Layout.preferredWidth
                glyph: "checkmark"
                ink: option.highlighted ? (ui.onDark(ui.accent) ? "white" : "#111723") : ui.accent
            }
        }
        background: Rectangle { color: option.highlighted ? ui.accent : "transparent"; radius: 9*choice.u }
    }
    function pick(index) {
        popup.close()
        if (index < 0 || index >= count) return
        // One step at a time keeps the binding of whoever owns this. While the list is still on
        // screen the same steps go through the list instead, so it must be gone by now.
        for (let steps = Math.abs(index - currentIndex); steps > 0; steps--)
            currentIndex < index ? incrementCurrentIndex() : decrementCurrentIndex()
        if (currentIndex !== index) currentIndex = index
        activated(index)
    }
    wheelEnabled: false
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.minimumHeight: tv ? Math.round(54*u) : 0
    Accessible.name: caption
    Binding { target: choice.background; property: "visible"; value: false; when: choice.tv }
    Binding { target: choice.indicator; property: "visible"; value: false; when: choice.tv }
    Binding { target: choice.contentItem; property: "visible"; value: false; when: choice.tv }
    Binding { target: choice; property: "delegate"; value: choice.row; when: choice.tv }
    Binding { target: choice.tv ? choice.popup : null; property: "exit"; value: choice.still; when: choice.tv }
    Binding { target: choice.tv ? choice.popup : null; property: "width"; value: choice.width; when: choice.tv }
    Binding { target: choice.tv ? choice.popup : null; property: "padding"; value: 7*choice.u; when: choice.tv }
    Binding {
        target: choice.tv ? choice.popup : null
        property: "background"
        when: choice.tv
        value: Rectangle {
            radius: 13*choice.u
            color: ui.panel
            border.color: ui.accent
            border.width: Math.ceil(1.5*choice.u)
        }
    }
    Rectangle {
        anchors.fill: parent
        visible: choice.tv
        opacity: choice.enabled ? 1 : .55
        radius: 11*choice.u
        color: choice.activeFocus ? ui.accent : choice.hovered ? ui.subtle : ui.panel
        border.color: choice.activeFocus ? ui.fg : ui.line
        border.width: choice.activeFocus ? Math.ceil(2*choice.u) : 1
        RowLayout {
            anchors { fill: parent; leftMargin: 16*choice.u; rightMargin: 16*choice.u }
            spacing: 14*choice.u
            C.Label {
                visible: !!choice.caption
                text: choice.caption
                textFormat: Text.PlainText
                color: choice.ink
                font.pixelSize: Math.round(18*choice.u)
                font.weight: Font.DemiBold
            }
            C.Label {
                objectName: "entryChoiceText"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: choice.displayText
                textFormat: Text.PlainText
                elide: Text.ElideRight
                horizontalAlignment: choice.caption ? Text.AlignRight : Text.AlignLeft
                color: choice.ink
                font.pixelSize: Math.round(18*choice.u)
            }
            MediaGlyph {
                Layout.preferredWidth: 24*choice.u
                Layout.preferredHeight: Layout.preferredWidth
                glyph: "go-down"
                ink: choice.activeFocus ? choice.ink : ui.accent
            }
        }
    }
    Keys.onShortcutOverride: event => { if (tv && open && event.key === Qt.Key_Escape) event.accepted = true }
    Keys.onPressed: event => {
        if (!tv) return event.accepted = false
        const ok = [Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter].includes(event.key)
        // Left and Right would lead out of the open list.
        event.accepted = ok || open && [Qt.Key_Left, Qt.Key_Right].includes(event.key)
        if (!ok || event.isAutoRepeat) return
        if (open) pick(highlightedIndex)
        else if (count) popup.open()
    }
    Keys.onReleased: event => {
        event.accepted = tv && [Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter].includes(event.key)
    }
}
