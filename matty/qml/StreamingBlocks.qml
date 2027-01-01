import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

// Whom an admin has unlinked. Nothing is here while there is nobody.
ColumnLayout {
    id: part
    readonly property var blocks: extras.streamingBlocks
    // Whose button had the focus before the rows were made anew, and where it was.
    property string who: ""
    property int at: -1
    signal emptied()
    visible: rows.count > 0
    spacing: Math.round(10 * ui.scale)

    ExtraText {
        Layout.topMargin: 4
        font.pixelSize: Math.round((client.bigscreen ? 20 : 16) * ui.scale)
        font.weight: Font.DemiBold
        text: qsTr("Can’t set up streaming")
    }
    Repeater {
        id: rows
        model: part.blocks.people
        delegate: RowLayout {
            id: line
            required property var modelData
            readonly property Item action: allow
            readonly property string handle: modelData.username ? "@" + modelData.username : ""
            objectName: "streamingBlock"
            Layout.fillWidth: true
            spacing: Math.round(10 * ui.scale)
            Avatar {
                presence: false
                size: Math.round((client.bigscreen ? 44 : 36) * ui.scale)
                Layout.preferredWidth: size
                Layout.preferredHeight: size
                user: ({ id: line.modelData.id, username: line.modelData.username, nickname: line.modelData.name })
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                ExtraText {
                    objectName: "streamingBlockName"
                    text: [line.modelData.name, line.handle, line.modelData.state].filter(Boolean).join(" · ")
                }
                ExtraText {
                    objectName: "streamingBlockAbout"
                    color: ui.muted
                    font.pixelSize: Math.round((client.bigscreen ? 16 : 13) * ui.scale)
                    text: line.modelData.about
                }
            }
            AdaptiveButton {
                id: allow
                objectName: "allowStreaming"
                title: qsTr("Allow again")
                about: qsTr("%1 can set up streaming again").arg(line.modelData.name || line.handle || line.modelData.state)
                onTriggered: part.blocks.allow(line.modelData.id)
            }
        }
    }
    ExtraText {
        objectName: "streamingBlocksError"
        visible: !!text
        text: part.blocks.error
        color: Kirigami.Theme.negativeTextColor
    }
    Connections {
        target: part.blocks
        // The answer can take a while, and the admin may have gone on to something else, which
        // keeps the focus. A button here gets it back, or what took the place of the one that went.
        function onAllowing() {
            part.at = -1
            for (let i = 0; i < rows.count; i++) {
                const row = rows.itemAt(i)
                if (!row.action.item?.activeFocus) continue
                part.at = i
                part.who = row.modelData.id
            }
        }
        function onAllowed() {
            if (part.at < 0) return
            Qt.callLater(() => {
                const same = part.blocks.people.findIndex(person => person.id === part.who)
                const next = rows.itemAt(same < 0 ? Math.min(part.at, rows.count - 1) : same)
                if (next) next.action.takeFocus()
                else part.emptied()
            })
        }
    }
}
