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
    page: true
    glyph: "preferences-desktop-theme"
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
        // A remote has the colors to choose from first, and the code of one beside them.
        RowLayout {
            Layout.fillWidth: true
            spacing: Math.round((sheet.tvPage ? 10 : 7) * ui.scale)
            Flow {
                visible: sheet.tvPage
                Layout.preferredWidth: Math.round(6 * 52 * ui.scale)
                spacing: Math.round(8 * ui.scale)
                Repeater { model: sheet.tvPage ? choice.swatches : []; delegate: swatchButton }
            }
            Rectangle {
                implicitWidth: sheet.tvPage ? Math.round(32 * ui.scale) : input.height
                implicitHeight: implicitWidth
                radius: sheet.tvPage ? width / 2 : 7 * ui.scale
                opacity: sheet.tvPage && !input.text ? 0 : 1
                color: input.text && input.acceptableInput ? input.text : "transparent"
                border.color: ui.line
            }
            EntryField {
                id: input
                Accessible.name: choice.label
                placeholderText: "#rrggbb"
                maximumLength: 7
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                validator: RegularExpressionValidator { regularExpression: /#[0-9a-fA-F]{6}/ }
            }
            PanelButton {
                mediaAction: true; slim: true
                text: qsTr("Clear")
                enabled: !!input.text
                onClicked: input.clear()
            }
        }
        Flow {
            visible: !sheet.tvPage
            Layout.fillWidth: true
            spacing: Math.round(6 * ui.scale)
            Repeater { model: sheet.tvPage ? [] : choice.swatches; delegate: swatchButton }
        }
        Component {
            id: swatchButton
            AbstractButton {
                id: swatch
                required property string modelData
                readonly property bool chosen: input.text.toLowerCase() === modelData
                implicitWidth: Math.round((client.bigscreen ? 44 : 28) * ui.scale)
                implicitHeight: implicitWidth
                Accessible.name: qsTr("Color %1").arg(modelData)
                onClicked: input.text = modelData
                background: Rectangle {
                    radius: width / 2
                    color: swatch.modelData
                    border.width: swatch.activeFocus ? Math.round(3 * ui.scale) : 1
                    border.color: swatch.activeFocus ? client.bigscreen ? ui.fg : ui.accent : ui.line
                    Rectangle {
                        visible: client.bigscreen && swatch.activeFocus
                        anchors { fill: parent; margins: parent.border.width }
                        radius: width / 2
                        color: "transparent"
                        border { width: parent.border.width; color: ui.accent }
                    }
                }
                contentItem: Item {
                    MediaGlyph {
                        anchors.centerIn: parent
                        visible: client.bigscreen && swatch.chosen
                        width: Math.round(20 * ui.scale)
                        height: width
                        glyph: "checkmark"
                        ink: ui.onDark(swatch.modelData) ? "white" : "#111723"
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
        PanelButton {
            mediaAction: true; slim: true
            objectName: "lookChoosePicture"
            text: sheet.look.picture ? qsTr("Change picture") : qsTr("Add picture behind name")
            enabled: !sheet.busy
            onClicked: sheet.pictureRequested()
        }
        PanelButton {
            mediaAction: true; slim: true
            visible: !!sheet.look.picture && !!sheet.look.animated
            text: qsTr("Adjust picture")
            enabled: !sheet.busy
            onClicked: plugin.rowEditor.adjust()
        }
        PanelButton {
            mediaAction: true; slim: true
            objectName: "lookRemovePicture"
            visible: !!sheet.look.picture
            text: qsTr("Remove picture")
            enabled: !sheet.busy
            onClicked: plugin.clearLookPicture()
        }
    }
}
