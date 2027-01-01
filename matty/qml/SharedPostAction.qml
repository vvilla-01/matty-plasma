import QtQuick

WorkspaceAction {
    id: action
    required property var post
    // open, change or watch.
    property string does: "open"
    readonly property bool offered: does==="watch" ? shared.canWatch : does==="change" ? shared.canChange : shared.canOpen
    SharedPostState { id: shared; post: action.post }
    objectName: ({open:"sharedPostOpen",change:"sharedPostChange",watch:"sharedPostWatch"})[does]
    text: ui.plain(does==="watch" ? shared.watching : does==="change" ? shared.secondary : shared.primary)
    icon.name: does==="watch" ? "media-playback-start" : does==="change" ? shared.actionIcon : shared.symbol
    visible: offered
    height: visible ? implicitHeight : 0
    enabled: visible
    onTriggered: does==="watch" ? shared.watch() : does==="change" ? shared.change() : shared.open()
}
