pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// When the reader works and when they are on holiday. work_hours.py holds what is being changed.
ExtraSheet {
    id: sheet
    objectName: "hoursEditor"
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property var hours: plugin.workHours
    readonly property var zone: hours.place(hours.zone)
    readonly property color onAccent: ui.accent.hslLightness > .56 ? "#09172a" : "white"
    property real now: 0
    title: qsTr("Your hours")
    primary: qsTr("Save")
    preferred: 480
    flush: true
    busy: hours.busy
    canSubmit: hours.canSave
    error: hours.problem
    hint: hours.missing
    initialFocus: zoneRow
    function edit() {
        now = Date.now()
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
        function onActiveFocusItemChanged() { sheet.fresh = null }
    }
    Connections {
        target: sheet.flick
        enabled: sheet.opened
        function onContentHeightChanged() { Qt.callLater(() => sheet.reveal(sheet.fresh ?? ui.activeFocusItem)) }
    }
    // A row that goes takes the focus with it.
    function keepFocus(rows, index) {
        const row = rows.itemAt(Math.min(index, rows.count - 1))
        const next = row ? row.remover : rows === shifts ? addShift : addHoliday
        next.forceActiveFocus(Qt.TabFocusReason)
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
            if (sheet.opened) Qt.callLater(() => zoneRow.forceActiveFocus(Qt.TabFocusReason))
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
            choose(button, sheet.hours.shifts[row][end])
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
        property int index: -1  // The holiday it is for, or the hours.
        onPicked: zone => index < 0 ? sheet.hours.setZone(zone) : sheet.hours.setHolidayZone(index, zone)
    }
    ExtraSheet {
        id: question
        objectName: "hoursQuestion"
        title: qsTr("Remove your hours?")
        primary: qsTr("Remove")
        onSubmitted: {
            close()
            sheet.hours.remove()
        }
        ExtraText { text: qsTr("Your work hours and holidays are deleted, and you no longer count for when everyone’s free.") }
    }
    ExtraSheet {
        id: leave
        objectName: "hoursLeave"
        title: qsTr("Discard your edits?")
        primary: qsTr("Discard")
        onSubmitted: sheet.hours.hide()
        onClosed: if (sheet.hours.shown) sheet.open()
        ExtraText { text: qsTr("Nothing you changed here has been saved.") }
    }

    component Quiet: ExtraText { color: ui.muted }
    component Press: PanelButton { mediaAction: true }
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

    ExtraText {
        color: ui.muted
        text: qsTr("Others see when you’re free or on holiday and your local time, never your hours.")
    }
    BusyIndicator {
        Layout.alignment: Qt.AlignHCenter
        visible: running
        running: sheet.visible && sheet.hours.loading
    }
    ColumnLayout {
        id: form
        visible: !sheet.hours.loading && !!sheet.hours.zone
        enabled: !sheet.busy
        Layout.fillWidth: true
        spacing: 10*sheet.u
        Keys.onPressed: event => keys.take(event)
        FormKeys { id: keys; area: form }

        AbstractButton {
            id: zoneRow
            readonly property bool nativeKeys: true
            readonly property bool lit: sheet.tv && activeFocus
            readonly property color ink: lit ? sheet.onAccent : ui.fg
            objectName: "hoursZone"
            Layout.fillWidth: true
            implicitHeight: Math.round((sheet.tv ? 52 : 42)*sheet.u)
            focusPolicy: Qt.StrongFocus
            leftPadding: 12*sheet.u
            rightPadding: leftPadding
            Accessible.name: qsTr("Time zone: %1, %2").arg(sheet.zone.name).arg(there.text)
            Keys.onReturnPressed: click()
            Keys.onEnterPressed: click()
            onClicked: {
                zones.index = -1
                zones.choose(sheet.hours.zone)
            }
            background: Rectangle {
                radius: 10*sheet.u
                color: zoneRow.lit ? ui.accent : zoneRow.hovered ? ui.subtle : ui.panel
                border.color: zoneRow.lit ? ui.fg : zoneRow.visualFocus ? ui.accent : ui.line
                border.width: zoneRow.lit || zoneRow.visualFocus ? Math.ceil(2*sheet.u) : 1
            }
            contentItem: RowLayout {
                spacing: 7*sheet.u
                ExtraText { text: qsTr("Time zone"); color: zoneRow.ink; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                ExtraText {
                    Layout.fillWidth: false
                    text: sheet.zone.name
                    color: zoneRow.ink
                    font.weight: Font.DemiBold
                }
                Quiet {
                    Layout.fillWidth: false
                    visible: !!text
                    text: sheet.zone.region
                    color: zoneRow.lit ? zoneRow.ink : ui.muted
                }
                Quiet {
                    id: there
                    Layout.fillWidth: false
                    Layout.leftMargin: 6*sheet.u
                    text: sheet.now ? sheet.hours.clock(sheet.hours.zone) : ""
                    color: zoneRow.lit ? zoneRow.ink : ui.muted
                }
                MediaGlyph {
                    glyph: "go-next"
                    ink: zoneRow.lit ? zoneRow.ink : ui.muted
                    Layout.preferredWidth: 16*sheet.u
                    Layout.preferredHeight: 16*sheet.u
                }
            }
        }
        RowLayout {
            objectName: "hoursElsewhere"
            visible: sheet.hours.zone !== sheet.hours.here
            Layout.fillWidth: true
            Layout.leftMargin: 12*sheet.u
            Quiet { text: qsTr("This device is in %1").arg(sheet.hours.place(sheet.hours.here).name) }
            Press {
                objectName: "hoursHere"
                flat: true
                text: qsTr("Use")
                Accessible.name: qsTr("Use %1").arg(sheet.hours.place(sheet.hours.here).name)
                onClicked: {
                    sheet.hours.setZone(sheet.hours.here)
                    zoneRow.forceActiveFocus(Qt.TabFocusReason)
                }
            }
        }

        Repeater {
            id: shifts
            // The count, so that a change keeps the rows and the focus in them.
            model: sheet.hours.shifts.length
            delegate: Block {
                id: block
                required property int index
                readonly property var shift: sheet.hours.shifts[index] ?? ({days: []})
                readonly property Item first: days.count ? days.itemAt(0) : null
                readonly property Item remover: removeShift
                RowLayout {
                    Layout.fillWidth: true
                    spacing: (sheet.tv ? 7 : 6)*sheet.u
                    Repeater {
                        id: days
                        model: sheet.hours.week
                        delegate: AbstractButton {
                            id: toggle
                            readonly property bool nativeKeys: true
                            required property var modelData
                            readonly property bool on: block.shift.days.includes(modelData.day)
                            objectName: "shift" + block.index + "day" + modelData.day
                            implicitWidth: Math.round((sheet.tv ? 46 : 32)*sheet.u)
                            implicitHeight: implicitWidth
                            focusPolicy: Qt.StrongFocus
                            Accessible.role: Accessible.CheckBox
                            Accessible.name: modelData.name
                            Accessible.checkable: true
                            Accessible.checked: on
                            Keys.onReturnPressed: event => { if (!event.isAutoRepeat) click() }
                            Keys.onEnterPressed: event => { if (!event.isAutoRepeat) click() }
                            onClicked: sheet.hours.toggleDay(block.index, modelData.day)
                            background: Rectangle {
                                radius: width/2
                                color: toggle.on ? ui.accent : toggle.hovered ? ui.subtle : "transparent"
                                border.color: toggle.visualFocus || (sheet.tv && toggle.activeFocus) ? ui.fg :
                                              toggle.on ? ui.accent : Qt.alpha(ui.fg, .25)
                                border.width: toggle.visualFocus || (sheet.tv && toggle.activeFocus) ?
                                              Math.ceil((sheet.tv ? 3 : 2)*sheet.u) : 1
                            }
                            contentItem: Label {
                                text: toggle.modelData.letter
                                textFormat: Text.PlainText
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                                font.pixelSize: Math.round((sheet.tv ? 17 : 13)*sheet.u)
                                font.weight: Font.DemiBold
                                color: toggle.on ? sheet.onAccent : ui.muted
                            }
                        }
                    }
                    Item { Layout.fillWidth: true }
                    Remove {
                        id: removeShift
                        objectName: "shift" + block.index + "remove"
                        tip: qsTr("Remove these hours")
                        onClicked: {
                            const at = block.index
                            sheet.hours.removeShift(at)
                            Qt.callLater(sheet.keepFocus, shifts, at)
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8*sheet.u
                    Press {
                        id: from
                        objectName: "shift" + block.index + "from"
                        text: block.shift.fromText || ""
                        Accessible.name: qsTr("From %1").arg(text)
                        onClicked: clock.change(from, block.index, "from")
                    }
                    Quiet { Layout.fillWidth: false; text: "–" }
                    Press {
                        id: to
                        objectName: "shift" + block.index + "to"
                        text: block.shift.toText || ""
                        Accessible.name: qsTr("To %1").arg(text)
                        onClicked: clock.change(to, block.index, "to")
                    }
                    Quiet {
                        objectName: "shift" + block.index + "next"
                        text: block.shift.nextDay ? qsTr("next day") : ""
                    }
                }
            }
        }
        Quiet {
            objectName: "hoursFree"
            visible: !shifts.count
            text: qsTr("No fixed hours. You count as free all day.")
        }
        Press {
            id: addShift
            objectName: "hoursAdd"
            flat: true
            visible: sheet.hours.roomForShift
            icon.name: "list-add"
            text: shifts.count ? qsTr("Add other hours") : qsTr("Add hours")
            onClicked: {
                sheet.hours.addShift()
                Qt.callLater(sheet.begin, shifts)
            }
        }

        ExtraText {
            Layout.topMargin: 6*sheet.u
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
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6*sheet.u
                    Pick {
                        objectName: "holiday" + holiday.index + "free"
                        text: qsTr("Free")
                        highlighted: !holiday.row.away
                        onClicked: sheet.hours.setAway(holiday.index, false)
                    }
                    Pick {
                        objectName: "holiday" + holiday.index + "away"
                        text: qsTr("Away")
                        highlighted: !!holiday.row.away
                        onClicked: sheet.hours.setAway(holiday.index, true)
                    }
                    Item { Layout.fillWidth: true }
                    Press {
                        objectName: "holiday" + holiday.index + "zone"
                        visible: !holiday.row.away
                        Layout.maximumWidth: 230*sheet.u
                        flat: true
                        text: holiday.row.zone ? qsTr("in %1").arg(sheet.hours.place(holiday.row.zone).name) : qsTr("Another time zone")
                        onClicked: {
                            zones.index = holiday.index
                            zones.choose(holiday.row.zone, true)
                        }
                    }
                }
            }
        }
        Quiet {
            visible: holidays.count > 0
            text: qsTr("Free: off work, up for plans. Away: not free at all.")
        }
        Press {
            id: addHoliday
            objectName: "holidayAdd"
            flat: true
            visible: sheet.hours.roomForHoliday
            icon.name: "list-add"
            text: qsTr("Add a holiday")
            onClicked: {
                sheet.hours.addHoliday()
                Qt.callLater(sheet.begin, holidays)
            }
        }
        Press {
            objectName: "hoursRemove"
            Layout.topMargin: 6*sheet.u
            visible: sheet.hours.entered
            flat: true
            text: qsTr("Remove my hours")
            onClicked: question.open()
        }
    }
}
