import QtQuick
AnimatedImage {
    id: picture
    property string path
    readonly property bool gifReady: status === Image.Ready && source.toString().startsWith("file:///proc/self/fd/")
    fillMode: Image.PreserveAspectFit
    cache: false
    playing: visible
    onPathChanged: source = path ? media.image(path) : ""
    Connections {
        target: media
        function onReady(key,src) { if (key === picture.path) picture.source = src }
    }
    Connections { target: client; function onSessionEnded() { picture.source = "" } }
}
