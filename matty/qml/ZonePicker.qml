pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// Every time zone this computer knows, its own first.
C.Dialog {
    id: picker
    objectName: "zonePicker"
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    readonly property var hours: plugin.workHours
    // A holiday can also be where the reader works. That is the first row then, and no zone.
    property bool same: false
    property string chosen: ""
    property real now: 0
    signal picked(string zone)

    function choose(zone, orSame=false) {
        chosen = zone
        same = orSame
        query.clear()
        fill()
        open()
    }
    function fill() {
        const words = query.text.trim()
        list.model = (same && !words ? [""] : []).concat(hours.find(words, chosen))
        list.currentIndex = words ? 0 : Math.max(0, list.model.indexOf(chosen))
        list.positionViewAtBeginning()
    }
    function take(index) {
        if (index < 0 || index >= list.count) return
        picked(list.model[index])
        close()
    }
    title: qsTr("Time zone")
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    popupType: C.Popup.Item
    width: Math.min((tv ? 600 : 420)*u, ui.width - 36)
    height: Math.min((tv ? 520 : 480)*u, ui.height - 36)
    padding: 16*u
    modal: true
    focus: true
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    background: Rectangle { radius: 12*picker.u; color: ui.bg; border.color: ui.line }
    // A remote starts in the list, where a text field would open its keyboard.
    onOpened: (tv ? list : query).forceActiveFocus(Qt.TabFocusReason)
    onAboutToShow: now = Date.now()
    Timer { interval: 15000; repeat: true; running: picker.visible; onTriggered: picker.now = Date.now() }

    component Words: C.Label {
        textFormat: Text.PlainText
        color: ui.fg
        elide: Text.ElideRight
        font.pixelSize: Math.round((picker.tv ? 17 : 14)*picker.u)
    }
    header: Words {
        text: picker.title
        font.pixelSize: Math.round((picker.tv ? 24 : 19)*picker.u)
        font.weight: Font.DemiBold
        topPadding: picker.padding
        leftPadding: picker.padding
        rightPadding: picker.padding
    }
    contentItem: ColumnLayout {
        spacing: 10*picker.u
        C.TextField {
            id: query
            objectName: "zoneSearch"
            readonly property Item tvDown: list
            readonly property Item tvUp: query
            Layout.fillWidth: true
            Layout.minimumHeight: picker.tv ? 42*picker.u : implicitHeight
            font.pixelSize: Math.round((picker.tv ? 17 : 14)*picker.u)
            placeholderText: qsTr("Search for a city")
            Accessible.name: qsTr("Search time zones")
            maximumLength: 64
            onTextChanged: if (picker.visible) picker.fill()
            onAccepted: picker.take(list.currentIndex)
            Keys.onDownPressed: list.forceActiveFocus(Qt.TabFocusReason)
        }
        ListView {
            id: list
            objectName: "zoneList"
            readonly property bool handlesDpad: true
            Layout.fillWidth: true
            Layout.fillHeight: true
            activeFocusOnTab: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            highlightMoveDuration: 0
            spacing: 2*picker.u
            WheelScroll { view: list }
            Keys.onPressed: event => {
                const page = Math.max(1, Math.floor(height/(46*picker.u)) - 1)
                const go = index => { currentIndex = Math.max(0, Math.min(count - 1, index)) }
                if ([Qt.Key_Select, Qt.Key_Enter, Qt.Key_Return, Qt.Key_Space].includes(event.key)) {
                    if (!event.isAutoRepeat) picker.take(currentIndex)
                } else if (event.key === Qt.Key_Up) {
                    if (currentIndex > 0) go(currentIndex - 1)
                    else query.forceActiveFocus(Qt.TabFocusReason)
                } else if (event.key === Qt.Key_Down) go(currentIndex + 1)
                else if (event.key === Qt.Key_PageUp) go(currentIndex - page)
                else if (event.key === Qt.Key_PageDown) go(currentIndex + page)
                else if (event.key === Qt.Key_Left || event.key === Qt.Key_Right) return void (event.accepted = true)
                else return
                event.accepted = true
            }
            delegate: C.ItemDelegate {
                id: row
                // The list hands its focus to the row it is at.
                readonly property bool handlesDpad: true
                required property int index
                required property string modelData
                readonly property string zone: modelData || picker.hours.zone
                readonly property var there: picker.hours.place(zone)
                readonly property string name: modelData ? there.name : qsTr("Same as your free times")
                readonly property string where: !modelData ? there.name :
                    modelData === picker.hours.here ? qsTr("This device") : there.region
                readonly property bool lit: picker.tv && list.activeFocus && ListView.isCurrentItem
                readonly property color ink: !lit ? ui.fg : ui.accent.hslLightness > .56 ? "#09172a" : "white"
                objectName: "zone" + index
                width: list.width - (picker.tv ? 0 : 12*picker.u)
                height: Math.round((picker.tv ? 48 : 36)*picker.u)
                focusPolicy: Qt.NoFocus
                leftInset: 0; rightInset: 0; topInset: 0; bottomInset: 0
                leftPadding: 12*picker.u
                rightPadding: leftPadding
                Accessible.name: [name, where, when.text].filter(Boolean).join(", ")
                onClicked: picker.take(index)
                background: Rectangle {
                    radius: 8*picker.u
                    color: row.lit ? ui.accent : row.modelData === picker.chosen ? ui.tint :
                           row.hovered || list.activeFocus && row.ListView.isCurrentItem ? ui.subtle : "transparent"
                }
                contentItem: RowLayout {
                    spacing: 8*picker.u
                    Words { text: row.name; color: row.ink; Layout.maximumWidth: row.width*.6 }
                    Words {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: row.where
                        color: row.lit ? row.ink : ui.muted
                    }
                    Words {
                        id: when
                        text: picker.now ? picker.hours.clock(row.zone) : ""
                        color: row.lit ? row.ink : ui.muted
                    }
                }
            }
            Words {
                visible: !list.count
                anchors.centerIn: parent
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: ui.muted
                text: qsTr("Not in the list. Try a bigger city with the same time.")
            }
        }
    }
}
