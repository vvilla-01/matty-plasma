pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

C.ItemDelegate {
    id: tile
    required property var card
    // The address as it was sent. Opening uses the plain one without share parameters.
    readonly property string sentLink: card.link || card.url
    signal menuRequested(point at)
    readonly property bool music: card.provider === "Spotify"
    readonly property bool video: card.provider === "YouTube"
    readonly property bool player: music || video
    readonly property string artPath: {
        for (const candidate of card.artwork || [])
            if (!candidate.site || candidate.site === client.site) return candidate.path
        return card.coverUrl && client.online && client.settings.linkPreviews &&
               !client.settings.disposableLinks ? media.coverKey(card.coverUrl) : ""
    }
    property bool held: false
    padding: player ? 0 : Math.round(11 * ui.scale)
    implicitWidth: (player ? 530 : 430) * ui.scale
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    Accessible.name: [card.title, card.kind, card.domain].filter(Boolean).join(" · ")
    onPressed: held = false
    onPressAndHold: { held = true; menuRequested(Qt.point(pressX,pressY)) }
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
        visible: !tile.player
        color: tile.hovered || tile.down ? ui.tint : client.bigscreen ? ui.subtle : ui.panel
        radius: 8 * ui.scale
        border.color: tile.visualFocus ? ui.accent : ui.line
        border.width: tile.visualFocus ? 2 : 1
    }
    contentItem: Loader {
        sourceComponent: tile.player ? mediaLayout : webLayout
    }
    Component {
        id: mediaLayout
        MediaCard {
            entry: tile.card
            coverPath: tile.artPath
            highlighted: tile.visualFocus || tile.down || (!ui.tv && tile.hovered)
        }
    }
    Component {
        id: webLayout
        RowLayout {
            spacing: 11 * ui.scale
            K.Icon {
                source: "internet-services"
                implicitWidth: ui.tv ? 30*ui.scale : ui.barIcon
                implicitHeight: implicitWidth
                isMask: true
                color: ui.accent
            }
            ColumnLayout {
                Layout.minimumWidth: 0
                Layout.fillWidth: true
                spacing: Math.round(3 * ui.scale)
                C.Label {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    textFormat: Text.PlainText
                    text: tile.card.domain
                    color: ui.muted
                    font.pixelSize: Math.round((client.bigscreen ? 14 : 12) * ui.scale)
                    elide: Text.ElideRight
                }
                C.Label {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    textFormat: Text.PlainText
                    text: tile.card.title
                    color: ui.fg
                    font.weight: Font.DemiBold
                    font.pixelSize: Math.round((client.bigscreen ? 17 : 15) * ui.scale)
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
                    font.pixelSize: Math.round((client.bigscreen ? 15 : 13) * ui.scale)
                    maximumLineCount: 2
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
}
