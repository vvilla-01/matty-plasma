import QtQuick

EntryChoice {
    id: choice
    required property var field
    readonly property string source: field.data_source || ""
    readonly property string hint: ui.plain(field.placeholder || field.name || qsTr("Choose an option"))
    readonly property string initial: String(field.default_option || field.default || "")
    model: ((field.options?.length ? field.options : extras.state.options[client.teamId + ":" + source]) || [])
        .map(o => ({text: ui.plain(o.text), value: o.value}))
    textRole: "text"
    valueRole: "value"
    displayText: currentIndex < 0 ? hint : currentText
    currentIndex: preset()
    Accessible.name: field.display_name || field.name || hint
    // By its rows. What ComboBox knows of a new list can still be that of the last one.
    function preset() { return initial ? model.findIndex(o => String(o.value) === initial) : -1 }
    function load() {
        if (source && !field.options?.length) extras.loadOptions(source)
    }
    onPressedChanged: if (pressed) load()
    Component.onCompleted: load()
    onModelChanged: currentIndex = preset()
}
