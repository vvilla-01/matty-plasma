import QtQuick

// Compare the result of a navigation key with the state immediately before it.
// Ignore startup, incoming posts, hover and background focus restoration.
Timer {
    id: cue
    interval: 18
    required property bool enabled
    required property string page
    required property string channel
    required property bool popup
    required property bool viewer
    property string previousPage
    property string previousChannel
    property bool hadPopup
    property bool hadViewer
    property bool backing
    property Item previousFocus
    property int previousIndex

    onEnabledChanged: if (!enabled) {
        stop()
        previousFocus=null
        navigationCues.stop()
    }
    function begin(key,repeat) {
        if (!enabled) return
        const back=key===Qt.Key_Escape
        const arrow=key>=Qt.Key_Left && key<=Qt.Key_Down
        if (repeat && !arrow) return
        if (!arrow && !back && ![Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter,Qt.Key_Tab,
                Qt.Key_Menu,Qt.Key_Info,Qt.Key_F6,Qt.Key_Guide,Qt.Key_ChannelDown,
                Qt.Key_ChannelUp,Qt.Key_TopMenu,Qt.Key_unknown].includes(key)) return
        if (running) finish()
        backing=back
        previousFocus=ui.activeFocusItem
        previousIndex=previousFocus?.currentIndex ?? -1
        previousPage=page
        previousChannel=channel
        hadPopup=popup
        hadViewer=viewer
        restart()
    }
    function play(name) {
        stop()
        previousFocus=null
        previousChannel=""
        if (enabled) navigationCues.play(name)
    }
    function finish() {
        const moved=previousFocus!==ui.activeFocusItem ||
            previousIndex!==(ui.activeFocusItem?.currentIndex ?? -1)
        const changed=previousPage!==page || hadPopup!==popup ||
            hadViewer!==viewer || previousChannel!==channel
        if (changed || moved) {
            const leaving=backing || (hadViewer && !viewer) ||
                (hadPopup && !popup && previousChannel===channel && previousPage===page)
            play(leaving ? "back" : changed ? "open" : "move")
        }
        previousFocus=null
        previousChannel=""
    }
    onTriggered: finish()
}
