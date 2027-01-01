import QtQuick
import QtQuick.Controls as C

// That somebody is on the air, or has paused.
Rectangle {
    property bool paused: false
    implicitWidth: word.implicitWidth + Math.round(14*ui.scale)
    implicitHeight: word.implicitHeight + Math.round(4*ui.scale)
    radius: height/2
    color: paused ? "#b3000000" : "#c8102e"
    C.Label {
        id: word
        anchors.centerIn: parent
        text: parent.paused ? qsTr("PAUSED") : qsTr("LIVE")
        textFormat: Text.PlainText
        color: "white"
        font.pixelSize: Math.round((client.bigscreen ? 12 : 10)*ui.scale)
        font.weight: Font.Bold
    }
}
