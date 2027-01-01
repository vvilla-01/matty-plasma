pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

// Matty Plugin's settings, drawn from what the server says each one is.
Item {
    id: page
    readonly property var service: extras.pluginSettings
    readonly property var info: service.info
    readonly property bool inside: !!info.section.key

    function dismiss() {
        for (const popup of [warning, leave, sheet]) ui.dismissForSwitch(popup)
        query.clear()
    }
    function show(key) {
        const from = info.section.key
        service.show(key)
        sheet.flick.contentY = 0
        sheet.lastRow = null
        Qt.callLater(land, key ? "" : from)
    }
    // Where the focus goes on the page that is shown now. From a section it goes back to its row.
    function land(from="") {
        const row = sections.model.findIndex(s => s.key === from)
        if (row >= 0 && client.bigscreen) sections.itemAt(row).forceActiveFocus(Qt.TabFocusReason)
        else if (sheet.tvPage) sheet.toPage()
        else if (inside) back.takeFocus()
        else query.forceActiveFocus(Qt.TabFocusReason)
    }

    // How a test went stands under its button, which may be the last thing in view.
    function said(line) {
        if (!line.text) return
        line.Accessible.announce(line.text)
        Qt.callLater(() => {
            if (!line) return
            // The page only grows for the new line with its next layout, which is too late to scroll to it.
            line.parent.ensurePolished()
            line.parent.parent.ensurePolished()
            sheet.reveal(line)
        })
    }

    // Nothing counts until it is saved.
    component Choice: EntryChoice {
        id: choice
        property string name
        property var options: []
        property string value
        readonly property int index: options.findIndex(o => o.value === value)
        readonly property string shown: index < 0 ? qsTr("Choose an option") : options[index].text
        signal picked(string value)
        model: options.map(o => ({text: ui.plain(o.text), value: o.value}))
        textRole: "text"
        displayText: shown
        currentIndex: index
        Accessible.name: name
        onActivated: row => {
            value = options[row].value
            picked(value)
        }
    }

    Connections {
        target: page.service
        function onOpened() { query.clear(); sheet.open() }
        function onSaved() { if (page.inside) page.land() }
        function onChanged() {
            if (!page.info.warnings.length) warning.close()
            else if (!warning.visible) warning.open()
        }
    }

    ExtraSheet {
        id: sheet
        objectName: "pluginSettings"
        title: page.inside ? page.info.section.title : qsTr("Matty Plugin settings")
        page: true
        glyph: "configure"
        keepsSide: true
        over: [ui.serverName, page.inside ? qsTr("Matty Plugin settings") : ""].filter(Boolean).join("  ·  ")
        backTo: page.inside ? qsTr("All settings") : ""
        onBacked: page.show("")
        asides: TvRow {
            objectName: "pluginSettingsAll"
            visible: page.inside
            glyph: "go-previous"
            text: qsTr("All settings")
            onClicked: page.show("")
        }
        preferred: 620
        busy: !!page.info.saving || !!page.info.loading
        error: page.info.error
        primary: page.service.count ? qsTr("Save %1").arg(page.service.count === 1 ? qsTr("1 change")
                 : qsTr("%1 changes").arg(page.service.count)) : ""
        canSubmit: Object.keys(page.service.problems).length === 0
        onSubmitted: page.service.save(false)
        onClosed: {
            if (page.service.count) leave.open()
            else page.service.discard()
        }

        ExtraText {
            visible: page.info.loading
            text: qsTr("Loading settings…")
            color: ui.muted
        }
        EntryField {
            id: query
            objectName: "pluginSettingsQuery"
            prose: true
            visible: !page.inside
            placeholderText: qsTr("Find a setting")
            onTextChanged: page.service.filter(text)
        }
        Repeater {
            id: sections
            model: page.inside ? [] : page.service.sections
            delegate: client.bigscreen ? tvSection : deskSection
        }
        Component {
            id: tvSection
            TvRow {
                required property var modelData
                objectName: "pluginSection-" + modelData.key
                text: modelData.title
                about: [modelData.edited > 0 ? qsTr("Edited") : "", modelData.note].filter(Boolean).join("  ·  ")
                verb: qsTr("Open")
                onYChanged: if (activeFocus) sheet.reveal(this)
                onClicked: page.show(modelData.key)
            }
        }
        Component {
            id: deskSection
            ItemDelegate {
                id: row
                required property var modelData
                objectName: "pluginSection-" + modelData.key
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: ui.plain(modelData.title)
                contentItem: ColumnLayout {
                    spacing: 2
                    RowLayout {
                        ExtraText { text: row.modelData.title; font.weight: Font.DemiBold }
                        Label {
                            visible: row.modelData.edited > 0
                            text: qsTr("Edited")
                            textFormat: Text.PlainText
                            color: ui.accent
                        }
                    }
                    ExtraText {
                        visible: !!text
                        text: row.modelData.note
                        color: ui.muted
                        maximumLineCount: 2
                        elide: Text.ElideRight
                    }
                }
                onClicked: page.show(modelData.key)
            }
        }
        ExtraText {
            visible: !page.inside && !page.info.loading && !!query.text && !page.service.sections.length
            text: qsTr("No settings found.")
            color: ui.muted
        }

        AdaptiveButton {
            id: back
            objectName: "pluginSettingsBack"
            visible: page.inside && !sheet.tvPage
            title: qsTr("All settings")
            glyph: "go-previous"
            onTriggered: page.show("")
        }
        ExtraText {
            visible: page.inside && !!text
            text: page.info.section.subtitle || ""
            color: ui.muted
        }
        Repeater {
            model: page.service.items
            delegate: ColumnLayout {
                id: field
                required property var modelData
                readonly property string key: modelData.key
                readonly property string type: modelData.type
                readonly property string problem: page.service.problems[key] || ""
                readonly property var tested: page.info.test.key === key ? page.info.test : ({})
                property bool removing: modelData.removing
                property bool ready: false
                function edit(value) { if (ready) page.service.edit(key, value) }
                Component.onCompleted: ready = true
                Layout.fillWidth: true
                Layout.topMargin: 6
                spacing: 4
                enabled: !page.info.saving

                ExtraText {
                    visible: !["bool", "test"].includes(field.type)
                    text: field.modelData.name
                    font.weight: Font.DemiBold
                }
                AdaptiveCheckBox {
                    objectName: "pluginSwitch-" + field.key
                    visible: field.type === "bool"
                    text: ui.plain(field.modelData.name)
                    checked: field.modelData.value === true
                    onToggled: field.edit(checked)
                }
                Choice {
                    objectName: "pluginChoice-" + field.key
                    visible: field.type === "dropdown"
                    name: field.modelData.name
                    options: field.modelData.options
                    value: String(field.modelData.value)
                    onPicked: value => field.edit(value)
                }
                Choice {
                    id: minimum
                    objectName: "pluginMinimum-" + field.key
                    visible: field.type === "minimum"
                    name: field.modelData.name
                    options: [{text: qsTr("No minimum"), value: ""}, {text: qsTr("The latest release of Matty"), value: "latest"},
                              {text: qsTr("This version or newer"), value: "version"}]
                    value: ["", "latest"].includes(field.modelData.value) ? field.modelData.value : "version"
                    onPicked: value => {
                        // A version still to be typed is no version, never no minimum.
                        field.edit(value === "version" ? line.text.trim() || " " : value)
                        if (value === "version" && !client.bigscreen) line.forceActiveFocus(Qt.TabFocusReason)
                    }
                }
                EntryField {
                    id: line
                    objectName: "pluginText-" + field.key
                    visible: ["text", "number"].includes(field.type) || (field.type === "minimum" && minimum.value === "version")
                    Accessible.name: field.modelData.name
                    text: ["bool", "dropdown", "longtext"].includes(field.type) || field.modelData.value === "latest"
                          ? "" : String(field.modelData.value).trim()
                    echoMode: field.modelData.secret ? TextInput.Password : TextInput.Normal
                    inputMethodHints: field.modelData.secret ? Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                                    : field.type === "number" ? Qt.ImhDigitsOnly : Qt.ImhNoPredictiveText
                    placeholderText: field.type === "minimum" ? "0.1.41"
                                   : !field.modelData.secret ? ui.plain(field.modelData.placeholder)
                                   : field.removing ? qsTr("Removed when you save")
                                   : field.modelData.saved ? qsTr("Saved. Type to replace it.") : qsTr("Not set")
                    onTextEdited: {
                        field.removing = false
                        field.edit(field.type === "minimum" ? text.trim() || " " : text)
                    }
                }
                AdaptiveButton {
                    objectName: "pluginForget-" + field.key
                    visible: field.modelData.saved
                    title: field.removing ? qsTr("Keep the saved one") : qsTr("Remove the saved one")
                    onTriggered: {
                        const remove = !field.removing
                        line.clear()
                        if (remove) page.service.forget(field.key)
                        else page.service.edit(field.key, "")
                        field.removing = remove
                    }
                }
                EntryArea {
                    objectName: "pluginArea-" + field.key
                    visible: field.type === "longtext"
                    Accessible.name: field.modelData.name
                    placeholderText: ui.plain(field.modelData.placeholder)
                    text: field.type === "longtext" ? field.modelData.value : ""
                    onTextChanged: if (field.type === "longtext") field.edit(text)
                }
                AdaptiveButton {
                    objectName: "pluginTest-" + field.key
                    visible: field.type === "test"
                    enabled: page.service.testable
                    title: field.tested.running ? qsTr("Testing…") : field.modelData.name
                    onTriggered: page.service.test(field.key)
                }
                ExtraText {
                    objectName: "pluginTestDone-" + field.key
                    visible: !!text
                    text: field.tested.done || ""
                    onTextChanged: page.said(this)
                }
                ExtraText {
                    objectName: "pluginTestFailed-" + field.key
                    visible: !!text
                    text: field.tested.failed || ""
                    color: Kirigami.Theme.negativeTextColor
                    onTextChanged: page.said(this)
                }
                ExtraText {
                    visible: !!text
                    text: field.problem
                    color: Kirigami.Theme.negativeTextColor
                }
                ExtraText {
                    id: help
                    property bool whole: false
                    visible: !!text
                    text: field.modelData.help
                    color: ui.muted
                    maximumLineCount: whole ? 1000 : 3
                    elide: Text.ElideRight
                }
                AdaptiveButton {
                    visible: help.truncated || help.whole
                    title: help.whole ? qsTr("Show less") : qsTr("Read more")
                    onTriggered: help.whole = !help.whole
                }
            }
        }
        ExtraText {
            readonly property var names: page.info.section.console || []
            visible: page.inside && names.length > 0
            text: qsTr("Only in the System Console: %1.").arg(names.join(", "))
            color: ui.muted
        }
    }

    ExtraSheet {
        id: warning
        objectName: "pluginSettingsWarning"
        title: qsTr("Save these settings?")
        primary: qsTr("Save anyway")
        onSubmitted: page.service.save(true)
        onClosed: if (page.info.warnings.length) page.service.dismissWarnings()
        Repeater {
            model: page.info.warnings
            delegate: ExtraText { required property string modelData; text: modelData }
        }
    }

    ExtraSheet {
        id: leave
        objectName: "pluginSettingsLeave"
        title: qsTr("Discard your edits?")
        primary: qsTr("Discard")
        onSubmitted: { page.service.discard(); close() }
        onClosed: if (page.service.count) sheet.resume(sheet.lastRow)
        ExtraText { text: qsTr("Nothing you changed here has been saved.") }
    }
}
