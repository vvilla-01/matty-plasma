pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: picker
    objectName: "tvMediaPicker"
    signal otherFiles()
    signal restoreFocus()
    readonly property var library: client.mediaPicker
    readonly property real u: Math.min(ui.scale, width/880, height/460)
    readonly property var places: [qsTr("Recent"), qsTr("Pictures"), qsTr("Videos"),
                                   qsTr("Downloads"), qsTr("Other files…"), qsTr("Cancel")]
    readonly property var icons: ["document-open-recent","image-x-generic","video-x-generic",
                                  "document-save","folder","go-previous"]
    property bool useDialog: false
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: (parent?.width || 1024)*.93
    height: (parent?.height || 570)*.91
    padding: 21*u
    modal: true
    focus: true
    closePolicy: Popup.NoAutoClose
    Overlay.modal: Rectangle { color: "#b0050810" }
    background: Rectangle { color: ui.bg; radius: 22*picker.u; border.color: ui.line }
    onOpened: {
        useDialog=false
        keys.zone="places"
        keys.enterGrid=true
        keys.place=0
        keys.forceActiveFocus(Qt.TabFocusReason)
        library.begin()
    }
    onClosed: {
        library.clear()
        if (useDialog) otherFiles()
        else restoreFocus()
    }

    contentItem: Item {
        id: keys
        objectName: "mediaControls"
        readonly property bool nativeKeys: true
        property int place: 0
        property string zone: "places"
        property bool enterGrid: true
        readonly property int tile: tiles.currentIndex
        function focusTile(row) {
            if (row<0 || row>=tiles.count) return
            zone="grid"
            tiles.currentIndex=row
            tiles.positionViewAtIndex(row,GridView.Contain)
        }
        function openPlace(row) {
            place=row
            zone="places"
            if (row<4) {
                enterGrid=true
                picker.library.choose(row)
            } else if (row===4) {
                if (picker.library.picked) return
                picker.useDialog=true
                picker.close()
            } else picker.close()
        }
        function back() {
            enterGrid=true
            if (!picker.library.up()) picker.close()
        }
        function confirm() {
            if (picker.library.attach()) picker.close()
        }
        function navigate(key,repeat) {
            const count=tiles.count, cols=tiles.columns
            if ([Qt.Key_Back,Qt.Key_Escape,Qt.Key_Backspace].includes(key)) {
                if (!repeat) back()
            } else if ([Qt.Key_Return,Qt.Key_Enter,Qt.Key_Select,Qt.Key_Space].includes(key)) {
                if (repeat) return
                if (zone==="attach") confirm()
                else if (zone==="places") openPlace(place)
                else {
                    enterGrid=true
                    picker.library.toggle(tile)
                }
            } else if (zone==="attach") {
                if (key===Qt.Key_Left || !count) zone="places"
                else if (key===Qt.Key_Down) focusTile(Math.max(0,tile))
            } else if (zone==="places") {
                enterGrid=false
                if (key===Qt.Key_Up && place===0 && picker.library.picked) zone="attach"
                else if (key===Qt.Key_Up) place=Math.max(0,place-1)
                else if (key===Qt.Key_Down) place=Math.min(picker.places.length-1,place+1)
                else if (key===Qt.Key_Right) {
                    if (count) focusTile(Math.max(0,tile))
                    else if (picker.library.picked) zone="attach"
                }
            } else if (key===Qt.Key_Left && tile%cols===0) {
                place=picker.library.album
                zone="places"
            } else if (key===Qt.Key_Left) focusTile(tile-1)
            else if (key===Qt.Key_Right && tile%cols!==cols-1) focusTile(tile+1)
            else if (key===Qt.Key_Down && (Math.floor(tile/cols)+1)*cols<count)
                focusTile(Math.min(tile+cols,count-1))
            else if (key===Qt.Key_Up && tile<cols && picker.library.picked) zone="attach"
            else if (key===Qt.Key_Up) focusTile(tile-cols)
        }
        Keys.onPressed: event => {
            if (![Qt.Key_Left,Qt.Key_Right,Qt.Key_Up,Qt.Key_Down,Qt.Key_Select,Qt.Key_Return,
                  Qt.Key_Enter,Qt.Key_Space,Qt.Key_Escape,Qt.Key_Back,Qt.Key_Backspace].includes(event.key)) return
            event.accepted=true
            navigate(event.key,event.isAutoRepeat)
        }
        Connections {
            target: picker.library
            function onReady(row) {
                tiles.positionViewAtBeginning()
                tiles.currentIndex=row
                if (keys.enterGrid && row>=0) keys.focusTile(row)
                else if (row<0 && keys.zone==="grid") keys.zone="places"
            }
        }
        ColumnLayout {
            anchors.fill: parent
            spacing: 12*picker.u
            RowLayout {
                Layout.fillWidth: true
                spacing: 14*picker.u
                MediaGlyph { glyph: "mail-attachment"; ink: ui.accent; Layout.preferredWidth: 30*picker.u; Layout.preferredHeight: 30*picker.u }
                Label {
                    text: picker.library.folder || (picker.library.album===0 ? qsTr("Recent media") : picker.places[picker.library.album])
                    textFormat: Text.PlainText
                    font.pixelSize: 26*picker.u; font.bold: true; color: ui.fg
                    elide: Text.ElideMiddle
                    Layout.fillWidth: true
                }
                Rectangle {
                    id: attachButton
                    objectName: "mediaAttach"
                    Layout.preferredWidth: 170*picker.u; Layout.preferredHeight: 46*picker.u
                    radius: height/2
                    color: picker.library.picked ? ui.accent : ui.subtle
                    border.color: keys.zone==="attach" ? ui.fg : "transparent"
                    border.width: 3*picker.u
                    enabled: picker.library.picked>0
                    Accessible.role: Accessible.Button
                    Accessible.name: attachLabel.text
                    Accessible.onPressAction: keys.confirm()
                    Label {
                        textFormat: Text.PlainText
                        id: attachLabel
                        anchors.centerIn: parent
                        font.bold: true; font.pixelSize: 19*picker.u
                        color: attachButton.enabled ? ui.bg : ui.muted
                        text: picker.library.picked ? qsTr("Attach (%1)").arg(picker.library.picked) : qsTr("Attach")
                    }
                    TapHandler { gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: keys.confirm() }
                }
            }
            RowLayout {
                Layout.fillHeight: true
                spacing: 14*picker.u
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop
                    spacing: 6*picker.u
                    Repeater {
                        model: picker.places
                        delegate: Rectangle {
                            id: location
                            required property int index
                            required property string modelData
                            readonly property bool current: keys.zone==="places" && keys.place===index
                            Layout.preferredWidth: 190*picker.u
                            Layout.preferredHeight: 48*picker.u
                            radius: 13*picker.u
                            color: current ? ui.tint : picker.library.album===index ? ui.subtle : "transparent"
                            border.color: current ? ui.accent : "transparent"; border.width: 3*picker.u
                            Accessible.role: Accessible.Button
                            Accessible.name: modelData
                            opacity: index===4 && picker.library.picked && !current ? .55 : 1
                            Accessible.onPressAction: keys.openPlace(index)
                            Row {
                                anchors.verticalCenter: parent.verticalCenter
                                x: 13*picker.u; spacing: 11*picker.u
                                MediaGlyph {
                                    width: 23*picker.u; height: width
                                    glyph: picker.icons[location.index]
                                    ink: location.current ? ui.accent : ui.fg
                                }
                                Label {
                                    textFormat: Text.PlainText
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: location.modelData; color: ui.fg
                                    font.pixelSize: 17*picker.u; font.bold: location.current
                                }
                            }
                            TapHandler { gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: keys.openPlace(location.index) }
                        }
                    }
                }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    BusyIndicator { anchors.centerIn: parent; running: picker.library.loading }
                    Label {
                        anchors.centerIn: parent
                        visible: !picker.library.loading && !tiles.count
                        text: qsTr("No media here. Choose another folder.")
                        color: ui.muted; font.pixelSize: 18*picker.u
                    }
                    GridView {
                        id: tiles
                        objectName: "mediaGrid"
                        anchors.fill: parent
                        clip: true
                        model: picker.library
                        readonly property int columns: 4
                        cellWidth: Math.floor(width/columns)
                        cellHeight: Math.floor(height/2)
                        keyNavigationEnabled: false
                        boundsBehavior: Flickable.StopAtBounds
                        cacheBuffer: 0
                        ScrollBar.vertical: ScrollBar { width: 4*picker.u }
                        delegate: Item {
                            id: cell
                            required property int index
                            required property string fileLabel
                            required property string detail
                            required property string kind
                            required property string thumbnail
                            required property bool chosen
                            readonly property bool current: keys.zone==="grid" && GridView.isCurrentItem
                            width: tiles.cellWidth
                            height: tiles.cellHeight
                            Accessible.role: kind==="folder" ? Accessible.Button : Accessible.CheckBox
                            Accessible.name: fileLabel
                            Accessible.checked: chosen
                            Accessible.onPressAction: picker.library.toggle(index)
                            Rectangle {
                                anchors.fill: parent
                                anchors.margins: 4*picker.u
                                color: cell.chosen ? ui.tint : ui.panel
                                radius: 13*picker.u
                                border.width: (cell.current ? 3 : 1)*picker.u
                                border.color: cell.current ? ui.accent : ui.line
                                Item {
                                    anchors { left: parent.left; right: parent.right; top: parent.top; bottom: caption.top; margins: 8*picker.u }
                                    Image {
                                        id: art
                                        anchors.fill: parent
                                        source: cell.thumbnail; cache: false
                                        fillMode: Image.PreserveAspectFit
                                    }
                                    MediaGlyph {
                                        visible: art.status!==Image.Ready
                                        anchors.centerIn: parent
                                        width: 46*picker.u; height: width
                                        ink: ui.muted
                                        glyph: cell.kind==="folder" ? "folder" : cell.kind==="video" ? "video-x-generic" :
                                                cell.kind==="audio" ? "audio-headphones" : "image-x-generic"
                                    }
                                    Rectangle {
                                        visible: cell.kind==="video" || cell.chosen
                                        anchors { right: parent.right; top: parent.top }
                                        height: 29*picker.u; width: height; radius: height/2
                                        color: cell.chosen ? ui.accent : "#c0000000"
                                        MediaGlyph {
                                            anchors.centerIn: parent
                                            width: 18*picker.u; height: width
                                            glyph: cell.chosen ? "checkmark" : "media-playback-start"
                                            ink: cell.chosen ? ui.bg : "white"
                                        }
                                    }
                                }
                                Label {
                                    id: caption
                                    anchors { bottom: parent.bottom; left: parent.left; right: parent.right; margins: 9*picker.u }
                                    text: cell.fileLabel; textFormat: Text.PlainText
                                    horizontalAlignment: Text.AlignHCenter; elide: Text.ElideMiddle
                                    color: ui.fg; font.pixelSize: 15*picker.u; font.bold: cell.current
                                }
                            }
                            TapHandler {
                                gesturePolicy: TapHandler.ReleaseWithinBounds
                                onTapped: {
                                    keys.focusTile(cell.index)
                                    keys.enterGrid=true
                                    picker.library.toggle(cell.index)
                                }
                            }
                        }
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                text: keys.zone==="places" && keys.place===4 && picker.library.picked
                      ? qsTr("Attach or deselect your media before choosing other files.")
                      : picker.library.message || (keys.zone==="grid" && tiles.currentItem
                      ? [tiles.currentItem.fileLabel,tiles.currentItem.detail].filter(Boolean).join("   ·   ")
                      : qsTr("Pictures and Videos first"))
                textFormat: Text.PlainText; elide: Text.ElideMiddle
                font.pixelSize: 16*picker.u; color: picker.library.message ? ui.accent : ui.fg
            }
            Label {
                Layout.fillWidth: true
                text: qsTr("OK   Select     ·     ↑   Attach from first row     ·     ←   Folders     ·     Back   Return")
                color: ui.muted; font.pixelSize: 15*picker.u; elide: Text.ElideRight
            }
        }
    }
}
