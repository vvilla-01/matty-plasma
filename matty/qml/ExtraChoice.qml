import QtQuick
import QtQuick.Controls

ComboBox {
    id: choice
    wheelEnabled: false
    required property var field
    readonly property string source: field.data_source || ""
    readonly property string hint: ui.plain(field.placeholder || field.name || qsTr("Choose an option"))
    readonly property string initial: String(field.default_option || field.default || "")
    model: ((field.options?.length ? field.options : extras.state.options[client.teamId + ":" + source]) || [])
        .map(o => ({text: ui.plain(o.text), value: o.value}))
    textRole: "text"
    valueRole: "value"
    displayText: currentIndex < 0 ? hint : currentText
    currentIndex: initial ? indexOfValue(initial) : -1
    Accessible.name: field.display_name || field.name || hint
    function load() {
        if (source && !field.options?.length) extras.loadOptions(source)
    }
    onPressedChanged: if (pressed) load()
    Component.onCompleted: load()
    onModelChanged: currentIndex = initial ? indexOfValue(initial) : -1
}
