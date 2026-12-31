import QtQuick
import QtQuick.Layouts

// The way out of a dialog that has nothing to cancel, at the end of its title. Only in a window:
// a television has a button with a word.
ActionIcon {
    property real edge: 18*ui.scale
    visible: !client.bigscreen
    Layout.topMargin: Math.round(edge/2)
    Layout.rightMargin: Math.round(edge/2)
    Layout.alignment: Qt.AlignTop
    glyph: "window-close"
    tip: qsTr("Close")
}
