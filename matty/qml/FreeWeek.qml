pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The week somebody is usually free in: a row for every day, with its morning, its afternoon and its
// evening to press. What they are free for is filled and says so. The name of a day presses all of it,
// and the name of a part presses it on every day. free_week.py holds what a press comes to.
ColumnLayout {
    id: week
    objectName: "freeWeek"
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property var hours: plugin.workHours
    // Asked once for all of them.
    readonly property var cells: hours.cells
    readonly property color onAccent: ui.accent.hslLightness > .56 ? "#09172a" : "white"
    readonly property real names: Math.round((tv ? 66 : 46)*u)
    readonly property Item first: days.count ? days.itemAt(0).first : null
    // The Tab key has one stop here, where the arrows were last. Row and column 0 are the names.
    property string stop: "1 1"
    spacing: Math.round(4*u)
    Accessible.role: Accessible.Grouping

    component Words: Label {
        textFormat: Text.PlainText
        color: ui.fg
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        font.pixelSize: Math.round((week.tv ? 18 : 14)*week.u)
    }
    component Press: AbstractButton {
        id: press
        required property string place
        readonly property bool nativeKeys: true
        readonly property bool arrows: true
        readonly property bool ringed: visualFocus || (week.tv && activeFocus)
        Layout.minimumWidth: 0
        focusPolicy: week.tv || week.stop === place ? Qt.StrongFocus : Qt.ClickFocus
        onActiveFocusChanged: if (activeFocus) week.stop = place
        Keys.onReturnPressed: event => { if (!event.isAutoRepeat) click() }
        Keys.onEnterPressed: event => { if (!event.isAutoRepeat) click() }
    }
    // A name presses all of its parts, and says to a screen reader whether they are all free.
    component Name: Press {
        id: name
        required property string spoken
        required property string tip
        required property var states
        Accessible.role: Accessible.Button
        Accessible.name: spoken
        Accessible.checkable: true
        Accessible.checked: states.every(state => state === "all")
        Accessible.checkStateMixed: !Accessible.checked && states.some(state => state !== "none")
        ToolTip.visible: hovered && !week.tv
        ToolTip.text: tip
        ToolTip.delay: 450
        background: ChoiceFace {
            on: false
            ringed: name.ringed
            pointed: name.hovered
            edge: "transparent"
        }
    }

    RowLayout {
        spacing: week.spacing
        Item { Layout.preferredWidth: week.names; implicitHeight: 1 }
        Repeater {
            model: week.hours.parts
            delegate: Name {
                id: part
                required property int index
                required property var modelData
                objectName: "weekPart" + index
                place: "0 " + (index + 1)
                spoken: modelData.spoken
                tip: modelData.tip
                states: week.cells.map(row => row[index].state)
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                topPadding: Math.round(3*week.u)
                bottomPadding: topPadding
                onClicked: week.hours.pressPart(-1, index)
                contentItem: ColumnLayout {
                    spacing: 0
                    Words {
                        Layout.fillWidth: true
                        text: part.modelData.name
                        font.weight: Font.DemiBold
                    }
                    Words {
                        Layout.fillWidth: true
                        text: part.modelData.times
                        color: ui.muted
                        font.pixelSize: Math.round((week.tv ? 15 : 12)*week.u)
                        fontSizeMode: Text.HorizontalFit
                        minimumPixelSize: 8
                    }
                }
            }
        }
    }
    Repeater {
        id: days
        model: week.hours.week
        delegate: RowLayout {
            id: day
            required property int index
            required property var modelData
            readonly property Item first: parts.count ? parts.itemAt(0) : null
            spacing: week.spacing
            Name {
                id: every
                objectName: "weekDay" + day.modelData.day
                place: (day.index + 1) + " 0"
                spoken: qsTr("All of %1").arg(day.modelData.name)
                tip: spoken
                states: (week.cells[day.index] ?? []).map(cell => cell.state)
                Layout.preferredWidth: week.names
                Layout.fillHeight: true
                onClicked: week.hours.pressPart(day.modelData.day, -1)
                contentItem: Words {
                    text: day.modelData.short
                    font.weight: Font.DemiBold
                    fontSizeMode: Text.HorizontalFit
                    minimumPixelSize: 8
                }
            }
            Repeater {
                id: parts
                model: week.hours.parts
                delegate: Press {
                    id: cell
                    required property int index
                    readonly property var free: week.cells[day.index]?.[index] ?? ({state: "none", spans: []})
                    readonly property bool all: free.state === "all"
                    readonly property bool some: free.state === "some"
                    objectName: "week" + day.modelData.day + "part" + index
                    place: (day.index + 1) + " " + (index + 1)
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    implicitHeight: Math.round((week.tv ? 37 : 36)*week.u)
                    text: free.words || ""
                    Accessible.role: Accessible.CheckBox
                    Accessible.name: free.spoken || ""
                    Accessible.checkable: true
                    Accessible.checked: all
                    Accessible.checkStateMixed: some
                    onClicked: week.hours.pressPart(day.modelData.day, index)
                    background: ChoiceFace {
                        id: face
                        on: cell.all
                        ringed: cell.ringed
                        pointed: cell.hovered
                        rest: ui.panel
                        edge: cell.some ? Qt.alpha(ui.accent, .6) : Qt.alpha(ui.muted, .5)
                        // As much of it as they are free for.
                        Repeater {
                            model: cell.some ? cell.free.spans : 0
                            delegate: Rectangle {
                                id: span
                                required property var modelData
                                readonly property real room: parent.width - 2
                                x: 1 + modelData[0]*room
                                y: 1
                                width: (modelData[1] - modelData[0])*room
                                height: parent.height - 2
                                color: Qt.alpha(ui.accent, .32)
                                topLeftRadius: modelData[0] > 0 ? 0 : parent.radius - 1
                                bottomLeftRadius: topLeftRadius
                                topRightRadius: modelData[1] < 1 ? 0 : parent.radius - 1
                                bottomRightRadius: topRightRadius
                            }
                        }
                    }
                    contentItem: Words {
                        text: cell.text
                        color: cell.all ? week.onAccent : ui.fg
                        font.weight: cell.all ? Font.DemiBold : Font.Normal
                        font.pixelSize: Math.round((week.tv ? 18 : cell.all ? 14 : 13)*week.u)
                        fontSizeMode: Text.HorizontalFit
                        minimumPixelSize: 8
                    }
                }
            }
        }
    }
}
