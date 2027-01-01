pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as C
import org.kde.kirigami as K

Rectangle {
    id: tile
    required property var entry
    required property string coverPath
    required property bool highlighted
    readonly property real u: ui.scale
    readonly property bool music: entry.provider==="Spotify"
    readonly property bool compact: music && !!entry.compact
    readonly property bool narrow: width<400*u
    readonly property bool darkEmbed: music && !!entry.dark
    readonly property real inset: Math.round((compact ? 9 : 12)*u)
    readonly property real artHeight: Math.round((compact ? 68 : narrow ? 92 : 108)*u)
    readonly property color accent: music ? "#50eb8c" : "#ff767b"
    readonly property bool hasCover: cover.status===Image.Ready && !!coverPath
    readonly property string startTime: {
        const seconds=Number(entry.startSeconds || 0)
        return seconds ? Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0") : ""
    }
    readonly property color tint: artColors.palette.length && artColors.source ?
        Qt.tint(artColors.dominant,"#99080d18") : music ? "#18463e" : "#4d293c"
    // The card footprint stays fixed as artwork arrives. Dark embeds opt out
    // of cover-derived tinting. Never pass a post URL to Kirigami or Image.
    K.ImageColors {
        id: artColors
        source: tile.hasCover && !tile.darkEmbed && !cover.animated ? cover.frame : null
    }
    implicitWidth: 540*u
    implicitHeight: artHeight+2*inset
    radius: 13*u
    border.width: highlighted ? Math.ceil(2*u) : 1
    border.color: highlighted ? tile.accent : "#32ffffff"
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: tile.darkEmbed ? "#262626" : tile.tint }
        GradientStop { position: 1; color: tile.darkEmbed ? "#202020" : tile.music ? "#102327" : "#1d1b2c" }
    }
    component PlayMark: Rectangle {
        required property bool song
        implicitWidth: (song ? (tile.compact || tile.narrow ? 32 : 40) : 44)*tile.u
        implicitHeight: song ? implicitWidth : implicitWidth*.7
        radius: song ? width/2 : width*.18
        color: song ? "#45eb82" : "#ed1835"
        K.Icon {
            anchors.centerIn: parent
            width: parent.height*.62
            height: width
            isMask: true
            color: parent.song ? "#0a271b" : "white"
            source: "media-playback-start"
        }
    }
    RowLayout {
        anchors.fill: parent
        anchors.margins: tile.inset
        spacing: (tile.narrow ? 9 : 15)*tile.u
        Item {
            id: art
            Layout.preferredHeight: tile.artHeight
            Layout.preferredWidth: tile.music ? tile.artHeight :
                Math.round(Math.min(tile.width*.41,tile.artHeight*16/9))
            clip: true
            Image {
                anchors.fill: parent
                source: tile.music ? "record.svg" : "cinema.svg"
                visible: !tile.hasCover
                fillMode: Image.PreserveAspectCrop
                sourceSize.height: Math.round(tile.artHeight*Screen.devicePixelRatio)
            }
            Picture {
                id: cover
                anchors.fill: parent
                path: tile.coverPath
                marked: true
                fillMode: Image.PreserveAspectCrop
                playing: false
            }
            PlayMark { visible: !tile.music; song: false; anchors.centerIn: parent }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: Math.round((tile.compact ? 2 : 5)*tile.u)
            RowLayout {
                Layout.fillWidth: true
                spacing: 6*tile.u
                Image {
                    source: tile.music ? "music-mark.svg" : "video-mark.svg"
                    Layout.preferredWidth: (tile.music ? 17 : 22)*tile.u
                    Layout.preferredHeight: 17*tile.u
                    fillMode: Image.PreserveAspectFit
                    sourceSize.width: Math.ceil(30*tile.u)
                }
                C.Label {
                    text: tile.entry.provider
                    color: "white"
                    font.pixelSize: Math.round((tile.compact ? 13 : 14)*tile.u)
                    font.weight: Font.DemiBold
                    textFormat: Text.PlainText
                }
                C.Label {
                    text: tile.entry.kind
                    visible: !tile.entry.fallback && !tile.narrow
                    color: "#c5ceda"
                    font.pixelSize: 13*tile.u
                    textFormat: Text.PlainText
                    Layout.minimumWidth: 0
                    elide: Text.ElideRight
                }
                Item { Layout.fillWidth: true }
                K.Icon {
                    visible: !tile.music && !tile.narrow
                    source: "external-link-symbolic"
                    isMask: true
                    color: "#c8d1de"
                    Layout.preferredWidth: client.bigscreen ? 15*tile.u : ui.smallIcon
                    Layout.preferredHeight: Layout.preferredWidth
                }
            }
            C.Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                textFormat: Text.PlainText
                text: tile.entry.title
                color: "white"
                font.weight: Font.DemiBold
                font.pixelSize: Math.round((tile.compact || tile.narrow ? 16 : 18)*tile.u)
                maximumLineCount: tile.compact ? 1 : 2
                wrapMode: Text.Wrap
                elide: Text.ElideRight
            }
            C.Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                visible: !!text
                textFormat: Text.PlainText
                text: [tile.startTime ? qsTr("Shared at %1").arg(tile.startTime) : "",tile.entry.description].filter(Boolean).join("  ·  ")
                color: "#d1dbe2"
                font.pixelSize: Math.round((tile.compact ? 13 : 14)*tile.u)
                elide: Text.ElideRight
                maximumLineCount: 1
            }
        }
        PlayMark { visible: tile.music && tile.width>295*tile.u; song: true }
    }
}
