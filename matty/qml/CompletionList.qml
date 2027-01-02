import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

// What "@", "~", ":" and "/" offer above the chat bar of the desktop. It lies
// over the messages, with the rows of KDE's file manager: a picture, the name,
// and another ground for every other row. The chat bar keeps the focus and
// passes its keys on.
K.ShadowedRectangle {
    id: popup
    property var rows: []
    property real room: 400
    property real widest: 400
    // The row that Enter takes. The list view would choose one by itself.
    property int current: -1
    readonly property int rowHeight: Math.max(30,Math.ceil(letters.height)+9)
    signal chosen(var row)
    function move(by) {
        current=current<0 ? (by>0 ? 0 : rows.length-1) : (current+by+rows.length)%rows.length
        list.positionViewAtIndex(current,ListView.Contain)
        Accessible.announce(name(rows[current]))
    }
    function name(row) { return [row.title,row.hint].filter(Boolean).join(", ") }
    onRowsChanged: {
        current=rows[0]?.pick ? 0 : -1
        list.positionViewAtBeginning()
        // Wide enough for what it shows, and no dance with every letter that is typed.
        let wide=0
        for (const row of rows) wide=Math.max(wide,letters.advanceWidth(row.title)+small.advanceWidth(row.hint || ""))
        width=Math.min(widest,Math.max(300,Math.ceil(wide)+70))
    }
    width: 300
    height: list.height+10
    color: ui.bg
    radius: K.Units.cornerRadius
    border { width: 1; color: ui.edge }
    shadow { size: 20; yOffset: 4; color: Qt.rgba(0,0,0,ui.dark ? .6 : .25) }
    FontMetrics { id: letters; font.pixelSize: 14 }
    FontMetrics { id: small; font.pixelSize: 12 }
    // A click between two rows is not for the message below.
    MouseArea { anchors.fill: parent; hoverEnabled: true; onWheel: wheel=>wheel.accepted=true }
    ListView {
        id: list
        objectName: "completions"
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 1; rightMargin: 1 }
        // Half a row at the end shows that there is more.
        height: popup.rowHeight*Math.max(1,Math.min(count,8.5,Math.floor((popup.room-10)/popup.rowHeight)))
        clip: true
        model: popup.rows
        currentIndex: -1
        boundsBehavior: Flickable.StopAtBounds
        WheelScroll { view: list }
        delegate: C.ItemDelegate {
            id: row
            required property var modelData
            required property int index
            readonly property bool chosen: popup.current===index
            readonly property color ground: index%2 ? ui.stripe : ui.bg
            readonly property color veil: chosen ? Qt.alpha(ui.accent,.3) : hovered ? Qt.alpha(ui.fg,.07) : "transparent"
            width: ListView.view.width
            height: popup.rowHeight
            leftPadding: 9; rightPadding: 14; topPadding: 0; bottomPadding: 0
            leftInset: 0; rightInset: 0; topInset: 0; bottomInset: 0
            focusPolicy: Qt.NoFocus
            Accessible.name: popup.name(modelData)
            background: Rectangle {
                color: row.ground
                Rectangle {
                    anchors.fill: parent
                    anchors.leftMargin: 3; anchors.rightMargin: 3
                    radius: K.Units.cornerRadius
                    color: row.veil
                    border { width: row.chosen ? 1 : 0; color: ui.accent }
                }
            }
            contentItem: RowLayout {
                spacing: 9
                Item {
                    visible: !!(row.modelData.user || row.modelData.name)
                    implicitWidth: ui.barIcon; implicitHeight: ui.barIcon
                    Loader {
                        anchors.centerIn: parent
                        active: !!row.modelData.user
                        sourceComponent: Avatar { user: row.modelData.user; size: ui.barIcon; ground: Qt.tint(row.ground,row.veil) }
                    }
                    Loader {
                        anchors.fill: parent
                        active: !!row.modelData.picture
                        sourceComponent: Picture { path: "emoji/"+row.modelData.picture+"/image"; fillMode: Image.PreserveAspectFit }
                    }
                    SystemIcon {
                        anchors.centerIn: parent
                        visible: !!row.modelData.locked
                        glyph: "lock"; color: ui.muted
                        implicitWidth: ui.smallIcon; implicitHeight: ui.smallIcon
                    }
                    C.Label {
                        anchors.centerIn: parent
                        visible: !row.modelData.user && !row.modelData.picture && !row.modelData.locked
                        text: row.modelData.symbol || "#"
                        textFormat: Text.PlainText
                        font.pixelSize: 18; color: row.modelData.symbol ? ui.fg : ui.muted
                    }
                }
                C.Label {
                    text: row.modelData.title
                    textFormat: Text.PlainText; elide: Text.ElideRight; maximumLineCount: 1
                    font.pixelSize: 14; color: ui.fg
                    // What stands at the right gives way first, down to a third.
                    Layout.maximumWidth: Math.min(Math.ceil(implicitWidth),row.width-65-Math.min(hint.implicitWidth,row.width/3))
                }
                C.Label {
                    id: hint
                    text: row.modelData.hint || ""
                    textFormat: Text.PlainText; elide: Text.ElideRight; maximumLineCount: 1
                    font.pixelSize: 12; color: ui.muted
                    horizontalAlignment: Text.AlignRight
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                }
            }
            onClicked: popup.chosen(modelData)
        }
    }
}
