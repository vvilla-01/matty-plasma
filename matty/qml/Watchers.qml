import QtQuick
import QtQuick.Controls as C
import QtQuick.Templates as T

// Who is watching a stream, under a remote: a few of their faces, and their names as far as there
// is room. OK leads to all of them. What it says is made in audience.py.
T.Button {
    id: watchers
    property var audience: ({})
    // The most that it may take up.
    property real room: 420*u
    // Under something that hides it, so that its faces need not be made.
    property bool asleep: false
    readonly property var people: audience.people || []
    readonly property real u: ui.scale
    readonly property bool nativeKeys: true
    readonly property bool lit: activeFocus || down
    readonly property color ink: lit ? (ui.onDark(ui.accent) ? "white" : "#111723") : ui.fg
    readonly property int faceSize: Math.round(26*u)
    // The client can learn of a newer picture later.
    property int arrivals: 0
    Connections { target: client; function onRoster() { watchers.arrivals++ } }
    text: {
        const lines = audience.lines || [], fits = lines.find(line => metrics.advanceWidth(line) <= wide)
        if (fits || !lines.length) return fits || ""
        // A name that is too long is cut, and not how many more there are.
        const last = lines[lines.length - 1], rest = audience.rest
        return metrics.elidedText(last.slice(0, last.length - rest.length), Qt.ElideRight, wide - metrics.advanceWidth(rest)) + rest
    }
    readonly property real wide: Math.max(0, room - 2*padding - eye.width - crowd.width - 2*marks.spacing)
    visible: people.length > 0
    implicitWidth: Math.min(room, Math.ceil(marks.implicitWidth + 2*padding))
    implicitHeight: Math.round(46*u)
    padding: 13*u
    focusPolicy: Qt.StrongFocus
    Accessible.name: qsTr("Who is watching: %1").arg((audience.lines || [])[0] || "")
    Keys.onReturnPressed: event => { if (!event.isAutoRepeat) click() }
    Keys.onEnterPressed: event => { if (!event.isAutoRepeat) click() }
    Keys.onSelectPressed: event => { if (!event.isAutoRepeat) click() }
    FontMetrics { id: metrics; font: words.font }
    background: Rectangle {
        radius: 11*watchers.u
        color: watchers.lit ? ui.accent : watchers.hovered ? Qt.tint(ui.subtle, ui.tint) : ui.subtle
        border.color: watchers.lit ? ui.fg : Qt.alpha(ui.fg, .16)
        border.width: watchers.lit ? Math.ceil(2*watchers.u) : 1
    }
    contentItem: Row {
        id: marks
        spacing: 9*watchers.u
        MediaGlyph {
            id: eye
            tv: true
            glyph: "view-visible"
            ink: watchers.ink
            width: Math.round(23*watchers.u)
            height: width
            anchors.verticalCenter: parent.verticalCenter
        }
        Row {
            id: crowd
            objectName: "watcherFaces"
            spacing: -Math.round(.27*watchers.faceSize)
            anchors.verticalCenter: parent.verticalCenter
            Repeater {
                // A list of people would make every face anew with each answer of the server. A face asks
                // for its picture, also where nobody can see it.
                model: watchers.visible && !watchers.asleep ? Math.min(3, watchers.people.length) : 0
                Rectangle {
                    id: ring
                    required property int index
                    readonly property var person: watchers.people[index] || ({id: "", name: ""})
                    width: watchers.faceSize + 2*Math.round(2*watchers.u)
                    height: width
                    radius: width/2
                    // Each stands a little before the one on its left.
                    color: watchers.lit ? ui.accent : ui.subtle
                    // Initials are made for the color of a page, not for the one of the remote.
                    Rectangle { anchors.centerIn: parent; width: watchers.faceSize; height: width; radius: width/2; color: ui.panel }
                    Avatar {
                        anchors.centerIn: parent
                        size: watchers.faceSize
                        presence: false
                        extra: ({})
                        user: { const told = watchers.arrivals; return client.face(ring.person.id, ring.person.name) }
                    }
                }
            }
        }
        C.Label {
            id: words
            width: Math.min(implicitWidth, watchers.wide)
            anchors.verticalCenter: parent.verticalCenter
            text: watchers.text
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: watchers.ink
            font.pixelSize: Math.round(17*watchers.u)
            font.weight: Font.DemiBold
        }
    }
}
