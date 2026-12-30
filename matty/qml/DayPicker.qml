pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

// A month to choose a day from, or the first and then the last day of a stretch. Days are YYYY-MM-DD.
PickerPopup {
    id: picker
    objectName: "dayPicker"
    property bool stretch: false
    property bool ending: false     // The first day is chosen, and the last one is next.
    property string from: ""
    property string to: ""
    property string least: ""
    property string most: ""
    property string current: ""
    readonly property int year: Number(current.slice(0, 4))
    readonly property int month: Number(current.slice(5, 7)) - 1
    readonly property var week: plugin.workHours.week
    // Empty places before the first of the month.
    readonly property int offset: current ? week.findIndex(d => d.day === new Date(year, month, 1, 12).getDay()) : 0
    signal picked(string from, string to)
    first: grid

    function text(date) {
        return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map(n => String(n).padStart(2, "0")).join("-")
    }
    function shifted(day, by) {
        const [y, m, d] = day.split("-").map(Number)
        return text(new Date(y, m - 1, d + by, 12))
    }
    function choose(button, first, last=first) {
        from = first
        to = last
        ending = false
        go(first)
        openAt(button)
    }
    function go(day) {
        if (day < least) day = least
        if (most && day > most) day = most
        current = day
    }
    // The same day of another month, or its last one.
    function turn(by) {
        const last = new Date(year, month + by + 1, 0, 12).getDate()
        go(text(new Date(year, month + by, Math.min(Number(current.slice(8)), last), 12)))
    }
    function take(day) {
        if (!day || day < least || (most && day > most)) return
        current = day
        if (stretch && !ending) {
            from = to = day
            ending = true
            return
        }
        const [a, b] = stretch && day < from ? [day, from] : [stretch ? from : day, day]
        picked(a, b)
        close()
    }

    contentItem: ColumnLayout {
        spacing: 6*picker.u
        RowLayout {
            Layout.fillWidth: true
            ActionIcon {
                glyph: "go-previous"
                tip: qsTr("Previous month")
                focusPolicy: Qt.NoFocus
                enabled: picker.current.slice(0, 7) > picker.least.slice(0, 7)
                onClicked: picker.turn(-1)
            }
            ColumnLayout {
                spacing: 0
                PickerPopup.Words {
                    objectName: "dayPickerMonth"
                    Layout.fillWidth: true
                    text: picker.current ? Qt.formatDate(new Date(picker.year, picker.month, 1, 12), "MMMM yyyy") : ""
                    font.weight: Font.DemiBold
                }
                PickerPopup.Words {
                    objectName: "dayPickerStep"
                    visible: picker.stretch
                    Layout.fillWidth: true
                    text: picker.ending ? qsTr("Last day") : qsTr("First day")
                    color: ui.muted
                    font.pixelSize: Math.round((picker.tv ? 15 : 12)*picker.u)
                }
            }
            ActionIcon {
                glyph: "go-next"
                tip: qsTr("Next month")
                focusPolicy: Qt.NoFocus
                enabled: !picker.most || picker.current.slice(0, 7) < picker.most.slice(0, 7)
                onClicked: picker.turn(1)
            }
        }
        GridLayout {
            id: grid
            objectName: "dayPickerGrid"
            readonly property bool handlesDpad: true
            activeFocusOnTab: true
            columns: 7
            rowSpacing: 1
            columnSpacing: 1
            Accessible.role: Accessible.Table
            Accessible.name: picker.current ? Qt.formatDate(new Date(picker.year, picker.month, Number(picker.current.slice(8)), 12), "dddd d MMMM") : ""
            Keys.onPressed: event => {
                if ([Qt.Key_Select, Qt.Key_Enter, Qt.Key_Return, Qt.Key_Space].includes(event.key)) {
                    if (!event.isAutoRepeat) picker.take(picker.current)
                } else if (event.key === Qt.Key_Left) picker.go(picker.shifted(picker.current, -1))
                else if (event.key === Qt.Key_Right) picker.go(picker.shifted(picker.current, 1))
                else if (event.key === Qt.Key_Up) picker.go(picker.shifted(picker.current, -7))
                else if (event.key === Qt.Key_Down) picker.go(picker.shifted(picker.current, 7))
                else if (event.key === Qt.Key_PageUp) picker.turn(-1)
                else if (event.key === Qt.Key_PageDown) picker.turn(1)
                else return
                event.accepted = true
            }
            Repeater {
                model: picker.week
                delegate: PickerPopup.Words {
                    required property var modelData
                    Layout.fillWidth: true
                    text: modelData.letter
                    color: ui.muted
                    font.pixelSize: Math.round((picker.tv ? 14 : 12)*picker.u)
                    Accessible.ignored: true
                }
            }
            Repeater {
                // Always six weeks, so that the months are of one height.
                model: 42
                delegate: PickerPopup.Choice {
                    required property int index
                    readonly property string day: picker.current ?
                        picker.shifted(picker.current.slice(0, 8) + "01", index - picker.offset) : ""
                    // While the last day is being chosen, the stretch follows the remote.
                    readonly property string end: picker.ending ? picker.current : picker.to
                    objectName: "day" + day
                    enabled: !!day && day >= picker.least && (!picker.most || day <= picker.most)
                    text: Number(day.slice(8)) || ""
                    faint: day.slice(0, 7) !== picker.current.slice(0, 7)
                    chosen: day === picker.from || day === end
                    between: day > (picker.from < end ? picker.from : end) && day < (picker.from < end ? end : picker.from)
                    current: day === picker.current && grid.activeFocus
                    marked: day === picker.text(new Date())
                    onPicked: picker.take(day)
                }
            }
        }
    }
}
