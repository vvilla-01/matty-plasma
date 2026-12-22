import QtQuick
import Matty.Playback 1.0

// A still or moving picture. Another process decodes every frame, so the
// frames come as finished pixels and never as a file for Qt to read.
Image {
    id: movie
    property string picture: ""
    property bool playing: true
    property bool paused: false
    readonly property bool moving: picture.startsWith("movie:")
    readonly property bool loaded: status === Image.Ready
    readonly property bool failed: moving ? feed.status === Image.Error : status === Image.Error
    readonly property int frameCount: feed.frameCount
    readonly property int currentFrame: feed.currentFrame
    source: moving ? feed.url : picture
    cache: false

    MovieFeed {
        id: feed
        source: movie.moving ? movie.picture : ""
        playing: movie.playing
        paused: movie.paused
    }
}
