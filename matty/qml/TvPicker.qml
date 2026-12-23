import QtQuick
import QtQuick.Controls

// The whole window of the picker process. The application is not in it.
ApplicationWindow {
    id: page
    title: "Matty"
    visible: true
    visibility: Window.FullScreen
    color: ui.bg
    property bool finished: false
    function finish(other) {
        if (finished) return
        finished = true
        client.finish(other)
    }
    TvMediaPicker {
        id: chooser
        onOtherFiles: page.finish(true)
        onRestoreFocus: page.finish(false)
    }
    Component.onCompleted: chooser.open()
}
