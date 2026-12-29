pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Templates as T

// Somebody's awards: a square for each, with how often they have it on its corner, and under the
// squares what the chosen one is for. That is the first until another one is clicked or reached
// with the remote. An only award has its words beside it.
Item {
    id: list
    required property var records
    property Item navigation: null
    // What the squares stand on. Their numbers are cut out of it.
    property color ground: ui.subtle
    readonly property alias rows: squares
    readonly property alias about: words
    readonly property string text: records.map(r => r.says).join("\n")
    readonly property real unit: ui.scale
    // Three months won are three awards. Their own biggest fan isn't one of theirs.
    readonly property int held: records.reduce((n, r) => n + (r.fan ? 0 : r.count), 0)
    // By its key, so that the records can change while one is chosen.
    property string chosen: ""
    readonly property int current: Math.max(0, records.findIndex(r => r.key === chosen))
    readonly property bool alone: records.length === 1
    readonly property real gap: Math.round((client.bigscreen ? 10 : 8) * unit)
    readonly property real least: Math.round((client.bigscreen ? 64 : 54) * unit)
    readonly property int across: Math.max(3, Math.floor((width + gap) / (least + gap)))
    readonly property real side: alone ? least : Math.floor((width - (across - 1) * gap) / across)
    visible: records.length > 0
    implicitHeight: alone ? Math.max(side, words.height) : words.y + words.height

    Grid {
        id: grid
        columns: list.across
        spacing: list.gap
        Repeater {
            id: squares
            // By number, so that new figures don't take the square from under the remote.
            model: list.records.length
            delegate: T.Button {
                id: square
                required property int index
                readonly property var award: list.records[index] ?? ({})
                readonly property bool mediaFace: client.bigscreen
                readonly property bool nativeKeys: true
                readonly property bool picked: !list.alone && index === list.current
                readonly property bool lit: client.bigscreen && activeFocus
                readonly property color metal: award.rank === 2 ? "#c7cfd9" : award.rank === 3 ? "#db944f" : "#f2c94c"
                // Gold, silver or bronze under its picture. A coin has its own.
                readonly property color tint: award.rank === 1 ? "#e1b044" : award.rank === 2 ? "#96aec6" : award.rank === 3 ? "#cd884f" : ui.fg
                objectName: "profileAward-" + index
                width: list.side
                height: width
                hoverEnabled: !client.bigscreen
                // There is nothing to choose with only one, but the remote has to get to it.
                focusPolicy: list.alone && !client.bigscreen ? Qt.NoFocus : Qt.StrongFocus
                Accessible.role: list.alone ? Accessible.StaticText : Accessible.RadioButton
                Accessible.name: award.says || ""
                Accessible.checkable: !list.alone
                Accessible.checked: picked
                C.ToolTip.visible: hovered && !list.alone
                C.ToolTip.delay: 450
                C.ToolTip.text: ui.plain([award.title, award.detail].filter(Boolean).join("\n"))
                onAwardChanged: if (activeFocus) list.chosen = award.key || ""
                onActiveFocusChanged: if (activeFocus) {
                    list.chosen = award.key || ""
                    // Its words as well, once they are in place.
                    if (list.navigation) Qt.callLater(list.navigation.reveal)
                }
                onClicked: list.chosen = award.key || ""
                Keys.onPressed: event => list.navigation?.navigate(square, event)
                background: Rectangle {
                    radius: Math.round(square.width * .27)
                    color: Qt.alpha(square.tint, (square.award.rank ? .17 : .08) + (square.lit || square.down ? .14 : square.hovered && !list.alone ? .07 : 0))
                    border.width: square.lit ? Math.ceil(3 * list.unit) : square.picked || square.visualFocus ? Math.ceil(2 * list.unit) : 0
                    border.color: square.lit ? ui.accent : square.visualFocus ? ui.fg : client.bigscreen ? Qt.alpha(ui.fg, .35) : ui.accent
                }
                contentItem: Item {
                    AwardArt {
                        visible: !square.award.fan
                        anchors.centerIn: parent
                        width: Math.round(square.width * .62)
                        art: square.award.art || ""
                        studs: square.award.studs || 0
                    }
                    // Whose face it is matters more than the heart, which is on its rim.
                    Loader {
                        anchors.centerIn: parent
                        active: !!square.award.fan
                        sourceComponent: Rectangle {
                            width: Math.round(square.width * .6)
                            height: width
                            radius: width / 2
                            color: square.metal
                            Rectangle {
                                anchors.fill: face
                                radius: width / 2
                                color: list.ground
                            }
                            Avatar {
                                id: face
                                anchors.centerIn: parent
                                user: square.award.fan
                                size: parent.width - 2 * Math.ceil(1.5 * list.unit)
                                presence: false
                            }
                            AwardArt {
                                anchors { right: parent.right; bottom: parent.bottom; margins: -Math.round(width * .22) }
                                width: Math.round(parent.width * .5)
                                art: "fan_biggest"
                            }
                        }
                    }
                }
                // How often they have it, cut out of the card.
                Rectangle {
                    objectName: "awardCount"
                    visible: square.award.count > 1
                    anchors { right: parent.right; top: parent.top; margins: -Math.round(6 * list.unit) }
                    height: number.height + 2 * Math.ceil(2 * list.unit)
                    width: number.width + 2 * Math.ceil(2 * list.unit)
                    radius: height / 2
                    color: list.ground
                    Rectangle {
                        id: number
                        anchors.centerIn: parent
                        height: Math.round((client.bigscreen ? 23 : 18) * list.unit)
                        width: Math.max(height, digits.implicitWidth + Math.round(10 * list.unit))
                        radius: height / 2
                        color: square.metal
                        C.Label {
                            id: digits
                            anchors.centerIn: parent
                            textFormat: Text.PlainText
                            text: square.award.count > 99 ? "99+" : square.award.count || ""
                            color: "#102338"
                            font.pixelSize: Math.round((client.bigscreen ? 15 : 11) * list.unit)
                            font.weight: Font.Bold
                        }
                    }
                }
            }
        }
    }
    Column {
        id: words
        objectName: "awardWords"
        readonly property var award: list.records[list.current] ?? ({})
        x: list.alone ? list.side + Math.round(12 * list.unit) : 0
        y: list.alone ? Math.max(0, Math.round((list.side - height) / 2)) : grid.height + Math.round(12 * list.unit)
        width: Math.max(0, list.width - x)
        spacing: Math.round(1 * list.unit)
        ExtraText {
            width: parent.width
            text: words.award.title || ""
            font.weight: Font.DemiBold
        }
        ExtraText {
            width: parent.width
            visible: !!text
            text: words.award.detail || ""
            color: ui.muted
            font.pixelSize: Math.round((client.bigscreen ? 15 : 13) * list.unit)
        }
    }
}
