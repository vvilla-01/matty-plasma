import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// The system-wide notification of the server on screen. Its administrator chose
// the text and both colors. The bar shows one line, and OK or a click the rest.
Rectangle {
    id: bar
    objectName: "systemWideBar"
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property var notice: client.systemWide
    readonly property var chosen: client.systemWideColors(notice.color || "",notice.ink || "",ui.bg)
    // A bright strip that never moves is what wears an OLED panel. Protection
    // leaves the administrator's color to an edge and the icon.
    readonly property bool spare: ui.sparePanel
    readonly property color ink: spare ? ui.fg : chosen.text
    readonly property color symbol: {
        if (!spare) return ink
        // On the dark bar, a color that is too dark to see becomes that of the
        // text. A full white would wear the panel most of all.
        const seen=client.systemWideColors(String(ui.panel),chosen.back,ui.bg).text
        return Qt.colorEqual(seen,chosen.back) ? seen : ui.fg
    }
    color: spare ? ui.panel : chosen.back
    visible: client.signedIn && !!notice.mark
    implicitHeight: Math.ceil(Math.max((tv ? 46 : 36)*u,caption.implicitHeight+12*u))+edge.height
    clip: true

    function focusControls() { whole.forceActiveFocus(Qt.TabFocusReason) }
    function showWhole() { wholeText.show() }
    // The players have this key while one of them is here.
    Shortcut {
        sequence: "Ctrl+J"
        enabled: bar.visible && !ui.hasPlayback && !ui.popupFocused && !ui.mediaSurface
        onActivated: ui.focusActivity()
    }

    // Read aloud when it appears or changes, and not again for a page or a
    // server that somebody only comes back to. Never during a video or picture
    // that has the whole window.
    readonly property bool seen: visible && ui.visible && !ui.mediaSurface && ui.visibility!==Window.Minimized
    function speak() {
        const text=seen ? client.unspokenSystemWide() : ""
        if (text) bar.Accessible.announce(whole.label+". "+text)
    }
    onSeenChanged: speak()
    Connections {
        target: client
        function onSystemWideChanged() { bar.speak() }
    }

    component Control: C.AbstractButton {
        id: control
        readonly property bool nativeKeys: true
        readonly property bool lit: bar.tv && activeFocus
        // The two colors change places under the remote. They always contrast.
        readonly property color ink: lit && !bar.spare ? bar.color : bar.ink
        // A click must not take the keyboard from a message that is being written.
        focusPolicy: bar.tv ? Qt.StrongFocus : Qt.TabFocus
        hoverEnabled: true
        // The whole height of the bar can be hit. Only the highlight stays off its edges.
        topInset: 3*bar.u
        bottomInset: topInset
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        background: Rectangle {
            radius: (bar.tv ? 9 : 5)*bar.u
            color: control.lit ? (bar.spare ? ui.tint : bar.ink) :
                   control.hovered || control.down ? Qt.alpha(bar.ink,.14) : "transparent"
            border.width: control.lit && bar.spare || control.visualFocus && !bar.tv ? Math.ceil(2*bar.u) : 0
            border.color: bar.spare ? ui.accent : bar.ink
        }
        Keys.onShortcutOverride: event=>{ if (event.key===Qt.Key_Escape) event.accepted=true }
        Keys.onPressed: event=>{
            if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(event.key)) { if (!event.isAutoRepeat) click() }
            else if (event.key===Qt.Key_Space && event.isAutoRepeat) {}
            else if (event.key===Qt.Key_Left) whole.forceActiveFocus(Qt.TabFocusReason)
            else if (event.key===Qt.Key_Right) { if (away.visible) away.forceActiveFocus(Qt.TabFocusReason) }
            else if (event.key===Qt.Key_Down) ui.belowSystemWide()
            else if (event.key===Qt.Key_Up) {}
            else if ([Qt.Key_Escape,Qt.Key_Close,Qt.Key_Back].includes(event.key)) ui.returnFromActivity()
            else return
            event.accepted=true
        }
    }
    RowLayout {
        anchors.fill: parent
        anchors.bottomMargin: edge.height
        anchors.leftMargin: ui.tv ? ui.tvSafe-whole.leftPadding : 2*bar.u
        anchors.rightMargin: ui.tv ? ui.tvSafe : 6*bar.u
        spacing: 4*bar.u
        Control {
            id: whole
            objectName: "systemWideOpen"
            readonly property string label: qsTr("System-wide notification")
            Layout.fillWidth: true
            Layout.fillHeight: true
            leftPadding: 10*bar.u
            rightPadding: leftPadding
            Accessible.role: Accessible.Button
            Accessible.name: [label,bar.notice.line].filter(Boolean).join(". ")
            Accessible.description: qsTr("Show the whole text")
            onClicked: bar.showWhole()
            contentItem: RowLayout {
                spacing: 9*bar.u
                MediaGlyph {
                    glyph: "documentinfo"
                    ink: whole.lit ? whole.ink : bar.symbol
                    Layout.preferredWidth: Math.round((bar.tv ? 24 : 18)*bar.u)
                    Layout.preferredHeight: Layout.preferredWidth
                }
                C.Label {
                    id: caption
                    objectName: "systemWideLine"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: bar.notice.line || whole.label
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    maximumLineCount: 1
                    color: whole.ink
                    font.pixelSize: Math.round((bar.tv ? 18 : 14)*bar.u)
                    font.weight: Font.Medium
                }
            }
        }
        Control {
            id: away
            objectName: "systemWideDismiss"
            visible: !!bar.notice.canDismiss
            implicitWidth: Math.round((bar.tv ? 46 : 36)*bar.u)
            Layout.fillHeight: true
            padding: (bar.tv ? 13 : 10)*bar.u
            Accessible.role: Accessible.Button
            Accessible.name: qsTr("Dismiss system-wide notification")
            C.ToolTip.visible: hovered || lit
            C.ToolTip.text: qsTr("Dismiss")
            C.ToolTip.delay: bar.tv ? 200 : 450
            onClicked: client.dismissSystemWide()
            onVisibleChanged: if (!visible && activeFocus && bar.visible) bar.focusControls()
            contentItem: MediaGlyph { glyph: "window-close"; ink: away.ink }
        }
    }
    Rectangle {
        id: edge
        objectName: "systemWideEdge"
        anchors.bottom: parent.bottom
        width: parent.width
        height: bar.spare ? Math.ceil(2*bar.u) : 1
        color: bar.spare ? bar.chosen.back : ui.line
    }
    SystemWideText { id: wholeText }
}
