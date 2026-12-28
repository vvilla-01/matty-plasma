import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// Twitch plays in a window of its own. This bar controls the stream from here
// and leads back to that window, which Matty would otherwise cover for good.
Rectangle {
    id: bar
    readonly property var player: client.twitch
    property bool attachmentActive: false
    readonly property real u: ui.scale
    color: ui.panel
    visible: !!player?.playing
    implicitHeight: Math.round(78*u)

    function focusControls() { enlarge.forceActiveFocus(Qt.TabFocusReason) }
    function setPlaying(play) { if (player.muted===play) player.toggleMute() }
    readonly property bool keysHere: visible && !attachmentActive
    // A held key must not switch the sound on and off.
    component Key: Shortcut { enabled: bar.keysHere; autoRepeat: false }
    Key { sequence: "Ctrl+J"; onActivated: ui.focusActivity() }
    Key { sequence: "Media Stop"; onActivated: bar.player.stop() }
    Key { sequence: "Media Pause"; onActivated: bar.setPlaying(false) }
    Key { sequence: "Media Play"; onActivated: bar.setPlaying(true) }
    Key { sequence: "Toggle Media Play/Pause"; onActivated: bar.player.toggleMute() }

    component Control: ActionIcon {
        id: control
        mediaAction: true
        readonly property bool nativeKeys: true
        // A click must not take the keyboard from a message that is being written.
        focusPolicy: client.bigscreen ? Qt.StrongFocus : Qt.TabFocus
        implicitWidth: Math.round((mediaFace ? 52 : 38)*bar.u)
        Keys.onShortcutOverride: event=>{ if (event.key===Qt.Key_Escape) event.accepted=true }
        Keys.onPressed: event=>{
            const keys=[audio,enlarge,stopButton]
            const next=keys[keys.indexOf(control)+(event.key===Qt.Key_Right ? 1 : -1)]
            if ([Qt.Key_Close,Qt.Key_Escape,Qt.Key_Back].includes(event.key)) ui.returnFromActivity()
            else if (event.key===Qt.Key_Down) ui.belowPlayback()
            else if (event.key===Qt.Key_Up) ui.aboveLive()
            else if ([Qt.Key_Left,Qt.Key_Right].includes(event.key)) next?.forceActiveFocus(Qt.TabFocusReason)
            else if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(event.key)) { if (!event.isAutoRepeat) click() }
            else if (event.key===Qt.Key_Space && event.isAutoRepeat) {}
            else if (event.key===Qt.Key_M) { if (!event.isAutoRepeat) bar.player.toggleMute() }
            else if (event.key===Qt.Key_F) { if (!event.isAutoRepeat) bar.player.present() }
            else return
            event.accepted=true
        }
    }
    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: ui.line
    }
    RowLayout {
        anchors.fill: parent
        anchors.margins: 7*bar.u
        anchors.leftMargin: 12*bar.u
        anchors.rightMargin: 12*bar.u
        spacing: (client.bigscreen ? 9 : 5)*bar.u
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: height*16/9
            Layout.rightMargin: 7*bar.u
            color: "#07090c"
            MediaGlyph {
                anchors.centerIn: parent
                width: 26*bar.u
                height: width
                visible: still.status!==Image.Ready
                glyph: "media-playback-start"
                ink: "white"
            }
            // It can be a GIF. Hold its first frame.
            Movie {
                id: still
                objectName: "twitchStill"
                anchors.fill: parent
                fillMode: Image.PreserveAspectCrop
                clip: true
                playing: false
                picture: bar.visible ? bar.player.picture : ""
            }
            TapHandler { onTapped: bar.player.present() }
            HoverHandler { cursorShape: Qt.PointingHandCursor }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 2*bar.u
            C.Label {
                objectName: "twitchTitle"
                Layout.fillWidth: true
                text: bar.player?.title ?? ""
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: ui.fg
                font.pixelSize: 15*bar.u
                font.weight: Font.DemiBold
            }
            C.Label {
                objectName: "twitchState"
                Layout.fillWidth: true
                text: [client.accountName(bar.player?.site ?? ""),qsTr("Live on Twitch"),
                       bar.player?.muted ? qsTr("Muted") : ""].filter(Boolean).join("  ·  ")
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: ui.muted
                font.pixelSize: 13*bar.u
            }
            TapHandler { onTapped: bar.player.present() }
        }
        Control {
            id: audio
            objectName: "twitchMute"
            glyph: bar.player?.muted ? "audio-volume-muted" : "audio-volume-high"
            tip: bar.player?.muted ? qsTr("Unmute") : qsTr("Mute")
            onClicked: bar.player.toggleMute()
        }
        Control {
            id: enlarge
            objectName: "twitchReturn"
            glyph: "view-fullscreen"
            tip: qsTr("Return to the stream")
            onClicked: bar.player.present()
        }
        Control {
            id: stopButton
            objectName: "twitchStop"
            glyph: "window-close"
            tip: qsTr("Stop and close")
            onClicked: bar.player.stop()
        }
    }
}
