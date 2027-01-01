import QtQuick

// Plasma brings its own keyboard to every field that takes the focus. With the number keys of the
// remote in use it would only be in the way, so the field does not ask for one then. Every field
// needs this. tests/test_tv_entry.py looks for the ones without.
Item {
    required property Item field
    readonly property bool remote: ui.tv && ui.remoteDigits
    visible: false
    function tell() { remotePad.remoteEditor(field, remote) }
    onRemoteChanged: tell()
    Component.onCompleted: tell()
    Connections {
        target: field
        ignoreUnknownSignals: true
        function onReadOnlyChanged() { tell() }
        // It can still be up from somewhere else.
        function onActiveFocusChanged() { if (remote && field.activeFocus) Qt.inputMethod.hide() }
    }
}
