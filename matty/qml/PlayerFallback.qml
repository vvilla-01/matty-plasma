import QtQuick
import Matty.Playback 1.0

Loader {
    required property var sink
    active: visible && !!sink && GraphicsInfo.api === GraphicsInfo.Software
    sourceComponent: SoftwareVideoFrame {}
    onLoaded: item.attach(sink)
    onSinkChanged: if (item) item.attach(sink)
}
