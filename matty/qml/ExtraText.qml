import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Label {
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    wrapMode: Text.Wrap
    textFormat: Text.PlainText
    color: ui.fg
    font.pixelSize: Math.round((client.bigscreen ? 17 : 14) * ui.scale)
}
