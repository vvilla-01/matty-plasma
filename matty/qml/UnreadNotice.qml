import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// The signal only carries a session-bound row ID. No post text, notification
// history, or focusable popup on top of a dialog, call or playing stream.
Rectangle {
    id: notice
    objectName: "unreadNotice"
    parent: C.Overlay.overlay
    z: 500
    anchors.horizontalCenter: parent.horizontalCenter
    y: 16*u
    readonly property real u: ui.scale
    property string rowId: ""
    readonly property var row: rowId ? client.unreadRows.find(r=>r.id===rowId) : null
    readonly property bool tagged: !!row?.mentions
    readonly property bool showLocation: client.settings.previews && !!row
    readonly property bool allowed: client.settings.notifications && client.settings.activityBanners && client.signedIn && ui.active &&
                                    !ui.quitting && !ui.launching && !(finder.visible && finder.unread)
    onAllowedChanged: if (!allowed) rowId=""
    visible: opacity>0 && !!row && allowed
    opacity: lifetime.running && row && allowed ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: 160 } }
    color: "#f51a253b"
    border.color: tagged ? "#fe92a7" : "#799ed2"
    border.width: Math.max(1,u)
    width: Math.min(ui.width-24*u, Math.max(240*u, Math.min(458*u,content.implicitWidth+36*u)))
    height: content.implicitHeight+21*u
    radius: 16*u
    Accessible.role: Accessible.StaticText
    Accessible.name: title.text+" "+location.text
    Timer { id: lifetime; interval: 8000 }
    Timer { id: quiet; interval: 20000 }
    Connections {
        target: client
        function onUnreadArrived(key) {
            if (!notice.allowed) return
            const item=client.unreadRows.find(r=>r.id===key)
            if (!item) return
            if (lifetime.running && notice.row && (notice.tagged || !item.mentions)) return
            if (!item.mentions && !item.direct && (quiet.running || chat.readingChat || ui.mediaSurface)) return
            notice.rowId=key
            lifetime.interval=item.mentions ? 8000 : 5500
            lifetime.restart()
            quiet.restart()
        }
        function onUnreadChanged() {
            if (notice.rowId && !client.unreadRows.some(r=>r.id===notice.rowId)) notice.rowId=""
        }
    }
    RowLayout {
        id: content
        anchors.centerIn: parent
        width: parent.width-32*notice.u
        spacing: 13*notice.u
        Rectangle {
            implicitWidth: 37*notice.u; implicitHeight: implicitWidth; radius: width/2
            color: notice.tagged ? "#c02749" : "#215a92"
            C.Label {
                textFormat: Text.PlainText
                anchors.centerIn: parent
                text: notice.tagged ? "@" : "●"
                color: "white"; font.weight: Font.Bold; font.pixelSize: (notice.tagged ? 22 : 14)*notice.u
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1*notice.u
            C.Label {
                textFormat: Text.PlainText
                id: title
                Layout.fillWidth: true
                color: "#ffffff"; font.weight: Font.DemiBold; font.pixelSize: (ui.tv ? 19 : 16)*notice.u
                text: notice.tagged ? qsTr("You were mentioned") :
                      notice.row?.direct ? qsTr("New direct message") :
                      notice.row?.thread ? qsTr("New thread reply") : qsTr("New message")
                elide: Text.ElideRight
            }
            C.Label {
                id: location
                objectName: "unreadNoticeLocation"
                Layout.fillWidth: true
                text: notice.showLocation ? [notice.row.label,notice.row.siteName].filter(Boolean).join("   ·   ") :
                      qsTr("Open Unread to catch up")
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: "#d1def6"; font.pixelSize: (ui.tv ? 16 : 14)*notice.u
            }
        }
    }
}
