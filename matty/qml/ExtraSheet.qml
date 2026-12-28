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
    readonly property real bodyWidth: Math.max(0, availableWidth - Math.ceil(20 * ui.scale))
    property string primary: ""
    property bool busy: false
    property bool canSubmit: true
    property string error: ""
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
    padding: 18 * ui.scale
    modal: true
    focus: true
    closePolicy: busy ? Popup.NoAutoClose : Popup.CloseOnEscape
    onOpened: {
        view.contentItem.contentY = 0
        if (initialFocus?.visible && initialFocus.enabled) initialFocus.forceActiveFocus(Qt.TabFocusReason)
        else if (customClose.item) customClose.item.forceActiveFocus(Qt.TabFocusReason)
        else dismiss.takeFocus()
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
        radius: 12 * ui.scale
    }
    header: Label {
        color: ui.fg
        text: sheet.title
        textFormat: Text.PlainText
        font.pixelSize: Math.round((client.bigscreen ? 24 : 19) * ui.scale)
        font.weight: Font.DemiBold
        elide: Text.ElideRight
        topPadding: sheet.padding
        leftPadding: sheet.padding
        rightPadding: sheet.padding
    }
    contentItem: ScrollView {
        id: view
        clip: true
        contentWidth: availableWidth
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
            height: parent.height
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
            visible: sheet.error !== ""
            Layout.leftMargin: sheet.padding
            Layout.rightMargin: sheet.padding
            text: sheet.error
            color: Kirigami.Theme.negativeTextColor
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: sheet.padding
            Layout.rightMargin: sheet.padding
            Layout.bottomMargin: sheet.padding
            BusyIndicator {
                visible: running
                running: sheet.busy
                Layout.preferredHeight: 24
                Layout.preferredWidth: 24
            }
            Item { Layout.fillWidth: true; visible: !customClose.active }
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
                onTriggered: sheet.submitted()
            }
        }
    }
}
