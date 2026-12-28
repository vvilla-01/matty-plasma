import QtQuick
import QtQuick.Controls as C
import QtQuick.Window
import org.kde.kirigami as K

// Desktop scrolling. Every list and page has one of these inside it, and
// tests/test_scrolling.py looks for it. The television layout ignores it.
//
// Qt's Wayland plugin gives a plain mouse wheel the small pixel distances of a
// touchpad, and Flickable restarts its own animation at each click, so quick
// clicks go almost nowhere. This adds the clicks up, stops at both ends, and
// gives every screen the same speed and the same hiding scroll bar. A list
// that sets its own ScrollBar keeps that one on television only.
MouseArea {
    id: scroller
    // Set one of them. A ScrollView also needs an explicit contentHeight,
    // because it only measures its content while that is its single child.
    property C.ScrollView area: null
    property Flickable view: area ? area.contentItem as Flickable : null
    // A row of items also follows a plain wheel, because only that can reach
    // the ones outside it without a touchpad.
    property bool sideways: (view as ListView)?.orientation===ListView.Horizontal
    property QuietBar bar: null
    readonly property bool coasting: frames.running
    // Fingers rest on a touchpad, or are moving over it.
    property bool gesture: false
    // For the scroll bar: true while scrolling and shortly afterwards.
    readonly property bool lately: frames.running || recent.running
    readonly property real wheelStep: 40*(Qt.styleHints.wheelScrollLines || 3)*ui.scale
    readonly property bool animated: K.Units.longDuration>0 && K.Units.shortDuration>0
    readonly property real pixel: 1/Math.max(1,Screen.devicePixelRatio)
    // Signed distances: still to travel, and travelled but smaller than a pixel.
    property real pending: 0
    property real rest: 0
    property real speed: 0
    property bool thrown: false
    property int settled: 0
    property var trail: []

    // Below the content, so that a list or text field inside this page moves
    // first and hands over at its end. On top while this page moves, so that
    // a control passing under the pointer neither stops it nor changes value.
    parent: view?.contentItem ?? null
    x: view?.contentX ?? 0
    y: view?.contentY ?? 0
    z: coasting || gesture || turning.running ? 1e6 : -1
    width: view?.width ?? 0
    height: view?.height ?? 0
    enabled: !client.bigscreen
    acceptedButtons: Qt.NoButton
    onWheel: event=>take(event)
    Component { id: quiet; QuietBar { wheel: scroller } }
    Component.onCompleted: if (!client.bigscreen) dress()
    Component.onDestruction: halt()

    function dress() {
        // A mouse selects and clicks. Only fingers on a screen push content.
        view.acceptedButtons=Qt.NoButton
        view.boundsBehavior=Flickable.StopAtBounds
        const host=area || view
        bar=quiet.createObject(host)
        if (sideways) host.C.ScrollBar.horizontal=bar
        else host.C.ScrollBar.vertical=bar
        if (!area) return
        // Plasma's style reserves room beside the content for its own bar.
        area.rightPadding=0
        area.leftPadding=0
    }

    function position() { return sideways ? view.contentX : view.contentY }
    function bounded(at) {
        const first=sideways ? view.originX-view.leftMargin : view.originY-view.topMargin
        const last=sideways ? view.originX+view.contentWidth+view.rightMargin-view.width
                            : view.originY+view.contentHeight+view.bottomMargin-view.height
        return Math.max(first,Math.min(at,last))
    }
    // The chat puts its own in place of take, moveBy and finish.
    function moveBy(distance) {
        const at=bounded(position()+distance)
        if (sideways) view.contentX=at
        else view.contentY=at
    }
    // Text stays sharp only on whole pixels of the screen.
    function travel(distance) {
        rest+=distance
        const whole=Math.round(rest/pixel)*pixel
        if (!whole) return
        rest-=whole
        moveBy(whole)
        recent.restart()
    }
    function room(direction) {
        const at=position()
        return Math.abs(bounded(at+direction*1e7)-at)
    }
    function stop() { halt() }
    function halt() {
        frames.stop()
        fingers.stop()
        pending=rest=speed=0
        thrown=gesture=false
        trail=[]
    }
    // A click, throw or gesture has come to rest.
    function finish() { stop() }

    // Flickable and Plasma's own handler sit behind this and must not see any
    // of it. Whatever has no use here goes straight to the page around it.
    function take(event) {
        if (!scroll(event)) around()?.take(event)
        event.accepted=true
    }
    function around() {
        for (let item=view.parent; item; item=item.parent)
            for (const child of item.children)
                if (child instanceof WheelScroll && child.enabled) return child
        return null
    }
    // Returns whether there was anything to do.
    function scroll(event) {
        const x=event.angleDelta.x, y=event.angleDelta.y
        const angle=sideways && Math.abs(x)>Math.abs(y) ? x : y
        // Touching the pad stops a throw, as it does everywhere in Plasma.
        if (event.phase===Qt.ScrollBegin || event.phase===Qt.ScrollEnd) {
            const held=gesture
            if (event.phase===Qt.ScrollEnd && held) release()
            else if (coasting || held) finish()
            return false
        }
        // Clicks after the end belong to the same turn of the wheel. Only a
        // new one may move the page around this list.
        if (!angle || (room(angle>0 ? -1 : 1)<pixel && !turning.running && !coasting)) return false
        turning.restart()
        if (view.flicking) view.cancelFlick()
        if (event.phase===Qt.NoScrollPhase) click(-angle/120*wheelStep)
        else drag(-angle/120*60*ui.scale,Date.now())
        return true
    }
    function click(distance) {
        fingers.stop()
        gesture=false
        const goal=(!thrown && pending*distance>0 ? pending : 0)+distance
        if (thrown || speed*distance<0) speed=0
        thrown=false
        pending=Math.sign(goal)*Math.min(Math.abs(goal),room(goal))
        if (!frames.running) frames.start()
    }
    function drag(distance,now) {
        if (coasting) stop()
        gesture=true
        fingers.restart()
        trail=trail.filter(step=>now-step.time<90)
        trail.push({time: now, distance: distance})
        travel(distance)
    }
    function release() {
        const now=Date.now()
        const steps=trail.filter(step=>now-step.time<90)
        const time=steps.length>2 ? steps[steps.length-1].time-steps[0].time : 0
        // The first step was travelled before its own time stamp.
        const pace=time ? steps.slice(1).reduce((sum,step)=>sum+step.distance,0)*1000/time : 0
        fingers.stop()
        gesture=false
        trail=[]
        if (!animated || Math.abs(pace)<150) {
            finish()
            return
        }
        const goal=Math.max(-6000,Math.min(6000,pace))*.28
        thrown=true
        pending=Math.sign(goal)*Math.min(Math.abs(goal),room(goal))
        frames.start()
    }
    function advance(time) {
        if (time<=0) return
        if (!animated) {
            // All of it at once. Rows that come into view may then take on
            // their real height and push the others along for a few frames.
            if (pending) {
                travel(pending)
                pending=0
                settled=0
            } else moveBy(0)
            if (++settled>3) finish()
            return
        }
        time=Math.min(time,.1)
        let step
        if (thrown) step=pending*(1-Math.exp(-time/.28))
        else {
            // A spring without overshoot. Its speed carries over from one
            // click to the next, so a turning wheel gives one even movement.
            const stiff=30
            const pull=stiff*pending-speed
            const fade=Math.exp(-stiff*time)
            const ahead=(pending+pull*time)*fade
            speed=(speed+stiff*pull*time)*fade
            step=pending-ahead
        }
        pending-=step
        // The last pixels of a throw would take seconds.
        const near=Math.abs(pending)<(thrown ? 2 : pixel/2)
        travel(near ? step+pending : step)
        if (near || room(pending)<pixel) finish()
    }
    FrameAnimation { id: frames; onTriggered: scroller.advance(frameTime) }
    // A lost end of gesture must not leave the page thinking it is held.
    Timer { id: fingers; interval: 400; onTriggered: scroller.finish() }
    Timer { id: turning; interval: 300 }
    Timer { id: recent; interval: 900 }
}
