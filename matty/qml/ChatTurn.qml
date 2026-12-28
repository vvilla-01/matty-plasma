import QtQuick
import QtQuick.Window
import org.kde.kirigami as K

// Opening a chat on the desktop. A picture of the chat you leave stays in
// front until the next one has its rows and its place. Then both scroll up
// together. Without it the list goes blank, shows its oldest rows for a frame
// and jumps to the end. The television layout has its own page motion.
MouseArea {
    id: turn
    required property ListView view
    readonly property bool animated: K.Units.longDuration>0 && K.Units.shortDuration>0
    readonly property bool able: !client.bigscreen && animated && chat.visible && ui.visible &&
        ui.visibility!==Window.Minimized && !ui.launchTransition && GraphicsInfo.api!==GraphicsInfo.Software
    // The model keeps the old rows for the frame that takes their picture.
    property bool holding: false
    // The new rows are missing, or are not at their place yet.
    property bool waiting: false
    property bool covered: false
    property bool another: false
    property string scene: ""
    property int way: 1
    property real progress: 0
    property real lift: 0
    // Where and how the list itself is drawn.
    readonly property real offset: (covered && !holding ? way*(1-progress)*height : 0)+lift
    property real shade: 1
    readonly property bool moving: slide.running || settle.running || appear.running
    // Neither the picture nor a row on its way in is there to be clicked.
    enabled: holding || covered
    visible: enabled
    acceptedButtons: Qt.AllButtons
    onWheel: event=>{ event.accepted=true }
    clip: true

    Binding { target: client.timelineModel; property: "linger"; value: turn.able }
    Connections {
        target: client.timelineModel
        function onLeaving() { turn.leave() }
    }
    function current() { return client.channelId+"/"+client.rootId }
    function leave() {
        holding=true
        // A quick second choice lets the first one finish its way in.
        if (slide.running) another=true
        else take()
    }
    function take() {
        another=false
        settle.stop()
        appear.stop()
        lift=0
        // Nothing new to show since the last picture, so go on with that one.
        if (waiting || (covered && !slide.running)) {
            taken()
            return
        }
        still.sourceItem=view
        still.scheduleUpdate()
        patience.interval=100
        patience.restart()
        covered=true
        progress=0
    }
    function taken() {
        if (!holding) return
        holding=false
        const from=scene
        scene=current()
        // The same chat reloads in place. A thread closes the way it came.
        way=scene===from ? 0 : from.startsWith(scene) && !client.rootId ? -1 : 1
        waiting=true
        shade=0
        client.timelineModel.release()
        patience.interval=250
        patience.restart()
        chat.schedulePosition()
    }
    // A chat opens with nothing to take a picture of.
    function open() {
        if (client.bigscreen || holding || covered) return
        scene=current()
        waiting=true
        shade=0
    }
    // The new rows are laid out where they belong.
    function placed() {
        if (!waiting || holding) return
        waiting=false
        patience.stop()
        if (covered && progress<.2) {
            shade=1
            if (!slide.running) settle.start()
        } else if (animated && chat.visible && !chatMotion.running) appear.start()
        else shade=1
    }
    function go() {
        if (way) slide.start()
        else done()
    }
    function done() {
        covered=false
        progress=0
        still.sourceItem=null
        if (another) take()
    }
    function cancel() {
        for (const motion of [patience,settle,slide,appear]) motion.stop()
        another=holding=waiting=covered=false
        progress=lift=0
        shade=1
        still.sourceItem=null
        client.timelineModel.release()
    }
    ShaderEffectSource {
        id: still
        width: turn.width
        height: turn.height
        y: -turn.way*turn.progress*height
        live: false
        onScheduledUpdateCompleted: turn.taken()
    }
    Timer {
        id: patience
        onTriggered: {
            if (turn.holding) turn.taken()
            else if (turn.covered && turn.waiting) turn.go()
        }
    }
    // Let the new rows reach the screen's memory behind the picture first.
    FrameAnimation { id: settle; onTriggered: if (currentFrame>1) { stop(); turn.go() } }
    NumberAnimation {
        id: slide
        target: turn
        property: "progress"
        from: 0
        to: 1
        duration: Math.round(1.5*K.Units.longDuration)
        easing.type: Easing.OutCubic
        onFinished: turn.done()
    }
    ParallelAnimation {
        id: appear
        NumberAnimation { target: turn; property: "shade"; from: 0; to: 1; duration: K.Units.longDuration }
        NumberAnimation { target: turn; property: "lift"; from: Math.round(36*ui.scale); to: 0; duration: K.Units.longDuration; easing.type: Easing.OutCubic }
    }
}
