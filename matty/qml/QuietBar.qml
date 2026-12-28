import QtQuick
import QtQuick.Templates as T
import org.kde.kirigami as K

// The desktop scroll bar. It lies over the content, shows while the list is
// scrolled or the pointer is at its edge, and otherwise stays out of the way.
T.ScrollBar {
    id: bar
    property WheelScroll wheel: null
    readonly property bool wanted: hovered || pressed || !!wheel?.lately || !!wheel?.gesture || !!wheel?.view.moving
    readonly property bool thick: hovered || pressed
    readonly property int room: Math.round(12*ui.scale)
    // Qt only lays out a bar inside a Flickable, not one beside it in a ScrollView.
    x: vertical && !mirrored ? (parent?.width ?? 0)-width : 0
    y: vertical ? 0 : (parent?.height ?? 0)-height
    width: vertical ? room : parent?.width ?? 0
    height: vertical ? parent?.height ?? 0 : room
    padding: Math.round(2*ui.scale)
    minimumSize: Math.min(1,30*ui.scale/Math.max(1,vertical ? height : width))
    hoverEnabled: true
    z: 2
    visible: policy===T.ScrollBar.AlwaysOn || (policy===T.ScrollBar.AsNeeded && size>0 && size<1)
    opacity: wanted ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: bar.wanted ? K.Units.shortDuration : K.Units.longDuration } }
    contentItem: Item {
        Rectangle {
            property real breadth: Math.round((bar.thick ? 8 : 5)*ui.scale)
            x: bar.vertical && !bar.mirrored ? parent.width-width : 0
            y: parent.height-height
            width: bar.vertical ? breadth : parent.width
            height: bar.vertical ? parent.height : breadth
            radius: breadth/2
            color: Qt.alpha(ui.fg,bar.pressed ? .7 : bar.hovered ? .55 : .4)
            Behavior on breadth { NumberAnimation { duration: K.Units.shortDuration } }
        }
    }
}
