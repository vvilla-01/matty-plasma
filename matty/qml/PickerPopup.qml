import QtQuick
import QtQuick.Controls as C

// A small choice under the button that asked for it: a day or a time.
C.Popup {
    id: picker
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property color onAccent: ui.accent.hslLightness > .56 ? "#09172a" : "white"
    // Has the keys while this is open.
    property Item first: null
    function openAt(button) {
        parent = button
        open()
        first?.forceActiveFocus(Qt.TabFocusReason)
    }
    y: (parent?.height ?? 0) + 5*u
    margins: 10*u
    padding: (tv ? 16 : 12)*u
    modal: true
    dim: false
    focus: true
    popupType: C.Popup.Item
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    background: Rectangle {
        radius: 12*picker.u
        color: ui.panel
        border.color: Qt.alpha(ui.fg, .22)
    }

    component Words: C.Label {
        textFormat: Text.PlainText
        color: ui.fg
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: Math.round((picker.tv ? 17 : 14)*picker.u)
    }
    // One choice of many. The keys stay with the list of them, which says where they are.
    component Choice: Item {
        id: choice
        property string text
        property bool chosen: false
        property bool current: false
        property bool between: false
        property bool marked: false
        property bool faint: false
        signal picked()
        implicitWidth: (picker.tv ? 46 : 36)*picker.u
        implicitHeight: (picker.tv ? 42 : 34)*picker.u
        Accessible.ignored: !enabled
        Accessible.role: Accessible.Button
        Accessible.name: text
        Accessible.onPressAction: picked()
        // A tap handler would let the press through to what is under the popup.
        MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: !picker.tv
            onClicked: choice.picked()
        }
        Rectangle {
            anchors.fill: parent
            anchors.margins: 1
            radius: 8*picker.u
            // On TV a filled face is where the remote is, as everywhere else.
            readonly property bool filled: picker.tv ? choice.current : choice.chosen
            color: filled ? ui.accent :
                   choice.chosen || choice.between ? ui.tint : mouse.containsMouse ? ui.subtle : "transparent"
            border.color: choice.current ? ui.fg : choice.chosen ? ui.accent : "transparent"
            border.width: choice.current ? Math.ceil((picker.tv ? 2 : 1)*picker.u) : 1
            Words {
                anchors.fill: parent
                text: choice.text
                color: parent.filled ? picker.onAccent :
                       !choice.enabled ? Qt.alpha(ui.muted, .35) : choice.faint ? ui.muted : choice.marked ? ui.accent : ui.fg
                font.weight: choice.chosen || choice.marked ? Font.DemiBold : Font.Normal
            }
        }
    }
}
