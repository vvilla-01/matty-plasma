pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

// The hour, then the minutes. Digits set any minute.
PickerPopup {
    id: picker
    objectName: "timePicker"
    property string value: "00:00"  // On a 24 hour clock.
    property int current: 0         // The 24 hours, then every fifth minute.
    property string typed: ""
    readonly property int hour: Number(value.slice(0, 2))
    readonly property int minute: Number(value.slice(3))
    readonly property bool twelve: /[aA]/.test(Qt.locale().timeFormat(Locale.ShortFormat))
    // A press beside it keeps what was set. Escape and Back do not.
    property string before: ""
    signal picked(string value)
    first: grid
    onAboutToHide: if (value !== before) picked(value)

    function choose(button, time) {
        before = value = time
        typed = ""
        current = hour
        openAt(button)
    }
    function set(hours, minutes) {
        value = String(hours).padStart(2, "0") + ":" + String(minutes).padStart(2, "0")
    }
    function take(index) {
        typed = ""
        if (index < 24) {
            set(index, minute)
            current = 24 + Math.min(11, Math.round(minute/5))
        } else {
            set(hour, 5*(index - 24))
            close()
        }
    }
    function type(digit) {
        const digits = typed.length < 4 ? typed + digit : digit
        const hours = Number(digits.slice(0, 2)), minutes = Number(digits.slice(2).padEnd(2, "0"))
        // An hour of one digit: 9 for nine, and 930 for half past.
        if (digits.length === 1 && digits > "2") {
            typed = "0"
            return type(digit)
        }
        if (hours > 23 || minutes > 59) return
        typed = digits
        set(hours, digits.length > 2 ? minutes : 0)
        current = digits.length < 2 ? hour : 24 + Math.min(11, Math.floor(minute/5))
    }

    contentItem: ColumnLayout {
        spacing: 8*picker.u
        PickerPopup.Words {
            objectName: "timePickerValue"
            Layout.fillWidth: true
            text: plugin.workHours.timeText(picker.value)
            font.pixelSize: Math.round((picker.tv ? 26 : 20)*picker.u)
            font.weight: Font.DemiBold
        }
        GridLayout {
            id: grid
            objectName: "timePickerGrid"
            readonly property bool handlesDpad: true
            activeFocusOnTab: true
            columns: 6
            rowSpacing: 2*picker.u
            columnSpacing: 2*picker.u
            Accessible.role: Accessible.Table
            Accessible.name: plugin.workHours.timeText(picker.value)
            Keys.onPressed: event => {
                const at = picker.current
                if ([Qt.Key_Select, Qt.Key_Enter, Qt.Key_Return].includes(event.key)) {
                    if (event.isAutoRepeat) return
                    if (picker.typed) picker.close()
                    else picker.take(at)
                } else if (event.key === Qt.Key_Space) picker.take(at)
                else if (event.key === Qt.Key_Left) picker.current = Math.max(0, at - 1)
                else if (event.key === Qt.Key_Right) picker.current = Math.min(35, at + 1)
                else if (event.key === Qt.Key_Up) picker.current = at > 5 ? at - 6 : at
                else if (event.key === Qt.Key_Down) picker.current = at < 30 ? at + 6 : at
                else if (event.key === Qt.Key_Escape || event.key === Qt.Key_Back) {
                    picker.value = picker.before
                    picker.close()
                } else if (/^[0-9]$/.test(event.text)) picker.type(event.text)
                else return
                if (!/^[0-9]$/.test(event.text)) picker.typed = ""
                event.accepted = true
            }
            Repeater {
                model: 36
                delegate: PickerPopup.Choice {
                    required property int index
                    readonly property bool minutes: index > 23
                    objectName: "timeChoice" + index
                    Layout.topMargin: index > 23 && index < 30 ? 10*picker.u : 0
                    implicitWidth: (picker.tv ? 58 : picker.twelve ? 52 : 38)*picker.u
                    text: minutes ? ":" + String(5*(index - 24)).padStart(2, "0") :
                          picker.twelve ? Qt.formatTime(new Date(2000, 0, 1, index), "h AP") : String(index).padStart(2, "0")
                    chosen: minutes ? picker.minute === 5*(index - 24) : picker.hour === index
                    current: picker.current === index && grid.activeFocus
                    onPicked: picker.take(index)
                }
            }
        }
    }
}
