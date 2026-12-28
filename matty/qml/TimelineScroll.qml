import QtQuick
import org.kde.kirigami as K

// On television only discrete wheel and key steps use the glide below, and
// continuous gestures remain under Flickable's control. On the desktop the
// wheel and touchpad follow WheelScroll, held to a real post in the same way.
WheelScroll {
    id: motion
    property int direction: 0
    property bool keyed: false
    readonly property bool running: travel.running || coasting || gesture
    property double placed: 0
    property string anchorPost
    property int anchorIndex
    property real anchorY
    property real correction
    property real shift: 0
    // Over the list rather than inside it, where its rows are recycled.
    parent: view.parent
    x: 0
    y: 0
    z: 0
    enabled: true
    scrollGestureEnabled: !client.bigscreen

    function stop() {
        halt()
        travel.stop()
        anchorPost=""
        shift=0
        keyed=false
    }
    function finish() {
        if (shift) view.contentY=bounded(view.contentY-shift)
        stop()
        chat.keepPlace()
    }
    // Called inside ListView's layout pass. Only move the scene transform
    // here. Re-entering layout by setting contentY can recycle a live row.
    function tailMoved(bottom) {
        if (chat.restoring || turn.holding || view.interacting || running) return
        const offset=view.contentY+view.height-bottom
        if (view.contentHeight>view.height && Math.abs(offset)<view.height) shift=offset
        chat.schedulePosition()
    }
    function rowMoved(id,y) {
        if (chat.restoring || turn.holding || view.interacting) return
        if (running) {
            if (id===anchorPost) shift=anchorY+correction-y
        } else if (!chat.followingEnd && id===chat.anchorPost) {
            shift=view.contentY-chat.anchorOffset-y
            chat.schedulePosition()
        }
    }
    function settleShift() {
        if (!shift) return
        // A key can arrive before the next animation or deferred layout.
        if (running) {
            correction-=shift
            view.contentY=bounded(view.contentY-shift)
            shift=0
        } else chat.positionTimeline()
    }
    // A row above can take on its real height at any moment and push all the
    // others along. Go on from where a post on screen is now.
    function moveBy(distance) {
        const row=view.itemAtIndex(anchorIndex)
        const pushed=anchorPost && row?.modelData?.id===anchorPost ? row.y-anchorY : 0
        shift=0
        if (distance) direction=Math.sign(distance)
        view.contentY=bounded(view.contentY+pushed+distance)
        holdOn()
    }
    // Hold one that was on screen before this step. The new ones at the other
    // edge are the ones that still change.
    function holdOn() {
        const row=view.itemAt(2,view.contentY+view.height*(direction<0 ? .85 : .15))
        anchorPost=row?.modelData?.id || ""
        anchorIndex=row?.index ?? -1
        anchorY=row?.y ?? 0
        correction=0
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
        shift=0
        anchorPost=""
        if (view.flicking) view.cancelFlick()
        keyed=fromKey
        const destination=bounded(y)
        const distance=destination-view.contentY
        direction=delta
        // A backlog of key repeats can outrun the delegate cache. Catch up
        // once the requested move spans a full screen instead of animating
        // through a long series of estimated, not yet laid out positions.
        const behind=fromKey && Math.abs(distance)>view.height
        if (distance*delta>1 && K.Units.shortDuration>0 && !behind) {
            // A wrapped delegate added above us can move every visible row by
            // a line or more during layout. Animate relative to a real post.
            const anchor=fromKey ? view.currentItem : view.itemAt(2,view.contentY+view.height*(delta<0 ? .15 : .85))
            anchorPost=anchor?.modelData?.id || ""
            anchorIndex=anchor?.index ?? -1
            anchorY=anchor?.y ?? 0
            correction=0
            // Shorten consecutive steps so a held direction cannot leave
            // the selected post trailing a full animation behind the remote.
            // Carry momentum on held keys. Replaying a steep ease-out at
            // each repeat looks like a sequence of stops and starts.
            travel.easing.type=repeat ? Easing.Linear : Easing.OutQuad
            const duration=repeat && fromKey ? Math.min(76,Math.round(30*view.height/Math.abs(distance))) : repeat ? 76 : 162
            travel.duration=Math.min(duration,K.Units.longDuration)
            travel.from=view.contentY
            travel.to=destination
            travel.start()
        } else if (distance*delta>0) view.contentY=destination
        keepPlace()
    }
    function keepPlace() {
        // A recycled delegate can acquire its real media height during a
        // glide. Positioning by its old edge can leave the bottom of the
        // selection clipped, even when Down has reached the newest post.
        const row=view.currentItem
        if (keyed && !running && row && row.height<=view.height) {
            const y=bounded(Math.max(row.y+row.height-view.height, Math.min(row.y,view.contentY)))
            if (Math.abs(y-view.contentY)>1) view.contentY=y
        }
        chat.keepPlace(keyed)
    }
    NumberAnimation {
        id: travel
        target: motion
        property: "animatedY"
        easing.type: Easing.OutQuad
        onFinished: { motion.anchorPost=""; motion.keepPlace() }
    }
    property real animatedY
    onAnimatedYChanged: {
        if (!travel.running) return
        // Never set contentY from a delegate's yChanged. That signal fires
        // inside ListView layout, while Qt may be recycling the same row.
        // Sample a live row on each animation tick instead.
        const row=keyed ? view.currentItem : view.itemAtIndex(anchorIndex)
        if (anchorPost && row?.modelData?.id===anchorPost) correction=row.y-anchorY
        view.contentY=bounded(Math.round(animatedY+correction))
        shift=0
    }

    function step(delta) {
        // A history insertion and the next key can arrive before Qt's next
        // frame. Resolve pending row indices before computing the step.
        view.forceLayout()
        if (!view.count) return false
        settleShift()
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
        anchorPost=""
        view.currentIndex=index
        const target=view.currentItem
        if (!target) return false
        const spare=h-target.height
        const top=target.y-(spare>=0 ? spare/2 : delta<0 ? spare : 0)
        glide(top,delta,true)
        return true
    }
    function take(event) {
        if (!chat.tv) {
            wheelOrPad(event)
            return
        }
        const angle=event.angleDelta.y
        if (!angle || event.modifiers || event.pixelDelta.y || event.phase!==Qt.NoScrollPhase ||
                !view.count || view.interacting) {
            event.accepted=false
            return
        }
        const lines=Qt.styleHints.wheelScrollLines || 3
        const delta=-angle*lines*24*ui.scale/120
        settleShift()
        const start=running && !keyed && direction*delta>0 ? travel.to+correction : view.contentY
        const limit=view.height*1.25
        glide(Math.max(view.contentY-limit,Math.min(view.contentY+limit,start+delta)),Math.sign(delta),false)
        event.accepted=true
    }
    function wheelOrPad(event) {
        event.accepted=true
        if (!view.count || bar?.pressed) return
        const angle=event.angleDelta.y
        if (angle && (!running || keyed)) {
            // Settle a key step or a late row before the wheel takes over.
            settleShift()
            if (keyed || travel.running) stop()
            direction=angle>0 ? -1 : 1
            holdOn()
        }
        const used=scroll(event)
        // Reading receipts and older messages follow at a steady pace, not at
        // each of the many small steps of a touchpad.
        const now=Date.now()
        if (used && running && now-placed>60) {
            placed=now
            chat.keepPlace()
        }
    }
}
