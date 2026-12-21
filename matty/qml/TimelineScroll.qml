import QtQuick
import org.kde.kirigami as K

// Only discrete wheel and key steps use this animation. Continuous gestures,
// drag selection and the scroll bar remain under Flickable's control.
MouseArea {
    id: motion
    required property ListView view
    property int direction: 0
    property bool keyed: false
    readonly property bool running: travel.running
    property Item anchor
    property int anchorIndex
    property real anchorY
    property real correction
    acceptedButtons: Qt.NoButton
    scrollGestureEnabled: false

    function stop() {
        travel.stop()
        anchor=null
        keyed=false
    }
    function bounded(y) {
        // contentHeight and originY are estimates for mixed media and text.
        // Clamp to actual end delegates as they enter the viewport.
        const first=view.itemAtIndex(0)
        const last=view.itemAtIndex(view.count-1)
        if (last) y=Math.min(y,last.y+last.height-view.height)
        if (first) y=Math.max(y,first.y-(view.headerItem?.height || 0))
        return y
    }
    function glide(y,delta,fromKey) {
        const repeat=running && keyed===fromKey && direction===delta
        travel.stop()
        anchor=null
        if (view.flicking) view.cancelFlick()
        keyed=fromKey
        const destination=bounded(y)
        const distance=destination-view.contentY
        direction=delta
        if (distance*delta>1 && K.Units.shortDuration>0) {
            // A wrapped delegate added above us can move every visible row by
            // a line or more during layout. Animate relative to a real post.
            anchor=fromKey ? view.currentItem : view.itemAt(2,view.contentY+view.height*(delta<0 ? .15 : .85))
            anchorIndex=anchor?.index ?? -1
            anchorY=anchor?.y ?? 0
            correction=0
            // Shorten consecutive steps so a held direction cannot leave
            // the selected post trailing a full animation behind the remote.
            // Carry momentum on held keys. Replaying a steep ease-out at
            // each repeat looks like a sequence of stops and starts.
            travel.easing.type=repeat ? Easing.Linear : Easing.OutQuad
            travel.duration=Math.min(repeat ? 76 : 162,K.Units.longDuration)
            travel.from=view.contentY
            travel.to=destination
            travel.start()
        } else if (distance*delta>0) view.contentY=destination
        chat.keepPlace(keyed)
    }
    NumberAnimation {
        id: travel
        target: motion
        property: "animatedY"
        easing.type: Easing.OutQuad
        onFinished: { motion.anchor=null; chat.keepPlace(motion.keyed) }
    }
    property real animatedY
    onAnimatedYChanged: if (travel.running) view.contentY=bounded(Math.round(animatedY+correction))
    Connections {
        target: motion.anchor
        function onYChanged() {
            if (!motion.running || motion.anchor.index!==motion.anchorIndex) return
            motion.correction=motion.anchor.y-motion.anchorY
            view.contentY=motion.bounded(motion.animatedY+motion.correction)
        }
    }

    function step(delta) {
        if (!view.count) return false
        const y=running && keyed ? travel.to+correction : view.contentY
        const h=view.height
        const row=view.currentItem
        // Traverse a tall post in overlapping sections before moving to the
        // next message. This includes posts at both ends of a conversation.
        const outside=!keyed && row && (row.y+row.height<=y || row.y>=y+h)
        if (!outside && row && row.height>h) {
            const edge=delta<0 ? row.y : row.y+row.height-h
            if ((edge-y)*delta>1) {
                glide(y+delta*Math.min(h*.78,Math.abs(edge-y)),delta,true)
                return true
            }
        }
        let index=view.currentIndex+delta
        // A wheel may have left keyboard selection well outside the viewport.
        if (outside)
            index=view.itemAt(2,y+h/2)?.index ?? index
        if (index<0 || index>=view.count) return false
        anchor=null
        view.currentIndex=index
        const target=view.currentItem
        if (!target) return false
        const spare=h-target.height
        const top=target.y-(spare>=0 ? spare/2 : delta<0 ? spare : 0)
        glide(top,delta,true)
        return true
    }
    onWheel: event=>{
        const angle=event.angleDelta.y
        if (!angle || event.modifiers || event.pixelDelta.y || event.phase!==Qt.NoScrollPhase ||
                !view.count || view.interacting) {
            event.accepted=false
            return
        }
        const lines=Qt.styleHints.wheelScrollLines || 3
        const delta=-angle*lines*24*ui.scale/120
        const start=running && !keyed && direction*delta>0 ? travel.to+correction : view.contentY
        const limit=view.height*1.25
        glide(Math.max(view.contentY-limit,Math.min(view.contentY+limit,start+delta)),Math.sign(delta),false)
        event.accepted=true
    }
}
