import QtQuick
import org.kde.kirigami as K

// Move just the incoming content. The outgoing page is never cached, and
// focus can change immediately even when a remote key is held down.
Translate {
    id: motion
    required property Item page
    property string scene: ""
    property bool backwards: false
    // Restoring an existing window is not navigation to a new page.
    readonly property bool showing: page.visible
    readonly property bool running: slide.running
    property bool ready: false
    Component.onCompleted: ready=true
    onShowingChanged: play()
    onSceneChanged: play()
    function play() {
        if (!ready) return
        slide.stop()
        x=0
        if (!showing || ui.launchTransition || !ui.visible || ui.visibility===Window.Minimized || K.Units.shortDuration<=0 || K.Units.longDuration<=0) return
        const rtl=Qt.application.layoutDirection===Qt.RightToLeft
        slide.from=(backwards!==rtl ? -1 : 1)*Math.round((ui.tv ? 26 : 15)*ui.scale)
        slide.start()
    }
    readonly property NumberAnimation slide: NumberAnimation {
        target: motion
        property: "x"
        to: 0
        duration: Math.min(185,K.Units.longDuration)
        easing.type: Easing.OutCubic
    }
}
