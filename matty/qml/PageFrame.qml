import QtQuick

// Lets a dialog with a layout of its own fill the television, as ExtraSheet.qml does with a form.
// It brings a PageTop and a PageFoot itself, and a width and a height for its window. After a change
// of the layout Qt gives back what was said there, and has nothing to give back where nothing was.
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
    Binding { target: frame.popup; property: "topPadding"; value: frame.on ? frame.above : frame.popup.padding }
    Binding { target: frame.popup; property: "bottomPadding"; value: frame.on ? frame.below : frame.popup.padding }
}
