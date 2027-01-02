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
    readonly property real bodyWidth: tvPage ? Math.max(0, availableWidth - Math.round(14*u)) : bare ? availableWidth : Math.max(0, availableWidth - (flush ? 2*edge : Math.ceil(20 * ui.scale)))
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
    readonly property Item ahead: tvPage ? pageSubmit ?? pageTop.item?.closeButton.item ?? null : submit.visible && submit.enabled ? submit.item : crossed ? cross : dismiss.item
    // A sheet with its own remote navigation can include the footer in
    // that navigation. Other forms keep their default close/cancel button.
    property Item initialFocus: null
    // From the Tab key or a remote it has a ring. Without one, nothing looks chosen to somebody with a mouse.
    property int arrival: (bare || crossed) && !client.bigscreen ? Qt.PopupFocusReason : Qt.TabFocusReason
    property Component tvClose: null
    readonly property Item tvCloseButton: customClose.item
    // A form or a list. On a television it fills the screen, as Settings does, where a question
    // stays a card. What it does stands at the left, the rest in wide rows beside that.
    property bool page: false
    readonly property bool tvPage: page && client.bigscreen
    // For one that needs the whole width. Its button is at the top then.
    property bool wide: false
    property string glyph: ""
    // Under the title, and what stands over it in place of the server.
    property string under: ""
    property string over: client.signedIn ? ui.serverName : ""
    property string submitGlyph: "checkmark"
    // Somebody else's question. With nothing on the page to fill in, the remote starts on the way
    // out, as it does in a question that stays a card, and not on what the page does.
    property bool asks: false
    readonly property real u: ui.scale
    readonly property bool sided: tvPage && (!!primary || keepsSide) && !wide
    // It has nothing to save yet, and its rows must not move once it has.
    property bool keepsSide: false
    // More rows below the button that saves.
    property alias asides: more.data
    // Back leads from a part of the page to the rest of it, and only from there out of it.
    property string backTo: ""
    signal backed()
    readonly property real sideWidth: Math.min(270*u, width*.3)
    readonly property real pageEdge: Math.min(ui.tvSafe, ui.height*.056)
    // Where the remote was last among the rows. Right leads back there from the side.
    property Item lastRow: null
    // Rows that are made anew take it along. Says which one it was on, or null.
    property var whereabouts: () => null
    readonly property alias rows: body
    signal submitted()
    parent: Overlay.overlay
    // Plasma's dialog centers itself on half a pixel, which takes the edge off the buttons in it.
    anchors.centerIn: null
    x: Math.round(((parent?.width || 0) - width) / 2)
    y: Math.round(((parent?.height || 0) - height) / 2)
    width: tvPage ? parent?.width || 1000 : Math.min((client.bigscreen ? Math.max(600,preferred) : preferred) * ui.scale, (parent?.width || 1000) - 30)
    height: tvPage ? parent?.height || 800 : Math.min(implicitHeight, (parent?.height || 800) - 40 * ui.scale)
    font.pixelSize: Math.round((client.bigscreen ? 17 : 14) * ui.scale)
    padding: bare ? 0 : edge
    leftPadding: tvPage ? pageEdge + (sided ? sideWidth + 30*u : 0) : flush ? 0 : padding
    rightPadding: tvPage ? pageEdge : leftPadding
    topPadding: tvPage ? 18*u : padding
    bottomPadding: tvPage ? 16*u : padding
    modal: true
    focus: true
    // A press beside it while the desktop's file dialog is open only brings Matty forward.
    closePolicy: busy || tvPage && backTo ? Popup.NoAutoClose : casual && !client.bigscreen && !client.choosing
                                            ? Popup.CloseOnEscape | Popup.CloseOnPressOutside : Popup.CloseOnEscape
    // It would remember this button from the last time. A second quick OK would press it again,
    // before anybody could read what is asked now.
    onAboutToShow: {
        submit.focus = false
        lastRow = null
    }
    // Opens again where it was, after a question about leaving it.
    property Item resumed: null
    function resume(row) {
        resumed = row
        open()
    }
    onOpened: {
        view.contentItem.contentY = 0
        if (tvPage) {
            // It has just given the focus to what had it last, maybe a while ago.
            lastRow = resumed
            resumed = null
            toPage()
        } else if (initialFocus?.visible && initialFocus.enabled) {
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
            const bottom = y + item.height + (tvPage ? 14*u : 6)
            // On a television with the words over it, and the first one with all that is above it.
            const over = tvPage ? 44*u : 6
            if (tvPage && bottom <= view.height && item === arrows.controls(body)[0]) view.contentItem.contentY = 0
            else if (y < top + (tvPage ? over : 0)) view.contentItem.contentY = Math.max(0, y - over)
            else if (bottom > top + view.height)
                view.contentItem.contentY = Math.min(Math.max(0, view.contentHeight - view.height), bottom - view.height)
            return
        }
    }
    // What the controls leave over: the arrows, OK for what does not take it itself, and OK in a
    // field, which goes on to what is below.
    function takeKey(event) {
        if (!tvPage) return event.accepted = false
        if (backTo && !busy && [Qt.Key_Escape, Qt.Key_Back].includes(event.key)) {
            event.accepted = true
            if (!event.isAutoRepeat) backed()
            return
        }
        const done = [Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select].includes(event.key), at = ui.activeFocusItem
        if (!done && ![Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right].includes(event.key)) return event.accepted = false
        event.accepted = true
        // A field that sent the form with this key has closed it, and what has the focus now is
        // on the page below.
        if (!opened || !activeFocus) return
        if (!done) tvStep(event.key)
        else if (event.isAutoRepeat) return
        else if (at?.cursorPosition !== undefined) tvStep(Qt.Key_Down)
        else if (at?.click) at.click()
    }
    // Where the remote goes when this opens, and when what had the focus is gone.
    function toPage() {
        if (!tvPage || !opened || !activeFocus) return
        const all = arrows.controls(body)
        // What was there can be hidden or disabled by now. Then to what is nearest.
        if (lastRow && !all.includes(lastRow)) lastRow = holds(body, lastRow) ? arrows.level(lastRow) : null
        // A field would bring Plasma's keyboard along, unless the number keys write in it. Without
        // them the remote starts on the button that opens Matty's.
        const first = item => !item?.visible || !item.enabled || !holds(body, item) ? null :
                              item.cursorPosition === undefined || ui.remoteDigits ? item :
                              item.keyboardButton?.visible ? item.keyboardButton : null
        const to = (lastRow && all.includes(lastRow) ? lastRow : null) ?? whereabouts() ?? first(initialFocus) ?? first(all[0]) ??
                   (!(asks && !all.length) && pageSubmit?.enabled ? pageSubmit : null) ?? pageTop.item?.closeButton.item
        to?.forceActiveFocus(Qt.TabFocusReason)
        if (to) reveal(to)
    }
    function holds(area, item) {
        while (item && item !== area) item = item.parent
        return !!item
    }
    // The arrow keys of a remote, by where things are on the page. Main.qml asks for it.
    function tvStep(key) {
        if (!tvPage || !opened) return false
        const at = ui.activeFocusItem?.host ?? ui.activeFocusItem, flick = view.contentItem
        const close = pageTop.item?.closeButton.item ?? null, save = pageSubmit?.enabled ? pageSubmit : null
        const first = wide ? null : arrows.controls(side)[0] ?? null
        const go = item => { item?.forceActiveFocus(Qt.TabFocusReason); return true }
        const all = arrows.controls(body), last = Math.max(0, flick.contentHeight - flick.height)
        const inside = lastRow && all.includes(lastRow) ? lastRow : all[0]
        // Words without anything to select go by a part of the screen at a time.
        const down = key === Qt.Key_Down, leap = flick.height*.7
        const turn = () => {
            flick.contentY = Math.max(0, Math.min(last, flick.contentY + (down ? leap : -leap)))
            return true
        }
        if (!all.length && (down ? flick.contentY < last - 1 : key === Qt.Key_Up && flick.contentY > 1) &&
            !(holds(side, at) && arrows.controls(side)[arrows.controls(side).indexOf(at) + (down ? 1 : -1)])) return turn()
        if (holds(pageTop.item, at)) {
            const row = [save && wide ? save : null, close].filter(Boolean), i = row.indexOf(at)
            if (key === Qt.Key_Down) return go(inside ?? first)
            if (key === Qt.Key_Left) return go(row[i - 1] ?? (wide ? null : first ?? inside))
            if (key === Qt.Key_Right) return go(row[i + 1])
            return true
        }
        if (holds(side, at)) {
            const column = arrows.controls(side), i = column.indexOf(at)
            if (key === Qt.Key_Up) return go(column[i - 1] ?? close)
            return go(key === Qt.Key_Down ? column[i + 1] : key === Qt.Key_Right ? inside : null)
        }
        if (!holds(body, at)) { toPage(); return true }
        const next = arrows.neighbour(at, key)
        if (key === Qt.Key_Left || key === Qt.Key_Right) return go(next ?? (key === Qt.Key_Left ? first : null))
        const y = next ? next.mapToItem(body, 0, 0).y - flick.contentY : 0
        if (down ? next ? y > flick.height + leap : flick.contentY < last - 1 : next ? y + next.height < -leap : flick.contentY > 1) return turn()
        // A page of full width saves at the top, and both ends of it lead there.
        return go(next ?? (wide ? save ?? (down ? null : close) : down ? first : close))
    }
    FormKeys { id: arrows; area: body; enclosed: true }
    // What the server answers takes its place from the page, and not from the row that has the focus.
    Connections {
        target: sheet.tvPage && sheet.opened ? view : null
        function onHeightChanged() { Qt.callLater(() => sheet.reveal(ui.activeFocusItem)) }
    }
    // What has the focus can go while something is saved or read.
    onBusyChanged: if (tvPage && opened && !busy) Qt.callLater(focusAgain)
    function focusAgain() {
        const at = ui.activeFocusItem
        if (opened && activeFocus && !busy &&
            (!(at?.activeFocusOnTab || at?.host) || !at.visible || !at.enabled || holds(at, body))) toPage()
    }
    // Something can take itself away with the press that it is there for. Hidden, it keeps the focus.
    Connections {
        target: sheet.tvPage && sheet.opened ? ui.activeFocusItem : null
        function onVisibleChanged() { Qt.callLater(sheet.focusAgain) }
        function onEnabledChanged() { Qt.callLater(sheet.focusAgain) }
    }
    Binding { target: sheet; property: "margins"; value: 0; when: sheet.tvPage }
    Binding { target: sheet; property: "enter"; value: null; when: sheet.tvPage }
    // A question as well: the page below can close while it fades, and then nothing has the focus.
    Binding { target: sheet; property: "exit"; value: null; when: client.bigscreen }
    background: Rectangle {
        color: ui.bg
        border.color: ui.line
        border.width: sheet.tvPage ? 0 : 1
        radius: sheet.tvPage ? 0 : (sheet.bare ? 16 : 12) * ui.scale
        topLeftRadius: sheet.squareTop ? 0 : radius
        topRightRadius: topLeftRadius
    }
    header: ColumnLayout {
        visible: !sheet.bare
        spacing: 0
        Loader {
            id: pageTop
            active: sheet.tvPage
            visible: active
            Layout.fillWidth: true
            Layout.leftMargin: sheet.pageEdge
            Layout.rightMargin: sheet.pageEdge
            Layout.topMargin: sheet.pageEdge
            sourceComponent: PageTop {
                function tvStep(key) { return sheet.tvStep(key) }
                Keys.onPressed: event => sheet.takeKey(event)
                title: sheet.title
                over: sheet.over
                about: sheet.under
                glyph: sheet.glyph
                busy: sheet.busy
                leave: sheet.primary ? qsTr("Cancel") : qsTr("Close")
                onDismissed: sheet.reject()
                // Why there is nothing to save yet. Its place is not taken from the page.
                ExtraText {
                    objectName: "pageNote"
                    visible: sheet.wide && !!text
                    Layout.fillWidth: false
                    Layout.maximumWidth: Math.round(sheet.width*.36)
                    Layout.rightMargin: 6*sheet.u
                    text: sheet.hint
                    color: ui.muted
                    horizontalAlignment: Text.AlignRight
                }
                TvRow {
                    id: topSubmit
                    objectName: "pageSubmit"
                    visible: sheet.wide && !!sheet.primary
                    Layout.fillWidth: false
                    Layout.preferredWidth: implicitContentWidth + leftPadding + rightPadding
                    enabled: !sheet.busy && sheet.canSubmit
                    leading: true
                    glyph: sheet.submitGlyph
                    text: sheet.primary
                    onClicked: sheet.submitted()
                }
                readonly property Item submitButton: topSubmit
            }
        }
        RowLayout {
            visible: !sheet.tvPage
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
    }
    // What the page does, at its left.
    ColumnLayout {
        id: side
        parent: view.parent
        visible: sheet.sided
        x: sheet.pageEdge
        y: view.y
        width: sheet.sideWidth
        height: view.height
        spacing: 14*sheet.u
        function tvStep(key) { return sheet.tvStep(key) }
        Keys.onPressed: event => sheet.takeKey(event)
        Loader {
            id: sideSubmit
            active: sheet.sided && !!sheet.primary
            visible: active
            Layout.fillWidth: true
            sourceComponent: TvRow {
                objectName: "pageSubmit"
                enabled: !sheet.busy && sheet.canSubmit
                leading: true
                glyph: sheet.submitGlyph
                text: sheet.primary
                Accessible.description: sheet.hint
                onClicked: sheet.submitted()
            }
        }
        ColumnLayout {
            id: more
            visible: children.length > 0
            spacing: 8*sheet.u
        }
        ExtraText {
            objectName: "pageHint"
            visible: !!text
            text: sheet.sided ? sheet.hint : ""
            color: ui.muted
            font.pixelSize: Math.round(15*sheet.u)
        }
        Item { Layout.fillHeight: true }
    }
    readonly property Item pageSubmit: !tvPage || !primary ? null : wide ? pageTop.item?.submitButton ?? null : sideSubmit.item
    contentItem: ScrollView {
        id: view
        function tvStep(key) { return sheet.tvStep(key) }
        Keys.onPressed: event => sheet.takeKey(event)
        clip: true
        contentWidth: availableWidth
        Binding on rightPadding { value: 0; when: sheet.flush || sheet.tvPage }
        contentHeight: body.implicitHeight
        implicitHeight: body.implicitHeight
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: !narrowBar && contentHeight > availableHeight + 1
                                     ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff

        // Keep the indicator of a television outside the scrolling content and focus chain.
        readonly property bool narrowBar: customClose.active || sheet.tvPage || sheet.flush && client.bigscreen
        SlimBar {
            parent: view
            flick: view.contentItem
            visible: view.narrowBar && view.contentHeight > view.availableHeight + 1
            anchors.right: parent.right
            anchors.rightMargin: sheet.bare ? Math.round(6 * ui.scale) : 0
            y: sheet.bare ? Math.round(18 * ui.scale) : 0
            height: parent.height - y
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
            x: sheet.flush && !sheet.bare && !sheet.tvPage ? sheet.edge : 0
            width: sheet.bodyWidth
        }
        // Keep the keyboard and remote focus inside the visible part of a long form.
        Connections {
            target: sheet.parent?.Window.window ?? null
            function onActiveFocusItemChanged() {
                if (!target) return
                const at = target.activeFocusItem
                sheet.reveal(at)
                if (!sheet.tvPage || !at) return
                if ((at.activeFocusOnTab || at.arrows) && sheet.holds(body, at)) sheet.lastRow = at
                // What had it is disabled, and the focus is on the page as a whole now.
                else if (sheet.opened && sheet.holds(at, body)) Qt.callLater(sheet.focusAgain)
            }
        }
    }
    footer: ColumnLayout {
        spacing: 8
        // A refusal is beside what it is about, and not at the other end of the screen.
        Rectangle {
            objectName: "pageProblem"
            readonly property color danger: ui.dark ? "#ff96ac" : "#b82448"
            visible: sheet.tvPage && !!sheet.error
            Layout.fillWidth: true
            Layout.leftMargin: sheet.leftPadding
            Layout.rightMargin: sheet.rightPadding
            Layout.bottomMargin: 8*sheet.u
            implicitHeight: reason.implicitHeight + 20*sheet.u
            radius: 11*sheet.u
            color: Qt.alpha(danger, .14)
            border.color: Qt.alpha(danger, .5)
            ExtraText {
                id: reason
                objectName: "pageReason"
                anchors { left: parent.left; right: parent.right; margins: 16*sheet.u; verticalCenter: parent.verticalCenter }
                text: sheet.error
                color: parent.danger
                maximumLineCount: 3
                elide: Text.ElideRight
            }
        }
        ExtraText {
            objectName: "pageNote"
            visible: sheet.tvPage && !sheet.sided && !sheet.wide && !!text
            Layout.leftMargin: sheet.leftPadding
            Layout.rightMargin: sheet.rightPadding
            Layout.bottomMargin: 8*sheet.u
            text: sheet.hint
            color: ui.muted
        }
        Loader {
            active: sheet.tvPage
            visible: active
            Layout.fillWidth: true
            Layout.leftMargin: sheet.pageEdge
            Layout.rightMargin: sheet.pageEdge
            Layout.bottomMargin: sheet.pageEdge
            sourceComponent: PageFoot { leave: sheet.busy ? "" : sheet.backTo || (sheet.primary ? qsTr("Cancel") : qsTr("Close")) }
        }
        ExtraText {
            objectName: "sheetNote"
            visible: !sheet.tvPage && !!text
            Layout.leftMargin: sheet.edge
            Layout.rightMargin: sheet.edge
            Layout.topMargin: sheet.bare ? 8 : 0
            Layout.bottomMargin: buttons.visible ? 0 : sheet.edge
            text: sheet.error || (sheet.roomy && !sheet.crossed ? "" : sheet.hint)
            color: sheet.error ? Kirigami.Theme.negativeTextColor : ui.muted
        }
        RowLayout {
            id: buttons
            visible: !sheet.tvPage && (!sheet.bare && !sheet.crossed || customClose.active || sheet.busy)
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
