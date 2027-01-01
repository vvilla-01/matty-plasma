import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import QtMultimedia
import org.kde.kirigami as K

Item {
    id: root
    property var player: plugin.player
    property string ownerName: ""
    property string callStatus: ""
    property bool awayFromOwner: false
    property bool attachmentActive: false
    signal returnRequested()
    signal switchRequested()
    signal upRequested()
    signal downRequested()
    signal rememberFocusRequested()
    signal backRequested()
    signal clipClosed(string key)
    signal saveRequested(string key)
    signal shareRequested(var info)
    // A live stream started in the window instead of full screen.
    signal stayed()
    // Who is watching, in a list that stays clear of what is this high at the bottom.
    signal watchersRequested(real under)
    property bool listing: false
    // The stream has a chat that could be below its picture and is not.
    property bool chatHidden: false
    signal chatRequested()
    property bool canShare: false
    // Where the picture of a live stream goes on the desktop. Without it there is only the bar here.
    property Item dock: null
    property bool roomy: true
    // The person shrank the picture to the bar. The next stream starts with its picture again.
    property bool shrunk: false
    readonly property real u: ui.scale
    readonly property bool expanded: screen.visible
    // The person asked for full screen. Nothing on the desktop takes it by itself.
    property bool grown: false
    readonly property bool fills: client.bigscreen || player.live || grown && ui.visibility===Window.FullScreen
    // On the desktop a clip lies over the page like a dialog, with Matty and the screen still around it.
    readonly property bool card: expanded && !fills
    readonly property bool filled: expanded && fills
    // On the desktop a live stream plays in the window, and everything around it stays in use.
    // A TV has no pointer to share between the two, so it has only the bar and the full screen.
    readonly property bool canStay: player.active && player.live && !client.bigscreen && roomy
    readonly property bool open: canStay && !!dock && !expanded && !shrunk
    readonly property bool playing: player.active && player.ready &&
        !player.error && !player.paused && !player.ended && !player.held
    // What must stay bright while the still page around it dims.
    readonly property Item moving: open && playing ? picture : null
    readonly property real barHeight: Math.round((filled ? (client.bigscreen ? 76 : 66) : card ? 84 : open ? 58 : 78)*u)
    readonly property real shape: {
        const size=video.sourceRect
        return size.width>0 && size.height>0 ? Math.max(4/3,Math.min(size.width/size.height,3.6)) : 16/9
    }
    function heightFor(width, most) {
        return Math.round(Math.max(barHeight,Math.min(width/shape+barHeight,most)))
    }
    readonly property bool clipReady: !player.live && player.ready
    // A moving picture fills the window or lies in front of it. A paused or finished one is as still as any page.
    readonly property bool watching: expanded && playing
    readonly property var info: player.clipInfo
    readonly property bool present: clipReady && !awayFromOwner && !!info.id && plugin.enabled && !plugin.demoMode
    readonly property bool canAct: present && plugin.access==="linked"
    readonly property bool canVote: present && plugin.canVote && info.canVote===true
    readonly property bool downloading: canAct && typeof plugin.clipDownloads[info.id]==="number"
    property bool chrome: true
    property real overlayOpacity: 1
    readonly property bool canHide: filled && chrome && !listing && player.active && player.ready &&
        !player.error && !player.paused && !player.ended &&
        (player.live ? !mute.pressed && !resizeButton.pressed && !done.pressed
                     : surface.activeFocus && !seek.pressed)

    visible: player.active && (expanded || player.live)
    implicitHeight: expanded || open ? 0 : barHeight

    function minimize(restore=true) {
        if (!player.live || !expanded) return
        screen.restoreFocus=restore
        screen.close()
    }
    function workspaceChanged() {
        // A server switch establishes its own focus in the new workspace.
        if (player.live) minimize(false)
        else if (expanded) surface.forceActiveFocus(Qt.OtherFocusReason)
    }
    function dismiss() {
        const key=info.id
        const restore=!!key && !awayFromOwner
        player.dismiss()
        if (restore) clipClosed(key)
    }
    function reveal() {
        chrome=true
        if (idle.running) idle.restart()
    }
    function hideControls() {
        // Never send the next OK to a hidden mute, dock, or stop button.
        // Setting focus inside our scope leaves unrelated popups alone.
        surface.focus=true
        chrome=false
    }
    NumberAnimation {
        id: fade
        target: root
        property: "overlayOpacity"
        to: 0
        duration: Math.min(180,K.Units.longDuration)
        easing.type: Easing.OutQuad
    }
    onChromeChanged: {
        fade.stop()
        if (chrome) overlayOpacity=1
        else if (expanded && player.live) fade.start()
        else overlayOpacity=0
    }
    Timer {
        id: idle
        objectName: "playbackIdle"
        interval: 3500
        running: root.canHide
        onTriggered: if (root.canHide) root.hideControls()
    }
    function elapsed(ms) {
        const sec = Math.floor(ms / 1000)
        return Math.floor(sec / 60) + ":" + String(sec % 60).padStart(2, "0")
    }
    // From the list of who is watching to its button again, or to what there is instead.
    function leaveWatchers() {
        if (watchers.visible) watchers.forceActiveFocus(Qt.TabFocusReason)
        else if (visible) mute.forceActiveFocus(Qt.TabFocusReason)
        else backRequested()
    }
    function focusControls() {
        if (expanded) reveal()
        if (expanded && !player.live) { surface.forceActiveFocus(Qt.OtherFocusReason); return }
        resizeButton.forceActiveFocus(Qt.TabFocusReason)
    }
    function grow() {
        screen.before=ui.visibility
        if (screen.before!==Window.FullScreen) ui.showFullScreen()
        grown=true
    }
    function ungrow() {
        if (!grown) return
        grown=false
        if (ui.visibility!==Window.FullScreen) return
        if ([Window.Windowed,Window.Maximized].includes(screen.before)) ui.showNormal()
        // KWin does not maximize a window that is still full screen.
        if (screen.before===Window.Maximized) ui.showMaximized()
    }
    function expand() {
        if (!player.active) return
        if (expanded) {
            reveal()
            surface.forceActiveFocus(Qt.OtherFocusReason)
            return
        }
        rememberFocusRequested()
        screen.restoreFocus=true
        if (client.bigscreen || player.live) grow()
        chrome=true
        screen.open()
        surface.forceActiveFocus(Qt.OtherFocusReason)
    }
    function toggleSize() {
        if (player.live) {
            if (expanded) screen.close()
            else expand()
        } else if (expanded && !client.bigscreen) {
            if (filled) ungrow()
            else grow()
        }
    }
    // Plasma can also take full screen away. The card and the full screen do not have all the same controls.
    onFillsChanged: {
        if (!expanded || player.live || client.bigscreen) return
        reveal()
        if (!resizeButton.activeFocus) surface.forceActiveFocus(Qt.OtherFocusReason)
    }
    function shrink(small) {
        const item=ui.activeFocusItem
        const held=[mute,talk,shrinkButton,resizeButton,owner,done,surface].includes(item)
        shrunk=small
        // Moving the controls to their other place can lose the keyboard.
        if (held) item.forceActiveFocus(Qt.TabFocusReason)
    }
    function enlarge() {
        if (canStay && dock && shrunk) shrink(false)
        else expand()
    }
    function setPlaying(play) {
        if (player.live) {
            if (player.muted === play) player.toggleMute()
        } else if (clipReady && player.paused === play) player.togglePause()
    }
    function playPause() {
        if (player.live) player.toggleMute()
        else if (clipReady) player.togglePause()
    }
    function key(event) {
        switch (event.key) {
        case Qt.Key_Menu:
        case Qt.Key_S:
            if (!expanded || (event.key===Qt.Key_S &&
                (!(event.modifiers & Qt.ControlModifier) || !(event.modifiers & Qt.ShiftModifier)))) return
            if (player.live) minimize()
            switchRequested()
            break
        case Qt.Key_Back:
        case Qt.Key_Close:
        case Qt.Key_Escape:
            if (filled && !player.live && !client.bigscreen && event.key!==Qt.Key_Close) toggleSize()
            else if (expanded && !player.live) dismiss()
            else if (expanded) screen.close()
            else backRequested()
            break
        case Qt.Key_M:
            player.toggleMute()
            break
        case Qt.Key_F:
            toggleSize()
            break
        case Qt.Key_Space:
        case Qt.Key_MediaTogglePlayPause:
            playPause()
            break
        case Qt.Key_MediaPlay:
        case Qt.Key_MediaPause:
            setPlaying(event.key === Qt.Key_MediaPlay)
            break
        case Qt.Key_MediaStop:
            dismiss()
            break
        default:
            return
        }
        event.accepted = true
    }

    Shortcut {
        sequence: "Ctrl+J"
        enabled: root.visible && !root.expanded && !root.attachmentActive
        onActivated: {
            root.rememberFocusRequested()
            root.focusControls()
        }
    }
    // Let the remote control the compact player without leaving the conversation.
    readonly property bool mediaKeys: visible && !expanded && !stage.activeFocus && !attachmentActive
    Shortcut { sequence: "Media Play"; enabled: root.mediaKeys; onActivated: root.setPlaying(true) }
    Shortcut { sequence: "Media Pause"; enabled: root.mediaKeys; onActivated: root.setPlaying(false) }
    Shortcut { sequence: "Toggle Media Play/Pause"; enabled: root.mediaKeys; onActivated: root.playPause() }
    Shortcut { sequence: "Media Stop"; enabled: root.mediaKeys; onActivated: root.player.stop() }
    Connections {
        target: media
        function onVideo(src) {
            if (client.twitch?.active) client.twitch.stop()
            root.player.interrupt()
        }
    }
    Connections {
        target: root.player
        function onOpening() {
            root.player.attach(video.videoSink)
            root.shrunk=false
            if (root.canStay) root.stayed()
            else if (client.bigscreen || !root.player.live) root.expand()
        }
        function onChanged() {
            if (ui.quitting) return
            if (!root.player.active) {
                if (root.expanded) screen.close()
            } else if (root.player.ended || root.player.paused || root.player.error) {
                if (root.player.ended && stage.activeFocus) surface.forceActiveFocus(Qt.OtherFocusReason)
                root.reveal()
            }
        }
    }

    QQC.Popup {
        id: screen
        property int before: Window.Windowed
        property bool restoreFocus: true
        parent: QQC.Overlay.overlay
        readonly property real roomWide: parent ? parent.width : 0
        readonly property real roomHigh: parent ? parent.height : 0
        // Room for the page around a card, and for the card around its picture.
        readonly property real edge: Math.round(Math.max(14*root.u,Math.min(roomWide,roomHigh)*.05))
        readonly property real rim: root.fills ? 0 : Math.round(8*root.u)
        x: Math.round((roomWide-width)/2)
        y: Math.round((roomHigh-height)/2)
        width: root.fills ? roomWide : Math.round(Math.min(roomWide-2*edge,Math.max(640*root.u,roomWide*.8),1280*root.u,
            (roomHigh-2*edge-rim-root.barHeight)*root.shape+2*rim))
        height: root.fills ? roomHigh : rim+root.heightFor(width-2*rim,roomHigh-2*edge-rim)
        padding: 0
        modal: true
        focus: true
        closePolicy: root.fills ? QQC.Popup.NoAutoClose : QQC.Popup.CloseOnPressOutside
        QQC.Overlay.modal: Rectangle { color: "#99040b16" }
        background: Rectangle {
            color: root.fills ? "#07090c" : ui.panel
            radius: root.fills ? 0 : 14*root.u
            border.width: root.fills ? 0 : 1
            border.color: ui.line
            // Holds a press on the card, or Qt offers it to the page behind as well.
            TapHandler {
                acceptedButtons: Qt.AllButtons
                gesturePolicy: TapHandler.ReleaseWithinBounds
            }
        }
        enter: Transition {}
        exit: Transition {}
        onClosed: {
            if (ui.quitting) return
            root.ungrow()
            // The original live tile may have been destroyed by a refresh.
            // Who is watching, or a profile from there, can still be open in front of it. That list
            // gives the remote back later.
            if (restoreFocus && !(root.listing && ui.popupFocused)) root.backRequested()
            root.chrome=true
            // A press beside the card closed it.
            if (root.player.active && !root.player.live) root.dismiss()
        }
    }

    component Control: ActionIcon {
        readonly property bool nativeKeys: true
        mediaAction: true
        // A click must not take the keyboard from a message that is being written, or from the clip.
        focusPolicy: client.bigscreen ? Qt.StrongFocus : Qt.TabFocus
        selected: client.bigscreen && activeFocus
        onActiveFocusChanged: if (activeFocus && root.expanded && root.player.live) root.reveal()
        implicitWidth: Math.round((mediaFace ? 52 : 38) * root.u)
        Keys.onReturnPressed: click()
        Keys.onEnterPressed: click()
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Select) {
                click()
                event.accepted = true
            } else root.key(event)
        }
    }

    component SeekBar: QQC.Slider {
        readonly property bool nativeKeys: true
        focusPolicy: client.bigscreen ? Qt.StrongFocus : Qt.TabFocus
        from: 0
        to: Math.max(1, root.player.duration)
        value: root.player.position
        stepSize: 1000
        // The desktop's style would draw a mark for every second.
        K.StyleHints.tickMarkStepSize: -1
        Accessible.name: qsTr("Clip position")
        onMoved: root.player.seek(value)
        Keys.onPressed: event => {
            if ([Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter].includes(event.key)) {
                root.playPause()
                event.accepted = true
            }
        }
        Keys.onUpPressed: event => event.accepted = false
        Keys.onDownPressed: event => event.accepted = false
    }

    // Only live streams can dock. A clip keeps its sink when the user
    // switches servers, but Back ends it and releases the video buffer.
    FocusScope {
        id: stage
        parent: root.expanded ? screen.contentItem : root.open ? root.dock : root
        anchors.fill: parent
        HoverHandler {
            enabled: root.expanded && root.player.live
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            property point previous: Qt.point(-1,-1)
            onPointChanged: {
                if (!hovered) return
                // Hiding the bar can replay hover under a stationary cursor.
                const p=point.scenePosition
                const moved=previous.x>=0 && Math.abs(p.x-previous.x)+Math.abs(p.y-previous.y)>=3
                if (previous.x<0 || moved) previous=p
                if (moved) root.reveal()
            }
        }
        Keys.onShortcutOverride: event => {
            if (event.key === Qt.Key_Escape) event.accepted = true
        }
        Keys.onPressed: event => {
            if (!root.expanded && (event.key===Qt.Key_Up || event.key===Qt.Key_Down)) {
                if (event.key===Qt.Key_Up) root.upRequested()
                else root.downRequested()
                event.accepted = true
            } else if ([Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down].includes(event.key)) {
                const fwd = event.key === Qt.Key_Down || event.key === Qt.Key_Right
                const items=[cardSeek, pause, seek, watchers, mute, vote, like, save, share, talk, owner, shrinkButton, resizeButton, done]
                            .filter(item=>item.visible && item.enabled)
                const at=items.indexOf(ui.activeFocusItem)
                const target=items[at+(fwd ? 1 : -1)]
                if (target) target.forceActiveFocus(Qt.TabFocusReason)
                else if (root.expanded) surface.forceActiveFocus(Qt.OtherFocusReason)
                else items[fwd ? 0 : items.length-1]?.forceActiveFocus(Qt.TabFocusReason)
                event.accepted = true
            } else root.key(event)
        }
        Item {
            id: surface
            objectName: "playbackSurface"
            readonly property bool nativeKeys: true
            focus: true
            Keys.onPressed: event => {
                if (!root.expanded) return
                const k=event.key
                if (k===Qt.Key_Info && root.player.ready && !root.player.error) {
                    if (!event.isAutoRepeat) {
                        if (root.chrome) root.hideControls()
                        else root.reveal()
                    }
                    event.accepted=true
                    return
                }
                const wakeOnly=root.player.live && !root.chrome
                root.reveal()
                if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(k)) {
                    if (!event.isAutoRepeat && !wakeOnly) root.playPause()
                } else if (root.clipReady && [Qt.Key_Left,Qt.Key_Right,Qt.Key_MediaRewind,Qt.Key_MediaFastForward].includes(k)) {
                    const back=k===Qt.Key_Left || k===Qt.Key_MediaRewind
                    root.player.seek(root.player.position+(back ? -10000 : 10000))
                } else if ([Qt.Key_Up,Qt.Key_Down,Qt.Key_Left,Qt.Key_Right].includes(k)) {
                    (pause.visible ? pause : mute).forceActiveFocus(Qt.TabFocusReason)
                } else return
                event.accepted=true
            }
        }
        Rectangle {
            id: bar
            z: root.filled ? 1 : 0
            opacity: root.filled ? root.overlayOpacity : 1
            visible: opacity>0
            anchors.bottom: parent.bottom
            width: parent.width
            height: root.expanded || root.open ? root.barHeight : parent.height
            color: root.card ? "transparent" : root.expanded && root.player.live ? Qt.alpha(ui.panel,.9) : ui.panel
            Rectangle {
                visible: !root.card
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: ui.line
            }
        }
        Rectangle {
            id: picture
            objectName: "playbackPicture"
            readonly property bool wide: root.expanded || root.open
            x: root.card ? screen.rim : wide ? 0 : Math.round(12 * root.u)
            y: root.card ? screen.rim : wide ? 0 : Math.round(7 * root.u)
            height: Math.max(0, parent.height - (root.filled ? 0 : wide ? y + bar.height : 2 * y))
            width: wide ? parent.width - 2 * x : Math.round(height * 16 / 9)
            color: "#07090c"
            VideoOutput {
                id: video
                objectName: "playbackVideo"
                anchors.fill: parent
                fillMode: VideoOutput.PreserveAspectFit
            }
            PlayerFallback { anchors.fill: parent; sink: video.videoSink }
            EndPicture {
                objectName: "clipEndPicture"
                anchors.fill: parent
                shown: root.player.resting
                source: root.player.poster
            }
            QQC.BusyIndicator {
                anchors.centerIn: parent
                running: root.player.active && !root.player.ready && !root.player.error
            }
            QQC.Label {
                objectName: "playbackProblem"
                visible: picture.wide && !!text
                anchors.centerIn: parent
                width: parent.width * 0.75
                horizontalAlignment: Text.AlignHCenter
                color: "white"
                text: root.player.error
                textFormat: Text.PlainText
                font.pixelSize: (root.open ? 14 : 17) * root.u
                wrapMode: Text.Wrap
            }
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: root.expanded && root.player.live && !root.chrome ? Qt.BlankCursor :
                             root.open ? Qt.ArrowCursor : Qt.PointingHandCursor
                property point previous: Qt.point(-1,-1)
                property bool replayed: false
                onPositionChanged: mouse => {
                    // Burn-in protection moves the picture under a parked pointer.
                    const p=mapToItem(null,mouse.x,mouse.y)
                    const moved=p.x!==previous.x || p.y!==previous.y
                    previous=p
                    if (moved && !root.player.live) root.reveal()
                }
                onClicked: {
                    if (root.open) return
                    if (root.player.live && !root.expanded) root.enlarge()
                    else {
                        root.reveal()
                        surface.forceActiveFocus(Qt.OtherFocusReason)
                        replayed=root.player.ended
                        if (!root.player.live) root.playPause()
                    }
                }
                onDoubleClicked: mouse => {
                    if (root.expanded && root.player.live) root.minimize()
                    else if (root.open) root.expand()
                    else if (root.expanded && !client.bigscreen) {
                        // Take back what the first of the two clicks did, unless it started a finished clip again.
                        if (!replayed) root.playPause()
                        root.toggleSize()
                    } else mouse.accepted=false
                }
            }
            QQC.Label {
                objectName: "clipEndPrompt"
                anchors.centerIn: parent
                visible: root.expanded && root.player.ended
                text: qsTr("Replay")
                padding: 18 * root.u
                font.pixelSize: 24 * root.u
                font.weight: Font.DemiBold
                color: "white"
                background: Rectangle { radius: 15*root.u; color: "#de101c2c" }
            }
        }
        RowLayout {
            id: track
            objectName: "clipTrack"
            visible: root.card && root.clipReady
            anchors { left: bar.left; right: bar.right; top: bar.top; leftMargin: screen.rim; rightMargin: screen.rim }
            height: Math.round(30*root.u)
            spacing: Math.round(10*root.u)
            SeekBar { id: cardSeek; objectName: "clipSeek"; Layout.fillWidth: true }
            QQC.Label {
                objectName: "clipTime"
                text: root.elapsed(root.player.position)+" / "+root.elapsed(root.player.duration)
                textFormat: Text.PlainText
                color: ui.muted
                font.pixelSize: 13*root.u
                // Digits of different widths must not move the end of the bar.
                font.features: ({tnum:1})
            }
        }
        RowLayout {
            z: 2
            visible: bar.visible
            opacity: bar.opacity
            enabled: !root.filled || root.chrome
            objectName: "playbackControls"
            anchors.fill: bar
            anchors.topMargin: root.card ? track.height-Math.round(6*root.u) : 0
            anchors.leftMargin: root.card ? screen.rim : (picture.wide ? 0 : picture.x + picture.width) + Math.round(12 * root.u)
            anchors.rightMargin: root.card ? screen.rim : Math.round(12 * root.u)
            spacing: Math.round((client.bigscreen ? 9 : 5) * root.u)
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 2 * root.u
                QQC.Label {
                    id: title
                    Layout.fillWidth: true
                    objectName: "playbackTitle"
                    readonly property string clipper: root.info.clipper?.name || ""
                    readonly property string clipped: clipper ? qsTr("Clipped by %1").arg(clipper) : ""
                    text: (root.player.title || root.ownerName || plugin.name) +
                          (clipped && !root.card ? "  ·  " + clipped : "")
                    textFormat: Text.PlainText
                    color: ui.fg
                    elide: Text.ElideRight
                    font.pixelSize: 15 * root.u
                    font.weight: Font.DemiBold
                }
                QQC.Label {
                    Layout.fillWidth: true
                    objectName: "playbackState"
                    readonly property string stateText: root.player.error ? (picture.wide ? qsTr("Playback failed") : root.player.error) :
                          !root.player.ready ? qsTr("Loading…") :
                          root.player.live ? (watching ? qsTr("Live")+"  ·  "+watching : qsTr("Live")) : root.card ? "" :
                          root.elapsed(root.player.position) + " / " + root.elapsed(root.player.duration)
                    readonly property string streamer: root.info.streamer?.name || ""
                    readonly property int viewers: client.bigscreen && root.player.audience.count || 0
                    readonly property string watching: viewers ? qsTr("%n watching","",viewers) : ""
                    // A card has the time beside its bar, and the server's own name is behind it.
                    text: (root.card ? [root.awayFromOwner ? root.ownerName : "",stateText,streamer,title.clipped]
                                     : [root.ownerName,stateText,streamer]).filter(Boolean).join("  ·  ")
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: ui.muted
                    font.pixelSize: 13 * root.u
                }
                QQC.Label {
                    Layout.fillWidth: true
                    visible: root.filled && !!text
                    text: root.callStatus
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: ui.fg
                    font.pixelSize: 13 * root.u
                }
                TapHandler {
                    enabled: !root.open && root.player.live
                    gesturePolicy: TapHandler.ReleaseWithinBounds
                    onTapped: root.expanded ? root.toggleSize() : root.enlarge()
                }
            }
            Control {
                id: pause
                objectName: "playbackPause"
                visible: root.clipReady
                glyph: root.player.ended ? "view-refresh" : root.player.paused ? "media-playback-start" : "media-playback-pause"
                tip: root.player.ended ? qsTr("Replay") : root.player.paused ? qsTr("Resume") : qsTr("Pause")
                onClicked: root.player.togglePause()
            }
            SeekBar {
                id: seek
                objectName: "playbackSeek"
                visible: root.clipReady && root.filled
                Layout.preferredWidth: Math.min(stage.width * 0.28, 520 * root.u)
            }
            Watchers {
                id: watchers
                objectName: "playbackWatchers"
                // Their pictures and profiles are on the server of the stream.
                readonly property bool near: client.bigscreen && root.player.live && !root.awayFromOwner
                visible: near && people.length>0
                audience: near ? root.player.audience : ({})
                room: stage.width*.4
                onActiveFocusChanged: if (activeFocus && root.expanded) root.reveal()
                onVisibleChanged: {
                    if (visible || !focus) return
                    if (activeFocus) mute.forceActiveFocus(Qt.TabFocusReason)
                    // Another window has the keyboard, or the list does.
                    else mute.focus=true
                }
                onClicked: root.watchersRequested(root.expanded ? root.barHeight : 0)
                Keys.onPressed: event => root.key(event)
            }
            Control {
                id: mute
                objectName: "playbackMute"
                glyph: root.player.muted ? "audio-volume-muted" : "audio-volume-high"
                tip: root.player.muted ? qsTr("Unmute") : qsTr("Mute")
                onClicked: {
                    if (root.expanded && root.player.live) root.reveal()
                    root.player.toggleMute()
                }
            }
            Control {
                id: vote
                objectName: "playbackVote"
                visible: root.canVote && !root.card
                glyph: root.info.voted ? "like-liked" : "like"
                tip: (root.info.voted ? qsTr("Remove upvote") : qsTr("Upvote clip")) + " · " + (root.info.upvotes || 0)
                onClicked: if (visible) plugin.vote(root.info.id, !root.info.voted)
            }
            PanelButton {
                id: like
                objectName: "clipLike"
                visible: root.canVote && root.card
                focusPolicy: Qt.TabFocus
                highlighted: !!root.info.voted
                drawn: true
                icon.name: highlighted ? "like-liked" : "like"
                text: String(root.info.upvotes || 0)
                readonly property string tip: highlighted ? qsTr("Remove upvote") : qsTr("Upvote clip")
                Accessible.name: tip+" · "+text
                QQC.ToolTip.visible: hovered
                QQC.ToolTip.text: tip
                QQC.ToolTip.delay: 450
                onClicked: plugin.vote(root.info.id, !root.info.voted)
            }
            Control {
                id: save
                objectName: "playbackSave"
                visible: root.canAct && root.info.canDownload===true
                glyph: root.downloading ? "process-stop" : "document-save"
                tip: root.downloading ? qsTr("Cancel clip download") : client.bigscreen ?
                     qsTr("Save clip to Downloads") : qsTr("Save clip")
                onClicked: {
                    if (!visible) return
                    if (root.downloading) plugin.cancelDownload(root.info.id)
                    else root.saveRequested(root.info.id)
                }
            }
            Control {
                id: share
                objectName: "playbackShare"
                visible: root.canAct && root.canShare && root.info.canShare===true
                glyph: "document-share"
                tip: qsTr("Share to this conversation")
                onClicked: if (visible) root.shareRequested(root.info)
            }
            Control {
                id: talk
                objectName: "playbackChat"
                visible: root.open && root.chatHidden
                glyph: "view-conversation-balloon"
                tip: qsTr("Show the stream’s chat")
                onClicked: root.chatRequested()
            }
            Control {
                id: owner
                objectName: "playbackOwner"
                visible: !root.expanded && (!ui.showingPlugin || root.awayFromOwner)
                glyph: "video-display"
                tip: qsTr("Return to %1").arg(root.ownerName || plugin.name)
                onClicked: root.returnRequested()
            }
            Control {
                id: shrinkButton
                objectName: "playbackShrink"
                visible: root.canStay && !!root.dock && !root.expanded
                glyph: root.shrunk ? "view-restore" : "window-minimize"
                tip: root.shrunk ? qsTr("Show the picture") : qsTr("Shrink to a bar")
                onClicked: root.shrink(!root.shrunk)
            }
            Control {
                id: resizeButton
                visible: root.player.live || root.expanded && !client.bigscreen
                objectName: "playbackResize"
                glyph: root.filled ? "view-restore" : "view-fullscreen"
                tip: !root.filled ? qsTr("Full screen") : root.canStay || !root.player.live ? qsTr("Leave full screen") : qsTr("Minimize player")
                onClicked: root.toggleSize()
            }
            Control {
                id: done
                objectName: "playbackStop"
                glyph: "window-close"
                tip: qsTr("Stop and close")
                onClicked: root.dismiss()
            }
        }
    }
}
