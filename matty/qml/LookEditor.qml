pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Colours for the reader's own name. The server adjusts what can't be read. Before plugin 4.11.1
// it refuses a background that no text can be read on.
ExtraSheet {
    id: sheet
    objectName: "lookEditor"
    readonly property var look: { const revision = plugin.peopleRevision; return plugin.look(client.myId) }
    property var start: ({})
    property bool saving: false
    readonly property bool valid: [nameField, backgroundField, accentField].every(field => !field.text || field.acceptableInput)
    signal pictureRequested()
    title: qsTr("Your look")
    primary: qsTr("Save colors")
    busy: plugin.lookBusy
    canSubmit: valid
    error: plugin.lookError
    function edit() {
        const now = look
        nameField.text = now.name || ""
        // The row is drawn in "background". Where the server had to move it, this is what was chosen.
        backgroundField.text = now.chosenBackground || now.background || ""
        accentField.text = now.accent || ""
        saving = false
        open()
    }
    onSubmitted: {
        saving = true
        plugin.saveLook({name: nameField.text, background: backgroundField.text, accent: accentField.text})
    }
    Connections {
        target: plugin
        function onLookChanged() {
            if (!sheet.saving || plugin.lookBusy) return
            sheet.saving = false
            if (!plugin.lookError) sheet.close()
        }
    }

    component Choice: ColumnLayout {
        id: choice
        required property string label
        required property var swatches
        property alias text: input.text
        readonly property alias acceptableInput: input.acceptableInput
        Layout.fillWidth: true
        spacing: Math.round(5 * ui.scale)
        ExtraText { text: choice.label; font.weight: Font.DemiBold }
        RowLayout {
            Layout.fillWidth: true
            spacing: Math.round(7 * ui.scale)
            Rectangle {
                implicitWidth: input.height; implicitHeight: input.height
                radius: 7 * ui.scale
                color: input.text && input.acceptableInput ? input.text : "transparent"
                border.color: ui.line
            }
            TextField {
                id: input
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Accessible.name: choice.label
                placeholderText: "#rrggbb"
                maximumLength: 7
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                validator: RegularExpressionValidator { regularExpression: /#[0-9a-fA-F]{6}/ }
            }
            Button {
                text: qsTr("Clear")
                enabled: !!input.text
                onClicked: input.clear()
            }
        }
        Flow {
            Layout.fillWidth: true
            spacing: Math.round(6 * ui.scale)
            Repeater {
                model: choice.swatches
                delegate: AbstractButton {
                    id: swatch
                    required property string modelData
                    implicitWidth: Math.round((client.bigscreen ? 40 : 28) * ui.scale)
                    implicitHeight: implicitWidth
                    Accessible.name: qsTr("Color %1").arg(modelData)
                    onClicked: input.text = modelData
                    background: Rectangle {
                        radius: width / 2
                        color: swatch.modelData
                        border.width: swatch.activeFocus ? 3 : 1
                        border.color: swatch.activeFocus ? ui.accent : ui.line
                    }
                }
            }
        }
    }

    Choice {
        id: nameField
        objectName: "lookName"
        label: qsTr("Name")
        swatches: ["#94cfff","#b3a5ff","#ff9c93","#67dbc2","#f6c484","#f7a4d6"]
    }
    Choice {
        id: backgroundField
        objectName: "lookBackground"
        label: qsTr("Background behind your name")
        swatches: ["#0b2239","#2a1747","#4a1220","#0c3a31","#f3e8d2","#e2efff"]
    }
    Choice {
        id: accentField
        objectName: "lookAccent"
        label: qsTr("Profile accent")
        swatches: ["#1666c7","#7245b4","#bf3541","#007768","#925100","#ad3772"]
    }
    ExtraText {
        color: ui.muted
        text: qsTr("Everyone on this server sees your look. The server may lighten or darken a color so it can be read.")
    }
    Flow {
        Layout.fillWidth: true
        visible: plugin.lookPictures
        spacing: Math.round(8 * ui.scale)
        Button {
            objectName: "lookChoosePicture"
            text: sheet.look.picture ? qsTr("Change picture") : qsTr("Add picture behind name")
            enabled: !sheet.busy
            onClicked: sheet.pictureRequested()
        }
        Button {
            visible: !!sheet.look.picture && !!sheet.look.animated
            text: qsTr("Adjust picture")
            enabled: !sheet.busy
            onClicked: plugin.rowEditor.adjust()
        }
        Button {
            objectName: "lookRemovePicture"
            visible: !!sheet.look.picture
            text: qsTr("Remove picture")
            enabled: !sheet.busy
            onClicked: plugin.clearLookPicture()
        }
    }
}
