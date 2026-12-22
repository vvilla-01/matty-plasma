import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K

// Edit a single route without contacting Qubes or changing its parent route.
C.Dialog {
    id: sheet
    readonly property bool tv: client.bigscreen
    readonly property real u: ui.scale
    property Item origin: null
    readonly property Item inheritFrom: origin?.inheritFrom ?? null
    readonly property bool inherits: !!inheritFrom && mode.currentIndex===0
    readonly property int kind: mode.currentIndex - (inheritFrom ? 1 : 0)
    readonly property bool named: kind===1 || kind===2
    readonly property string target: inherits ? "" : kind===0 ? "@dispvm" :
                                     kind===1 ? "@dispvm:"+name.text : name.text
    readonly property bool valid: visible && !!origin && !!client.settings.disposableLinks &&
                                  mode.currentIndex>=0 && (!named || (!!name.text && !name.text.startsWith("@"))) &&
                                  client.validQubeTarget(target)

    function edit(button) {
        origin=button
        const saved=button.destination
        const template=saved.startsWith("@dispvm:")
        const offset=inheritFrom ? 1 : 0
        mode.currentIndex=!saved ? 0 : offset+(saved==="@dispvm" ? 0 : template ? 1 : 2)
        name.text=template ? saved.slice(8) : named ? saved : ""
        open()
    }
    function advance() {
        if (named) name.forceActiveFocus(Qt.TabFocusReason)
        else save.takeFocus()
    }
    function commit() {
        if (!valid) return
        client.setting(origin.key,target)
        accept()
    }

    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min((tv ? 610 : 490)*u,ui.width-44)
    padding: tv ? 25*u : 18
    modal: true
    focus: true
    closePolicy: C.Popup.CloseOnEscape
    enter: Transition {}
    exit: Transition {}
    title: origin?.label ?? ""
    onOpened: mode.forceActiveFocus(Qt.TabFocusReason)
    onClosed: {
        const button=origin
        origin=null
        name.clear()
        if (button?.visible && button.enabled) button.forceActiveFocus(Qt.TabFocusReason)
    }
    background: Rectangle {
        color: sheet.tv ? ui.panel : sheet.palette.window
        radius: (sheet.tv ? 20 : 8)*sheet.u
        border.color: sheet.tv ? ui.line : sheet.palette.mid
    }
    header: C.Label {
        textFormat: Text.PlainText
        text: sheet.title
        color: sheet.tv ? ui.fg : sheet.palette.windowText
        font.pixelSize: Math.round((sheet.tv ? 24 : 18)*sheet.u)
        font.weight: Font.DemiBold
        leftPadding: sheet.padding; rightPadding: leftPadding; topPadding: leftPadding
    }
    component Note: C.Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        color: sheet.tv ? ui.muted : sheet.palette.windowText
        font.pixelSize: Math.round((sheet.tv ? 17 : 14)*sheet.u)
    }
    contentItem: ColumnLayout {
        spacing: (sheet.tv ? 14 : 10)*sheet.u
        Note { text: sheet.origin?.description ?? "" }
        C.ComboBox {
            id: mode
            objectName: "qubeRouteMode"
            readonly property bool handlesDpad: sheet.tv
            readonly property color ink: !activeFocus ? ui.fg :
                                         ui.accent.hslLightness>.56 ? "#09172a" : "white"
            Accessible.name: qsTr("Destination type")
            model: {
                const types=[qsTr("Default disposable"),qsTr("Disposable from a template"),qsTr("Existing qube")]
                if (sheet.inheritFrom) types.unshift(qsTr("Same as %1").arg(sheet.inheritFrom.label))
                return types
            }
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.minimumHeight: sheet.tv ? 50*sheet.u : 0
            function cycle(step) { currentIndex=(currentIndex+step+count)%count }
            Keys.onPressed: event=>{
                if (!sheet.tv) return
                const key=event.key
                if (key===Qt.Key_Left || key===Qt.Key_Right) {
                    cycle(key===Qt.Key_Left ? -1 : 1)
                    ui.playCue("move")
                } else if (key===Qt.Key_Up) cancel.takeFocus()
                else if (key===Qt.Key_Down || [Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return,Qt.Key_Space].includes(key)) {
                    if (!event.isAutoRepeat) sheet.advance()
                } else return
                event.accepted=true
            }
            Binding { target: mode.background; property: "visible"; value: false; when: sheet.tv }
            Binding { target: mode.indicator; property: "visible"; value: false; when: sheet.tv }
            Binding { target: mode.contentItem; property: "visible"; value: false; when: sheet.tv }
            Rectangle {
                anchors.fill: parent
                visible: sheet.tv
                color: mode.activeFocus ? ui.accent : ui.subtle
                radius: 10*sheet.u
                border.color: mode.activeFocus ? ui.fg : ui.line
                border.width: mode.activeFocus ? Math.ceil(2*sheet.u) : 1
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 11*sheet.u
                    K.Icon { source: "go-previous"; isMask: true; color: mode.ink; implicitWidth: 24*sheet.u; implicitHeight: implicitWidth }
                    C.Label {
                        textFormat: Text.PlainText
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: mode.currentText
                        color: mode.ink
                        horizontalAlignment: Text.AlignHCenter
                        font.pixelSize: Math.round(18*sheet.u)
                        elide: Text.ElideRight
                    }
                    K.Icon { source: "go-next"; isMask: true; color: mode.ink; implicitWidth: 24*sheet.u; implicitHeight: implicitWidth }
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: mouse=>{
                        mode.forceActiveFocus(Qt.MouseFocusReason)
                        mode.cycle(mouse.x<width/2 ? -1 : 1)
                    }
                }
            }
        }
        Note {
            text: sheet.inherits ? qsTr("Current destination from %1 is %2.").arg(sheet.inheritFrom.label).arg(sheet.inheritFrom.resolved) :
                  sheet.kind===0 ? qsTr("Qubes creates a fresh disposable using the system default.") :
                  sheet.kind===1 ? qsTr("Qubes creates a fresh disposable from the template you name.") :
                  qsTr("An existing qube can keep files and browsing history after you close them.")
        }
        C.TextField {
            id: name
            objectName: "qubeRouteName"
            visible: sheet.named
            readonly property Item tvUp: mode
            readonly property Item tvDown: sheet.valid ? save.item : cancel.item
            readonly property bool remoteEntry: sheet.tv && ui.remoteDigits
            Component.onCompleted: remotePad.remoteEditor(name,remoteEntry)
            onRemoteEntryChanged: remotePad.remoteEditor(name,remoteEntry)
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            font.pixelSize: (sheet.tv ? 18 : 14)*sheet.u
            color: sheet.tv ? ui.fg : palette.text
            padding: (sheet.tv ? 12 : 9)*sheet.u
            placeholderText: sheet.kind===1 ? qsTr("Disposable template name") : qsTr("Qube name")
            placeholderTextColor: sheet.tv ? ui.muted : palette.placeholderText
            Accessible.name: placeholderText
            Accessible.description: guidance.text
            inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
            background: Rectangle {
                color: sheet.tv ? ui.subtle : sheet.palette.base
                border.color: name.activeFocus ? ui.accent : sheet.tv ? ui.line : sheet.palette.mid
                border.width: name.activeFocus ? 2 : 1
                radius: (sheet.tv ? 10 : 5)*sheet.u
            }
            onAccepted: if (sheet.valid) {
                if (sheet.tv) save.takeFocus()
                else sheet.commit()
            }
        }
        Note {
            id: guidance
            visible: sheet.named && !sheet.valid
            text: (name.text ? qsTr("Invalid or reserved name. ") : "") +
                  qsTr("Start with a letter. Use 1–31 characters from A–Z, a–z, 0–9, underscore, dot or hyphen.")
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 12*sheet.u
            uniformCellSizes: true
            AdaptiveButton {
                id: cancel
                objectName: "qubeRouteCancel"
                Layout.fillWidth: true
                title: qsTr("Cancel")
                tvUp: sheet.named ? name : mode
                tvDown: mode
                tvLeft: cancel.item
                tvRight: save.enabled ? save.item : cancel.item
                onTriggered: sheet.reject()
            }
            AdaptiveButton {
                id: save
                objectName: "qubeRouteSave"
                Layout.fillWidth: true
                title: qsTr("Save")
                primary: true
                enabled: sheet.valid
                tvUp: sheet.named ? name : mode
                tvDown: mode
                tvLeft: cancel.item
                tvRight: save.item
                onTriggered: sheet.commit()
            }
        }
    }
}
