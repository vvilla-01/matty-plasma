import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

ListView {
    id: strip
    objectName: "uploadStrip"
    signal editorRequested()
    signal timelineRequested()
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property bool nativeKeys: true
    property bool hadFocus: false
    visible: count > 0
    implicitHeight: Math.round((tv ? 82 : 70) * u)
    orientation: ListView.Horizontal
    boundsBehavior: Flickable.StopAtBounds
    highlightMoveDuration: 100
    spacing: 6 * u
    clip: true
    // Keep delegates and active focus stable as progress and frames arrive.
    model: client.attachments.length
    C.ScrollBar.horizontal: C.ScrollBar { policy: strip.tv ? C.ScrollBar.AlwaysOff : C.ScrollBar.AsNeeded }
    onActiveFocusChanged: {
        if (activeFocus) {
            hadFocus = true
            if (currentIndex < 0 && count) currentIndex = 0
            if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
        } else if (client.attachments.length) hadFocus = false
    }
    onCountChanged: {
        if (!count && hadFocus) {
            hadFocus = false
            editorRequested()
        }
    }
    function discard(index) {
        const keepFocus = activeFocus
        client.removeUpload(index)
        if (count && keepFocus) {
            currentIndex = Math.min(index, count - 1)
            forceActiveFocus(Qt.TabFocusReason)
        }
    }
    function move(delta) {
        currentIndex = Math.max(0, Math.min(count - 1, currentIndex + delta))
        positionViewAtIndex(currentIndex, ListView.Contain)
    }
    function sizeText(bytes) {
        if (!bytes) return ""
        if (bytes < 1024) return qsTr("%1 B").arg(bytes)
        if (bytes < 1048576) return qsTr("%1 KiB").arg(Math.ceil(bytes / 1024))
        return qsTr("%1 MiB").arg((bytes / 1048576).toFixed(1))
    }

    delegate: FocusScope {
        id: tile
        required property int index
        readonly property var entry: client.attachments[index] || ({})
        readonly property string label: (entry.name || "").replace(/</g, "‹").replace(/>/g, "›")
        readonly property bool pending: !entry.id
        readonly property string status: entry.preparing && entry.progress >= 0 ?
            (entry.attempt === 0 ? qsTr("GPU %1%") : entry.attempt === 2 ? qsTr("Resizing %1%") : qsTr("Compressing %1%")).arg(entry.progress) :
            entry.preparing ? qsTr("Preparing…") :
            !pending ? (entry.saved ? qsTr("%1% smaller").arg(entry.saved) : qsTr("Ready")) :
            entry.progress >= 0 ? qsTr("%1%").arg(entry.progress) : qsTr("Uploading…")
        readonly property string detail: [strip.sizeText(entry.size), status].filter(Boolean).join("  ·  ")
        width: Math.min(strip.width, (strip.tv ? 268 : 222) * strip.u)
        height: strip.height - (strip.tv ? 0 : 5 * strip.u)
        Rectangle {
            anchors.fill: parent
            radius: 10 * strip.u
            color: tile.activeFocus ? Qt.tint(ui.panel, Qt.alpha(ui.accent, .13)) : ui.panel
            border.color: tile.activeFocus ? ui.accent : ui.line
            border.width: tile.activeFocus ? Math.ceil(2 * strip.u) : 1
        }
        RowLayout {
            anchors.fill: parent
            anchors.margins: 7 * strip.u
            spacing: 7 * strip.u
            Rectangle {
                Layout.fillHeight: true
                Layout.preferredWidth: height
                color: ui.subtle
                radius: 5 * strip.u
                K.Icon {
                    anchors.centerIn: parent
                    visible: preview.status !== Image.Ready
                    width: parent.width * .55
                    height: width
                    source: tile.entry.video ? "video-x-generic" : "text-x-generic"
                }
                Image {
                    id: preview
                    objectName: "uploadThumbnail" + tile.index
                    anchors.fill: parent
                    fillMode: Image.PreserveAspectCrop
                    clip: true
                    cache: false
                    source: typeof tile.entry.preview === "string" &&
                            tile.entry.preview.startsWith("data:image/jpeg;base64,") ? tile.entry.preview : ""
                }
                Rectangle {
                    anchors.centerIn: parent
                    visible: !!tile.entry.video && preview.status === Image.Ready
                    width: 26 * strip.u
                    height: width
                    radius: width / 2
                    color: "#b0000000"
                    K.Icon {
                        anchors.centerIn: parent
                        source: "media-playback-start"
                        width: parent.width * .7
                        height: width
                        isMask: true
                        color: "white"
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 2 * strip.u
                C.Label {
                    Layout.fillWidth: true
                    text: tile.entry.name || ""
                    textFormat: Text.PlainText
                    font.pixelSize: (strip.tv ? 17 : 14) * strip.u
                    font.weight: Font.DemiBold
                    color: ui.fg
                    elide: Text.ElideMiddle
                }
                C.Label {
                    Layout.fillWidth: true
                    text: tile.detail
                    textFormat: Text.PlainText
                    font.pixelSize: (strip.tv ? 15 : 12) * strip.u
                    color: ui.muted
                    elide: Text.ElideLeft
                }
                C.ProgressBar {
                    visible: tile.pending
                    Layout.fillWidth: true
                    Layout.preferredHeight: 5 * strip.u
                    indeterminate: visible && !(tile.entry.progress >= 0)
                    value: Math.max(0, tile.entry.progress || 0) / 100
                    Accessible.name: tile.entry.preparing ? qsTr("Preparing %1").arg(tile.entry.name || "")
                                                         : qsTr("Uploading %1").arg(tile.entry.name || "")
                }
            }
            ActionIcon {
                objectName: "removeUpload" + tile.index
                mediaAction: true
                readonly property bool nativeKeys: true
                focus: true
                glyph: "window-close"
                tip: tile.pending ? qsTr("Cancel upload of %1").arg(tile.label) :
                                    qsTr("Remove %1").arg(tile.label)
                Accessible.description: tile.detail
                onClicked: strip.discard(tile.index)
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Left) strip.move(-1)
                    else if (event.key === Qt.Key_Right) strip.move(1)
                    else if (event.key === Qt.Key_Down) strip.editorRequested()
                    else if (event.key === Qt.Key_Up) strip.timelineRequested()
                    else if ([Qt.Key_Select, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Delete].includes(event.key)) {
                        if (!event.isAutoRepeat) click()
                    } else return
                    event.accepted = true
                }
            }
        }
    }
}
