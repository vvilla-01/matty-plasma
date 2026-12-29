pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as QQC

// The first few awards, and all of them once expanded. A short row is one stop on the TV
// remote. Long monthly histories are paged in place.
Column {
    id: list
    required property var records
    property Item navigation: null
    readonly property alias rows: awards
    readonly property string text: records.map(r => [r.title, ...r.pages].join(" · ")).join("\n")
    readonly property real unit: ui.scale
    property bool expanded: false
    // What stands under a heading, such as the achievements, isn't counted on its own.
    readonly property int total: records.filter(r => !r.compact).length
    // All of a few, or the first three. A heading isn't left behind without what stands under it.
    readonly property int first: {
        if (records.length <= 4) return records.length
        let n = 3
        while (n > 1 && records[n].compact) --n
        return records[n].compact ? 3 : n
    }
    visible: records.length > 0
    Repeater {
        id: awards
        model: list.expanded ? list.records : list.records.slice(0, list.first)
        delegate: Rectangle {
            id: row
            required property var modelData
            required property int index
            objectName: "profileAward-" + index
            readonly property bool compact: modelData.compact
            readonly property bool paged: modelData.pages.length > 1
            readonly property bool handlesDpad: paged || !!list.navigation
            readonly property real margin: Math.round((compact ? 4 : 7) * list.unit)
            readonly property real edge: Math.round(14 * list.unit)
            readonly property color tint: modelData.rank === 1 ? "#e1b044" :
                                          modelData.rank === 2 ? "#96aec6" :
                                          modelData.rank === 3 ? "#cd884f" : ui.accent
            property int page: 0

            function turn(delta) {
                if (paged) page = (page + modelData.pages.length + delta) % modelData.pages.length
            }
            width: list.width
            height: Math.max(mark.height, words.height) + 2 * margin
            radius: Math.round(9 * list.unit)
            color: activeFocus && client.bigscreen ? Qt.alpha(ui.accent, 0.14) : "transparent"
            border.width: activeFocus ? Math.max(2, Math.round(2 * list.unit)) : 0
            border.color: ui.accent
            activeFocusOnTab: client.bigscreen || paged
            Accessible.role: paged ? Accessible.Button : Accessible.StaticText
            Accessible.name: [modelData.title, ...modelData.pages].join(" · ")
            Accessible.description: paged ? qsTr("Press OK for more months") : ""
            Accessible.onPressAction: turn(1)
            Keys.onPressed: event => {
                if (list.navigation && (event.key === Qt.Key_Up || event.key === Qt.Key_Down)) {
                    list.navigation.navigate(row, event)
                    return
                }
                if (!paged) {
                    if (list.navigation && (event.key === Qt.Key_Left || event.key === Qt.Key_Right))
                        event.accepted = true
                    return
                }
                switch (event.key) {
                case Qt.Key_Left: turn(-1); break
                case Qt.Key_Right: case Qt.Key_Select: case Qt.Key_Return: case Qt.Key_Enter:
                    turn(1)
                    break
                case Qt.Key_Up: case Qt.Key_Down:
                    nextItemInFocusChain(event.key === Qt.Key_Down).forceActiveFocus(Qt.TabFocusReason)
                    break
                default: return
                }
                event.accepted = true
            }
            TapHandler { enabled: row.paged; onTapped: row.turn(1) }

            // Gold, silver or bronze under its picture.
            Rectangle {
                id: mark
                x: row.edge + (row.compact ? Math.round(12 * list.unit) : 0)
                anchors.verticalCenter: parent.verticalCenter
                width: Math.round((row.compact ? 26 : client.bigscreen ? 44 : 38) * list.unit)
                height: width
                radius: Math.round(11 * list.unit)
                color: row.compact ? "transparent" : Qt.alpha(row.tint, 0.17)
                AwardArt {
                    anchors.centerIn: parent
                    width: Math.round(parent.width * (row.compact ? 1 : 0.74))
                    art: row.modelData.art
                    studs: row.modelData.studs
                }
            }

            Column {
                id: words
                x: mark.x + mark.width + Math.round(12 * list.unit)
                width: Math.max(0, badge.x - x - row.margin)
                anchors.verticalCenter: parent.verticalCenter
                spacing: Math.round(1 * list.unit)
                ExtraText {
                    width: parent.width
                    text: row.modelData.title
                    font.weight: row.compact ? Font.Normal : Font.DemiBold
                }
                ExtraText {
                    width: parent.width
                    visible: !!text
                    text: row.modelData.pages[row.page] || ""
                    color: ui.muted
                    font.pixelSize: Math.round((client.bigscreen ? 14 : 13) * list.unit)
                }
            }
            QQC.Label {
                id: badge
                anchors.right: parent.right
                anchors.rightMargin: row.edge
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: row.paged ? qsTr("%1/%2  ›").arg(row.page + 1).arg(row.modelData.pages.length) :
                      row.modelData.count > 1 ? "×" + row.modelData.count :
                      row.modelData.rank > 3 ? "#" + row.modelData.rank : ""
                color: ui.muted
                font.pixelSize: Math.round(13 * list.unit)
                font.weight: Font.DemiBold
            }
        }
    }
}
