import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// The whole text of the bar above the page, with links that work.
C.Dialog {
    id: sheet
    objectName: "systemWideText"
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    property var whole: ({})
    title: qsTr("System-wide notification")
    modal: true
    focus: true
    header: null
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(ui.width-32,(tv ? 640 : 560)*u)
    height: Math.min(implicitHeight,ui.height-40*u)
    padding: (tv ? 22 : 18)*u
    font.pixelSize: Math.round((tv ? 17 : 14)*u)
    enter: Transition {}
    exit: Transition {}
    closePolicy: C.Popup.CloseOnEscape
    background: Rectangle {
        color: sheet.tv ? ui.panel : ui.bg
        radius: (sheet.tv ? 18 : 12)*sheet.u
        border.color: ui.line
    }
    function show() {
        whole=client.systemWideText()
        if (whole.html===undefined) return
        page.contentY=0
        open()
    }
    function follow(target) {
        if (!visible || !whole.links?.includes(target)) return
        close()
        client.openLink(target)
    }
    onOpened: {
        // Two passes are needed, one for the width and one for the height of the wrapped text.
        body.ensurePolished()
        body.ensurePolished()
        // Start in a text that is longer than the screen, so that Down reads on.
        const first=tv && page.canScroll ? page : done
        first.forceActiveFocus(Qt.TabFocusReason)
    }
    onClosed: { destinations.close(); whole=({}) }
    Connections {
        target: client
        enabled: sheet.visible
        // The server changed it, switched it off, or is no longer on screen.
        function onSystemWideChanged() {
            const next=client.systemWideText()
            if (next.html===undefined) { sheet.close(); return }
            if (!next.links.length && links.activeFocus) done.forceActiveFocus(Qt.TabFocusReason)
            sheet.whole=next
        }
        function onEmojiChanged() { sheet.whole=client.systemWideText() }
    }
    component Control: PanelButton {
        id: action
        Layout.fillWidth: sheet.tv
        Layout.minimumWidth: 0
        onVisibleChanged: if (!visible && activeFocus && sheet.visible) done.forceActiveFocus(Qt.TabFocusReason)
        Keys.onPressed: event=>{
            const row=[links,dismiss,done].filter(button=>button.visible)
            const next=row[row.indexOf(action)+(event.key===Qt.Key_Right ? 1 : -1)]
            if ([Qt.Key_Left,Qt.Key_Right].includes(event.key)) next?.forceActiveFocus(Qt.TabFocusReason)
            else if (event.key===Qt.Key_Up) { if (page.canScroll) page.forceActiveFocus(Qt.TabFocusReason) }
            else if (event.key===Qt.Key_Select) { if (!event.isAutoRepeat) click() }
            else if (event.key!==Qt.Key_Down) return
            event.accepted=true
        }
    }
    contentItem: ColumnLayout {
        id: body
        spacing: 14*sheet.u
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2*sheet.u
            C.Label {
                Layout.fillWidth: true
                text: sheet.title
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: ui.fg
                font.pixelSize: Math.round((sheet.tv ? 24 : 19)*sheet.u)
                font.weight: Font.DemiBold
                Accessible.role: Accessible.Heading
            }
            C.Label {
                Layout.fillWidth: true
                visible: client.accounts.length>1
                text: ui.serverName
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                color: ui.muted
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: Math.min(60*sheet.u,Layout.preferredHeight)
            Layout.preferredHeight: copy.implicitHeight+2*page.anchors.margins
            color: sheet.tv ? ui.bg : ui.panel
            radius: 10*sheet.u
            border.color: page.activeFocus ? ui.accent : ui.line
            border.width: page.activeFocus ? Math.ceil(2*sheet.u) : 1
            Flickable {
                id: page
                objectName: "systemWidePage"
                readonly property bool nativeKeys: true
                readonly property bool canScroll: contentHeight>height+1
                activeFocusOnTab: canScroll || activeFocus
                // The label would give a screen reader its tags.
                Accessible.role: Accessible.StaticText
                Accessible.name: sheet.whole.words || ""
                anchors.fill: parent
                anchors.margins: 13*sheet.u
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                contentWidth: width
                contentHeight: copy.implicitHeight
                C.ScrollBar.vertical: C.ScrollBar { policy: page.canScroll ? C.ScrollBar.AlwaysOn : C.ScrollBar.AlwaysOff }
                WheelScroll { view: page }
                Keys.onPressed: event=>{
                    const step=({[Qt.Key_Up]:-.7,[Qt.Key_Down]:.7,[Qt.Key_PageUp]:-.95,[Qt.Key_PageDown]:.95})[event.key]
                    if (step>0 && atYEnd) done.forceActiveFocus(Qt.TabFocusReason)
                    else if (step) contentY=Math.max(0,Math.min(contentHeight-height,contentY+step*height))
                    else if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key) && links.visible) {
                        if (!event.isAutoRepeat) links.click()
                    } else return
                    event.accepted=true
                }
                C.Label {
                    id: copy
                    objectName: "systemWideWhole"
                    property int revision: 0
                    Accessible.ignored: true
                    width: Math.max(1,page.width-14*sheet.u)
                    textFormat: Text.RichText
                    wrapMode: Text.Wrap
                    color: ui.fg
                    font.pixelSize: Math.round((sheet.tv ? 20 : 15)*sheet.u)
                    text: {
                        const rev=revision
                        const html=(sheet.whole.html || "").replace(/color:#0000ff;/g,"color:"+ui.accent+";")
                        return sheet.whole.custom?.length ?
                            emojiEditor.inlineBody(html,sheet.whole.custom,Math.round(1.3*font.pixelSize)) : html
                    }
                    onLinkActivated: link=>sheet.follow(link)
                    HoverHandler { cursorShape: copy.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
                    Connections {
                        target: emojiEditor
                        enabled: !!sheet.whole.custom?.length
                        function onImageAvailable(key) { if (sheet.whole.custom.some(e=>e.id===key)) copy.revision++ }
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 10*sheet.u
            uniformCellSizes: sheet.tv
            Control {
                id: links
                objectName: "systemWideLinks"
                visible: !!sheet.whole.links?.length
                text: qsTr("Links (%1)").arg(sheet.whole.links?.length || 0)
                icon.name: "insert-link"
                onClicked: destinations.show("")
            }
            Item { visible: !sheet.tv; Layout.fillWidth: true }
            Control {
                id: dismiss
                objectName: "systemWideTextDismiss"
                visible: !!client.systemWide.canDismiss
                text: qsTr("Dismiss")
                onClicked: client.dismissSystemWide()
            }
            Control {
                id: done
                objectName: "systemWideClose"
                text: qsTr("Close")
                onClicked: sheet.close()
            }
        }
    }
    MessageLinks {
        id: destinations
        z: sheet.z+1
        forNotification: true
        onChosenElsewhere: target=>sheet.follow(target)
    }
}
