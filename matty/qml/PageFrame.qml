import QtQuick

// Lets a dialog with a layout of its own fill the television, as ExtraSheet.qml does with a form.
// It brings a PageTop and a PageFoot itself.
Item {
    id: frame
    required property var popup
    property bool on: client.bigscreen
    readonly property real edge: Math.min(ui.tvSafe, ui.height*.056)
    // Below the head and over the foot, where these are not part of the content.
    property real above: edge
    property real below: edge
    visible: false
    Binding { target: frame.popup; property: "width"; value: ui.width; when: frame.on }
    Binding { target: frame.popup; property: "height"; value: ui.height; when: frame.on }
    Binding { target: frame.popup; property: "margins"; value: 0; when: frame.on }
    Binding { target: frame.popup; property: "padding"; value: frame.edge; when: frame.on }
    Binding { target: frame.popup; property: "topPadding"; value: frame.above; when: frame.on }
    Binding { target: frame.popup; property: "bottomPadding"; value: frame.below; when: frame.on }
}
