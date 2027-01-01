pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// Everybody who is watching a stream, for a remote: up and down go through them, OK opens a profile
// and Back leads to where this was opened. It follows who comes and goes.
C.Dialog {
    id: list
    objectName: "watcherList"
    property string handle
    // Over the stream itself it stands at the side, and goes by itself like the player's own controls.
    property bool beside: false
    property real below: 0
    // Where the remote goes once it is closed.
    property var after: null
    // A profile was opened from here and may still be in front of it.
    property bool led: false
    // Nobody is left to show. It only closes once nothing is in front of it any more, or the remote
    // would go to the page behind both.
    property bool gone: false
    property var audience: ({})
    property var people: []
    property string stream
    readonly property real u: ui.scale
    readonly property real edge: Math.round(ui.tvSafe || 20*u)

    // Over the stream, [under] is the height of what stands below it there.
    function show(of, under=0, then=null) {
        handle = of
        below = under
        beside = under > 0
        after = then
        people = []
        led = gone = false
        follow()
        if (!people.length) return
        roster.currentIndex = 0
        open()
    }
    function follow() {
        const now = plugin.audience(handle), at = roster.currentItem?.person.id
        gone = !now.people.length
        audience = now
        stream = plugin.streams.find(s => s.handle === handle)?.title || ""
        // The rows are only made anew when they are others. The remote stays with whom it is on.
        if (JSON.stringify(now.people) === JSON.stringify(people)) return
        const index = roster.currentIndex
        people = now.people
        const same = people.findIndex(person => person.id === at)
        roster.currentIndex = same < 0 ? Math.max(0, Math.min(index, people.length - 1)) : same
        roster.positionViewAtIndex(roster.currentIndex, ListView.Contain)
    }
    onGoneChanged: if (gone) Qt.callLater(settle)
    function settle() {
        if (gone && (roster.activeFocus || !led && !ui.active)) close()
    }

    parent: C.Overlay.overlay
    // KDE's own dialogs are always in the middle.
    anchors.centerIn: beside ? null : parent
    x: Math.round(parent.width - width - edge)
    y: Math.round(parent.height - below - height - 14*u)
    width: Math.round(Math.min(400*u, parent.width - 2*edge))
    height: Math.min(implicitHeight, parent.height - (beside ? below + 14*u + edge : 2*edge))
    padding: Math.round(8*u)
    topPadding: 0
    modal: true
    dim: !beside
    focus: true
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    // While a popup fades away, a quick key goes to the page behind it.
    exit: Transition {}
    // Somebody quick has opened a profile before this list is done appearing.
    onOpened: if (!led) roster.forceActiveFocus(Qt.TabFocusReason)
    onClosed: {
        const then = after
        after = null
        // Who watched is not kept.
        handle = stream = ""
        people = []
        audience = ({})
        if (then && !ui.quitting) then()
    }
    Connections {
        target: plugin
        enabled: list.visible
        function onCardsChanged() { list.follow() }
    }
    Timer {
        id: idle
        objectName: "watcherListIdle"
        interval: 15000
        running: list.beside && roster.activeFocus
        onTriggered: list.close()
    }

    background: Rectangle {
        color: ui.panel
        border.color: ui.line
        radius: 14*list.u
    }
    header: ColumnLayout {
        spacing: 0
        C.Label {
            objectName: "watcherCount"
            Layout.fillWidth: true
            Layout.leftMargin: 18*list.u
            Layout.rightMargin: 18*list.u
            Layout.topMargin: 15*list.u
            text: qsTr("%n watching", "", list.audience.count || 0)
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: ui.fg
            font.pixelSize: Math.round(21*list.u)
            font.weight: Font.DemiBold
        }
        C.Label {
            Layout.fillWidth: true
            Layout.leftMargin: 18*list.u
            Layout.rightMargin: 18*list.u
            Layout.bottomMargin: 10*list.u
            visible: !!text
            text: list.stream
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: ui.muted
            font.pixelSize: Math.round(16*list.u)
        }
    }
    contentItem: ListView {
        id: roster
        objectName: "watcherRows"
        focus: true
        readonly property bool nativeKeys: true
        implicitHeight: contentHeight
        clip: true
        model: list.people
        onActiveFocusChanged: if (activeFocus) {
            list.led = false
            if (list.gone) Qt.callLater(list.settle)
        }
        boundsBehavior: Flickable.StopAtBounds
        highlightMoveDuration: 120
        WheelScroll { view: roster }
        readonly property bool longer: contentHeight > height + 1
        // The same mark as on the other sheets of a television.
        Rectangle {
            parent: roster
            visible: roster.longer && client.bigscreen
            anchors.right: parent.right
            width: Math.round(4*list.u)
            height: parent.height
            radius: width/2
            color: ui.line
            Rectangle {
                width: parent.width
                height: Math.max(12*list.u, parent.height*roster.visibleArea.heightRatio)
                y: Math.max(0, Math.min(parent.height - height, parent.height*roster.visibleArea.yPosition))
                radius: width/2
                color: ui.accent
            }
        }
        Keys.onPressed: event => {
            if (idle.running) idle.restart()
            switch (event.key) {
            case Qt.Key_Select:
            case Qt.Key_Return:
            case Qt.Key_Enter:
                if (!event.isAutoRepeat) currentItem?.openProfile()
                break
            case Qt.Key_Up: decrementCurrentIndex(); break
            case Qt.Key_Down:
                // Whoever can't be named stands below the last one.
                if (currentIndex === count - 1) positionViewAtEnd()
                else incrementCurrentIndex()
                break
            case Qt.Key_Left:
            case Qt.Key_Back:
            case Qt.Key_Close:
                list.close()
                break
            case Qt.Key_Right: break
            default: return
            }
            event.accepted = true
        }
        delegate: Rectangle {
            id: row
            required property int index
            required property var modelData
            readonly property bool nativeKeys: true
            readonly property var person: modelData
            readonly property bool lit: ListView.isCurrentItem && roster.activeFocus
            readonly property color ink: lit ? (ui.onDark(ui.accent) ? "white" : "#111723") : ui.fg
            objectName: "watcher-" + person.id
            function openProfile() {
                const user = client.known(person.id)
                list.led = true
                ui.profile(user.id ? user : {id: person.id, nickname: person.name})
            }
            width: roster.width - (roster.longer ? Math.round(10*list.u) : 0)
            height: Math.round(58*list.u)
            radius: 11*list.u
            color: lit ? ui.accent : pointer.hovered ? ui.subtle : "transparent"
            Accessible.role: Accessible.Button
            Accessible.name: [person.name, person.me ? qsTr("You") : "", face.voiceLabel].filter(Boolean).join(", ")
            Accessible.onPressAction: openProfile()
            HoverHandler { id: pointer }
            TapHandler {
                gesturePolicy: TapHandler.ReleaseWithinBounds
                onTapped: {
                    roster.currentIndex = row.index
                    row.openProfile()
                }
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10*list.u
                anchors.rightMargin: 14*list.u
                spacing: 12*list.u
                Avatar {
                    id: face
                    // Initials are made for the color of a page, not for the one of the remote.
                    Rectangle { anchors.fill: parent; z: -1; radius: width/2; color: ui.panel }
                    size: Math.round(40*list.u)
                    ground: row.lit ? ui.accent : ui.panel
                    user: client.face(row.person.id, row.person.name)
                    // That they are here is known. Whether they also talk is worth a mark.
                    status: ""
                }
                ColumnLayout {
                    spacing: 0
                    C.Label {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: row.person.name
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        color: row.lit ? row.ink : ui.nameColor(row.person.id, ui.panel, ui.fg)
                        font.pixelSize: Math.round(18*list.u)
                        font.weight: Font.DemiBold
                    }
                    C.Label {
                        Layout.fillWidth: true
                        visible: !!text
                        text: [row.person.me ? qsTr("You") : "", face.voiceLabel].filter(Boolean).join("  ·  ")
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        color: row.lit ? row.ink : ui.muted
                        font.pixelSize: Math.round(14*list.u)
                    }
                }
                TvHint {
                    opacity: row.lit ? 1 : 0
                    button: qsTr("OK")
                    action: qsTr("Profile")
                    ink: row.ink
                    actionInk: row.ink
                }
            }
        }
        footer: Item {
            readonly property int more: list.audience.more || 0
            width: roster.width
            height: more ? unnamed.implicitHeight : 0
            C.Label {
                id: unnamed
                objectName: "watchersUnnamed"
                visible: parent.more > 0
                width: parent.width
                leftPadding: 12*list.u
                topPadding: 10*list.u
                bottomPadding: 10*list.u
                text: parent.more === 1 ? qsTr("and 1 more person") : qsTr("and %1 more people").arg(parent.more)
                textFormat: Text.PlainText
                color: ui.muted
                font.pixelSize: Math.round(16*list.u)
            }
        }
    }
}
