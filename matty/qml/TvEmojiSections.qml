pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import org.kde.kirigami as K

ListView {
    id: rail
    objectName: "expressionSections"
    required property var sections
    required property int selected
    required property Item emojiSearch
    signal choose(int section)
    signal returnToGrid()
    readonly property bool handlesDpad: true
    readonly property real u: ui.scale
    model: sections
    boundsBehavior: Flickable.StopAtBounds
    clip: true
    spacing: 5*u
    keyNavigationEnabled: false
    highlightMoveDuration: Math.min(115,K.Units.shortDuration)
    function resetPosition() {
        currentIndex=Math.max(0,sections.findIndex(entry=>entry.value===selected))
        positionViewAtIndex(currentIndex,ListView.Contain)
    }
    onActiveFocusChanged: resetPosition()
    onSelectedChanged: resetPosition()
    onModelChanged: Qt.callLater(resetPosition)
    Keys.onPressed: event=>{
        const key=event.key
        if (key===Qt.Key_Up && currentIndex===0) emojiSearch.forceActiveFocus(Qt.TabFocusReason)
        else if (key===Qt.Key_Up || key===Qt.Key_Down)
            currentIndex=Math.min(count-1,Math.max(0,currentIndex+(key===Qt.Key_Down ? 1 : -1)))
        else if (key===Qt.Key_Left) returnToGrid()
        else if ([Qt.Key_Right,Qt.Key_Return,Qt.Key_Enter,Qt.Key_Select,Qt.Key_Space].includes(key)) {
            if (!event.isAutoRepeat && sections[currentIndex]) choose(sections[currentIndex].value)
        } else return
        event.accepted=true
    }
    delegate: Item {
        id: tab
        readonly property bool handlesDpad: true
        readonly property Item emojiSearch: rail.emojiSearch
        required property int index
        required property var modelData
        readonly property bool current: rail.selected===modelData.value
        readonly property bool lit: rail.activeFocus && index===rail.currentIndex
        readonly property color ink: lit ? ui.dark ? "#081829" : "white" : current ? ui.accent : ui.fg
        width: rail.width
        height: 43*rail.u
        Accessible.role: Accessible.Button
        Accessible.name: modelData.label
        Accessible.selected: current
        Accessible.focused: lit
        Accessible.onPressAction: rail.choose(modelData.value)
        TapHandler { gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: rail.choose(tab.modelData.value) }
        HoverHandler { id: hover }
        Rectangle {
            anchors.fill: parent
            radius: 10*rail.u
            color: tab.lit ? ui.accent : tab.current ? ui.tint : hover.hovered ? ui.subtle : "transparent"
            border.width: tab.lit ? Math.ceil(2*rail.u) : 0
            border.color: ui.fg
        }
        K.Icon {
            id: badge
            anchors.left: parent.left
            anchors.leftMargin: 13*rail.u
            anchors.verticalCenter: parent.verticalCenter
            width: 21*rail.u; height: width
            source: tab.modelData.icon
            isMask: true
            color: tab.ink
        }
        C.Label {
            textFormat: Text.PlainText
            anchors.left: badge.right
            anchors.leftMargin: 10*rail.u
            anchors.right: parent.right
            anchors.rightMargin: 6*rail.u
            anchors.verticalCenter: parent.verticalCenter
            text: tab.modelData.label
            color: tab.ink
            font.pixelSize: Math.round(17*rail.u)
            font.weight: tab.current || tab.lit ? Font.DemiBold : Font.Normal
            elide: Text.ElideRight
        }
    }
}
