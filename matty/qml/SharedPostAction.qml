import QtQuick

WorkspaceAction {
    id: action
    required property var post
    property bool secondary: false
    SharedPostState { id: shared; post: action.post }
    objectName: secondary ? "sharedPostChange" : "sharedPostOpen"
    text: ui.plain(secondary ? shared.secondary : shared.primary)
    icon.name: secondary ? shared.actionIcon : shared.symbol
    visible: secondary ? shared.canChange : shared.canOpen
    height: visible ? implicitHeight : 0
    enabled: visible
    onTriggered: secondary ? shared.change() : shared.open()
}
