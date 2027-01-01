pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Plans a stream, or changes one of the reader's own plans. planning.py holds when it starts.
ExtraSheet {
    id: sheet
    objectName: "planEditor"
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property var planning: plugin.planning
    readonly property var times: plugin.freeTimes
    property string category: ""
    // Once there was a better time, its place stays. Taking it then moves nothing else.
    property bool chipSeen: false
    property real tallest: 0  // The same for the line above it, which can be of two lines.
    title: planning.ident ? qsTr("Change plan") : qsTr("Plan a stream")
    page: true
    glyph: "view-calendar"
    primary: qsTr("Save")
    flush: true
    busy: planning.busy
    canSubmit: !!titleField.text.trim()
    error: planning.problem
    initialFocus: titleField
    function plan(start) {
        planning.new(start)
        show()
    }
    function change(ident) {
        planning.change(ident)
        show()
    }
    function show() {
        if (!planning.shown) return
        chipSeen = false
        tallest = 0
        titleField.text = planning.title
        category = planning.category
        open()
    }
    function dismiss() {
        for (const popup of [clock, calendar, sheet]) ui.dismissForSwitch(popup)
    }
    onSubmitted: planning.save(titleField.text, category)
    onClosed: plugin.planning.hide()
    Connections {
        target: sheet.planning
        function onSaved() { sheet.close() }
        function onChanged() { if (!sheet.planning.shown) sheet.dismiss() }
    }
    Connections {
        target: sheet.times
        function onAskedChanged() { if (sheet.times.better.start) sheet.chipSeen = true }
    }
    TimePicker { id: clock; onPicked: value => sheet.planning.setTime(value) }
    DayPicker { id: calendar; onPicked: day => sheet.planning.setDay(day) }

    component Press: PanelButton { mediaAction: true }
    component Kind: Press {
        required property string value
        highlighted: sheet.category === value
        drawn: true
        Accessible.checkable: true
        Accessible.role: Accessible.CheckBox
        Accessible.checked: highlighted
        // Pressed again it is let go. A plan need not say what kind it is.
        onClicked: sheet.category = highlighted ? "" : value
    }

    ColumnLayout {
        id: form
        enabled: !sheet.busy
        Layout.fillWidth: true
        spacing: 10*sheet.u
        Keys.onPressed: event => keys.take(event)
        FormKeys { id: keys; area: form; enclosed: sheet.tvPage }
        EntryField {
            id: titleField
            objectName: "planTitle"
            prose: true
            Layout.minimumHeight: (sheet.tv ? 54 : 36)*sheet.u
            letters: Math.round(15*sheet.u)
            placeholderText: qsTr("What are you streaming?")
            Accessible.name: placeholderText
            // Counted in UTF-16 here, and in characters where it matters.
            maximumLength: 160
            onAccepted: if (!sheet.tv && sheet.canSubmit) sheet.submitted()
        }
        RowLayout {
            visible: !!sheet.planning.linked && sheet.category === sheet.planning.category
            Layout.leftMargin: 2*sheet.u
            ExtraText {
                objectName: "planLinked"
                text: sheet.planning.linked
                color: ui.muted
                elide: Text.ElideRight
                wrapMode: Text.NoWrap
            }
            ActionIcon {
                objectName: "planUnlink"
                readonly property bool nativeKeys: true
                focusPolicy: Qt.StrongFocus
                glyph: "window-close"
                tip: qsTr("Unlink %1").arg(sheet.planning.linked)
                ink: ui.muted
                onClicked: {
                    sheet.planning.unlink()
                    if (!sheet.tvPage) return titleField.forceActiveFocus(Qt.TabFocusReason)
                    sheet.lastRow = null
                    sheet.toPage()
                }
            }
        }
        RowLayout {
            spacing: 6*sheet.u
            Kind { id: movie; objectName: "planMovie"; value: "movie"; text: qsTr("Movie or show") }
            Kind { objectName: "planGame"; value: "game"; text: qsTr("Game") }
        }
        RowLayout {
            Layout.topMargin: 4*sheet.u
            spacing: 6*sheet.u
            Press {
                id: day
                objectName: "planDay"
                icon.name: "view-calendar-day"
                text: sheet.planning.dayText
                Accessible.name: qsTr("Day: %1").arg(text)
                onClicked: {
                    const today = calendar.text(new Date())
                    calendar.least = sheet.planning.day < today ? sheet.planning.day : today
                    calendar.most = sheet.planning.lastDay
                    calendar.choose(day, sheet.planning.day)
                }
            }
            Press {
                id: time
                objectName: "planTime"
                text: sheet.planning.timeText
                Accessible.name: qsTr("Time: %1").arg(text)
                onClicked: clock.choose(time, sheet.planning.time)
            }
        }
        ExtraText {
            objectName: "planAsked"
            Layout.minimumHeight: sheet.tallest
            onImplicitHeightChanged: if (visible) sheet.tallest = Math.max(sheet.tallest, implicitHeight)
            visible: !!sheet.times.askedLine || sheet.times.asking
            text: sheet.times.askedLine || " "
            color: ui.muted
            opacity: sheet.times.asking ? .5 : 1
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
        Item {
            visible: sheet.chipSeen
            Layout.fillWidth: true
            implicitHeight: better.implicitHeight
            Press {
                id: better
                objectName: "planBetter"
                visible: !!sheet.times.better.start
                width: Math.min(implicitWidth, parent.width)
                highlighted: true
                drawn: true
                text: sheet.times.better.text || ""
                onClicked: {
                    sheet.planning.take(sheet.times.better.start)
                    time.forceActiveFocus(Qt.TabFocusReason)
                }
            }
        }
    }
}
