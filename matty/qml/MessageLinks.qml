import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

C.Popup {
    id: sheet
    // Of a message, unless one of these is set.
    property bool forChannel: false
    property bool forNotification: false
    objectName: forNotification ? "notificationLinks" : forChannel ? "channelLinks" : "messageLinks"
    // Read only the current workspace's rendered links. Discard the selection
    // if a message is removed or an edit changes its destinations.
    property string postId
    property string channelId
    signal chosenElsewhere(string target)
    property var links: []
    property string chosen
    readonly property real u: ui.scale
    function source(id) {
        return forNotification ? client.systemWideText() : forChannel ? client.channelSections(id) :
               client.posts.find(p=>p.id===id)
    }
    function show(id) {
        const row=source(id)
        if (!row?.links?.length) return
        if (forChannel) channelId=id
        else if (!forNotification) postId=id
        links=row.links
        chosen=""
        open()
    }
    function label(url) {
        if (url.startsWith("matty:#")) return qsTr("Search %1").arg(url.slice(6))
        if (url.startsWith("matty:@")) return qsTr("Profile %1").arg(url.slice(6))
        if (url.startsWith("matty:~")) return qsTr("Channel %1").arg(url.slice(6))
        // Show the actual destination even when the Markdown label differs.
        return url
    }
    function valid() {
        const current=source(forChannel ? channelId : postId)?.links
        return current?.length===links.length && links.every((link,i)=>current[i]===link)
    }
    function copy(target) {
        if (forNotification) client.copyLink(target)
        else if (forChannel) client.copyChannelDestination(channelId,target)
        else client.copyDestination(postId,target)
    }
    function choose(target) {
        // Follow it from onClosed. A closing popup hands focus back when its
        // animation ends, which would take it from whatever the link opened.
        if (valid()) chosen=target
        close()
    }
    function follow() {
        const target=chosen
        chosen=""
        if (!target) return
        if (forChannel || forNotification) chosenElsewhere(target)
        else client.openPostLink(target)
    }
    Connections {
        target: client
        function onTimeline() { if (!sheet.forChannel && !sheet.forNotification && sheet.visible && !sheet.valid()) sheet.close() }
        function onNavigation() { if (sheet.forChannel && sheet.visible && !sheet.valid()) sheet.close() }
        function onSystemWideChanged() { if (sheet.forNotification && sheet.visible && !sheet.valid()) sheet.close() }
    }
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(540*u, (parent?.width || 800)-32)
    height: Math.min((parent?.height || 700)-32, (88+Math.min(links.length,6)*57)*u)
    padding: 18*u
    modal: true
    focus: true
    background: Rectangle { radius: 16*sheet.u; color: ui.bg; border.color: ui.line }
    onOpened: {
        choices.currentIndex=0
        choices.forceActiveFocus(Qt.TabFocusReason)
    }
    onClosed: { postId=""; channelId=""; links=[]; follow() }
    contentItem: ColumnLayout {
        spacing: 10*sheet.u
        RowLayout {
            Layout.fillWidth: true
            C.Label {
                Layout.fillWidth: true
                text: sheet.forNotification ? qsTr("Links") : qsTr("Links and hashtags")
                textFormat: Text.PlainText
                font.pixelSize: Math.round(21*sheet.u)
                font.weight: Font.DemiBold
                color: ui.fg
            }
            TvHint { visible: client.bigscreen; button: "→"; action: qsTr("Copy") }
            TvHint { visible: client.bigscreen; button: qsTr("Back"); action: qsTr("Close") }
            ActionIcon { visible: !client.bigscreen; glyph: "dialog-close"; tip: qsTr("Close"); onClicked: sheet.close() }
        }
        ListView {
            id: choices
            objectName: sheet.objectName.replace("Links","LinkChoices")
            readonly property bool nativeKeys: true
            Layout.fillHeight: true
            Layout.fillWidth: true
            clip: true
            model: sheet.links
            spacing: 4*sheet.u
            highlightMoveDuration: 0
            Keys.onPressed: event=>{
                if (event.matches(StandardKey.Copy) || (client.bigscreen && event.key===Qt.Key_Right)) {
                    if (!event.isAutoRepeat && currentItem) sheet.copy(currentItem.modelData)
                } else if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(event.key)) currentItem?.click()
                else return
                event.accepted=true
            }
            C.ScrollBar.vertical: C.ScrollBar {}
            WheelScroll { view: choices }
            delegate: C.AbstractButton {
                id: choice
                required property string modelData
                readonly property bool nativeKeys: true
                readonly property bool handlesDpad: true
                readonly property bool selected: ListView.isCurrentItem && choices.activeFocus
                width: choices.width
                implicitHeight: Math.max(50*sheet.u,contentItem.implicitHeight+16*sheet.u)
                horizontalPadding: 14*sheet.u
                text: sheet.label(modelData)
                background: Rectangle {
                    radius: 10*sheet.u
                    color: choice.selected ? ui.accent : choice.hovered ? ui.tint : ui.panel
                }
                contentItem: RowLayout {
                    C.Label {
                        id: caption
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: choice.text
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        font.pixelSize: Math.round((client.bigscreen ? 18 : 15)*sheet.u)
                        color: choice.selected ? (ui.accent.hslLightness>.56 ? "#09172a" : "white") : ui.fg
                    }
                    ActionIcon {
                        visible: !client.bigscreen
                        glyph: "edit-copy"
                        tip: qsTr("Copy destination")
                        ink: caption.color
                        onClicked: sheet.copy(choice.modelData)
                    }
                }
                onClicked: sheet.choose(modelData)
            }
        }
    }
}
