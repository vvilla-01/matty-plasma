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
    readonly property real bodyWidth: bare ? availableWidth : Math.max(0, availableWidth - (flush ? 2*edge : Math.ceil(20 * ui.scale)))
    // No title bar, the content from edge to edge, and on the desktop no
    // button at the foot: the sheet brings a way to close of its own there.
    property bool bare: false
    // Rows with a face of their own end where the buttons at the foot do, and
    // the scroll bar is in the margin beside them.
    property bool flush: false
    readonly property real edge: 18 * ui.scale
    // Nothing to send and nothing to cancel. In a window its way out is beside the title.
    readonly property bool crossed: !bare && !primary && !client.bigscreen
    // Nothing is written or shown only once here, so a click beside it may close it.
    property bool casual: bare
    readonly property Flickable flick: view.contentItem as Flickable
    property bool squareTop: false
    property string primary: ""
    property bool busy: false
    property bool canSubmit: true
    property string error: ""
    // Why it can't be submitted yet. Beside the buttons where there is room, so that nothing moves.
    property string hint: ""
    property bool roomy: !client.bigscreen
    // The button that submits is filled on the desktop as well.
    property bool filled: false
    // Where a remote or the arrow keys come from to the buttons, and go back to. Past the buttons is nothing.
    property Item above: null
    // The button that they come to: the way on, or the way out while there is none.
    readonly property Item ahead: submit.visible && submit.enabled ? submit.item : crossed ? cross : dismiss.item
    // A sheet with its own remote navigation can include the footer in
    // that navigation. Other forms keep their default close/cancel button.
    property Item initialFocus: null
    // From the Tab key or a remote it has a ring. Without one, nothing looks chosen to somebody with a mouse.
    property int arrival: (bare || crossed) && !client.bigscreen ? Qt.PopupFocusReason : Qt.TabFocusReason
    property Component tvClose: null
    readonly property Item tvCloseButton: customClose.item
    signal submitted()
    parent: Overlay.overlay
    // Plasma's dialog centers itself on half a pixel, which takes the edge off the buttons in it.
    anchors.centerIn: null
    x: Math.round(((parent?.width || 0) - width) / 2)
    y: Math.round(((parent?.height || 0) - height) / 2)
    width: Math.min((client.bigscreen ? Math.max(600,preferred) : preferred) * ui.scale, (parent?.width || 1000) - 30)
    height: Math.min(implicitHeight, (parent?.height || 800) - 40 * ui.scale)
    font.pixelSize: Math.round((client.bigscreen ? 17 : 14) * ui.scale)
    padding: bare ? 0 : edge
    leftPadding: flush ? 0 : padding
    rightPadding: leftPadding
    modal: true
    focus: true
    // A press beside it while the desktop's file dialog is open only brings Matty forward.
    closePolicy: busy ? Popup.NoAutoClose : casual && !client.bigscreen && !client.choosing
                                            ? Popup.CloseOnEscape | Popup.CloseOnPressOutside : Popup.CloseOnEscape
    // It would remember this button from the last time. A second quick OK would press it again,
    // before anybody could read what is asked now.
    onAboutToShow: submit.focus = false
    onOpened: {
        view.contentItem.contentY = 0
        if (initialFocus?.visible && initialFocus.enabled) {
            initialFocus.forceActiveFocus(arrival)
            // It can have had the focus again before this, and then nothing would bring it into view.
            reveal(initialFocus)
        } else if (customClose.item) customClose.item.forceActiveFocus(Qt.TabFocusReason)
        else if (crossed) cross.forceActiveFocus(arrival)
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
    header: RowLayout {
        visible: !sheet.bare
        spacing: 0
        Label {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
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
        SheetCross { id: cross; objectName: "sheetCross"; visible: sheet.crossed; enabled: !sheet.busy; onClicked: sheet.reject() }
    }
    contentItem: ScrollView {
        id: view
        clip: true
        contentWidth: availableWidth
        Binding on rightPadding { value: 0; when: sheet.flush }
        contentHeight: body.implicitHeight
        implicitHeight: body.implicitHeight
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: !narrowBar && contentHeight > availableHeight + 1
                                     ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff

        // Keep the indicator of a television outside the scrolling content and focus chain.
        readonly property bool narrowBar: customClose.active || sheet.flush && client.bigscreen
        Rectangle {
            parent: view
            visible: view.narrowBar && view.contentHeight > view.availableHeight + 1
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
            x: sheet.flush && !sheet.bare ? sheet.edge : 0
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
            text: sheet.error || (sheet.roomy && !sheet.crossed ? "" : sheet.hint)
            color: sheet.error ? Kirigami.Theme.negativeTextColor : ui.muted
        }
        RowLayout {
            id: buttons
            visible: !sheet.bare && !sheet.crossed || customClose.active || sheet.busy
            Layout.fillWidth: true
            Layout.leftMargin: sheet.edge
            Layout.rightMargin: sheet.edge
            Layout.topMargin: sheet.bare ? Math.round(10 * ui.scale) : 0
            Layout.bottomMargin: sheet.bare ? Math.round(14 * ui.scale) : sheet.edge
            // The arrow keys of a keyboard. A remote's come to the buttons themselves.
            Keys.onPressed: event => {
                const to = event.key === Qt.Key_Up ? dismiss.tvUp : event.key === Qt.Key_Left ? dismiss.item :
                           event.key === Qt.Key_Right ? sheet.ahead : null
                if (!sheet.above || !to) return
                to.forceActiveFocus(Qt.TabFocusReason)
                event.accepted = true
            }
            BusyIndicator {
                visible: running
                running: sheet.busy
                Layout.preferredHeight: 24
                Layout.preferredWidth: 24
            }
            ExtraText {
                objectName: "sheetHint"
                visible: !customClose.active
                text: sheet.roomy && !sheet.crossed ? sheet.hint : ""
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
                objectName: sheet.filled ? "sheetDismiss" : ""
                visible: !customClose.active && !sheet.crossed
                Layout.fillWidth: !sheet.roomy
                title: sheet.primary ? qsTr("Cancel") : qsTr("Close")
                tvUp: sheet.above?.visible ? sheet.above : null
                tvDown: sheet.above ? item : null
                tvLeft: tvDown
                tvRight: submit.visible && submit.enabled ? submit.item : tvDown
                enabled: !sheet.busy
                onTriggered: sheet.reject()
            }
            AdaptiveButton {
                id: submit
                objectName: sheet.filled ? "sheetSubmit" : ""
                filled: sheet.filled
                tvLeft: dismiss.item
                tvUp: dismiss.tvUp
                tvDown: sheet.above ? item : null
                tvRight: tvDown
                Layout.fillWidth: !sheet.roomy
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
