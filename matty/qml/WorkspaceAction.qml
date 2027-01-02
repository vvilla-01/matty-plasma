import QtQuick
import QtQuick.Controls as C

C.MenuItem {
    id: entry
    // On X11 the menu can appear under a parked cursor and steal D-pad focus.
    Binding { target: entry; property: "hoverEnabled"; value: false; when: client.bigscreen }
    readonly property bool lit: activeFocus || highlighted || down
    readonly property color ink: lit ? ui.dark ? "#07182a" : "white" : ui.fg
    Binding { target: entry.background; property: "visible"; value: !client.bigscreen }
    Binding { target: entry.contentItem; property: "opacity"; value: 0; when: client.bigscreen }
    Binding { target: entry; property: "implicitHeight"; value: Math.round(43*ui.scale); when: client.bigscreen }
    // The next one up or down in the menu. The order of the focus is the one in which they came in.
    function tvStep(key) {
        const way=key===Qt.Key_Down ? 1 : key===Qt.Key_Up ? -1 : 0, many=menu?.count ?? 0
        let at=0
        while (at<many && menu.itemAt(at)!==entry) ++at
        if (!way || at===many) return false
        for (let i=1; i<many; ++i) {
            const to=(at+way*i+many)%many, next=menu.itemAt(to)
            if (!next?.tvStep || !next.visible || !next.enabled) continue
            menu.currentIndex=to
            next.forceActiveFocus(Qt.TabFocusReason)
            break
        }
        return true
    }
    Rectangle {
        anchors.fill: parent
        visible: client.bigscreen
        color: entry.lit ? ui.accent : entry.hovered ? ui.subtle : ui.panel
        radius: Math.round(9*ui.scale)
        opacity: entry.enabled ? 1 : .45
        MediaGlyph {
            id: icon
            tv: true
            x: Math.round(13*ui.scale)
            anchors.verticalCenter: parent.verticalCenter
            width: Math.round(26*ui.scale); height: width
            glyph: entry.icon.name || "go-next"
            ink: entry.ink
        }
        C.Label {
            anchors { verticalCenter: parent.verticalCenter; left: icon.right; right: parent.right; margins: 12*ui.scale }
            text: entry.text
            textFormat: Text.PlainText
            elide: Text.ElideRight
            maximumLineCount: 1
            font.pixelSize: Math.round(18*ui.scale)
            font.weight: entry.lit ? Font.DemiBold : Font.Normal
            color: entry.ink
        }
    }
}
