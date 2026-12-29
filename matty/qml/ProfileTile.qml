import QtQuick
import QtQuick.Controls as C
import QtQuick.Templates as T

// One of the things to do on a profile. Upright, its icon stands over its word and it is as wide as
// the ones beside it. As a row it is a line of a card, with a chevron at its end.
T.Button {
    id: tile
    property bool row: false
    // A row with nothing but its words, in the middle.
    property bool wordOnly: false
    // The one most people came for, in this colour.
    property color primary: "transparent"
    readonly property bool leading: primary.a > 0 && !client.bigscreen
    readonly property bool mediaFace: client.bigscreen
    readonly property bool nativeKeys: true
    readonly property bool lit: client.bigscreen && (activeFocus || down)
    readonly property color face: leading ? primary : ui.accent
    readonly property color ink: lit || leading ? (ui.onDark(face) ? "white" : "#111723") : ui.fg
    readonly property real unit: ui.scale
    implicitHeight: Math.round((row ? (client.bigscreen ? 52 : 44) : (client.bigscreen ? 70 : 58)) * unit)
    implicitWidth: Math.max(implicitHeight, contentItem.implicitWidth + leftPadding + rightPadding)
    leftPadding: Math.round((row ? 14 : 6) * unit)
    rightPadding: leftPadding
    font.pixelSize: Math.round((client.bigscreen ? (row ? 18 : 16) : row ? 14 : 13) * unit)
    hoverEnabled: !client.bigscreen
    focusPolicy: Qt.StrongFocus
    opacity: enabled ? 1 : .55
    Accessible.name: text
    // OK held on something else can bring the remote here. Do not press this one as well.
    Keys.onReturnPressed: event => { if (!event.isAutoRepeat) click() }
    Keys.onEnterPressed: event => { if (!event.isAutoRepeat) click() }
    Keys.onSelectPressed: event => { event.accepted = event.isAutoRepeat }
    background: Rectangle {
        radius: Math.round((tile.row ? 10 : 14) * tile.unit)
        color: tile.lit ? ui.accent : tile.leading ? (tile.down ? Qt.darker(tile.primary, 1.15) : tile.hovered ? Qt.lighter(tile.primary, 1.08) : tile.primary)
             : tile.row && !client.bigscreen ? (tile.down ? Qt.alpha(ui.fg, .12) : tile.hovered ? Qt.alpha(ui.fg, .07) : "transparent")
             : client.bigscreen && tile.primary.a > 0 ? Qt.tint(ui.panel, ui.tint)
             : Qt.alpha(ui.fg, tile.down ? .17 : tile.hovered ? .13 : tile.row ? .05 : .09)
        border.width: tile.lit || tile.visualFocus ? Math.ceil(2 * tile.unit) : 0
        border.color: tile.lit ? ui.fg : tile.leading ? ui.fg : ui.accent
    }
    contentItem: Item {
        implicitWidth: tile.row ? glyph.width + label.implicitWidth + chevron.width + Math.round(24 * tile.unit) : Math.max(glyph.width, label.implicitWidth)
        MediaGlyph {
            id: glyph
            visible: !tile.wordOnly
            tv: true
            glyph: tile.icon.name
            ink: tile.ink
            width: Math.round((client.bigscreen ? 26 : 21) * tile.unit)
            height: width
            x: tile.row ? 0 : Math.round((parent.width - width) / 2)
            y: Math.round(tile.row ? (parent.height - height) / 2 : (parent.height - height - label.height - 4 * tile.unit) / 2)
        }
        C.Label {
            id: label
            text: tile.text
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: tile.ink
            font.pixelSize: tile.font.pixelSize
            font.weight: tile.row && !tile.wordOnly ? Font.Normal : Font.DemiBold
            horizontalAlignment: tile.row && !tile.wordOnly ? Text.AlignLeft : Text.AlignHCenter
            x: tile.row && !tile.wordOnly ? glyph.width + Math.round(14 * tile.unit) : 0
            width: tile.row && !tile.wordOnly ? Math.max(0, chevron.x - x - Math.round(8 * tile.unit)) : parent.width
            y: Math.round(tile.row ? (parent.height - height) / 2 : glyph.y + glyph.height + 4 * tile.unit)
        }
        MediaGlyph {
            id: chevron
            visible: tile.row && !tile.wordOnly
            tv: true
            glyph: "go-next"
            ink: tile.lit ? tile.ink : ui.muted
            width: tile.row ? Math.round(13 * tile.unit) : 0
            height: width
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
