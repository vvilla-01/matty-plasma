import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import QtMultimedia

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
    signal backRequested()
    readonly property real u: ui.scale
    readonly property bool expanded: screen.visible
    readonly property bool clipReady: !player.live && player.ready
    property var previousFocus: null

    visible: player.active
    implicitHeight: expanded ? 0 : Math.round(78 * u)

    function minimize() {
        // The workspace can disappear while this view still owns the same
        // live sink. Never return focus to a control belonging to its old chat.
        previousFocus=null
        if (expanded) screen.close()
    }
    function elapsed(ms) {
        const sec = Math.floor(ms / 1000)
        return Math.floor(sec / 60) + ":" + String(sec % 60).padStart(2, "0")
    }
    function focusControls(remember=true) {
        if (!remember) previousFocus=null
        else if (!stage.activeFocus) previousFocus = ui.activeFocusItem
        resizeButton.forceActiveFocus(Qt.TabFocusReason)
    }
    function returnFocus() {
        const item = previousFocus
        previousFocus = null
        if (item && item.visible && item.enabled) item.forceActiveFocus(Qt.TabFocusReason)
        else done.nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
    }
    function expand() {
        if (!player.active || expanded) return
        if (!stage.activeFocus) previousFocus = ui.activeFocusItem
        screen.before = ui.visibility
        if (screen.before !== Window.FullScreen) ui.showFullScreen()
        screen.open()
        resizeButton.forceActiveFocus(Qt.TabFocusReason)
    }
    function toggleSize() {
        if (expanded) screen.close()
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
            minimize()
            switchRequested()
            break
        case Qt.Key_Back:
        case Qt.Key_Close:
        case Qt.Key_Escape:
            if (expanded) screen.close()
            else if (previousFocus) returnFocus()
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
            player.stop()
            break
        default:
            return
        }
        event.accepted = true
    }

    Shortcut {
        sequence: "Ctrl+J"
        enabled: root.visible && !root.expanded && !root.attachmentActive
        onActivated: root.focusControls()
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
            root.expand()
        }
        function onChanged() {
            if (!root.player.active) {
                if (root.expanded) screen.close()
                else if (stage.activeFocus) root.returnFocus()
                root.previousFocus = null
            }
        }
    }

    QQC.Popup {
        id: screen
        property int before: Window.Windowed
        parent: QQC.Overlay.overlay
        width: parent ? parent.width : 0
        height: parent ? parent.height : 0
        padding: 0
        modal: true
        focus: true
        closePolicy: QQC.Popup.CloseOnEscape
        background: Rectangle { color: "#07090c" }
        enter: Transition {}
        exit: Transition {}
        onClosed: {
            if (ui.visibility === Window.FullScreen) {
                if (before === Window.Maximized) ui.showMaximized()
                else if (before === Window.Windowed) ui.showNormal()
            }
            if (root.previousFocus) root.returnFocus()
        }
    }

    component Control: ActionIcon {
        readonly property bool nativeKeys: true
        focusPolicy: Qt.StrongFocus
        selected: client.bigscreen && activeFocus
        implicitWidth: Math.round(38 * root.u)
        Keys.onReturnPressed: click()
        Keys.onEnterPressed: click()
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Select) {
                click()
                event.accepted = true
            } else root.key(event)
        }
    }

    // Move the entire view. The sink, receive-only peer, clip buffer and
    // playback position survive navigation and fullscreen transitions.
    FocusScope {
        id: stage
        parent: root.expanded ? screen.contentItem : root
        anchors.fill: parent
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
                const item = ui.activeFocusItem
                if (item) item.nextItemInFocusChain(fwd).forceActiveFocus(Qt.TabFocusReason)
                event.accepted = true
            } else root.key(event)
        }
        Rectangle {
            id: bar
            anchors.bottom: parent.bottom
            width: parent.width
            height: root.expanded ? Math.round(66 * root.u) : parent.height
            color: ui.panel
            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: ui.line
            }
        }
        Rectangle {
            id: picture
            x: root.expanded ? 0 : Math.round(12 * root.u)
            y: root.expanded ? 0 : Math.round(7 * root.u)
            height: Math.max(0, parent.height - (root.expanded ? bar.height : 2 * y))
            width: root.expanded ? parent.width : Math.round(height * 16 / 9)
            color: "#07090c"
            VideoOutput {
                id: video
                anchors.fill: parent
                fillMode: VideoOutput.PreserveAspectFit
            }
            PlayerFallback { anchors.fill: parent; sink: video.videoSink }
            QQC.BusyIndicator {
                anchors.centerIn: parent
                running: root.player.active && !root.player.ready && !root.player.error
            }
            QQC.Label {
                visible: root.expanded && !!text
                anchors.centerIn: parent
                width: parent.width * 0.75
                horizontalAlignment: Text.AlignHCenter
                color: "white"
                text: root.player.error
                textFormat: Text.PlainText
                font.pixelSize: 17 * root.u
                wrapMode: Text.Wrap
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.toggleSize()
            }
        }
        RowLayout {
            anchors.fill: bar
            anchors.leftMargin: (root.expanded ? 0 : picture.x + picture.width) + Math.round(12 * root.u)
            anchors.rightMargin: Math.round(12 * root.u)
            spacing: Math.round(5 * root.u)
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 2 * root.u
                QQC.Label {
                    Layout.fillWidth: true
                    objectName: "playbackTitle"
                    text: root.player.title || root.ownerName || plugin.name
                    textFormat: Text.PlainText
                    color: ui.fg
                    elide: Text.ElideRight
                    font.pixelSize: 15 * root.u
                    font.weight: Font.DemiBold
                }
                QQC.Label {
                    Layout.fillWidth: true
                    objectName: "playbackState"
                    readonly property string stateText: root.player.error ? (root.expanded ? qsTr("Playback failed") : root.player.error) :
                          !root.player.ready ? qsTr("Loading…") :
                          root.player.live ? qsTr("Live") :
                          root.elapsed(root.player.position) + " / " + root.elapsed(root.player.duration)
                    text: [root.ownerName,stateText].filter(Boolean).join("  ·  ")
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: ui.muted
                    font.pixelSize: 13 * root.u
                }
                QQC.Label {
                    Layout.fillWidth: true
                    visible: root.expanded && !!text
                    text: root.callStatus
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: ui.fg
                    font.pixelSize: 13 * root.u
                }
                TapHandler { onTapped: root.toggleSize() }
            }
            Control {
                objectName: "playbackPause"
                visible: root.clipReady
                glyph: root.player.paused ? "media-playback-start" : "media-playback-pause"
                tip: root.player.paused ? qsTr("Play") : qsTr("Pause")
                onClicked: root.player.togglePause()
            }
            QQC.Slider {
                readonly property bool nativeKeys: true
                visible: root.clipReady && (root.expanded || stage.width > 710 * root.u)
                Layout.preferredWidth: Math.min(stage.width * 0.28, 520 * root.u)
                from: 0
                to: Math.max(1, root.player.duration)
                value: root.player.position
                stepSize: 1000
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
            Control {
                objectName: "playbackMute"
                glyph: root.player.muted ? "audio-volume-muted" : "audio-volume-high"
                tip: root.player.muted ? qsTr("Unmute") : qsTr("Mute")
                onClicked: root.player.toggleMute()
            }
            Control {
                objectName: "playbackOwner"
                visible: !root.expanded && (!ui.showingPlugin || root.awayFromOwner)
                glyph: "video-display"
                tip: qsTr("Return to %1").arg(root.ownerName || plugin.name)
                onClicked: root.returnRequested()
            }
            Control {
                id: resizeButton
                objectName: "playbackResize"
                glyph: root.expanded ? "view-restore" : "view-fullscreen"
                tip: root.expanded ? qsTr("Minimize player") : qsTr("Full screen")
                onClicked: root.toggleSize()
            }
            Control {
                id: done
                objectName: "playbackStop"
                glyph: "window-close"
                tip: qsTr("Stop and close")
                onClicked: root.player.stop()
            }
        }
    }
}
