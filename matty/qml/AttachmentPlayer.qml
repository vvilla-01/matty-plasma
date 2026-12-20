import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import QtMultimedia

Rectangle {
    id: bar
    required property var viewer
    readonly property real u: ui.scale
    readonly property var movie: viewer.moviePlayer
    readonly property bool playing: movie.playbackState===MediaPlayer.PlayingState
    color: ui.panel
    visible: viewer.docked
    implicitHeight: Math.round(72*u)
    Component.onCompleted: viewer.previewHost=preview

    function focusControls() { enlarge.forceActiveFocus(Qt.TabFocusReason) }
    function stop() {
        const focused=buttons.children.some(c=>c.activeFocus)
        viewer.reset()
        if (focused) ui.returnFromActivity()
    }

    Shortcut { sequence: "Ctrl+J"; enabled: bar.visible; onActivated: ui.focusActivity() }
    Shortcut { sequence: "Media Stop"; enabled: bar.visible; onActivated: bar.stop() }
    Shortcut { sequence: "Media Pause"; enabled: bar.visible; onActivated: bar.movie.pause() }
    Shortcut { sequence: "Media Play"; enabled: bar.visible && bar.viewer.loaded; onActivated: bar.movie.play() }
    Shortcut { sequence: "Toggle Media Play/Pause"; enabled: bar.visible; onActivated: bar.viewer.toggle() }

    component Control: ActionIcon {
        id: control
        readonly property bool nativeKeys: true
        Keys.onPressed: event=>{
            const keys=[toggle,audio,enlarge,stopButton].filter(c=>c.enabled)
            const i=keys.indexOf(control)
            if ([Qt.Key_Close,Qt.Key_Escape,Qt.Key_Back,Qt.Key_Down].includes(event.key)) ui.returnFromActivity()
            else if (event.key===Qt.Key_Up) ui.aboveAttachment()
            else if (event.key===Qt.Key_Left) keys[(i+keys.length-1)%keys.length].forceActiveFocus(Qt.TabFocusReason)
            else if (event.key===Qt.Key_Right) keys[(i+1)%keys.length].forceActiveFocus(Qt.TabFocusReason)
            else if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(event.key)) click()
            else return
            event.accepted=true
        }
    }
    RowLayout {
        id: buttons
        anchors.fill: parent
        anchors.margins: 7*bar.u
        spacing: 5*bar.u
        Item {
            id: preview
            Layout.fillHeight: true
            Layout.preferredWidth: height*16/9
            TapHandler { onTapped: bar.viewer.restore() }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            C.Label {
                Layout.fillWidth: true
                elide: Text.ElideRight
                font.bold: true
                font.pixelSize: 15*bar.u
                textFormat: Text.PlainText
                text: client.accountName(bar.viewer.ownerSite)+" · "+(bar.viewer.current.name || qsTr("Attachment"))
            }
            C.Label {
                Layout.fillWidth: true
                elide: Text.ElideRight
                color: ui.muted
                font.pixelSize: 13*bar.u
                textFormat: Text.PlainText
                text: bar.viewer.problem || (bar.viewer.loaded ?
                    bar.viewer.elapsed(bar.movie.position)+" / "+bar.viewer.elapsed(bar.movie.duration) : qsTr("Loading video…"))
            }
        }
        Control {
            id: toggle
            objectName: "attachmentPause"
            glyph: bar.playing ? "media-playback-pause" : "media-playback-start"
            enabled: bar.viewer.loaded && !bar.viewer.problem
            tip: bar.playing ? qsTr("Pause") : qsTr("Play")
            onClicked: bar.viewer.toggle()
        }
        Control {
            id: audio
            objectName: "attachmentMute"
            glyph: bar.viewer.audio.muted ? "audio-volume-muted" : "audio-volume-high"
            tip: bar.viewer.audio.muted ? qsTr("Unmute") : qsTr("Mute")
            onClicked: bar.viewer.audio.muted=!bar.viewer.audio.muted
        }
        Control {
            id: enlarge
            objectName: "attachmentExpand"
            glyph: "view-fullscreen"
            tip: qsTr("Expand video")
            onClicked: bar.viewer.restore()
        }
        Control {
            id: stopButton
            objectName: "attachmentStop"
            glyph: "window-close"
            tip: qsTr("Stop and close")
            onClicked: bar.stop()
        }
    }
}
