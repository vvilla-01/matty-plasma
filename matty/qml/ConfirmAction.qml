import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// Keep destructive and external actions away from the initial OK press.
C.Dialog {
    id: prompt
    required property string action
    required property string message
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min((tv ? 532 : 460)*u,ui.width-44)
    padding: tv ? 25*u : 18
    modal: true
    focus: true
    closePolicy: C.Popup.CloseOnEscape
    enter: Transition {}
    exit: Transition {}
    standardButtons: tv ? C.Dialog.NoButton : C.Dialog.Cancel | C.Dialog.Ok
    onOpened: {
        if (tv) cancel.takeFocus()
        else {
            standardButton(C.Dialog.Ok).text=action
            standardButton(C.Dialog.Cancel).forceActiveFocus(Qt.TabFocusReason)
        }
    }
    background: Rectangle {
        color: prompt.tv ? ui.panel : prompt.palette.window
        radius: (prompt.tv ? 20 : 8)*prompt.u
        border.color: prompt.tv ? ui.line : prompt.palette.mid
    }
    header: C.Label {
        text: prompt.title
        textFormat: Text.PlainText
        color: prompt.tv ? ui.fg : prompt.palette.windowText
        font.pixelSize: Math.round((prompt.tv ? 24 : 18)*prompt.u)
        font.weight: Font.DemiBold
        wrapMode: Text.Wrap
        leftPadding: prompt.padding; rightPadding: leftPadding; topPadding: leftPadding
    }
    contentItem: ColumnLayout {
        spacing: 20*prompt.u
        C.Label {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: prompt.message
            textFormat: Text.PlainText
            color: prompt.tv ? ui.fg : prompt.palette.windowText
            font.pixelSize: Math.round((prompt.tv ? 17 : 14)*prompt.u)
            wrapMode: Text.WrapAnywhere
            maximumLineCount: 6
            elide: Text.ElideRight
        }
        RowLayout {
            visible: prompt.tv
            Layout.fillWidth: true
            spacing: 12*prompt.u
            uniformCellSizes: true
            AdaptiveButton {
                id: cancel
                objectName: "cancel"+prompt.objectName
                Layout.fillWidth: true
                title: qsTr("Cancel")
                tvRight: proceed.item
                tvLeft: cancel.item
                onTriggered: prompt.reject()
            }
            AdaptiveButton {
                id: proceed
                objectName: "accept"+prompt.objectName
                Layout.fillWidth: true
                title: prompt.action
                tvLeft: cancel.item
                tvRight: proceed.item
                onTriggered: prompt.accept()
            }
        }
    }
}
