pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// When the reader is free: a week to press, or exact times, and under it their holidays and the time zone.
// It asks when they are free, and nowhere when they are not. work_hours.py holds what is being changed.
// On a television the week and the rest are side by side, so that all of it is on screen.
ExtraSheet {
    id: sheet
    objectName: "hoursEditor"
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property var hours: plugin.workHours
    readonly property var zone: hours.place(hours.zone)
    readonly property color onAccent: ui.accent.hslLightness > .56 ? "#09172a" : "white"
    readonly property bool elsewhere: hours.zone !== hours.here
    property real now: 0
    title: qsTr("Your free times")
    page: true
    wide: true
    glyph: "view-calendar-day"
    primary: qsTr("Save")
    preferred: tv ? 940 : 480
    flush: true
    roomy: true
    filled: true
    busy: hours.busy
    canSubmit: hours.canSave
    error: hours.problem
    hint: hours.missing
    // Where they were, when they come back from the question that a change needs.
    property Item left: null
    initialFocus: left?.visible ? left : week.first
    // Whether they go by keys, which need to show where they are. With a mouse the first part of an
    // empty week would look as if it were chosen.
    property bool keyed: true
    arrival: tv || keyed ? Qt.TabFocusReason : Qt.PopupFocusReason
    // The sheet gives the focus back to what had it last, with a reason of its own.
    onOpened: if (initialFocus?.activeFocus) initialFocus.focusReason = arrival
    function edit() {
        now = Date.now()
        left = null
        const from = ui.activeFocusItem
        // A button that has the focus back from this sheet doesn't know any more how it had it before.
        keyed = !from || from.visualFocus || !from.hovered && from.focusReason !== Qt.MouseFocusReason
        hours.show()
        if (hours.shown) open()
    }
    function dismiss() {
        if (hours.shown) hours.hide()
        for (const popup of [clock, calendar, zones, question, leave, sheet]) ui.dismissForSwitch(popup)
    }
    // A new row has the focus, and all of it is on screen until the focus is elsewhere.
    property Item fresh: null
    function begin(rows) {
        const row = rows.itemAt(rows.count - 1)
        row.first.forceActiveFocus(tv ? Qt.TabFocusReason : Qt.OtherFocusReason)
        fresh = row
    }
    Connections {
        target: ui
        enabled: sheet.visible
        function onActiveFocusItemChanged() {
            sheet.fresh = null
            for (let part = ui.activeFocusItem; part; part = part.parent)
                if (part === form) {
                    sheet.above = ui.activeFocusItem
                    if (sheet.opened) sheet.keyed = !!sheet.above.visualFocus
                }
        }
    }
    Connections {
        target: sheet.flick
        enabled: sheet.opened
        function onContentHeightChanged() { Qt.callLater(() => sheet.reveal(sheet.fresh ?? ui.activeFocusItem)) }
    }
    // A row that goes takes the focus with it.
    function keepFocus(rows, index) {
        const row = rows.itemAt(Math.min(index, rows.count - 1))
        const next = row ? row.remover.visible ? row.remover : row.first : addHoliday
        next.forceActiveFocus(Qt.TabFocusReason)
    }
    // The button is below the rows that it opens, which can be more than fit.
    function beginExact(reason) {
        flick.contentY = 0
        times.itemAt(0)?.first.forceActiveFocus(reason)
    }
    // What says that the clock is another one goes, and leads to where that is said now.
    function useHere() {
        hours.setZone(hours.here)
        changeZone.forceActiveFocus(Qt.TabFocusReason)
    }
    onSubmitted: hours.save()
    onClosed: {
        if (hours.edited) leave.open()
        else plugin.workHours.hide()
    }
    Connections {
        target: sheet.hours
        function onOpened() {
            // The sheet can be on screen before the server has answered.
            if (sheet.opened) Qt.callLater(() => week.first.forceActiveFocus(sheet.arrival))
        }
        function onClosed() { sheet.close() }
        function onChanged() { if (!sheet.hours.shown) sheet.dismiss() }
    }
    Timer { interval: 15000; repeat: true; running: sheet.visible; onTriggered: sheet.now = Date.now() }
    TimePicker {
        id: clock
        property int index
        property string edge
        function change(button, row, end) {
            index = row
            edge = end
            choose(button, sheet.hours.times[row][end])
        }
        onPicked: value => sheet.hours.setTime(index, edge, value)
    }
    DayPicker {
        id: calendar
        property int index
        stretch: true
        onPicked: (from, to) => sheet.hours.setDates(index, from, to)
    }
    ZonePicker {
        id: zones
        property int index: -1  // The holiday it is for, or the week.
        onPicked: zone => index < 0 ? sheet.hours.setZone(zone) : sheet.hours.setHolidayZone(index, zone)
    }
    ExtraSheet {
        id: question
        objectName: "hoursQuestion"
        title: qsTr("Remove your free times?")
        primary: qsTr("Remove")
        onSubmitted: {
            close()
            sheet.hours.remove()
        }
        ExtraText { text: qsTr("Your free times and holidays are deleted, and you no longer count for when everyone’s free.") }
    }
    ExtraSheet {
        id: leave
        objectName: "hoursLeave"
        title: qsTr("Discard your edits?")
        primary: qsTr("Discard")
        onSubmitted: sheet.hours.hide()
        onClosed: {
            if (!sheet.hours.shown) return
            sheet.left = sheet.above
            sheet.open()
        }
        ExtraText { text: qsTr("Nothing you changed here has been saved.") }
    }

    component Quiet: ExtraText { color: ui.muted }
    component Press: PanelButton { mediaAction: true }
    // Words to press, with nothing round them on the desktop until they are pointed at.
    component Word: Press {
        flat: true
        drawn: true
        words: ui.accent
    }
    component Pick: Press {
        drawn: true
        Accessible.role: Accessible.RadioButton
        Accessible.checkable: true
        Accessible.checked: highlighted
    }
    component Remove: ActionIcon {
        readonly property bool nativeKeys: true
        readonly property bool aside: true
        mediaAction: true
        focusPolicy: Qt.StrongFocus
        glyph: "window-close"
        ink: ui.muted
    }
    component Block: Rectangle {
        default property alias rows: inside.data
        Layout.fillWidth: true
        implicitHeight: inside.implicitHeight + 2*inside.anchors.margins
        radius: 10*sheet.u
        color: ui.panel
        border.color: ui.line
        ColumnLayout {
            id: inside
            anchors.fill: parent
            anchors.margins: (sheet.tv ? 12 : 10)*sheet.u
            spacing: 8*sheet.u
        }
    }
    // The way to the exact times, and back to the week.
    component Swap: Word {
        words: ui.muted
        text: sheet.hours.exact ? qsTr("Back to the week") : qsTr("Set exact times")
        onClicked: {
            sheet.hours.setExact(!sheet.hours.exact)
            if (sheet.hours.exact && !sheet.tv) Qt.callLater(sheet.beginExact, focusReason)
        }
    }
    // The times are on another clock than the one of this device.
    component Elsewhere: GridLayout {
        visible: sheet.elsewhere
        Layout.fillWidth: true
        columns: sheet.tv ? 1 : 2
        columnSpacing: 12*sheet.u
        rowSpacing: 6*sheet.u
        Quiet {
            objectName: "hoursElsewhere"
            text: qsTr("These are %1 times, and this device is in %2.")
                .arg(sheet.zone.name).arg(sheet.hours.place(sheet.hours.here).name)
        }
        Press {
            objectName: "hoursHere"
            Layout.fillWidth: sheet.tv
            text: qsTr("Use %1").arg(sheet.hours.place(sheet.hours.here).name)
            onClicked: sheet.useHere()
        }
    }

    BusyIndicator {
        Layout.alignment: Qt.AlignHCenter
        visible: running
        running: sheet.visible && sheet.hours.loading
    }
    GridLayout {
        id: form
        visible: !sheet.hours.loading && !!sheet.hours.zone
        enabled: !sheet.busy
        Layout.fillWidth: true
        columns: sheet.tv ? 2 : 1
        columnSpacing: 28*sheet.u
        rowSpacing: 10*sheet.u

        Quiet {
            id: ask
            Layout.columnSpan: form.columns
            text: qsTr("Pick when you’re usually free. It repeats every week.")
        }
        ColumnLayout {
            id: main
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1.9
            Layout.alignment: Qt.AlignTop
            Layout.fillHeight: false
            spacing: 10*sheet.u
            Keys.onPressed: event => mainKeys.take(event)
            FormKeys {
                id: mainKeys
                area: main
                topmost: true
                enclosed: sheet.tv
                rightward: sheet.tv ? restKeys : null
            }
            Elsewhere { visible: sheet.elsewhere && !sheet.tv }
            FreeWeek {
                id: week
                visible: !sheet.hours.exact
                Layout.fillWidth: true
                Accessible.name: ask.text
            }
            Repeater {
                id: times
                // The count, so that a change keeps the rows and the focus in them.
                model: sheet.hours.times.length
                delegate: Block {
                    id: block
                    required property int index
                    readonly property var row: sheet.hours.times[index] ?? ({days: []})
                    readonly property Item first: days.count ? days.itemAt(0) : null
                    readonly property Item remover: removeTimes
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: (sheet.tv ? 6 : 4)*sheet.u
                        Repeater {
                            id: days
                            model: sheet.hours.week
                            delegate: AbstractButton {
                                id: toggle
                                readonly property bool nativeKeys: true
                                required property var modelData
                                readonly property bool on: block.row.days.includes(modelData.day)
                                readonly property bool ringed: visualFocus || (sheet.tv && activeFocus)
                                objectName: "times" + block.index + "day" + modelData.day
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                Layout.preferredWidth: 1
                                implicitHeight: Math.round((sheet.tv ? 46 : 34)*sheet.u)
                                focusPolicy: Qt.StrongFocus
                                Accessible.role: Accessible.CheckBox
                                Accessible.name: modelData.name
                                Accessible.checkable: true
                                Accessible.checked: on
                                Keys.onReturnPressed: event => { if (!event.isAutoRepeat) click() }
                                Keys.onEnterPressed: event => { if (!event.isAutoRepeat) click() }
                                onClicked: sheet.hours.toggleDay(block.index, modelData.day)
                                background: ChoiceFace {
                                    on: toggle.on
                                    ringed: toggle.ringed
                                    pointed: toggle.hovered
                                }
                                contentItem: Label {
                                    text: toggle.modelData.short
                                    textFormat: Text.PlainText
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                    font.pixelSize: Math.round((sheet.tv ? 17 : 13)*sheet.u)
                                    font.weight: toggle.on ? Font.DemiBold : Font.Normal
                                    fontSizeMode: Text.HorizontalFit
                                    minimumPixelSize: 8
                                    color: toggle.on ? sheet.onAccent : ui.fg
                                }
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8*sheet.u
                        Press {
                            id: from
                            objectName: "times" + block.index + "from"
                            text: block.row.fromText || ""
                            Accessible.name: qsTr("Free from %1").arg(text)
                            onClicked: clock.change(from, block.index, "from")
                        }
                        Quiet { Layout.fillWidth: false; text: qsTr("to") }
                        Press {
                            id: to
                            objectName: "times" + block.index + "to"
                            text: block.row.toText || ""
                            Accessible.name: qsTr("Free to %1").arg(text)
                            onClicked: clock.change(to, block.index, "to")
                        }
                        Quiet {
                            objectName: "times" + block.index + "next"
                            text: block.row.nextDay ? qsTr("next day") : ""
                        }
                        Remove {
                            id: removeTimes
                            visible: times.count > 1
                            objectName: "times" + block.index + "remove"
                            tip: qsTr("Remove these times")
                            onClicked: {
                                const at = block.index
                                sheet.hours.removeTimes(at)
                                Qt.callLater(sheet.keepFocus, times, at)
                            }
                        }
                    }
                }
            }
            RowLayout {
                id: ways
                readonly property bool more: sheet.hours.exact && sheet.hours.roomForTimes
                visible: !sheet.tv || more
                Layout.fillWidth: true
                Word {
                    id: addTimes
                    objectName: "timesAdd"
                    Layout.leftMargin: sheet.tv ? 0 : -13*sheet.u
                    visible: ways.more
                    text: qsTr("Add other times")
                    onClicked: {
                        sheet.hours.addTimes()
                        Qt.callLater(sheet.begin, times)
                    }
                }
                Item { visible: ways.more; Layout.fillWidth: true }
                Swap {
                    objectName: "hoursExact"
                    visible: !sheet.tv
                    // The words stand where the others do, and not the room round them.
                    Layout.leftMargin: ways.more ? 0 : -13*sheet.u
                    Layout.rightMargin: ways.more ? -13*sheet.u : 0
                }
                Item { visible: !ways.more; Layout.fillWidth: true }
            }
        }
        ColumnLayout {
            id: rest
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            Layout.alignment: Qt.AlignTop
            Layout.fillHeight: false
            spacing: 10*sheet.u
            Keys.onPressed: event => restKeys.take(event)
            FormKeys {
                id: restKeys
                area: rest
                topmost: sheet.tv
                enclosed: sheet.tv
                below: sheet.tv ? null : sheet.ahead
                leftward: sheet.tv ? mainKeys : null
            }
            Elsewhere { visible: sheet.elsewhere && sheet.tv }
            Swap { objectName: "hoursExact"; visible: sheet.tv; Layout.fillWidth: true }
            Rectangle {
                visible: !sheet.tv
                Layout.fillWidth: true
                implicitHeight: 1
                color: ui.line
            }
            ExtraText {
                visible: holidays.count > 0
                text: qsTr("Holidays")
                font.weight: Font.DemiBold
            }
            Repeater {
                id: holidays
                model: sheet.hours.off.length
                delegate: Block {
                    id: holiday
                    required property int index
                    readonly property var row: sheet.hours.off[index] ?? ({})
                    readonly property Item first: dates
                    readonly property Item remover: removeHoliday
                    RowLayout {
                        Layout.fillWidth: true
                        Press {
                            id: dates
                            objectName: "holiday" + holiday.index + "dates"
                            icon.name: "view-calendar-day"
                            text: holiday.row.text || ""
                            onClicked: {
                                const today = calendar.text(new Date())
                                calendar.index = holiday.index
                                calendar.least = holiday.row.first < today ? holiday.row.first : today
                                calendar.most = calendar.shifted(today, 730)
                                calendar.choose(dates, holiday.row.first, holiday.row.last)
                            }
                        }
                        Item { Layout.fillWidth: true }
                        Remove {
                            id: removeHoliday
                            objectName: "holiday" + holiday.index + "remove"
                            tip: qsTr("Remove this holiday")
                            onClicked: {
                                const at = holiday.index
                                sheet.hours.removeHoliday(at)
                                Qt.callLater(sheet.keepFocus, holidays, at)
                            }
                        }
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: sheet.tv ? 1 : 3
                        rowSpacing: 8*sheet.u
                        columnSpacing: 6*sheet.u
                        RowLayout {
                            spacing: 6*sheet.u
                            Pick {
                                objectName: "holiday" + holiday.index + "away"
                                text: qsTr("Away")
                                highlighted: !!holiday.row.away
                                onClicked: sheet.hours.setAway(holiday.index, true)
                            }
                            Pick {
                                objectName: "holiday" + holiday.index + "free"
                                text: qsTr("Free all day")
                                highlighted: !holiday.row.away
                                onClicked: sheet.hours.setAway(holiday.index, false)
                            }
                        }
                        Item { visible: !sheet.tv; Layout.fillWidth: true }
                        Word {
                            objectName: "holiday" + holiday.index + "zone"
                            visible: !holiday.row.away
                            Layout.maximumWidth: 200*sheet.u
                            words: ui.muted
                            text: holiday.row.zone ? qsTr("in %1").arg(sheet.hours.place(holiday.row.zone).name) : qsTr("Another time zone")
                            onClicked: {
                                zones.index = holiday.index
                                zones.choose(holiday.row.zone, true)
                            }
                        }
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: (sheet.tv ? 10 : 0)*sheet.u
                RowLayout {
                    visible: sheet.hours.roomForHoliday
                    Layout.fillWidth: true
                    spacing: 6*sheet.u
                    Quiet {
                        visible: !holidays.count
                        Layout.fillWidth: sheet.tv
                        text: qsTr("Going away?")
                    }
                    Word {
                        id: addHoliday
                        objectName: "holidayAdd"
                        Layout.fillWidth: sheet.tv && holidays.count > 0
                        Layout.leftMargin: !sheet.tv && holidays.count > 0 ? -13*sheet.u : 0
                        text: qsTr("Add a holiday")
                        onClicked: {
                            sheet.hours.addHoliday()
                            Qt.callLater(sheet.begin, holidays)
                        }
                    }
                    Item { visible: !sheet.tv; Layout.fillWidth: true }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6*sheet.u
                    Quiet {
                        objectName: "hoursZoneNow"
                        Layout.fillWidth: sheet.tv
                        Layout.maximumWidth: rest.width - changeZone.width - parent.spacing
                        text: qsTr("In %1 time, %2\u00a0now").arg(sheet.zone.name).arg(sheet.now ? sheet.hours.clock(sheet.hours.zone) : "")
                    }
                    Word {
                        id: changeZone
                        objectName: "hoursZone"
                        text: qsTr("Change")
                        Accessible.name: qsTr("Change the time zone")
                        onClicked: {
                            zones.index = -1
                            zones.choose(sheet.hours.zone)
                        }
                    }
                    Item { visible: !sheet.tv; Layout.fillWidth: true }
                }
            }
            Quiet {
                text: qsTr("Others only see that you added these, whether you’re free or on holiday at a time, and your local time.")
            }
            Word {
                objectName: "hoursRemove"
                Layout.leftMargin: sheet.tv ? 0 : -13*sheet.u
                visible: sheet.hours.entered
                words: ui.muted
                text: qsTr("Remove my free times")
                onClicked: question.open()
            }
        }
    }
}
