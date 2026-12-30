import QtQuick
import QtQuick.Templates as T

// The icon of a service somebody connected, small beside their @username. It says who they are there
// and opens that, or copies the name where there is no page to open.
T.Button {
    id: button
    required property string service
    // plugin.person()'s link for this service, once there is one.
    required property var link
    readonly property bool mediaFace: client.bigscreen
    readonly property bool nativeKeys: true
    readonly property bool lit: client.bigscreen && (activeFocus || down)
    readonly property string title: ({steam: "Steam", twitch: "Twitch", hytale: "Hytale"})[service] || service
    readonly property string about: service === "twitch" ? qsTr("Twitch channel") :
        service === "hytale" ? (client.bigscreen ? qsTr("Hytale username") : qsTr("Hytale username, click to copy")) :
        ({game: qsTr("In a game on Steam"), online: qsTr("Online on Steam"), busy: qsTr("Busy on Steam"),
          away: qsTr("Away on Steam")})[link?.state] || qsTr("Steam profile")
    readonly property string says: [link?.name, about].filter(Boolean).join("\n")
    // Scrolled out of view, it has nothing to say.
    property bool away: false
    readonly property bool telling: visible && !away && (lit || visualFocus || hovered)
    visible: !!link
    implicitWidth: Math.round((client.bigscreen ? 38 : 24) * ui.scale)
    implicitHeight: implicitWidth
    width: implicitWidth
    height: implicitHeight
    hoverEnabled: !client.bigscreen
    focusPolicy: Qt.StrongFocus
    Accessible.name: title + ". " + says.replace("\n", ". ")
    ProfileTip { visible: button.telling; text: button.says }
    Keys.onReturnPressed: event => { if (!event.isAutoRepeat) click() }
    Keys.onEnterPressed: event => { if (!event.isAutoRepeat) click() }
    onClicked: {
        // Who the demo shows isn't on any of these.
        if (client.isDemo || !link) return
        if (link.url) client.openLink(link.url)
        else client.copyName(link.name)
    }
    background: Rectangle {
        radius: height / 2
        color: button.lit ? ui.accent : Qt.alpha(ui.fg, button.down ? .16 : button.hovered ? .1 : 0)
        border.width: button.lit || button.visualFocus ? Math.ceil(2 * ui.scale) : 0
        border.color: button.lit ? ui.fg : ui.accent
    }
    contentItem: Item {
        ServiceGlyph {
            anchors.centerIn: parent
            width: Math.round((client.bigscreen ? 21 : 15) * ui.scale)
            height: width
            service: button.service
            ink: button.lit ? (ui.onDark(ui.accent) ? "white" : "#111723") : button.hovered ? ui.fg : ui.muted
        }
    }
}
