pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// When everybody is free on each of the next fourteen days. The server works it out, and
// free_times.py has the words.
FocusScope {
    id: card
    objectName: "freeTimes"
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property var times: plugin.freeTimes
    readonly property var line: times.line
    readonly property bool calendar: !times.note && times.days.length > 0
    readonly property color onAccent: ui.accent.hslLightness > .56 ? "#09172a" : "white"
    readonly property bool inside: activeFocus && !hours.activeFocus && !plan.activeFocus
    signal hoursRequested()
    signal planRequested(real start)
    // The way out of the card for a remote or the arrow keys.
    signal upRequested()
    signal downRequested()
    implicitHeight: body.implicitHeight + 24*u

    function enter(below) {
        if (below && plan.reachable) plan.forceActiveFocus(Qt.TabFocusReason)
        else if (calendar) go(times.chosen)
        else hours.forceActiveFocus(Qt.TabFocusReason)
    }
    function go(index) {
        cells.itemAt(index)?.forceActiveFocus(Qt.TabFocusReason)
        times.choose(index)
    }

    component Words: C.Label {
        textFormat: Text.PlainText
        color: ui.fg
        font.pixelSize: Math.round((card.tv ? 17 : 14)*card.u)
    }

    Rectangle {
        anchors.fill: parent
        radius: (card.tv ? 14 : 10)*card.u
        color: ui.panel
        border.color: ui.line
    }
    ColumnLayout {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.margins: (card.tv ? 16 : 14)*card.u
        spacing: (card.tv ? 8 : 10)*card.u
        RowLayout {
            Layout.fillWidth: true
            spacing: 10*card.u
            GridLayout {
                Layout.fillWidth: true
                columns: card.tv ? 2 : 1
                rowSpacing: 1
                columnSpacing: 12*card.u
                Words {
                    Layout.fillWidth: !card.tv || !card.times.counting
                    Layout.minimumWidth: 0
                    text: qsTr("When everyone’s free")
                    elide: Text.ElideRight
                    font.pixelSize: Math.round((card.tv ? 20 : 16)*card.u)
                    font.weight: Font.DemiBold
                }
                Words {
                    objectName: "freeTimesCounting"
                    visible: !!text
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    wrapMode: Text.Wrap
                    color: ui.muted
                    font.pixelSize: Math.round((card.tv ? 15 : 13)*card.u)
                    text: card.times.counting
                }
            }
            PanelButton {
                id: hours
                objectName: "freeTimesHours"
                mediaAction: true
                flat: card.times.mine
                highlighted: !card.times.mine
                drawn: true
                text: card.times.mine ? qsTr("Your hours") : qsTr("Add your hours")
                onClicked: card.hoursRequested()
                Keys.onUpPressed: card.upRequested()
                Keys.onDownPressed: card.calendar ? card.go(card.times.chosen) : card.downRequested()
                Keys.onLeftPressed: card.upRequested()
                Keys.onRightPressed: event => event.accepted = true
            }
        }
        Words {
            objectName: "freeTimesNote"
            visible: !!text
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: ui.muted
            text: card.times.note
        }
        GridLayout {
            visible: card.calendar
            Layout.fillWidth: true
            columns: 7
            uniformCellWidths: true
            rowSpacing: 5*card.u
            columnSpacing: 5*card.u
            Repeater {
                model: card.times.letters
                delegate: Words {
                    required property string modelData
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    color: ui.muted
                    font.pixelSize: Math.round((card.tv ? 14 : 12)*card.u)
                    text: modelData
                    Accessible.ignored: true
                }
            }
            Repeater {
                id: cells
                // The count, so that a new answer keeps the cells and the focus in them.
                model: card.times.days.length
                delegate: C.AbstractButton {
                    id: cell
                    readonly property bool nativeKeys: true
                    required property int index
                    readonly property var day: card.times.days[index] ?? ({})
                    readonly property bool chosen: index === card.times.chosen
                    // On TV a filled face is where the remote is, as everywhere else.
                    readonly property bool filled: chosen && (!card.tv || activeFocus)
                    objectName: "freeDay" + index
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    implicitHeight: Math.round((card.tv ? 54 : 48)*card.u)
                    focusPolicy: chosen || activeFocus ? Qt.StrongFocus : Qt.ClickFocus
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: day.spoken || ""
                    Accessible.checkable: true
                    Accessible.checked: chosen
                    onClicked: card.times.choose(index)
                    // At midnight the chosen day moves a cell, and the remote stays with it.
                    onChosenChanged: if (chosen && card.inside) forceActiveFocus(Qt.TabFocusReason)
                    Keys.onPressed: event => {
                        const last = cells.count - 1
                        if ([Qt.Key_Select, Qt.Key_Enter, Qt.Key_Return].includes(event.key)) {
                            if (!event.isAutoRepeat && plan.reachable) card.planRequested(card.line.start)
                        } else if (event.key === Qt.Key_Left) index ? card.go(index - 1) : card.upRequested()
                        else if (event.key === Qt.Key_Right) card.go(Math.min(last, index + 1))
                        else if (event.key === Qt.Key_Up)
                            index > 6 ? card.go(index - 7) : hours.forceActiveFocus(Qt.TabFocusReason)
                        else if (event.key === Qt.Key_Down) {
                            if (index + 7 <= last) card.go(index + 7)
                            else if (plan.reachable) plan.forceActiveFocus(Qt.TabFocusReason)
                            else card.downRequested()
                        } else return
                        event.accepted = true
                    }
                    background: Rectangle {
                        radius: (card.tv ? 11 : 9)*card.u
                        color: cell.filled ? ui.accent : cell.day.state === "everyone" ? Qt.alpha(ui.accent, .16) :
                               cell.hovered && !card.tv ? ui.subtle : "transparent"
                        border.color: cell.filled && cell.activeFocus && (card.tv || cell.visualFocus) ? ui.fg :
                                      cell.chosen ? ui.accent :
                                      cell.day.state === "some" ? Qt.alpha(ui.accent, .5) : "transparent"
                        border.width: cell.chosen ? Math.ceil(2*card.u) : 1
                    }
                    contentItem: ColumnLayout {
                        spacing: 0
                        Item { Layout.fillHeight: true }
                        Words {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: cell.day.day || ""
                            font.pixelSize: Math.round((card.tv ? 18 : 15)*card.u)
                            font.weight: cell.day.state === "none" ? Font.Normal : Font.DemiBold
                            color: cell.filled ? card.onAccent : cell.day.state === "everyone" ? ui.accent :
                                   cell.day.state === "none" ? Qt.alpha(ui.muted, .6) : ui.fg
                        }
                        Words {
                            visible: !!text
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: cell.day.time || ""
                            font.pixelSize: Math.round((card.tv ? 14 : 11)*card.u)
                            fontSizeMode: Text.HorizontalFit
                            minimumPixelSize: 7
                            color: cell.filled ? card.onAccent : cell.day.state === "everyone" ? ui.accent : ui.muted
                        }
                        Item { Layout.fillHeight: true }
                    }
                }
            }
        }
        RowLayout {
            visible: card.calendar
            Layout.fillWidth: true
            spacing: 12*card.u
            ColumnLayout {
                // Room for both lines, so that nothing below moves from day to day.
                Layout.minimumHeight: Math.max(plan.implicitHeight, 2*when.implicitHeight + 3*spacing)
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 2*card.u
                Item { Layout.fillHeight: true }
                Flow {
                    Layout.fillWidth: true
                    spacing: 10*card.u
                    Words {
                        id: when
                        objectName: "freeTimesWhen"
                        text: card.line.when || ""
                        font.weight: Font.DemiBold
                    }
                    Words {
                        objectName: "freeTimesWho"
                        width: Math.min(implicitWidth, parent.width)
                        wrapMode: Text.Wrap
                        text: card.line.who || ""
                        color: card.line.start ? ui.fg : ui.muted
                    }
                    Words {
                        visible: !!text
                        text: card.line.stretch || ""
                        color: ui.muted
                    }
                }
                Words {
                    objectName: "freeTimesAbout"
                    visible: !!text
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: card.line.about || ""
                    color: ui.muted
                }
                Item { Layout.fillHeight: true }
            }
            PanelButton {
                id: plan
                objectName: "freeTimesPlan"
                readonly property bool reachable: visible && enabled
                visible: plugin.canPlan
                enabled: !!card.line.start
                mediaAction: true
                text: qsTr("Plan it")
                onClicked: card.planRequested(card.line.start)
                Keys.onUpPressed: card.go(card.times.chosen)
                Keys.onLeftPressed: card.go(card.times.chosen)
                Keys.onRightPressed: event => event.accepted = true
                Keys.onDownPressed: card.downRequested()
            }
        }
    }
}
