pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ExtraSheet {
    id: modal
    property var form: ({})
    title: form.title || qsTr("Integration")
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
            CheckBox {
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
                Layout.fillWidth: true
                Layout.minimumWidth: 0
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
                    }
                    checked: field.initial === modelData.value
                    ButtonGroup.group: choice
                    Layout.fillWidth: true
                }
            }
            TextField {
                id: line
                Layout.fillWidth: true
                visible: !["textarea", "radio", "bool", "select"].includes(field.type)
                Accessible.name: field.name
                echoMode: field.modelData.subtype === "password" ? TextInput.Password : TextInput.Normal
                placeholderText: ui.plain(field.modelData.placeholder || "")
                maximumLength: field.modelData.max_length > 0 ? field.modelData.max_length : 32767
                text: field.initial
            }
            TextArea {
                Kirigami.SpellCheck.enabled: false
                id: area
                Layout.fillWidth: true
                Layout.minimumHeight: 80
                visible: field.type === "textarea"
                Accessible.name: field.name
                placeholderText: ui.plain(field.modelData.placeholder || "")
                text: field.initial
                wrapMode: TextEdit.Wrap
                textFormat: TextEdit.PlainText
            }
            ExtraText {
                visible: !!text
                text: field.problem || field.help
                color: field.problem ? Kirigami.Theme.negativeTextColor : ui.muted
            }
        }
    }
}
