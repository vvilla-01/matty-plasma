import QtQuick
import QtQuick.Templates as T
import org.kde.kirigami as Kirigami

// What a small thing on a profile stands for, over it: a name and a line or two about it. The
// desktop's own tooltip keeps its small letters on a TV, where these words are read from afar.
T.ToolTip {
    id: tip
    readonly property var lines: text.split("\n")
    readonly property real most: Math.round((client.bigscreen ? 420 : 280) * ui.scale)
    Kirigami.OverlayZStacking.layer: Kirigami.OverlayZStacking.ToolTip
    z: Kirigami.OverlayZStacking.z
    x: parent ? Math.round((parent.width - implicitWidth) / 2) : 0
    y: -implicitHeight - Math.round(4 * ui.scale)
    implicitWidth: contentWidth + leftPadding + rightPadding
    implicitHeight: contentHeight + topPadding + bottomPadding
    contentWidth: words.width
    contentHeight: words.height
    margins: Math.round(6 * ui.scale)
    horizontalPadding: Math.round(12 * ui.scale)
    verticalPadding: Math.round(8 * ui.scale)
    delay: client.bigscreen ? 200 : 450
    timeout: -1
    // It comes and goes with what it is about. Escape and Back are for the profile.
    closePolicy: T.Popup.NoAutoClose
    contentItem: Item {
        Column {
            id: words
            spacing: Math.round(1 * ui.scale)
            Repeater {
                model: tip.lines
                ExtraText {
                    required property int index
                    required property string modelData
                    width: Math.min(implicitWidth, tip.most)
                    text: modelData
                    color: index ? ui.muted : ui.fg
                    font.weight: index ? Font.Normal : Font.DemiBold
                    font.pixelSize: Math.round((client.bigscreen ? (index ? 15 : 17) : (index ? 13 : 14)) * ui.scale)
                }
            }
        }
    }
    background: Rectangle {
        radius: Math.round(10 * ui.scale)
        color: ui.subtle
        border.color: ui.line
    }
}
