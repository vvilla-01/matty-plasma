pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

C.ItemDelegate {
    id: tile
    required property var card
    signal menuRequested()
    readonly property bool music: card.provider === "Spotify"
    readonly property bool video: card.provider === "YouTube"
    readonly property color marker: music ? "#1db954" : video ? "#e63039" : ui.accent
    readonly property string artPath: {
        for (const candidate of card.artwork || [])
            if (!candidate.site || candidate.site === client.site) return candidate.path
        return ""
    }
    property bool held: false
    padding: Math.round(11 * ui.scale)
    implicitWidth: 430 * ui.scale
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    Accessible.name: [card.title, card.kind, card.domain].filter(Boolean).join(" · ")
    onPressed: held = false
    onPressAndHold: { held = true; menuRequested() }
    onClicked: if (!held) client.openPostLink(card.url)
    Keys.onReturnPressed: client.openPostLink(card.url)
    Keys.onEnterPressed: client.openPostLink(card.url)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Select) {
            client.openPostLink(card.url)
            event.accepted = true
        }
    }
    background: Rectangle {
        color: tile.hovered || tile.down ? ui.tint : ui.subtle
        radius: 8 * ui.scale
        border.color: tile.visualFocus ? ui.accent : ui.line
        border.width: tile.visualFocus ? 2 : 1
    }
    contentItem: RowLayout {
        spacing: 11 * ui.scale
        Rectangle {
            readonly property int side: Math.round((tile.music || tile.video ? 62 : 36) * ui.scale)
            Layout.preferredWidth: side
            Layout.preferredHeight: side
            radius: 6 * ui.scale
            color: Qt.alpha(tile.marker, 0.13)
            clip: true
            Picture {
                id: cover
                anchors.fill: parent
                path: tile.artPath
                fillMode: Image.PreserveAspectCrop
            }
            Rectangle {
                anchors.centerIn: parent
                width: Math.round((tile.video ? 34 : 26) * ui.scale)
                height: width
                radius: width / 2
                visible: tile.video || cover.status !== Image.Ready
                color: tile.video ? tile.marker : "transparent"
                K.Icon {
                    anchors.fill: parent
                    anchors.margins: tile.video ? 5 * ui.scale : 0
                    isMask: true
                    color: tile.video ? "white" : tile.music ? K.Theme.positiveTextColor : ui.accent
                    source: tile.video ? "media-playback-start" : tile.music ? "music-note-16th" : "internet-services"
                }
            }
        }
        ColumnLayout {
            Layout.minimumWidth: 0
            Layout.fillWidth: true
            spacing: Math.round(3 * ui.scale)
            C.Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                textFormat: Text.PlainText
                text: [tile.card.provider, tile.card.kind, tile.card.domain].filter(Boolean).join("  ·  ")
                color: ui.muted
                font.pixelSize: Math.round(12 * ui.scale)
                elide: Text.ElideRight
            }
            C.Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                textFormat: Text.PlainText
                text: tile.card.title
                color: ui.fg
                font.weight: Font.DemiBold
                font.pixelSize: Math.round(15 * ui.scale)
                maximumLineCount: 2
                wrapMode: Text.Wrap
                elide: Text.ElideRight
            }
            C.Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                visible: !!text
                textFormat: Text.PlainText
                text: tile.card.description
                color: ui.muted
                font.pixelSize: Math.round(13 * ui.scale)
                maximumLineCount: tile.music ? 1 : 2
                wrapMode: Text.Wrap
                elide: Text.ElideRight
            }
        }
        K.Icon {
            source: "external-link-symbolic"
            isMask: true
            color: ui.muted
            implicitWidth: 16 * ui.scale
            implicitHeight: implicitWidth
        }
    }
}
