import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import QtMultimedia
import Matty.Playback 1.0
import org.kde.kirigami as K

C.Popup {
    id: gallery
    objectName: "attachmentGallery"
    parent: C.Overlay.overlay
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0
    modal: true
    focus: true
    padding: 0
    // The viewer made the window full screen.
    readonly property bool grown: ui.visibility===Window.FullScreen && priorVisibility!==Window.FullScreen
    // On the desktop somebody asked for that, and Escape goes back to the window first.
    readonly property bool stepsBack: grown && !client.bigscreen
    closePolicy: stepsBack ? C.Popup.NoAutoClose : C.Popup.CloseOnEscape
    enter: Transition {}
    exit: Transition {}
    background: Rectangle {
        color: "#07090c"
        // The handlers in front only watch a press, and Qt then offers it to
        // the handlers behind this popup as well: a double click would react
        // to a message there, and the timeline would take over a drag. This
        // one holds the press. The drag handler in front may take it from it.
        TapHandler {
            acceptedButtons: Qt.AllButtons
            gesturePolicy: TapHandler.ReleaseWithinBounds
        }
    }

    signal saveRequested(var file)
    signal switchRequested()
    property string workspace: ""
    property string ownerSite: ""
    property string postId: ""
    property bool docked: false
    property Item previewHost: null
    readonly property alias moviePlayer: player
    readonly property alias audio: player
    readonly property bool ownWorkspace: workspace===ownerSite
    // The same player lives through loading, docking and server switches.
    // Keep the picture running. Only the user's audio button can restore sound.
    function protectOutput() {
        if (!movie || problem || player.muted) return false
        player.muted=true
        reveal()
        return true
    }
    function minimize() {
        if (!movie || !previewHost) return
        docked=true
        close()
    }
    function restore() {
        if (!docked) return
        priorVisibility=ui.visibility
        docked=false
        chrome=true
        open()
        surface.forceActiveFocus(Qt.TabFocusReason)
    }
    function switchWorkspace() {
        if (!movie || !previewHost || problem) { reset(); return }
        // Never allow Next, Save or image fetches to reuse a new account's token.
        files=[current]
        position=0
        arrive()
        minimize()
    }
    Shortcut {
        sequence: "Ctrl+Shift+S"
        enabled: gallery.visible && gallery.movie && !!gallery.previewHost
        onActivated: { gallery.minimize(); gallery.switchRequested() }
    }
    property var files: []
    property int position: -1
    readonly property var current: files[position] || ({})
    readonly property bool movie: !!current.video
    property string problem: ""
    // The video's picture from the chat, for when it has ended. It stays with
    // the video on another server, where media would not give it any more.
    property string poster: ""
    function findPoster(key="", src="") {
        if (!movie || !ownWorkspace) return
        const keys=[current.preview, "files/"+current.id+"/still"]
        if (!key) key=keys.find(held=>media.holds(held)) || ""
        if (keys.includes(key) && (!poster || key===keys[0])) poster=src || media.image(key)
    }
    property bool chrome: true
    // Reveal immediately for remote focus navigation. Fade the bars and
    // side arrows together only while a movie is playing.
    property real overlayOpacity: 1
    NumberAnimation {
        id: fade
        target: gallery
        property: "overlayOpacity"
        to: 0
        duration: Math.min(200,K.Units.longDuration)
        easing.type: Easing.OutQuad
    }
    onChromeChanged: {
        // A pause or key press during the fade must immediately restore
        // visible, focusable controls and cancel the outstanding animation.
        fade.stop()
        if (chrome) overlayOpacity=1
        else if (visible && movie && player.playing) fade.start()
        else overlayOpacity=0
    }
    property int priorVisibility: Window.Windowed
    // 1 fits the window. The shown values glide to these three.
    property real zoom: 1
    property real offsetX: 0
    property real offsetY: 0
    property var from: ({zoom:1,x:0,y:0})
    property real glide: 1
    readonly property real shownZoom: glide<1 ? from.zoom+(zoom-from.zoom)*glide : zoom
    readonly property real shownX: glide<1 ? from.x+(offsetX-from.x)*glide : offsetX
    readonly property real shownY: glide<1 ? from.y+(offsetY-from.y)*glide : offsetY
    NumberAnimation {
        id: glider
        target: gallery
        property: "glide"
        from: 0
        to: 1
        duration: Math.min(140,K.Units.longDuration)
        easing.type: Easing.OutCubic
    }
    // Pages stand side by side. This one is in the middle of the window, with
    // a fraction on the way from one to the next.
    property real place: 0
    readonly property real step: stage.width+24*u
    readonly property real slide: position<0 ? 0 : (position-place)*step
    // The page that was left keeps its look until the next one has arrived.
    property int leaving: -1
    property var left: ({zoom:1,x:0,y:0})
    // After a jump it stands where the neighbour of the new page would be.
    property int stand: -1
    // Pages beside this one are made ready while nothing moves.
    property int rest: 0
    readonly property Item page: pages.count>position ? pages.itemAt(position)?.item ?? null : null
    NumberAnimation {
        id: turn
        target: gallery
        property: "place"
        easing.type: Easing.OutCubic
        onFinished: gallery.arrive()
    }
    property real progress: -1
    readonly property bool loaded: movie ? player.ready : page?.status===Image.Ready
    readonly property real maxZoom: page?.maxZoom ?? 6
    // How far the picture reaches beyond the window on each side.
    readonly property real spillX: page ? beyond(page.fitWidth*zoom, stage.width) : 0
    readonly property real spillY: page ? beyond(page.fitHeight*zoom, stage.height) : 0
    function beyond(size, room) { return size-room<1 ? 0 : (size-room)/2 }
    readonly property bool roams: zoom>1 && (client.bigscreen || spillX>0 || spillY>0)
    onSpillXChanged: pan(offsetX, offsetY)
    onSpillYChanged: pan(offsetX, offsetY)
    readonly property real u: ui.scale
    readonly property bool watching: visible && movie && !problem && player.playing
    readonly property bool canHide: visible && movie && chrome && !problem && activeFocus
                                    && !drag.active && !seek.pressed
                                    && player.playing
    Timer {
        id: idle
        objectName: "galleryVideoIdle"
        interval: 4000
        running: gallery.canHide
        onTriggered: if (gallery.canHide) {
            // A slider keeps focus after a seek. Never leave subsequent
            // remote keys going to an invisible control.
            surface.forceActiveFocus(Qt.OtherFocusReason)
            gallery.chrome=false
        }
    }
    onProblemChanged: if (problem) chrome=true

    function reveal() {
        chrome=true
        if (canHide) idle.restart()
    }
    function toggleChrome() {
        if (problem) return
        chrome=!chrome
        surface.forceActiveFocus()
    }
    function skip(seconds) {
        if (!movie || !player.seekable || !loaded || problem) return
        player.position=Math.min(player.duration, Math.max(0,player.position+seconds*1000))
        reveal()
    }

    function present(list, index, post="", immersive=false) {
        if (!list.length || index<0 || index>=list.length) return
        docked=false
        ownerSite=workspace
        postId=post
        chrome=!immersive
        if (!visible) priorVisibility=ui.visibility
        // On the desktop the viewer stays in the window until somebody asks for more.
        if (client.bigscreen && immersive && ui.visibility!==Window.FullScreen) ui.showFullScreen()
        release()
        files=list.slice()
        open()
        show(index)
    }
    function show(index) {
        if (!ownWorkspace || index===position || index<0 || index>=files.length) return
        const before=position
        turn.stop()
        if (before<0) place=index
        else {
            left={zoom:shownZoom, x:shownX, y:shownY}
            leaving=before
            stand=-1
            if (Math.abs(index-before)>1 && Math.abs(index-place)>1.5) {
                stand=index>before ? index-1 : index+1
                place=stand+Math.max(-1, Math.min(1, place-before))
            } else place=Math.max(index-2, Math.min(index+2, place))
        }
        position=-1
        quiet()
        position=index
        surface.forceActiveFocus()
        if (movie) {
            findPoster()
            media.play(current.id, current.size || 0, postId)
        }
        settle()
    }
    // Let the pages come to rest.
    function settle() {
        const time=K.Units.longDuration
        const way=Math.abs(place-position)
        if (!way || time<=0) { arrive(); return }
        turn.to=position
        turn.duration=Math.min(260, time*1.3)*Math.min(1, .4+.6*way)
        turn.restart()
    }
    function arrive() {
        turn.stop()
        rest=place=Math.max(0,position)
        leaving=stand=-1
    }
    // Let go of the pages after a drag from one place, with this movement and
    // speed in pixels.
    function land(from, moved, speed) {
        const near=Math.round(from)
        let to=near
        if (Math.abs(speed)>500 && Math.abs(moved)>20*u) {
            // A flick turns one page, or takes the movement back.
            if (speed<0 && moved<0) to=near+1
            else if (speed>0 && moved>0) to=near-1
        } else if (from!==position) to=Math.round(place)
        else if (Math.abs(place-from)>.2) to=place>from ? near+1 : near-1
        to=Math.max(0, Math.min(files.length-1, to))
        if (visible && to!==position) show(to)
        else settle()
    }
    function quiet() {
        fade.stop()
        overlayOpacity=chrome ? 1 : 0
        player.close()
        media.closeVideo()
        glider.stop()
        glide=1
        zoom=1
        offsetX=offsetY=0
        progress=-1
        problem=poster=""
    }
    function release() {
        position=-1
        quiet()
        arrive()
    }
    function reset() {
        docked=false
        release()
        postId=ownerSite=""
        files=[]
        close()
    }
    onAboutToHide: {
        if (!docked) {
            release()
            files=[]
            postId=ownerSite=""
        }
        if (grown) leaveFullScreen()
    }
    function leaveFullScreen() {
        // KWin does not maximize a window that is still full screen.
        if (priorVisibility===Window.Maximized) ui.showNormal()
        ui.visibility=priorVisibility
    }
    function fullscreen() {
        if (priorVisibility===Window.FullScreen) return
        if (grown) leaveFullScreen()
        else ui.showFullScreen()
    }
    function elapsed(ms) {
        const sec=Math.floor(ms/1000)
        return Math.floor(sec/60)+":"+String(sec%60).padStart(2,"0")
    }
    function pan(x, y) {
        offsetX=Math.max(-spillX, Math.min(spillX, x))
        offsetY=Math.max(-spillY, Math.min(spillY, y))
    }
    // Change the view at once for a finger, and smoothly for keys and wheels.
    function look(change, smooth) {
        const start={zoom:shownZoom, x:shownX, y:shownY}
        glider.stop()
        glide=1
        change()
        if (!smooth || K.Units.longDuration<=0) return
        from=start
        glide=0
        glider.restart()
    }
    // Follow the hand, also while the view still glides to a new size.
    function drift(x, y) {
        const wasX=offsetX, wasY=offsetY
        pan(wasX+x, wasY+y)
        if (glide<1) from={zoom:from.zoom, x:from.x+offsetX-wasX, y:from.y+offsetY-wasY}
    }
    // Stop a running glide where it is.
    function hold() {
        const now={zoom:shownZoom, x:shownX, y:shownY}
        glider.stop()
        glide=1
        zoom=now.zoom
        pan(now.x, now.y)
    }
    // The spot at x and y stays where it is.
    function magnify(value, x=stage.width/2, y=stage.height/2, smooth=true) {
        if (movie || !loaded) return
        look(()=>{
            const old=zoom, wasX=offsetX, wasY=offsetY
            zoom=Math.min(maxZoom, Math.max(1, value))
            pan(wasX+(x-stage.width/2-wasX)*(1-zoom/old),
                wasY+(y-stage.height/2-wasY)*(1-zoom/old))
        }, smooth)
    }
    function toggle() {
        if (!loaded || problem) return
        if (!movie) magnify(zoom>1 ? 1 : 2)
        else if (player.playing) player.pause()
        else player.play()
    }
    function controls(forward) {
        reveal()
        const buttons=[surface, save, minimizeButton, expand, closeButton, previous, next, pager, minus, fit, plus, pause, seek, mute]
            .filter(item=>item.visible && item.enabled)
        const index=buttons.findIndex(item=>item.activeFocus)
        buttons[(index+(forward ? 1 : -1)+buttons.length)%buttons.length].forceActiveFocus(Qt.TabFocusReason)
    }
    function handle(event) {
        const key=event.key
        const right=key===Qt.Key_Right
        if (stepsBack && [Qt.Key_Back, Qt.Key_Escape].includes(key)) leaveFullScreen()
        else if ([Qt.Key_Close, Qt.Key_Back, Qt.Key_Escape, Qt.Key_MediaStop].includes(key)) close()
        else if (movie && previewHost && (key===Qt.Key_Menu || (key===Qt.Key_S &&
                 (event.modifiers & Qt.ControlModifier) && (event.modifiers & Qt.ShiftModifier)))) {
            minimize()
            switchRequested()
        }
        else if ([Qt.Key_Info,Qt.Key_I,Qt.Key_Menu].includes(key)) {
            if (!event.isAutoRepeat) toggleChrome()
        }
        else if (key===Qt.Key_S && event.modifiers & Qt.ControlModifier && ownWorkspace && current.id) saveRequested(current)
        else if (key===Qt.Key_Plus || key===Qt.Key_Equal) magnify(zoom*1.5)
        else if (key===Qt.Key_Minus) magnify(zoom/1.5)
        else if (key===Qt.Key_0) magnify(1)
        else if (key===Qt.Key_F) fullscreen()
        else if ([Qt.Key_MediaNext, Qt.Key_PageDown, Qt.Key_ChannelDown].includes(key)) show(position+1)
        else if ([Qt.Key_MediaPrevious, Qt.Key_PageUp, Qt.Key_ChannelUp].includes(key)) show(position-1)
        else if (key===Qt.Key_AudioForward && movie) skip(10)
        else if (key===Qt.Key_AudioRewind && movie) skip(-10)
        else if (key===Qt.Key_Left || right) {
            if (roams && surface.activeFocus) look(()=>pan(offsetX+(right ? -1 : 1)*stage.width/6, offsetY), true)
            else if (movie && surface.activeFocus && (files.length===1 || (event.modifiers & Qt.ShiftModifier)))
                skip(right ? 10 : -10)
            else show(position+(right ? 1 : -1))
        } else if (key===Qt.Key_Up || key===Qt.Key_Down) {
            if (roams && surface.activeFocus) look(()=>pan(offsetX, offsetY+(key===Qt.Key_Down ? -1 : 1)*stage.height/6), true)
            else controls(key===Qt.Key_Down)
        } else if ([Qt.Key_Return,Qt.Key_Enter,Qt.Key_Select,Qt.Key_Space,Qt.Key_MediaTogglePlayPause].includes(key))
            toggle()
        else if (key===Qt.Key_MediaPlay && movie && loaded) player.play()
        else if (key===Qt.Key_MediaPause && movie) player.pause()
        else return
        event.accepted=true
    }
    Connections {
        target: media
        function onVideo(fd) {
            if ((gallery.visible || gallery.docked) && gallery.movie) {
                player.open(fd)
                player.play()
            }
        }
        function onReady(key, src) { gallery.findPoster(key, src) }
        function onVideoEnded() { if (gallery.movie) gallery.reset() }
        function onVideoFailed(reason) { if (gallery.movie) gallery.problem=reason }
        function onVideoProgress(fraction) { if (gallery.movie) gallery.progress=fraction }
        function onImageFailed(path, reason) { if (!gallery.movie && path===gallery.page?.key) gallery.problem=reason }
    }
    component Control : ActionIcon {
        readonly property bool nativeKeys: true
        mediaAction: true
        onActiveFocusChanged: if (activeFocus && gallery.movie) gallery.reveal()
        onPressedChanged: if (gallery.movie && gallery.chrome) gallery.reveal()
        implicitWidth: (mediaFace ? 52 : 40)*gallery.u
        implicitHeight: implicitWidth
        opacity: enabled ? 1 : .35
        ink: "white"
        HoverHandler { cursorShape: Qt.ArrowCursor }
        Keys.onPressed: event=>{
            if ([Qt.Key_Return,Qt.Key_Enter,Qt.Key_Select].includes(event.key)) {
                click()
                event.accepted=true
            }
        }
        background: Rectangle {
            radius: parent.mediaFace ? 11*gallery.u : width/2
            color: parent.mediaFace ? (parent.tvFocus ? ui.accent : "#ea203450") :
                parent.hovered || parent.down ? "#465164" : "#c0272c35"
            border.width: parent.mediaFace ? (parent.tvFocus ? Math.ceil(2*gallery.u) : 1)
                                          : parent.visualFocus ? 2 : 0
            border.color: parent.mediaFace && !parent.tvFocus ? "#40ffffff" : "white"
        }
    }
    component PageLabel: C.Label {
        required property int page
        width: Math.min(implicitWidth, gallery.width*.7)
        anchors.horizontalCenter: parent.horizontalCenter
        padding: 10*gallery.u
        font.pixelSize: 16*gallery.u
        color: "white"
        textFormat: Text.PlainText
        text: visible ? qsTr("%1 of %2 · %3").arg(page+1).arg(gallery.files.length)
                        .arg(gallery.files[page]?.name || "") : ""
        elide: Text.ElideMiddle
        background: Rectangle { radius: 8*gallery.u; color: "#e0080a0e" }
    }
    contentItem: Item {
        id: surface
        objectName: "gallerySurface"
        readonly property bool nativeKeys: true
        focus: true
        Keys.onPressed: event=>gallery.handle(event)
        Item {
            id: stage
            anchors.fill: parent
            clip: true
            onWidthChanged: gallery.pan(gallery.offsetX, gallery.offsetY)
            onHeightChanged: gallery.pan(gallery.offsetX, gallery.offsetY)
            Repeater {
                id: pages
                model: gallery.files.length
                delegate: Loader {
                    id: holder
                    required property int index
                    readonly property bool current: index===gallery.position
                    readonly property bool leaving: !current && index===gallery.leaving
                    readonly property bool whole: index===gallery.position || index===gallery.leaving
                    readonly property int spot: leaving && gallery.stand>=0 ? gallery.stand : index
                    active: whole || visible || Math.abs(index-gallery.rest)<=1
                    visible: Math.abs(spot-gallery.place)<1 && (whole || index!==gallery.stand)
                    width: stage.width
                    height: stage.height
                    x: (spot-gallery.place)*gallery.step
                    sourceComponent: GalleryPage {
                        file: gallery.files[holder.index] || ({})
                        full: holder.whole
                        current: holder.current
                        zoom: holder.current ? gallery.shownZoom : holder.leaving ? gallery.left.zoom : 1
                        panX: holder.current ? gallery.shownX : holder.leaving ? gallery.left.x : 0
                        panY: holder.current ? gallery.shownY : holder.leaving ? gallery.left.y : 0
                        onStatusChanged: if (current && status===Image.Error) gallery.problem=qsTr("Could not display this picture.")
                    }
                }
            }
            Item {
                parent: gallery.docked && gallery.previewHost ? gallery.previewHost : stage
                anchors.fill: parent
                visible: gallery.movie
                transform: Translate { x: gallery.docked ? 0 : gallery.slide }
                VideoOutput { id: display; anchors.fill: parent }
                PlayerFallback { anchors.fill: parent; sink: display.videoSink }
                EndPicture {
                    objectName: "galleryEndPicture"
                    anchors.fill: parent
                    shown: player.resting
                    source: gallery.poster
                }
            }
            Film {
                id: player
                Component.onCompleted: media.watchPlayback(player)
                videoSink: display.videoSink
                onPlayingChanged: if (!playing && gallery.visible && gallery.movie) gallery.reveal()
                onFailed: message=>{ if (gallery.movie) gallery.problem=message }
            }
            PinchHandler {
                enabled: !gallery.movie
                target: null
                onActiveChanged: if (active) { gallery.hold(); drag.swipe=false; gallery.settle() }
                onScaleChanged: delta=>{
                    if (active) gallery.magnify(gallery.zoom*delta, centroid.position.x, centroid.position.y, false)
                }
            }
            WheelHandler {
                enabled: !gallery.movie
                target: null
                // Wayland reports some mouse wheels as a touchpad.
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onWheel: event=>{
                    const turned=event.angleDelta.y
                    // The many small steps of a touchpad are smooth already.
                    if (turned) gallery.magnify(gallery.zoom*Math.pow(1.2,turned/120), event.x, event.y, Math.abs(turned)>=60)
                }
            }
            TapHandler {
                exclusiveSignals: TapHandler.SingleTap | TapHandler.DoubleTap
                onSingleTapped: gallery.toggleChrome()
                // onDoubleTapped would wait for a third click.
                onTapped: point=>{
                    if (tapCount!==2) return
                    if (gallery.movie) gallery.toggle()
                    else gallery.magnify(client.bigscreen && gallery.zoom===1 ? 2 : 1, point.position.x, point.position.y)
                }
            }
            HoverHandler {
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                cursorShape: drag.active ? Qt.ClosedHandCursor :
                    !gallery.movie && (gallery.files.length>1 || gallery.spillX || gallery.spillY) ? Qt.OpenHandCursor : Qt.ArrowCursor
                // Qt can re-send a stationary hover during remote paging.
                property point lastHover: Qt.point(-1,-1)
                onPointChanged: {
                    const p=point.scenePosition
                    const moved=lastHover.x>=0 && (p.x!==lastHover.x || p.y!==lastHover.y)
                    lastHover=p
                    if (moved && hovered && gallery.movie && gallery.loaded && !drag.active) gallery.reveal()
                }
            }
            DragHandler {
                id: drag
                target: null
                property bool swipe: false
                property real base: 0
                property real moved: 0
                property real speed: 0
                property real told: 0
                onActiveChanged: {
                    if (active) {
                        const way=centroid.scenePosition.x-centroid.scenePressPosition.x
                        const across=Math.abs(way)>Math.abs(centroid.scenePosition.y-centroid.scenePressPosition.y)
                        // Move a large picture inside the window first. From
                        // its edge, or without anything to move, turn the page.
                        const room=gallery.spillX-(way>0 ? gallery.offsetX : -gallery.offsetX)
                        swipe=gallery.files.length>1 && (gallery.slide ||
                              (across ? room<1 : !gallery.spillX && !gallery.spillY))
                        if (swipe && gallery.stand>=0) gallery.arrive()
                        else if (swipe) turn.stop()
                        base=gallery.place
                        moved=speed=0
                    } else if (swipe) {
                        swipe=false
                        // A hand that rested before it let go does not throw.
                        gallery.land(base, moved, Date.now()-told<80 ? speed : 0)
                    }
                }
                onTranslationChanged: delta=>{
                    if (!active) return
                    if (!swipe) { gallery.drift(delta.x, delta.y); return }
                    moved+=delta.x
                    speed=centroid.velocity.x
                    told=Date.now()
                    const to=base-moved/gallery.step
                    const kept=Math.max(0, Math.min(gallery.files.length-1, to))
                    // Give a little beyond the first and the last page.
                    gallery.place=kept+(to-kept)*.2
                }
            }
        }
        Column {
            anchors.centerIn: parent
            width: parent.width*.74
            spacing: 10*gallery.u
            transform: Translate { x: gallery.slide }
            C.BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                readonly property bool waiting: gallery.visible && !gallery.loaded && !gallery.problem
                running: waiting && !patience.running
                visible: running
                // Most pictures arrive before anybody would miss them.
                Timer { id: patience; interval: 250 }
                onWaitingChanged: if (waiting) patience.restart()
                Component.onCompleted: if (waiting) patience.restart()
            }
            C.Label {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: gallery.problem || (gallery.loaded || gallery.progress<0 ? "" : qsTr("Loading video · %1%").arg(Math.round(gallery.progress*100)))
                visible: !!text && (gallery.chrome || !!gallery.problem)
                color: "white"
                font.pixelSize: 16*gallery.u
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }
        }
        Rectangle {
            opacity: gallery.overlayOpacity
            visible: opacity>0
            width: parent.width
            height: titleBar.implicitHeight+20*gallery.u
            color: "#c0080a0e"
            RowLayout {
                id: titleBar
                anchors.fill: parent
                anchors.margins: 10*gallery.u
                spacing: 10*gallery.u
                C.Label {
                    textFormat: Text.PlainText
                    visible: gallery.files.length>1
                    text: (gallery.position+1)+" / "+gallery.files.length
                    font.pixelSize: 14*gallery.u
                    color: "#b9c9de"
                }
                C.Label {
                    Layout.fillWidth: true
                    objectName: "galleryName"
                    // On a television nobody needs it. A screen reader still says it.
                    text: client.bigscreen ? "" : gallery.current.name || ""
                    Accessible.name: gallery.current.name || ""
                    textFormat: Text.PlainText
                    font.pixelSize: 16*gallery.u
                    font.weight: Font.DemiBold
                    color: "white"
                    elide: Text.ElideMiddle
                }
                Control { id: save; visible: gallery.ownWorkspace && !!gallery.current.id; glyph: "document-save"; tip: qsTr("Save file"); onClicked: gallery.saveRequested(gallery.current) }
                Control {
                    id: minimizeButton
                    objectName: "minimizeAttachment"
                    visible: gallery.movie && !!gallery.previewHost
                    glyph: "window-minimize"
                    tip: qsTr("Keep video playing while browsing")
                    onClicked: gallery.minimize()
                }
                Control {
                    id: expand
                    visible: gallery.priorVisibility!==Window.FullScreen
                    glyph: ui.visibility===Window.FullScreen ? "view-restore" : "view-fullscreen"
                    tip: ui.visibility===Window.FullScreen ? qsTr("Restore window") : qsTr("Full screen")
                    onClicked: gallery.fullscreen()
                }
                Control { id: closeButton; glyph: "window-close"; tip: qsTr("Close"); onClicked: gallery.close() }
            }
        }
        Control {
            id: previous
            anchors { left: parent.left; leftMargin: 12*gallery.u; verticalCenter: parent.verticalCenter }
            opacity: gallery.overlayOpacity * (enabled ? 1 : .35)
            visible: opacity>0 && gallery.files.length>1
            enabled: gallery.position>0
            glyph: "go-previous"
            tip: qsTr("Previous")
            onClicked: gallery.show(gallery.position-1)
        }
        Control {
            id: next
            anchors { right: parent.right; rightMargin: 12*gallery.u; verticalCenter: parent.verticalCenter }
            opacity: gallery.overlayOpacity * (enabled ? 1 : .35)
            visible: opacity>0 && gallery.files.length>1
            enabled: gallery.position<gallery.files.length-1
            glyph: "go-next"
            tip: qsTr("Next")
            onClicked: gallery.show(gallery.position+1)
        }
        Rectangle {
            id: pager
            objectName: "galleryPager"
            readonly property bool nativeKeys: true
            readonly property real step: Math.round((client.bigscreen ? 34 : 28)*gallery.u)
            readonly property int count: Math.max(1,Math.min(9, gallery.files.length, Math.floor((surface.width-40)/step)))
            property int cursor: 0
            readonly property int targetPage: activeFocus ? cursor : gallery.position
            readonly property int first: Math.max(0, Math.min(gallery.files.length-count, targetPage-Math.floor(count/2)))
            visible: gallery.chrome && !gallery.movie && gallery.files.length>1 && gallery.ownWorkspace
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: actionStrip.top
            anchors.bottomMargin: 7*gallery.u
            width: step*count+12*gallery.u
            height: step+4*gallery.u
            color: "#cc080a0e"
            radius: height/2
            border.width: activeFocus ? 2 : 0
            border.color: "white"
            activeFocusOnTab: true
            Accessible.role: Accessible.PageTabList
            Accessible.name: qsTr("Attachment %1 of %2").arg(targetPage+1).arg(gallery.files.length)
            onActiveFocusChanged: if (activeFocus) cursor=gallery.position
            PageLabel {
                objectName: "galleryPageTitle"
                visible: pager.activeFocus
                page: pager.cursor
                anchors.bottom: parent.top
                anchors.bottomMargin: 6*gallery.u
            }
            function selectPage(index) {
                if (index!==gallery.position) gallery.show(index)
                else surface.forceActiveFocus(Qt.TabFocusReason)
            }
            Keys.onPressed: event=>{
                if (event.key===Qt.Key_Left) cursor=Math.max(0,cursor-1)
                else if (event.key===Qt.Key_Right) cursor=Math.min(gallery.files.length-1,cursor+1)
                else if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select, Qt.Key_Space].includes(event.key))
                    selectPage(cursor)
                else return
                event.accepted=true
            }
            Row {
                anchors.centerIn: parent
                Repeater {
                    model: pager.count
                    delegate: Item {
                        id: dot
                        required property int index
                        readonly property int page: pager.first+index
                        readonly property bool current: gallery.position===page
                        readonly property bool highlighted: mouse.hovered || (pager.activeFocus && pager.cursor===page)
                        width: pager.step
                        height: width
                        Accessible.role: Accessible.PageTab
                        Accessible.selected: current
                        Accessible.name: gallery.files[page]?.name || ""
                        Accessible.onPressAction: pager.selectPage(page)
                        HoverHandler { id: mouse; cursorShape: Qt.PointingHandCursor }
                        TapHandler {
                            // Claim the press so the underlying picture's delayed
                            // single-tap handler cannot subsequently hide the bar.
                            gesturePolicy: TapHandler.ReleaseWithinBounds
                            onTapped: pager.selectPage(dot.page)
                        }
                        Rectangle {
                            anchors.centerIn: parent
                            width: (dot.current ? 19 : dot.highlighted ? 11 : 7)*gallery.u
                            height: (dot.highlighted ? 11 : 7)*gallery.u
                            radius: height/2
                            color: dot.highlighted ? "#80caff" : dot.current ? "white" : "#91a0b3"
                            Behavior on width { NumberAnimation { duration: 130 } }
                            Behavior on color { ColorAnimation { duration: 130 } }
                        }
                    }
                }
            }
        }
        Rectangle {
            id: actionStrip
            objectName: "galleryActionStrip"
            opacity: gallery.overlayOpacity
            visible: opacity>0 && (gallery.loaded || !gallery.movie) && !gallery.problem
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 16*gallery.u }
            height: (client.bigscreen ? 68 : 52)*gallery.u
            width: gallery.movie ? Math.min(parent.width-24,650*gallery.u) : (client.bigscreen ? 188 : 164)*gallery.u
            color: "#da080a0e"
            radius: client.bigscreen ? 16*gallery.u : height/2
            RowLayout {
                anchors.fill: parent
                anchors.margins: (client.bigscreen ? 8 : 6)*gallery.u
                spacing: (client.bigscreen ? 8 : 5)*gallery.u
                Control { id: minus; visible: !gallery.movie; enabled: gallery.zoom>1; glyph: "zoom-out"; tip: qsTr("Zoom out"); onClicked: gallery.magnify(gallery.zoom/1.5) }
                Control { id: fit; visible: !gallery.movie; glyph: "zoom-fit-best"; tip: qsTr("Fit image"); onClicked: gallery.magnify(1) }
                Control { id: plus; visible: !gallery.movie; enabled: gallery.zoom<gallery.maxZoom; glyph: "zoom-in"; tip: qsTr("Zoom in"); onClicked: gallery.magnify(gallery.zoom*1.5) }
                Control {
                    id: pause
                    visible: gallery.movie
                    readonly property bool playing: player.playing
                    glyph: playing ? "media-playback-pause" : "media-playback-start"
                    tip: playing ? qsTr("Pause") : qsTr("Play")
                    onClicked: gallery.toggle()
                }
                C.Slider {
                    id: seek
                    objectName: "gallerySeek"
                    readonly property bool nativeKeys: true
                    Layout.fillWidth: true
                    visible: gallery.movie
                    enabled: player.seekable
                    Accessible.name: qsTr("Video position")
                    to: Math.max(1,player.duration)
                    value: player.position
                    stepSize: 1000
                    K.StyleHints.tickMarkStepSize: -1
                    onActiveFocusChanged: if (activeFocus) gallery.reveal()
                    onMoved: { player.position=value; gallery.reveal() }
                    Keys.onPressed: event=>{
                        if (event.key===Qt.Key_Up || event.key===Qt.Key_Down) {
                            gallery.controls(event.key===Qt.Key_Down)
                            event.accepted=true
                        }
                    }
                }
                C.Label {
                    textFormat: Text.PlainText
                    visible: gallery.movie
                    font.pixelSize: 13*gallery.u
                    color: "white"
                    text: gallery.elapsed(player.position)+" / "+gallery.elapsed(player.duration)
                }
                Control {
                    id: mute
                    objectName: "galleryMute"
                    visible: gallery.movie
                    glyph: player.muted ? "audio-volume-muted" : "audio-volume-high"
                    tip: player.muted ? qsTr("Unmute") : qsTr("Mute")
                    onClicked: player.muted=!player.muted
                }
            }
        }
    }
}
