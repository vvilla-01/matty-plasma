pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ExtraSheet {
    id: sheet
    objectName: "bannerEditor"
    property var editor: plugin.bannerEditor
    // How wide the shown part is for its height, and what it is called.
    property real aspect: 3
    property string subject: qsTr("banner")
    readonly property var draft: editor.draft
    readonly property real ratio: (draft.width || 1) / (draft.height || 1)
    readonly property real baseWidth: Math.min(1, aspect / ratio)
    readonly property real baseHeight: Math.min(1, ratio / aspect)
    readonly property bool adjustable: !draft.gif || Math.min(baseWidth, baseHeight) >= 0.05
    readonly property real maxZoom: Math.max(1, Math.min(8, Math.max(3, baseWidth * (draft.width || 1) / 560),
        draft.gif ? Math.min(baseWidth, baseHeight) / 0.0502 : 8))
    property real zoom: 1
    property real centerX: 0.5
    property real centerY: 0.5
    property bool modified: false
    readonly property real partWidth: baseWidth / zoom
    readonly property real partHeight: baseHeight / zoom
    readonly property bool centered: zoom === 1 && centerX === 0.5 && centerY === 0.5

    title: draft.adjusting ? qsTr("Adjust %1").arg(subject) : aspect === 3 ? qsTr("Profile banner") : qsTr("Picture behind your name")
    page: true
    glyph: "image-x-generic"
    preferred: 640
    primary: draft.source ? qsTr("Save %1").arg(subject) : ""
    busy: editor.busy
    canSubmit: frame.ready && (adjustable || !draft.adjusting)
    error: editor.error || (frame.failed || (draft.gif && !draft.source) ? qsTr("Could not display this picture.") : "")
    onRejected: editor.cancel()
    onSubmitted: editor.save(modified && !centered ? frame.crop : [], modified)
    onOpened: Qt.callLater(focusFrame)

    function focusFrame() {
        if (opened && frame.enabled) frame.forceActiveFocus(Qt.TabFocusReason)
    }
    function setView(level, cx, cy) {
        zoom = Math.max(1, Math.min(maxZoom, level))
        centerX = Math.max(partWidth / 2, Math.min(1 - partWidth / 2, cx))
        centerY = Math.max(partHeight / 2, Math.min(1 - partHeight / 2, cy))
        modified = true
    }
    function move(dx, dy) {
        setView(zoom, centerX - dx * partWidth / frame.width, centerY - dy * partHeight / frame.height)
    }
    function zoomAt(level, x = frame.width / 2, y = frame.height / 2) {
        const next = Math.max(1, Math.min(maxZoom, level))
        setView(next, centerX + (x / frame.width - 0.5) * (partWidth - baseWidth / next),
                      centerY + (y / frame.height - 0.5) * (partHeight - baseHeight / next))
    }
    Connections {
        target: sheet.editor
        function onStarted() { sheet.open() }
        function onFinished() { sheet.close() }
        function onDraftChanged() {
            const c = sheet.draft.crop || []
            if (c.length === 4)
                sheet.setView(Math.max(sheet.baseWidth / c[2], sheet.baseHeight / c[3]), c[0] + c[2] / 2, c[1] + c[3] / 2)
            else sheet.setView(1, 0.5, 0.5)
            sheet.modified = false
            Qt.callLater(sheet.focusFrame)
        }
    }

    ExtraText {
        visible: !sheet.draft.source && sheet.busy
        text: qsTr("Preparing picture…")
    }
    BannerPicture {
        id: frame
        objectName: sheet.objectName === "bannerEditor" ? "bannerFrame" : "rowFrame"
        readonly property bool handlesDpad: true
        Layout.fillWidth: true
        Layout.preferredHeight: width / sheet.aspect
        visible: !!sheet.draft.source
        enabled: visible && !sheet.busy && sheet.adjustable
        activeFocusOnTab: true
        Accessible.name: qsTr("Banner preview. Move with arrows, zoom with plus and minus, press OK for controls.")
        picture: sheet.draft.source || ""
        crop: [sheet.centerX - sheet.partWidth / 2, sheet.centerY - sheet.partHeight / 2,
               sheet.partWidth, sheet.partHeight]
        Keys.onPressed: event => {
            const step = width / 12
            switch (event.key) {
            case Qt.Key_Left: sheet.move(-step, 0); break
            case Qt.Key_Right: sheet.move(step, 0); break
            case Qt.Key_Up: sheet.move(0, -step); break
            case Qt.Key_Down: sheet.move(0, step); break
            case Qt.Key_Plus: case Qt.Key_Equal: sheet.zoomAt(sheet.zoom * 1.25); break
            case Qt.Key_Minus: sheet.zoomAt(sheet.zoom / 1.25); break
            case Qt.Key_Select: case Qt.Key_Enter: case Qt.Key_Return:
                nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
                break
            default: return
            }
            event.accepted = true
        }
        PinchHandler {
            target: null
            property point lastCenter
            property real lastScale: 1
            onActiveChanged: {
                lastCenter = centroid.position
                lastScale = 1
            }
            onUpdated: {
                if (!active) return
                sheet.zoomAt(sheet.zoom * activeScale / lastScale, lastCenter.x, lastCenter.y)
                sheet.move(centroid.position.x - lastCenter.x, centroid.position.y - lastCenter.y)
                lastCenter = centroid.position
                lastScale = activeScale
            }
        }
        MouseArea {
            id: drag
            anchors.fill: parent
            property point last
            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            onPressed: mouse => {
                frame.forceActiveFocus(Qt.MouseFocusReason)
                last = Qt.point(mouse.x, mouse.y)
            }
            onPositionChanged: mouse => {
                if (!pressed) return
                sheet.move(mouse.x - last.x, mouse.y - last.y)
                last = Qt.point(mouse.x, mouse.y)
            }
            onDoubleClicked: mouse => sheet.zoomAt(sheet.zoom > 1.01 ? 1 : 2, mouse.x, mouse.y)
            onWheel: wheel => {
                sheet.zoomAt(sheet.zoom * Math.pow(1.15, wheel.angleDelta.y / 120), wheel.x, wheel.y)
                wheel.accepted = true
            }
        }
        Repeater {
            model: drag.pressed ? 2 : 0
            delegate: Item {
                required property int index
                anchors.fill: parent
                Rectangle { x: parent.width * (parent.index + 1) / 3; width: 1; height: parent.height; color: "#90ffffff" }
                Rectangle { y: parent.height * (parent.index + 1) / 3; width: parent.width; height: 1; color: "#90ffffff" }
            }
        }
        Rectangle {
            anchors.fill: parent
            color: "transparent"
            border.width: frame.activeFocus ? 2 : 1
            border.color: frame.activeFocus ? ui.accent : ui.line
        }
    }
    RowLayout {
        visible: !!sheet.draft.source && sheet.adjustable
        enabled: !sheet.busy
        Layout.fillWidth: true
        Label { text: qsTr("Zoom"); color: ui.fg }
        Slider {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Accessible.name: qsTr("Zoom")
            from: 1
            to: sheet.maxZoom
            enabled: to > from
            value: sheet.zoom
            stepSize: 0.05
            onMoved: sheet.zoomAt(value)
        }
        Label { textFormat: Text.PlainText; text: Math.round(sheet.zoom * 100) + "%"; color: ui.fg }
        PanelButton {
            mediaAction: true
            text: qsTr("Reset")
            icon.name: "edit-undo"
            onClicked: sheet.setView(1, 0.5, 0.5)
        }
    }
    ExtraText {
        visible: !!sheet.draft.source
        color: ui.muted
        text: !sheet.adjustable ? qsTr("This GIF is too tall to crop. Only its center can be shown.") :
              client.bigscreen ? qsTr("Use the arrows to move the picture. Press OK to reach the controls.") :
                                 qsTr("Drag or use the arrow keys to move. Scroll or press + and − to zoom.")
    }
    ExtraText {
        visible: !!sheet.draft.gif && !sheet.draft.adjusting
        text: qsTr("The full GIF will be shared, including parts outside the frame.")
    }
}
