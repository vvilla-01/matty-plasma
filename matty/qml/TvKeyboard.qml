import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// Optional D-pad keyboard. Keys edit the original field directly, so rich emoji,
// selections and password echo rules stay with the control that owns the input.
C.Popup {
    id: pad
    // Keep remote text entry above the KDE dialog that owns the field.
    z: 1000
    objectName: "tvKeyboard"
    exit: Transition {}
    parent: C.Overlay.overlay
    x: Math.round((parent.width-width)/2)
    y: chatField ? Math.round(ui.height-draftGap-height) : Math.round((parent.height-height)/2)
    width: Math.min(ui.width-2*ui.tvSafe,842*u)
    // Keep chat's real, scrolling editor visible below the keys. The top
    // strip remains available for number-pad choices even on a small TV.
    height: chatField ? Math.min(350*u,ui.height-draftGap-120*ui.scale) : Math.min(ui.height-2*ui.tvSafe,467*u)
    readonly property real u: Math.min(ui.scale,ui.height/(chatField ? 570 : 452))
    readonly property bool chatField: !!field && field.objectName==="composer"
    readonly property real draftGap: chatField ? field.draftSpace+12*u : 0
    padding: (chatField ? 12 : 18)*u
    property var field: null
    property bool upper: false
    onVisibleChanged: if (visible && !client.bigscreen) close()
    Connections {
        target: client
        function onPrefs() { if (pad.visible && !client.bigscreen) pad.close() }
    }
    // "letters", "symbols", "accents" or "signs", which are the other extended ASCII characters.
    // Every character of a password that Generate makes is on one of them.
    property string page: "letters"
    readonly property int eraseKey: 4
    readonly property int doneKey: 5
    property int row: 1
    property int col: 0
    property int cursor: 0
    property int rangeEnd: 0
    readonly property var keys: ({
        letters: upper ? ["QWERTYUIOP", "ASDFGHJKL:", "ZXCVBNM./@"] : ["qwertyuiop", "asdfghjkl:", "zxcvbnm./@"],
        symbols: ["!@#$%^&*()", "-_=+[]{}|~", "\\;'\"<>,.?`"],
        accents: upper ? ["ÀÁÂÃÄÅÆÇÈÉ", "ÊËÌÍÎÏÐÑÒÓ", "ÔÕÖØÙÚÛÜÝÞ"] : ["àáâãäåæçèé", "êëìíîïðñòó", "ôõöøùúûüýþ"],
        signs: ["ßÿ¡¿«»·¶§°", "×÷±¬¦¢£¤¥€", "©®ªº¹²³¼½¾"]
    })
    readonly property var labels: [
        "1234567890".split(""),
        ...keys[page].map(line => line.split("")),
        [upper ? "abc" : "ABC", page==="letters" ? "#+=" : "a…z", page==="accents" ? "¡¿" : "é", qsTr("Space"), "⌫", qsTr("Done")]
    ]
    // A field can have been told to show its secret.
    readonly property bool secret: !!field && !field.legible && ((field.echoMode !== undefined && field.echoMode !== TextInput.Normal)
        || !!(field.inputMethodHints & (Qt.ImhSensitiveData | Qt.ImhHiddenText)) || field.objectName==="loginMfa")
    focus: true
    modal: true
    C.Overlay.modal: Item {
        Rectangle {
            width: parent.width
            height: parent.height-pad.draftGap
            color: Qt.alpha(ui.bg,.88)
        }
    }
    closePolicy: C.Popup.CloseOnEscape
    background: Rectangle { radius: 16*pad.u; color: ui.panel; border.color: ui.line }
    function typeIn(target) {
        if (visible || !target || !target.visible || !target.enabled || target.readOnly) return
        field=target
        cursor=target.selectionStart
        rangeEnd=target.selectionEnd
        upper=false
        page="letters"
        row=1
        col=0
        open()
        Qt.inputMethod.hide()
        surface.forceActiveFocus(Qt.TabFocusReason)
    }
    function choose(r,c) {
        if (!field || !field.visible || !field.enabled || field.readOnly) { close(); return }
        if (r===4) {
            if (c===0) { upper=!upper; if (page!=="accents") page="letters"; return }
            if (c===1) { page=page==="letters" ? "symbols" : "letters"; return }
            if (c===2) { page=page==="accents" ? "signs" : "accents"; return }
            if (c===doneKey) { close(); return }
        }
        let current=field
        const erase=r===4 && c===eraseKey
        if (cursor===rangeEnd) cursor=rangeEnd=current.cursorPosition
        if (erase && cursor===rangeEnd && cursor>0) {
            cursor--
            const x=current.text.charCodeAt(cursor)
            if (cursor>0 && x>=0xdc00 && x<=0xdfff) cursor--
        }
        if (cursor<rangeEnd) current.remove(cursor,rangeEnd)
        current.cursorPosition=cursor
        if (!erase) current.insert(cursor, r===4 ? " " : labels[r][c])
        cursor=rangeEnd=current.cursorPosition
        if (typeof current.textEdited==="function") current.textEdited()
    }
    function step(dx,dy) {
        const before=labels[row].length
        const next=(row+dy+labels.length)%labels.length
        const after=labels[next].length
        col=(Math.floor((col+0.5)*after/before)+dx+after)%after
        row=next
    }
    onClosed: {
        const target=field
        field=null
        if (target && target.visible && target.enabled)
            target.forceActiveFocus(Qt.TabFocusReason)
    }
    Connections {
        target: pad.field
        ignoreUnknownSignals: true
        function onVisibleChanged() { if (!pad.field || !pad.field.visible) pad.close() }
        function onEnabledChanged() { if (!pad.field || !pad.field.enabled) pad.close() }
        function onReadOnlyChanged() { if (!pad.field || pad.field.readOnly) pad.close() }
    }
    contentItem: FocusScope {
        id: surface
        objectName: "tvKeyboardKeys"
        readonly property bool nativeKeys: true
        focus: true
        Keys.onPressed: event=>{
            const key=event.key
            if (key===Qt.Key_Up) pad.step(0,-1)
            else if (key===Qt.Key_Down) pad.step(0,1)
            else if (key===Qt.Key_Left) pad.step(-1,0)
            else if (key===Qt.Key_Right) pad.step(1,0)
            else if ([Qt.Key_Select,Qt.Key_Return,Qt.Key_Enter].includes(key)) pad.choose(pad.row,pad.col)
            else if (key===Qt.Key_Backspace) pad.choose(4,pad.eraseKey)
            else if (key===Qt.Key_Back || key===Qt.Key_Escape) pad.close()
            else return
            event.accepted=true
        }
        ColumnLayout {
            anchors.fill: parent
            spacing: 8*pad.u
            RowLayout {
                Layout.fillWidth: true
                C.Label {
                    Layout.fillWidth: true
                    color: ui.muted
                    font.pixelSize: 17*pad.u
                    text: pad.field?.placeholderText || qsTr("Enter text")
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                }
                C.Label {
                    color: ui.muted
                    font.pixelSize: 15*pad.u
                    text: qsTr("Back closes keyboard")
                }
            }
            C.Label {
                objectName: "keyboardPreview"
                visible: !pad.chatField
                Layout.fillWidth: true
                font.pixelSize: 24*pad.u
                textFormat: Text.PlainText
                text: !pad.field || pad.chatField ? "" : pad.secret ? "•".repeat(Math.min(pad.field.length,40)) :
                    pad.field.text.slice(0,pad.field.cursorPosition)+"│"+pad.field.text.slice(pad.field.cursorPosition)
                color: ui.fg
                maximumLineCount: 1
                elide: Text.ElideLeft
                Layout.bottomMargin: 7*pad.u
            }
            Repeater {
                model: pad.labels
                delegate: RowLayout {
                    id: strip
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 7*pad.u
                    Repeater {
                        model: strip.modelData
                        delegate: Rectangle {
                            id: keycap
                            required property string modelData
                            required property int index
                            property bool chosen: strip.index===pad.row && index===pad.col
                            Layout.preferredWidth: 1
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            color: chosen ? ui.accent : strip.index===4 && index===pad.doneKey ? ui.tint : ui.subtle
                            radius: 7*pad.u
                            border.width: chosen ? Math.ceil(2*pad.u) : 1
                            border.color: chosen ? ui.fg : ui.line
                            Accessible.role: Accessible.Button
                            Accessible.name: strip.index!==4 ? modelData : index===pad.eraseKey ? qsTr("Backspace") :
                                index!==2 ? modelData : pad.page==="accents" ? qsTr("Other extended characters") : qsTr("Accented letters")
                            Accessible.focused: chosen
                            Accessible.onPressAction: pad.choose(strip.index,index)
                            C.Label {
                                anchors.centerIn: parent
                                font.pixelSize: (strip.index===4 ? 19 : 23)*pad.u
                                font.weight: Font.DemiBold
                                color: keycap.chosen ? (ui.accent.hslLightness>.6 ? "#111111" : "white") : ui.fg
                                textFormat: Text.PlainText
                                text: keycap.modelData
                            }
                            TapHandler { gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: {pad.row=strip.index; pad.col=keycap.index; pad.choose(strip.index,keycap.index)} }
                        }
                    }
                }
            }
        }
    }
}
