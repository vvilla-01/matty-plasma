pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ExtraSheet {
    id: modal
    property var form: ({})
    objectName: "integrationForm"
    title: form.title || qsTr("Integration")
    page: true
    glyph: "plugins"
    // All the words in it are somebody else's. The server's name alone over them would vouch for them.
    over: ui.serverName ? qsTr("Form of an integration on %1").arg(ui.serverName) : qsTr("Form of an integration")
    asks: true
    primary: form.submit_label || qsTr("Submit")
    error: extras.state.formError || ""
    busy: !!extras.state.submitting
    onSubmitted: {
        const values = Object.create(null)
        for (let index = 0; index < fields.count; ++index) {
            const field = fields.itemAt(index)
            values[field.modelData.name] = field.value()
        }
        extras.submit(values, false)
    }
    onRejected: extras.submit({}, true)
    ExtraText {
        text: extras.render(modal.form.introduction_text || "")
        textFormat: Text.RichText
        onLinkActivated: link => client.openLink(link)
        visible: !!text
        color: ui.muted
    }
    Repeater {
        id: fields
        model: modal.form.elements || []
        delegate: ColumnLayout {
            id: field
            required property var modelData
            readonly property string name: modelData.display_name || modelData.name
            readonly property string type: modelData.type || "text"
            readonly property string initial: String(modelData.default ?? "")
            readonly property string help: modelData.help_text || ""
            readonly property string problem: extras.state.errors?.[modelData.name] || ""
            Layout.fillWidth: true
            spacing: 4
            function value() {
                if (type === "bool") return toggle.checked
                if (type === "select") return select.currentValue ?? initial
                if (type === "radio") return choice.checkedButton?.modelData.value ?? ""
                if (type === "textarea") return area.text
                return line.text
            }
            ExtraText {
                visible: field.type !== "bool"
                text: field.name + (field.modelData.optional ? qsTr(" (optional)") : "")
                font.weight: Font.DemiBold
            }
            AdaptiveCheckBox {
                id: toggle
                visible: field.type === "bool"
                checked: field.initial === "true"
                text: ui.plain(field.name)
                contentItem: ExtraText {
                    text: field.name
                    leftPadding: toggle.indicator.width + toggle.spacing
                    verticalAlignment: Text.AlignVCenter
                }
                Layout.fillWidth: true
            }
            ExtraChoice {
                id: select
                visible: field.type === "select"
                field: parent.modelData
            }
            ButtonGroup { id: choice }
            Repeater {
                model: field.type === "radio" ? (field.modelData.options || []) : []
                delegate: RadioButton {
                    id: option
                    required property var modelData
                    text: ui.plain(modelData.text)
                    contentItem: ExtraText {
                        text: option.modelData.text
                        leftPadding: option.indicator.width + option.spacing
                        verticalAlignment: Text.AlignVCenter
                        // The row on a television has words of its own.
                        opacity: client.bigscreen ? 0 : 1
                    }
                    checked: field.initial === modelData.value
                    ButtonGroup.group: choice
                    Layout.fillWidth: true
                    Layout.minimumHeight: client.bigscreen ? Math.round(50 * ui.scale) : 0
                    Binding { target: option.indicator; property: "opacity"; value: 0; when: client.bigscreen }
                    Rectangle {
                        readonly property color ink: option.activeFocus ? (ui.onDark(ui.accent) ? "white" : "#111723") : ui.fg
                        visible: client.bigscreen
                        anchors.fill: parent
                        radius: 9 * ui.scale
                        color: option.activeFocus ? ui.accent : option.checked ? Qt.tint(ui.panel, ui.tint) : ui.panel
                        border.color: option.activeFocus ? ui.fg : ui.line
                        border.width: option.activeFocus ? Math.ceil(2 * ui.scale) : 1
                        RowLayout {
                            id: choiceRow
                            anchors { fill: parent; leftMargin: 14 * ui.scale; rightMargin: 14 * ui.scale }
                            spacing: 12 * ui.scale
                            ExtraText { text: option.modelData.text; color: choiceRow.parent.ink; maximumLineCount: 2; elide: Text.ElideRight }
                            MediaGlyph {
                                visible: option.checked
                                glyph: "checkmark"
                                ink: choiceRow.parent.ink
                                Layout.preferredWidth: 22 * ui.scale
                                Layout.preferredHeight: Layout.preferredWidth
                            }
                        }
                    }
                }
            }
            EntryField {
                id: line
                prose: field.type === "text" && ["", "text"].includes(field.modelData.subtype || "")
                visible: !["textarea", "radio", "bool", "select"].includes(field.type)
                Accessible.name: field.name
                echoMode: field.modelData.subtype === "password" ? TextInput.Password : TextInput.Normal
                placeholderText: ui.plain(field.modelData.placeholder || "")
                maximumLength: field.modelData.max_length > 0 ? field.modelData.max_length : 32767
                text: field.initial
            }
            EntryArea {
                id: area
                prose: true
                visible: field.type === "textarea"
                Accessible.name: field.name
                placeholderText: ui.plain(field.modelData.placeholder || "")
                text: field.initial
            }
            ExtraText {
                visible: !!text
                text: field.problem || field.help
                color: field.problem ? Kirigami.Theme.negativeTextColor : ui.muted
            }
        }
    }
}
