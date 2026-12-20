import QtQuick
import QtQuick.Controls as C

C.Menu {
    id: popup
    modal: client.bigscreen
    font.pixelSize: client.bigscreen ? Math.round(18*ui.scale) : ui.font.pixelSize
    Binding {
        target: popup; property: "background"; when: client.bigscreen
        value: Rectangle {
            color: ui.panel
            radius: 15*ui.scale
            border.color: ui.line
        }
    }
    Binding { target: popup; property: "padding"; value: Math.round(10*ui.scale); when: client.bigscreen }
    Binding { target: popup; property: "width"; value: Math.round(332*ui.scale); when: client.bigscreen }
    Binding { target: popup; property: "margins"; value: Math.round(18*ui.scale); when: client.bigscreen }
}
