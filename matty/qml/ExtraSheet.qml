import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Dialog {
    id: sheet
    default property alias elements: body.data
    property int preferred: 480
    // Keep wrapping independent of scrollbar visibility. Otherwise a taller
    // form can make its own width oscillate during Qt's layout pass.
    readonly property real bodyWidth: bare ? availableWidth : Math.max(0, availableWidth - (flush ? edge : Math.ceil(20 * ui.scale)))
    // No title bar, the content from edge to edge, and on the desktop no
    // button at the foot: the sheet brings a way to close of its own there.
    property bool bare: false
    // Rows with a face of their own end where the buttons at the foot do, and
    // the scroll bar is in the margin beside them.
    property bool flush: false
    readonly property real edge: 18 * ui.scale
    readonly property Flickable flick: view.contentItem as Flickable
    property bool squareTop: false
    property string primary: ""
    property bool busy: false
    property bool canSubmit: true
    property string error: ""
    // Why it can't be submitted yet. Beside the buttons where there is room, so that nothing moves.
    property string hint: ""
    // A sheet with its own remote navigation can include the footer in
    // that navigation. Other forms keep their default close/cancel button.
    property Item initialFocus: null
    property Component tvClose: null
    readonly property Item tvCloseButton: customClose.item
    signal submitted()
    parent: Overlay.overlay
    x: Math.round(((parent?.width || 0) - width) / 2)
    y: Math.round(((parent?.height || 0) - height) / 2)
    width: Math.min((client.bigscreen ? Math.max(600,preferred) : preferred) * ui.scale, (parent?.width || 1000) - 30)
    height: Math.min(implicitHeight, (parent?.height || 800) - 40 * ui.scale)
    font.pixelSize: Math.round((client.bigscreen ? 17 : 14) * ui.scale)
    padding: bare ? 0 : edge
    rightPadding: flush ? 0 : padding
    modal: true
    focus: true
    // A press beside it while the desktop's file dialog is open only brings Matty forward.
    closePolicy: busy ? Popup.NoAutoClose : bare && !client.bigscreen && !client.choosing
                                            ? Popup.CloseOnEscape | Popup.CloseOnPressOutside : Popup.CloseOnEscape
    // It would remember this button from the last time. A second quick OK would press it again,
    // before anybody could read what is asked now.
    onAboutToShow: submit.focus = false
    onOpened: {
        view.contentItem.contentY = 0
        if (initialFocus?.visible && initialFocus.enabled)
            initialFocus.forceActiveFocus(bare && !client.bigscreen ? Qt.PopupFocusReason : Qt.TabFocusReason)
        else if (customClose.item) customClose.item.forceActiveFocus(Qt.TabFocusReason)
        else if (dismiss.visible && !submit.item?.activeFocus) dismiss.takeFocus()
    }
    function reveal(item) {
        if (!visible || !item) return
        for (let p = item; p; p = p.parent) {
            if (p !== body) continue
            const y = item.mapToItem(body, 0, 0).y
            const top = view.contentItem.contentY
            const bottom = y + item.height + 6
            if (y < top) view.contentItem.contentY = Math.max(0, y - 6)
            else if (bottom > top + view.height)
                view.contentItem.contentY = Math.min(Math.max(0, view.contentHeight - view.height), bottom - view.height)
            return
        }
    }
    background: Rectangle {
        color: ui.bg
        border.color: ui.line
        radius: (sheet.bare ? 16 : 12) * ui.scale
        topLeftRadius: sheet.squareTop ? 0 : radius
        topRightRadius: topLeftRadius
    }
    header: Label {
        visible: !sheet.bare
        color: ui.fg
        text: sheet.title
        textFormat: Text.PlainText
        font.pixelSize: Math.round((client.bigscreen ? 24 : 19) * ui.scale)
        font.weight: Font.DemiBold
        elide: Text.ElideRight
        topPadding: sheet.edge
        leftPadding: sheet.edge
        rightPadding: sheet.edge
    }
    contentItem: ScrollView {
        id: view
        clip: true
        contentWidth: availableWidth
        Binding on rightPadding { value: 0; when: sheet.flush }
        contentHeight: body.implicitHeight
        implicitHeight: body.implicitHeight
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: !customClose.active && contentHeight > availableHeight + 1
                                     ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff

        // Keep the profile indicator outside the scrolling content and focus chain.
        Rectangle {
            parent: view
            visible: customClose.active && view.contentHeight > view.availableHeight + 1
            anchors.right: parent.right
            anchors.rightMargin: sheet.bare ? Math.round(6 * ui.scale) : 0
            y: sheet.bare ? Math.round(18 * ui.scale) : 0
            height: parent.height - y
            width: Math.round(4 * ui.scale)
            radius: width/2
            color: ui.line
            Rectangle {
                readonly property var area: view.contentItem.visibleArea
                width: parent.width
                height: Math.max(12*ui.scale, parent.height * (area?.heightRatio || 0))
                y: Math.min(parent.height-height, Math.max(0, parent.height * (area?.yPosition || 0)))
                radius: width/2
                color: Qt.alpha(ui.accent,.75)
            }
        }
        // The way out of a bare sheet, over whatever scrolls by under it.
        ActionIcon {
            objectName: "sheetClose"
            parent: view
            z: 2
            visible: sheet.bare && !client.bigscreen
            enabled: !sheet.busy
            anchors { top: parent.top; right: parent.right; margins: Math.round(12 * ui.scale) }
            glyph: "window-close"
            tip: qsTr("Close")
            overPicture: true
            onClicked: sheet.reject()
        }
        WheelScroll { area: view }
        ColumnLayout {
            id: body
            spacing: Math.round(10 * ui.scale)
            width: sheet.bodyWidth
        }
        // Keep the keyboard and remote focus inside the visible part of a long form.
        Connections {
            target: sheet.parent?.Window.window ?? null
            function onActiveFocusItemChanged() {
                if (target) sheet.reveal(target.activeFocusItem)
            }
        }
    }
    footer: ColumnLayout {
        spacing: 8
        ExtraText {
            objectName: "sheetNote"
            visible: !!text
            Layout.leftMargin: sheet.edge
            Layout.rightMargin: sheet.edge
            Layout.topMargin: sheet.bare ? 8 : 0
            Layout.bottomMargin: buttons.visible ? 0 : sheet.edge
            text: sheet.error || (client.bigscreen ? sheet.hint : "")
            color: sheet.error ? Kirigami.Theme.negativeTextColor : ui.muted
        }
        RowLayout {
            id: buttons
            visible: !sheet.bare || customClose.active
            Layout.fillWidth: true
            Layout.leftMargin: sheet.edge
            Layout.rightMargin: sheet.edge
            Layout.topMargin: sheet.bare ? Math.round(10 * ui.scale) : 0
            Layout.bottomMargin: sheet.bare ? Math.round(14 * ui.scale) : sheet.edge
            BusyIndicator {
                visible: running
                running: sheet.busy
                Layout.preferredHeight: 24
                Layout.preferredWidth: 24
            }
            ExtraText {
                objectName: "sheetHint"
                visible: !customClose.active
                text: client.bigscreen ? "" : sheet.hint
                color: ui.muted
            }
            Loader {
                id: customClose
                active: client.bigscreen && !!sheet.tvClose
                sourceComponent: sheet.tvClose
                Layout.fillWidth: true
                visible: active
            }
            AdaptiveButton {
                id: dismiss
                visible: !customClose.active
                Layout.fillWidth: client.bigscreen
                title: sheet.primary ? qsTr("Cancel") : qsTr("Close")
                tvRight: submit.visible && submit.enabled ? submit.item : null
                enabled: !sheet.busy
                onTriggered: sheet.reject()
            }
            AdaptiveButton {
                id: submit
                tvLeft: dismiss.item
                Layout.fillWidth: client.bigscreen
                Layout.maximumWidth: sheet.width * 0.6
                visible: !!sheet.primary
                enabled: !sheet.busy && sheet.canSubmit
                primary: true
                title: sheet.primary
                about: sheet.hint
                onTriggered: sheet.submitted()
            }
        }
    }
}
