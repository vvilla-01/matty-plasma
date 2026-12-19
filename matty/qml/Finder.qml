import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K
C.Dialog {
    id: finder
    property string mode: "search"
    property var selected: []
    property bool grouping: false
    readonly property bool tv: client.bigscreen
    font.pixelSize: Math.round((tv ? 16 : 14)*ui.scale)
    function focusResults() {
        if (results.count) {
            if (results.currentIndex<0) results.currentIndex=0
            results.forceActiveFocus(Qt.TabFocusReason)
        } else standardButton(C.Dialog.Close).forceActiveFocus(Qt.TabFocusReason)
    }
    onClosed: searchDelay.stop()
    function clearSession() {
        searchDelay.stop()
        ui.dismissForSwitch(create)
        ui.dismissForSwitch(finder)
        query.clear()
        name.clear()
        secret.checked=false
        selected=[]
        grouping=false
    }
    onOpened: if (tv) {
        if (query.visible) query.forceActiveFocus(Qt.TabFocusReason)
        else if (threadFilter.visible) threadFilter.forceActiveFocus(Qt.TabFocusReason)
        else focusResults()
    }
    function find(kind,initial="") {
        mode = kind; grouping=false; selected=[]
        query.text=initial
        open()
        searchDelay.stop()
        client.search(mode,initial)
        if (query.visible) query.forceActiveFocus()
    }
    title: ({direct:qsTr("Direct messages"),unreadThreads:qsTr("Threads"),people:qsTr("People"),channels:qsTr("Browse channels"),teams:qsTr("Browse teams"),search:qsTr("Search messages"),pinned:qsTr("Pinned messages"),saved:qsTr("Saved messages"),threads:qsTr("Threads")})[mode]
    anchors.centerIn: parent; modal: true; focus: true
    width: Math.min(ui.width-48,620*ui.scale); height: Math.min(ui.height-48,630*ui.scale)
    standardButtons: C.Dialog.Close
    Timer { id: searchDelay; interval: 300; onTriggered: client.search(finder.mode,query.text) }
    contentItem: ColumnLayout {
        RowLayout {
            visible: ["channels","teams","search","people","direct"].includes(finder.mode)
            C.TextField {
                id: query
                objectName: "finderQuery"
                readonly property Item tvDown: createButton.visible ? createButton : groupButton.visible ? groupButton :
                    results.count ? results : finder.standardButton(C.Dialog.Close)
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                font.pixelSize: Math.round(16*ui.scale)
                placeholderText: finder.mode==="search" ? qsTr("Keywords, from:user, in:channel…") : qsTr("Find by name"); onTextEdited: searchDelay.restart(); onAccepted: client.search(finder.mode,text) }
            C.Button { id: createButton; readonly property Item tvUp: query; readonly property Item tvDown: results; visible: finder.mode==="channels"; text: qsTr("Create"); icon.name: "list-add"; onClicked: create.open() }
            C.Button { id: groupButton; readonly property Item tvUp: query; readonly property Item tvDown: startGroup.enabled ? startGroup : results; visible: finder.mode==="people"; text: qsTr("Group"); checkable: true; checked: finder.grouping; onClicked: finder.grouping=checked }
        }
        C.Button {
            id: startGroup
            readonly property Item tvDown: results
            visible: finder.grouping; enabled: finder.selected.length>=2
            text: qsTr("Start group message (%1)").arg(finder.selected.length)
            onClicked: { client.group(finder.selected); finder.close() }
        }
        C.CheckBox {
            id: threadFilter
            objectName: "unreadThreadsOnly"
            visible: ["threads","unreadThreads"].includes(finder.mode)
            text: qsTr("Unread threads only")
            checked: finder.mode==="unreadThreads"
            readonly property Item tvDown: results.count ? results : finder.standardButton(C.Dialog.Close)
            onClicked: {
                finder.mode=checked ? "unreadThreads" : "threads"
                client.search(finder.mode,"")
            }
        }
        ListView {
            id: results
            objectName: "finderResults"
            readonly property bool nativeKeys: finder.tv
            onActiveFocusChanged: if (activeFocus && count && currentIndex<0) currentIndex=0
            Keys.onPressed: event=>{
                if (!finder.tv) return
                if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return].includes(event.key)) {
                    if (currentItem) currentItem.click()
                } else if (event.key===Qt.Key_Up || event.key===Qt.Key_Left) {
                    if (event.key===Qt.Key_Up && currentIndex>0) decrementCurrentIndex()
                    else if (startGroup.visible && startGroup.enabled) startGroup.forceActiveFocus(Qt.TabFocusReason)
                    else if (threadFilter.visible) threadFilter.forceActiveFocus(Qt.TabFocusReason)
                    else if (query.visible) query.forceActiveFocus(Qt.TabFocusReason)
                    else finder.standardButton(C.Dialog.Close).forceActiveFocus(Qt.TabFocusReason)
                } else if (event.key===Qt.Key_Down || event.key===Qt.Key_Right) {
                    if (event.key===Qt.Key_Down && currentIndex<count-1) incrementCurrentIndex()
                    else finder.standardButton(C.Dialog.Close).forceActiveFocus(Qt.TabFocusReason)
                } else return
                event.accepted=true
            }
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true
            model: client.results
            C.ScrollBar.vertical: C.ScrollBar {}
            C.BusyIndicator { anchors.centerIn: parent; running: client.searching; visible: running }
            C.Label { anchors.centerIn: parent; visible: !client.searching && !results.count; text: finder.mode==="search" && !query.text ? qsTr("Search across this team") : qsTr("No results") }
            delegate: C.ItemDelegate {
                id: row
                objectName: "finderResult-"+modelData.id
                required property var modelData
                width: results.width
                implicitHeight: Math.max((finder.tv ? 46 : 36)*ui.scale, contentItem.implicitHeight+12*ui.scale)
                highlighted: finder.selected.includes(modelData.id) || (finder.tv && results.activeFocus && ListView.isCurrentItem)
                activeFocusOnTab: !finder.tv
                readonly property bool nativeKeys: finder.tv
                contentItem: ColumnLayout {
                    C.Label {
                        Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 3; textFormat: Text.PlainText
                        font.pixelSize: 15*ui.scale
                        text: row.modelData.message || row.modelData.display_name || row.modelData.username || qsTr("Attachment")
                        elide: Text.ElideRight
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        visible: threadFilter.visible
                        Repeater {
                            model: row.modelData.participants || []
                            Avatar { required property var modelData; user: modelData; size: 23*ui.scale }
                        }
                        C.Label {
                            Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                            text: qsTr("%1 replies · %2 unread · %3 mentions").arg(row.modelData.reply_count||0).arg(row.modelData.unreadReplies||0).arg(row.modelData.unreadMentions||0)
                            font.bold: !!row.modelData.unreadReplies
                        }
                    }
                    C.Label {
                        Layout.fillWidth: true; elide: Text.ElideRight; opacity: .8; textFormat: Text.PlainText
                        readonly property double timestamp: row.modelData.last_reply_at || row.modelData.create_at || 0
                        visible: !!text
                        text: finder.mode==="direct" ? (row.modelData.muted ? qsTr("Muted") : row.modelData.unread ? qsTr("Unread") : "")
                            : timestamp ? Qt.formatDateTime(new Date(timestamp),"ddd d MMM, hh:mm") : row.modelData.purpose || ""
                    }
                }
                onClicked: {
                    if (finder.grouping) {
                        if (modelData.id!==client.myId)
                            finder.selected = finder.selected.includes(modelData.id) ? finder.selected.filter(k=>k!==modelData.id) : finder.selected.concat([modelData.id])
                    } else { finder.close(); client.result(finder.mode,modelData.id) }
                }
            }
        }
    }
    C.Dialog {
        id: create
        anchors.centerIn: parent; modal: true
        title: qsTr("Create channel")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: { client.createChannel(name.text,secret.checked); finder.close() }
        ColumnLayout {
            C.TextField { id: name; placeholderText: qsTr("Channel name") }
            C.CheckBox { id: secret; text: qsTr("Private channel") }
        }
    }
}
