import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

C.Dialog {
    id: prompt
    objectName: "tvQuit"
    readonly property real u: ui.scale
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(464*u, ui.width-2*ui.tvSafe)
    padding: Math.round(25*u)
    modal: true
    focus: true
    title: qsTr("Quit Matty?")
    header: null
    footer: null
    closePolicy: C.Popup.CloseOnEscape
    // Transfer focus synchronously. An animated Popup.enter defers onOpened
    // and can swallow a quick Right press or reset the selected button.
    enter: Transition {}
    exit: Transition {}
    C.Overlay.modal: Rectangle { color: "#99040b16" }
    background: Rectangle {
        color: ui.panel
        radius: Math.round(20*prompt.u)
        border.color: ui.line
        border.width: Math.ceil(prompt.u)
    }
    onOpened: stay.takeFocus()
    onAccepted: ui.quitMatty()
    onRejected: {
        if (home.visible) Qt.callLater(home.enter)
        else if (sidebar.visible) Qt.callLater(sidebar.focusActive)
        else Qt.callLater(setup.initialFocus)
    }
    contentItem: ColumnLayout {
        id: quitBody
        transform: ViewMotion { page: quitBody }
        spacing: 20*prompt.u
        RowLayout {
            spacing: 15*prompt.u
            Image {
                Layout.preferredHeight: 52*prompt.u
                Layout.preferredWidth: Layout.preferredHeight
                source: "../matty.svg"
                sourceSize.width: Math.ceil(52*prompt.u)
            }
            ColumnLayout {
                spacing: 4*prompt.u
                C.Label {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: prompt.title
                    color: ui.fg
                    font.pixelSize: Math.round(26*prompt.u)
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                }
                C.Label {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: ui.inCall && ui.hasPlayback ? qsTr("This ends your call and stops playback.")
                          : ui.inCall ? qsTr("This ends your voice call.")
                          : ui.hasPlayback ? qsTr("This stops playback.")
                          : qsTr("Return to the TV home screen.")
                    color: ui.muted
                    font.pixelSize: Math.round(17*prompt.u)
                    wrapMode: Text.Wrap
                }
            }
        }
        RowLayout {
            spacing: 12*prompt.u
            uniformCellSizes: true
            AdaptiveButton {
                id: stay
                objectName: "tvStay"
                Layout.fillWidth: true
                title: qsTr("Cancel")
                glyph: "go-previous"
                tvLeft: item
                tvRight: quit.item
                tvUp: item
                tvDown: quit.item
                onTriggered: prompt.reject()
            }
            AdaptiveButton {
                id: quit
                objectName: "tvLeave"
                Layout.fillWidth: true
                title: qsTr("Quit")
                glyph: "application-exit"
                tvLeft: stay.item
                tvRight: item
                tvUp: stay.item
                tvDown: item
                onTriggered: prompt.accept()
            }
        }
    }
}
