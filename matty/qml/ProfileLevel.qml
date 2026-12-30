import QtQuick
import QtQuick.Controls as C
import QtQuick.Templates as T

// Somebody's level, small at the end of the line with their name. How far the next one is and where
// they stand show while it is pointed at, clicked or reached with the remote.
T.Button {
    id: button
    // plugin.rankCard()'s map. Until that has been read, only the level everybody's list gives.
    required property var rank
    required property color ink
    readonly property bool mediaFace: client.bigscreen
    readonly property bool nativeKeys: true
    readonly property bool lit: client.bigscreen && (activeFocus || down)
    readonly property color shownInk: ui.onDark(ui.accent) ? "white" : "#111723"
    readonly property real room: Math.round(6 * ui.scale)
    // A finger can't point at it, so a tap shows the words for a while.
    property bool asked: false
    Timer { running: button.asked; interval: 5000; onTriggered: button.asked = false }
    readonly property var lines: rank.level === undefined ? [] : [
        qsTr("Level %1").arg(rank.level),
        rank.needed ? qsTr("%1 of %2 XP to level %3").arg(counted(rank.xp)).arg(counted(rank.needed)).arg(rank.level + 1) : "",
        rank.messages === undefined ? "" : rank.place ? [qsTr("Rank %1").arg(rank.place), rank.messages === 1 ? qsTr("1 message") : qsTr("%1 messages").arg(counted(rank.messages))].join(" · ")
                   : qsTr("Not ranked yet")].filter(Boolean)
    readonly property string says: lines.join("\n")
    function counted(n) { return Number(n || 0).toLocaleString(Qt.locale(), "f", 0) }
    // Scrolled out of view, it has nothing to say.
    property bool away: false
    readonly property bool telling: visible && !away && (lit || visualFocus || asked || hovered)
    visible: lines.length > 0
    onVisibleChanged: asked = false
    onAwayChanged: asked = false
    implicitWidth: Math.max(ring.width, word.implicitWidth) + 2 * room
    implicitHeight: ring.height + word.height + Math.round(2 * ui.scale) + 2 * Math.round(4 * ui.scale)
    width: implicitWidth
    height: implicitHeight
    hoverEnabled: !client.bigscreen
    focusPolicy: Qt.StrongFocus
    Accessible.name: lines.join(". ")
    ProfileTip { visible: button.telling; text: button.says }
    onClicked: asked = !asked && !hovered
    onActiveFocusChanged: if (!activeFocus) asked = false
    background: Rectangle {
        radius: Math.round(14 * ui.scale)
        color: button.lit ? ui.accent : Qt.alpha(ui.fg, button.down ? .12 : button.hovered ? .07 : 0)
        border.width: button.lit || button.visualFocus ? Math.ceil(2 * ui.scale) : 0
        border.color: button.lit ? ui.fg : ui.accent
    }
    contentItem: Item {
        LevelRing {
            id: ring
            y: Math.round(4 * ui.scale)
            anchors.horizontalCenter: parent.horizontalCenter
            level: button.rank.level || 0
            progress: button.rank.progress || 0
            ink: button.lit ? button.shownInk : button.ink
            number: button.lit ? button.shownInk : ui.fg
            track: Qt.alpha(button.lit ? button.shownInk : ui.fg, button.lit ? .3 : .14)
        }
        C.Label {
            id: word
            anchors.top: ring.bottom
            anchors.topMargin: Math.round(2 * ui.scale)
            anchors.horizontalCenter: parent.horizontalCenter
            text: qsTr("Level")
            textFormat: Text.PlainText
            color: button.lit ? button.shownInk : ui.muted
            font.pixelSize: Math.round((client.bigscreen ? 13 : 11) * ui.scale)
            Accessible.ignored: true
        }
    }
}
