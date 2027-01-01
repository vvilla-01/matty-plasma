import QtQuick
import QtQuick.Controls as C
import QtQuick.Window
import org.kde.kirigami as K

// Spare an OLED panel from a picture that never changes. burnIn keeps the
// time. This draws the result over the workspace, dialogs and full-screen players.
Item {
    id: guard
    objectName: "burnInGuard"
    property string microphone: ""
    readonly property bool resting: burnIn.resting
    readonly property bool animated: K.Units.longDuration>0 && K.Units.shortDuration>0
    // Beside the popup overlay rather than under it.
    parent: C.Overlay.overlay.parent
    anchors.fill: parent
    z: 10000000
    // Nothing here takes input. Qt drops the wheel when the topmost enabled
    // item under the pointer is outside an open dialog, even an unseen one.
    enabled: false

    Binding { target: burnIn; property: "on"; value: ui.sparePanel && ui.visible && ui.visibility!==Window.Minimized }
    Binding { target: burnIn; property: "rests"; value: ui.tv }
    // The list of who is watching stands still in front of the stream, and so does a profile opened from it.
    Binding { target: burnIn; property: "busy"; value: ui.watching && !extraUI.watchersOpen }
    Binding { target: burnIn; property: "playing"; value: ui.playing }
    // An on-screen keyboard or input method edits the text without sending any key to the window.
    readonly property string typed: [ui.activeFocusItem?.length, ui.activeFocusItem?.preeditText].join()
    onTypedChanged: burnIn.wake()

    // Whole device pixels keep text sharp. The TV layout is magnified, so its
    // strokes are thicker and need a proportionally longer way to clear them.
    function offset(units) {
        const ratio=Screen.devicePixelRatio
        return Math.round(units*ui.scale*ratio)/ratio
    }
    Translate {
        id: shift
        x: guard.offset(burnIn.x)
        y: guard.offset(burnIn.y)
    }
    Component.onCompleted: {
        // Popups live beside the page. Move both, or menus drift from their buttons.
        ui.contentItem.transform=[shift]
        C.Overlay.overlay.transform=[shift]
    }

    // A dialog or picture in front of a stream is as still as the page. It keeps its own focus flag
    // while another application is in use, where activeFocusItem is null.
    readonly property bool covered: C.Overlay.overlay?.children.some(item=>item.visible && item.focus) ?? false
    // A stream that plays beside the chat moves all the time. Only the page around it is still.
    readonly property rect moving: {
        const item=ui.moving
        if (!item || !burnIn.dimmed || covered) return Qt.rect(0,0,0,0)
        // Follow everything that can move it. mapFromItem() alone is only read once.
        const at=[shift.x,shift.y]
        for (let part=item; part; part=part.parent) at.push(part.x,part.y)
        return guard.mapFromItem(item,0,0,item.width,item.height)
    }

    component Part: Rectangle { color: "black" }
    // Fade in, but answer the first key or movement at once.
    component Cover: Item {
        id: cover
        required property bool shown
        required property real strength
        // Stays uncovered.
        property rect gap: Qt.rect(0,0,0,0)
        anchors.fill: parent
        Part { width: cover.width; height: cover.gap.y }
        Part { y: cover.gap.y; width: cover.gap.x; height: cover.gap.height }
        Part { x: cover.gap.right; y: cover.gap.y; width: cover.width-x; height: cover.gap.height }
        Part { y: cover.gap.bottom; width: cover.width; height: cover.height-y }
        opacity: 0
        visible: opacity>0
        onShownChanged: {
            fade.stop()
            if (shown && guard.animated) fade.start()
            else opacity=shown ? strength : 0
        }
        NumberAnimation { id: fade; target: cover; property: "opacity"; to: cover.strength; duration: 900; easing.type: Easing.InOutQuad }
    }
    Cover { objectName: "burnInDim"; shown: burnIn.dimmed; strength: .5; gap: guard.moving }
    Cover {
        id: rest
        objectName: "burnInRest"
        shown: guard.resting
        strength: 1
        property date now: new Date()
        function drift() {
            now=new Date()
            const edge=ui.tvSafe
            card.x=edge+Math.random()*Math.max(0,width-card.width-2*edge)
            card.y=edge+Math.random()*Math.max(0,height-card.height-2*edge)
        }
        Timer { running: rest.visible; interval: 20000; repeat: true; triggeredOnStart: true; onTriggered: move.restart() }
        SequentialAnimation {
            id: move
            NumberAnimation { target: card; property: "opacity"; to: 0; duration: guard.animated ? 500 : 0 }
            ScriptAction { script: rest.drift() }
            NumberAnimation { target: card; property: "opacity"; to: 1; duration: guard.animated ? 700 : 0 }
        }
        Column {
            id: card
            objectName: "burnInCard"
            opacity: 0
            spacing: 6*ui.scale
            component Line: C.Label {
                textFormat: Text.PlainText
                color: "#76808e"
                font.pixelSize: Math.round(17*ui.scale)
                width: Math.min(implicitWidth,rest.width*.5)
                elide: Text.ElideRight
            }
            Line {
                objectName: "burnInClock"
                text: Qt.formatTime(rest.now,"hh:mm")
                font.pixelSize: Math.round(58*ui.scale)
                font.weight: Font.Light
            }
            // A screen that goes dark by itself must not look broken.
            Line { objectName: "burnInBreak"; visible: burnIn.inBreak; text: qsTr("Dark break · any button ends it") }
            // A covered microphone must never be a surprise.
            Line { objectName: "burnInCall"; visible: !!text; text: guard.microphone }
            Line {
                objectName: "burnInUnread"
                visible: client.signedIn && client.unreadRows.length>0
                text: (client.unreadMentions ? "@ "+client.unreadMentions+"   ·   " : "") +
                      qsTr("%1 unread").arg(client.unreadRows.length)
            }
        }
    }
}
