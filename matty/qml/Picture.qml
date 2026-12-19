import QtQuick
AnimatedImage {
    id: picture
    property string path
    fillMode: Image.PreserveAspectFit
    cache: false
    playing: visible
    onPathChanged: source = media.image(path)
    Connections {
        target: media
        function onReady(key,src) { if (key === picture.path) picture.source = src }
    }
    Connections { target: client; function onSessionEnded() { picture.source = "" } }
}
