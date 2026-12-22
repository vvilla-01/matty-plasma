import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import QtMultimedia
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
    closePolicy: C.Popup.CloseOnEscape
    enter: Transition {}
    exit: Transition {}
    background: Rectangle { color: "#07090c" }

    signal saveRequested(var file)
    signal switchRequested()
    property string workspace: ""
    property string ownerSite: ""
    property string postId: ""
    property bool docked: false
    property Item previewHost: null
    readonly property alias moviePlayer: player
    readonly property alias audio: sound
    readonly property bool ownWorkspace: workspace===ownerSite
    // The same AudioOutput lives through loading, docking and server switches.
    // Keep the picture running. Only the user's audio button can restore sound.
    function protectOutput() {
        if (!movie || problem || sound.muted) return false
        sound.muted=true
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
        else if (visible && movie && player.playbackState===MediaPlayer.PlayingState) fade.start()
        else overlayOpacity=0
    }
    property int priorVisibility: Window.Windowed
    property real zoom: 1
    property real offsetX: 0
    property real offsetY: 0
    property real progress: -1
    readonly property bool loaded: movie ? !!player.source.toString() : photo.status===Image.Ready
    readonly property real u: ui.scale
    readonly property bool watching: visible && movie && !problem && player.playbackState===MediaPlayer.PlayingState
    readonly property bool canHide: visible && movie && chrome && !problem && activeFocus
                                    && !drag.active && !seek.pressed
                                    && player.playbackState===MediaPlayer.PlayingState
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
        if (immersive && ui.visibility!==Window.FullScreen) ui.showFullScreen()
        files=list.slice()
        open()
        show(index)
    }
    function show(index) {
        if (!ownWorkspace || index<0 || index>=files.length) return
        release()
        position=index
        surface.forceActiveFocus()
        if (movie) media.play(current.id, current.size || 0, postId)
        else photo.path=current.inlineKey || "files/"+current.id
    }
    function release() {
        fade.stop()
        overlayOpacity=chrome ? 1 : 0
        position=-1
        player.stop()
        player.source=""
        media.closeVideo()
        photo.path=""
        zoom=1
        offsetX=offsetY=0
        progress=-1
        problem=""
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
        if (ui.visibility===Window.FullScreen && priorVisibility!==Window.FullScreen)
            ui.visibility=priorVisibility
    }
    function fullscreen() {
        if (priorVisibility===Window.FullScreen) return
        if (ui.visibility===Window.FullScreen) ui.visibility=priorVisibility
        else ui.showFullScreen()
    }
    function elapsed(ms) {
        const sec=Math.floor(ms/1000)
        return Math.floor(sec/60)+":"+String(sec%60).padStart(2,"0")
    }
    function pan(x, y) {
        const maxX=Math.max(0, (photo.paintedWidth*zoom-stage.width)/2)
        const maxY=Math.max(0, (photo.paintedHeight*zoom-stage.height)/2)
        offsetX=Math.max(-maxX, Math.min(maxX, x))
        offsetY=Math.max(-maxY, Math.min(maxY, y))
    }
    function magnify(value, x=stage.width/2, y=stage.height/2) {
        if (movie || !loaded) return
        const old=zoom
        zoom=Math.min(6, Math.max(1, value))
        pan(offsetX+(x-stage.width/2-offsetX)*(1-zoom/old),
            offsetY+(y-stage.height/2-offsetY)*(1-zoom/old))
    }
    function toggle() {
        if (!loaded || problem) return
        if (!movie) magnify(zoom>1 ? 1 : 2)
        else if (player.playbackState===MediaPlayer.PlayingState) player.pause()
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
        if ([Qt.Key_Close, Qt.Key_Back, Qt.Key_Escape, Qt.Key_MediaStop].includes(key)) close()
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
            if (zoom>1 && surface.activeFocus) pan(offsetX+(right ? -1 : 1)*stage.width/6, offsetY)
            else if (movie && surface.activeFocus && (files.length===1 || (event.modifiers & Qt.ShiftModifier)))
                skip(right ? 10 : -10)
            else show(position+(right ? 1 : -1))
        } else if (key===Qt.Key_Up || key===Qt.Key_Down) {
            if (zoom>1 && surface.activeFocus) pan(offsetX, offsetY+(key===Qt.Key_Down ? -1 : 1)*stage.height/6)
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
        function onVideo(src) {
            if ((gallery.visible || gallery.docked) && gallery.movie) {
                player.source=src
                player.play()
            }
        }
        function onVideoEnded() { if (gallery.movie) gallery.reset() }
        function onVideoFailed(reason) { if (gallery.movie) gallery.problem=reason }
        function onVideoProgress(fraction) { if (gallery.movie) gallery.progress=fraction }
        function onImageFailed(path, reason) { if (path===photo.path) gallery.problem=reason }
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
            Picture {
                id: photo
                objectName: "galleryPhoto"
                x: gallery.offsetX+drag.slide
                y: gallery.offsetY
                width: stage.width
                height: stage.height
                scale: gallery.zoom
                visible: !gallery.movie
                onStatusChanged: if (status===Image.Error) gallery.problem=qsTr("Could not display this picture.")
            }
            Item {
                parent: gallery.docked && gallery.previewHost ? gallery.previewHost : stage
                anchors.fill: parent
                visible: gallery.movie
                transform: Translate { x: gallery.docked ? 0 : drag.slide }
                VideoOutput { id: display; anchors.fill: parent }
                PlayerFallback { anchors.fill: parent; sink: display.videoSink }
            }
            MediaPlayer {
                id: player
                Component.onCompleted: media.watchPlayback(player)
                videoOutput: display
                audioOutput: AudioOutput { id: sound }
                onPlaybackStateChanged: {
                    if (gallery.visible && gallery.movie && playbackState===MediaPlayer.PausedState)
                        gallery.reveal()
                }
                onMediaStatusChanged: {
                    if (gallery.visible && gallery.movie && mediaStatus===MediaPlayer.EndOfMedia)
                        gallery.reveal()
                }
                onErrorOccurred: (code, message)=>{ if (gallery.movie) gallery.problem=message || qsTr("Can't play this video.") }
            }
            PinchHandler {
                enabled: !gallery.movie
                target: null
                onActiveChanged: if (active) drag.swipe=false
                onScaleChanged: delta=>{
                    if (active) gallery.magnify(gallery.zoom*delta, centroid.position.x, centroid.position.y)
                }
            }
            WheelHandler {
                enabled: !gallery.movie
                target: null
                onWheel: event=>gallery.magnify(gallery.zoom*Math.pow(1.2,event.angleDelta.y/120),event.x,event.y)
            }
            TapHandler {
                exclusiveSignals: TapHandler.SingleTap | TapHandler.DoubleTap
                onSingleTapped: gallery.toggleChrome()
                onDoubleTapped: point=>{
                    if (gallery.movie) gallery.toggle()
                    else gallery.magnify(gallery.zoom>1 ? 1 : 2, point.position.x, point.position.y)
                }
            }
            HoverHandler {
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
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
                property real dx: 0
                property real dy: 0
                readonly property int targetPage: gallery.position+(dx<0 ? 1 : -1)
                readonly property bool available: targetPage>=0 && targetPage<gallery.files.length
                property real slide: 0
                Behavior on slide {
                    enabled: !drag.active
                    NumberAnimation { duration: 140; easing.type: Easing.OutCubic }
                }
                onActiveChanged: {
                    if (active) {
                        swipe=gallery.zoom===1
                        dx=dy=0
                    } else {
                        if (gallery.visible && swipe && available && Math.abs(dx)>Math.max(45*gallery.u, Math.abs(dy)*1.5))
                            gallery.show(targetPage)
                        slide=0
                    }
                }
                onTranslationChanged: delta=>{
                    if (!active) return
                    dx+=delta.x
                    dy+=delta.y
                    if (!swipe) gallery.pan(gallery.offsetX+delta.x, gallery.offsetY+delta.y)
                    else if (Math.abs(dx)>Math.abs(dy))
                        slide=Math.max(-stage.width*.36,Math.min(stage.width*.36,dx*(available ? 1 : .15)))
                }
            }
            // Preview the destination using only its name. A drag must not
            // start another authenticated request, movie or audio output.
            PageLabel {
                visible: drag.active && drag.swipe && drag.available && Math.abs(drag.slide)>32*gallery.u
                page: drag.targetPage
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        Column {
            anchors.centerIn: parent
            width: parent.width*.74
            spacing: 10*gallery.u
            C.BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                running: gallery.visible && !gallery.loaded && !gallery.problem
                visible: running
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
                    text: gallery.current.name || ""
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
            visible: opacity>0 && gallery.loaded && !gallery.problem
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
                Control { id: plus; visible: !gallery.movie; enabled: gallery.zoom<6; glyph: "zoom-in"; tip: qsTr("Zoom in"); onClicked: gallery.magnify(gallery.zoom*1.5) }
                Control {
                    id: pause
                    visible: gallery.movie
                    readonly property bool playing: player.playbackState===MediaPlayer.PlayingState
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
                    glyph: sound.muted ? "audio-volume-muted" : "audio-volume-high"
                    tip: sound.muted ? qsTr("Unmute") : qsTr("Mute")
                    onClicked: sound.muted=!sound.muted
                }
            }
        }
    }
}
