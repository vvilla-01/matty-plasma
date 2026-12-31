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
    // Only the question to a reader who is not counted: over what is planned, with the calendar under it.
    property bool brief: false
    // Whether they are asked here at all.
    property bool asking: true
    readonly property bool calendar: !brief && times.calendar
    readonly property string asked: !asking ? "" : !brief ? times.asks : [times.asks, times.note].filter(Boolean).join(" ")
    // The line and the button for it are beside each other, and under each other where it is narrow.
    readonly property bool wide: tv || width > 520*u
    readonly property color onAccent: ui.accent.hslLightness > .56 ? "#09172a" : "white"
    readonly property bool inside: activeFocus && !hours.activeFocus && !plan.activeFocus
    signal hoursRequested()
    signal planRequested(real start)
    // The way out of the card for a remote or the arrow keys.
    signal upRequested()
    signal downRequested()
    implicitHeight: body.implicitHeight + 24*u

    // From above, what a reader who is not counted is asked comes first.
    function enter(below) {
        if (below && plan.reachable) plan.forceActiveFocus(Qt.TabFocusReason)
        else if (calendar && (below || !asked)) go(times.chosen)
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
        GridLayout {
            Layout.fillWidth: true
            columns: 2
            rowSpacing: body.spacing
            columnSpacing: 12*card.u
            GridLayout {
                Layout.columnSpan: hours.beside ? 1 : 2
                Layout.fillWidth: true
                columns: card.tv ? 2 : 1
                rowSpacing: 1
                columnSpacing: 12*card.u
                Words {
                    Layout.fillWidth: !card.tv || !counting.visible
                    Layout.minimumWidth: 0
                    text: qsTr("When everyone’s free")
                    elide: Text.ElideRight
                    font.pixelSize: Math.round((card.tv ? 20 : 16)*card.u)
                    font.weight: Font.DemiBold
                }
                Words {
                    id: counting
                    objectName: "freeTimesCounting"
                    visible: !!text
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    wrapMode: Text.Wrap
                    color: ui.muted
                    font.pixelSize: Math.round((card.tv ? 15 : 13)*card.u)
                    text: card.brief ? "" : card.times.counting
                }
            }
            Words {
                id: asks
                objectName: "freeTimesAsks"
                visible: !!text
                Layout.row: 1
                Layout.column: 0
                Layout.columnSpan: hours.beside || card.asked && card.wide ? 1 : 2
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: card.asked || card.times.thanks
                font.weight: Font.DemiBold
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            // One button, wherever it stands, so that the focus stays on it once they are counted.
            PanelButton {
                id: hours
                objectName: "freeTimesHours"
                // At the end of the first line, for whoever knows their way.
                readonly property bool beside: card.brief || !card.asked
                visible: beside ? card.brief || card.times.mine : true
                Layout.row: beside ? 0 : card.wide ? 1 : 2
                Layout.column: beside || card.wide ? 1 : 0
                Layout.rowSpan: card.brief ? 2 : 1
                Layout.columnSpan: beside || card.wide ? 1 : 2
                Layout.fillWidth: !beside && !card.wide
                Layout.minimumWidth: card.asked && card.wide ? 240*card.u : 0
                Layout.minimumHeight: Math.round((card.tv ? 54 : 44)*card.u*(card.asked ? 1 : 0))
                mediaAction: true
                highlighted: !!card.asked
                filled: !!card.asked
                drawn: true
                text: card.asked ? qsTr("Add your free times") : qsTr("Your free times")
                onClicked: card.hoursRequested()
                Keys.onUpPressed: card.upRequested()
                Keys.onDownPressed: card.calendar ? card.go(card.times.chosen) : card.downRequested()
                Keys.onLeftPressed: card.upRequested()
                Keys.onRightPressed: event => event.accepted = true
            }
        }
        Words {
            objectName: "freeTimesNote"
            visible: !!text && !card.brief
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
                model: card.times.weekdays
                delegate: Words {
                    required property string modelData
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    color: ui.muted
                    font.pixelSize: Math.round((card.tv ? 15 : 12)*card.u)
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
                    // On TV a filled face is where the remote is, as everywhere else. On the desktop a day that
                    // some can't make stays an outline, as the line under the days says.
                    readonly property bool filled: chosen && (card.tv ? activeFocus : day.state !== "some")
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
                        else if (event.key === Qt.Key_Up) {
                            if (index > 6) card.go(index - 7)
                            else if (hours.visible) hours.forceActiveFocus(Qt.TabFocusReason)
                            else card.upRequested()
                        }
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
                        border.color: cell.chosen && cell.activeFocus && (card.tv || cell.visualFocus) ? ui.fg :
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
                            color: cell.filled ? card.onAccent :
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
                            color: cell.filled ? card.onAccent : cell.day.state === "everyone" ? ui.fg : ui.muted
                        }
                        Item { Layout.fillHeight: true }
                    }
                }
            }
        }
        // What the colors of the days are.
        Flow {
            objectName: "freeTimesKey"
            visible: card.calendar
            Layout.fillWidth: true
            spacing: 16*card.u
            Repeater {
                model: [{all: true, text: qsTr("Everyone’s free")}, {all: false, text: qsTr("Some can’t")}]
                delegate: Row {
                    required property var modelData
                    spacing: 7*card.u
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.round((card.tv ? 14 : 12)*card.u)
                        height: width
                        radius: 3*card.u
                        color: parent.modelData.all ? Qt.alpha(ui.accent, .35) : "transparent"
                        border.color: parent.modelData.all ? "transparent" : Qt.alpha(ui.accent, .7)
                    }
                    Words {
                        text: parent.modelData.text
                        color: ui.muted
                        font.pixelSize: Math.round((card.tv ? 15 : 12)*card.u)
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
