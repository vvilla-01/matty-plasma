import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

C.Dialog {
    id: picker
    objectName: "voiceOutputPicker"
    property Item origin
    property var controller: mumble
    property var call: mumble
    onCallChanged: if (visible) close()
    readonly property real unit: ui.scale
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    popupType: C.Popup.Item
    width: Math.min(540*unit,ui.width-36)
    height: Math.min(ui.height-36, (158+Math.max(1,list.count)*(client.bigscreen ? 60 : 48))*unit)
    padding: 18*unit
    modal: true
    focus: true
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    title: qsTr("Voice output")
    background: Rectangle { radius: 15*picker.unit; color: ui.bg; border.color: ui.line }
    header: C.Label {
        textFormat: Text.PlainText
        padding: picker.padding
        text: picker.title
        font.pixelSize: Math.round((client.bigscreen ? 22 : 18)*picker.unit)
        font.weight: Font.DemiBold
        color: ui.fg
    }
    function chooseFrom(button) {
        origin=button
        open()
    }
    function selectCurrent() {
        if (!visible || !list.count) return
        list.currentIndex=Math.max(0,list.model.findIndex(d=>d.key===controller.selectedOutput))
        list.positionViewAtIndex(list.currentIndex,ListView.Contain)
    }
    onOpened: {
        selectCurrent()
        list.forceActiveFocus(Qt.TabFocusReason)
    }
    onClosed: {
        if (origin?.visible && origin.enabled) origin.forceActiveFocus(Qt.TabFocusReason)
        origin=null
    }
    Connections {
        target: picker.call
        function onChanged() { if (picker.visible && !picker.call.connected) picker.close() }
    }
    contentItem: ColumnLayout {
        spacing: 9*picker.unit
        ListView {
            id: list
            readonly property bool nativeKeys: true
            objectName: "voiceOutputs"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            highlightMoveDuration: 0
            model: picker.controller.outputOptions
            onModelChanged: if (picker.visible) Qt.callLater(picker.selectCurrent)
            spacing: Math.round(4*picker.unit)
            C.ScrollBar.vertical: C.ScrollBar {}
            WheelScroll { view: list }
            Keys.onPressed: event=>{
                if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key)) currentItem?.click()
                else if (event.key===Qt.Key_Down && currentIndex===count-1) back.forceActiveFocus(Qt.TabFocusReason)
                else return
                event.accepted=true
            }
            delegate: C.ItemDelegate {
                id: choice
                required property var modelData
                readonly property bool nativeKeys: true
                objectName: "voiceOutputChoice"
                readonly property bool chosen: modelData.key===picker.controller.selectedOutput
                readonly property bool lit: ListView.isCurrentItem && list.activeFocus
                readonly property color ink: lit ? ui.dark ? "#07182a" : "white" : ui.fg
                width: list.width
                height: (client.bigscreen ? 56 : 44)*picker.unit
                text: modelData.key ? ui.plain(modelData.name) : modelData.name ?
                    qsTr("System default · %1").arg(ui.plain(modelData.name)) : qsTr("System default · No output")
                Accessible.name: text
                Accessible.checked: chosen
                onClicked: {
                    picker.controller.chooseOutput(modelData.key)
                    picker.close()
                }
                background: Rectangle {
                    radius: 8*picker.unit
                    color: choice.lit ? ui.accent : choice.hovered ? ui.tint : ui.panel
                    border.color: choice.lit ? ui.fg : choice.chosen ? ui.accent : ui.line
                    border.width: Math.ceil(picker.unit)
                }
                contentItem: RowLayout {
                    spacing: 10*picker.unit
                    K.Icon {
                        source: choice.chosen ? "dialog-ok-apply" : "audio-volume-high"
                        isMask: true
                        color: choice.ink
                        implicitWidth: 22*picker.unit
                        implicitHeight: implicitWidth
                    }
                    C.Label {
                        text: choice.text
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        color: choice.ink
                        font.pixelSize: Math.round((client.bigscreen ? 17 : 14)*picker.unit)
                        font.weight: choice.lit || choice.chosen ? Font.DemiBold : Font.Normal
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            ExtraText { text: qsTr("Applies to this call only.") }
            PanelButton {
                id: back
                text: qsTr("Back")
                Keys.onUpPressed: list.forceActiveFocus(Qt.TabFocusReason)
                Keys.onPressed: event=>{
                    if (event.key===Qt.Key_Select) {
                        click()
                        event.accepted=true
                    }
                }
                onClicked: picker.close()
            }
        }
    }
}
