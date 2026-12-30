import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T

// A wide row for a remote: one thing to do, under it what that means, and beside it what OK does.
T.Button {
    id: row
    property string about
    property string verb
    property string glyph
    property bool dangerous: false
    property bool leading: false
    // Whether the page moves the remote itself.
    property bool nativeKeys: false
    readonly property real u: ui.scale
    readonly property bool lit: activeFocus || down
    readonly property color face: dangerous ? "#b82448" : ui.accent
    readonly property color ink: lit ? (ui.onDark(face) ? "white" : "#111723")
                                     : dangerous ? (ui.dark ? "#ff96ac" : "#b82448") : ui.fg
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    implicitHeight: Math.max(Math.round((about ? 62 : 50)*u), line.implicitHeight + 18*u)
    leftPadding: 16*u
    rightPadding: leftPadding
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    opacity: enabled ? 1 : .5
    Accessible.name: text
    Accessible.description: about

    component Words: Text {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        textFormat: Text.PlainText
        color: row.ink
        font.family: row.font.family
        wrapMode: Text.Wrap
        elide: Text.ElideRight
        maximumLineCount: 2
    }
    background: Rectangle {
        radius: 11*row.u
        color: row.lit ? row.face : row.leading ? Qt.tint(ui.panel, ui.tint) : row.hovered ? ui.subtle : ui.panel
        border.color: row.lit ? ui.fg : ui.line
        border.width: row.lit ? Math.ceil(2*row.u) : 1
    }
    contentItem: RowLayout {
        id: line
        spacing: 15*row.u
        MediaGlyph {
            tv: true
            visible: !!glyph
            glyph: row.glyph
            ink: row.ink
            Layout.preferredWidth: 26*row.u
            Layout.preferredHeight: Layout.preferredWidth
        }
        ColumnLayout {
            spacing: row.u
            Words {
                text: row.text
                font.pixelSize: Math.round(18*row.u)
                font.weight: Font.DemiBold
            }
            Words {
                visible: !!text
                text: row.about
                color: row.lit ? row.ink : ui.muted
                font.pixelSize: Math.round(15*row.u)
            }
        }
        TvHint {
            // Its place is kept, or the words beside it would move with the remote.
            visible: !!row.verb
            opacity: row.lit ? 1 : 0
            button: qsTr("OK")
            action: row.verb
            ink: row.ink
            actionInk: row.ink
        }
    }
}
