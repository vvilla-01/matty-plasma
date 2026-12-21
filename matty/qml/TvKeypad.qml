import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// The suggestion strip never takes focus. Keep the actual Qt editor in charge
// of selection, validation, emoji, text changes and undo.
Item {
    id: pad
    objectName: "tvKeypad"
    parent: C.Overlay.overlay
    z: 1500
    anchors.fill: parent
    visible: shown
    readonly property real u: ui.scale
    readonly property string preference: client.settings.tvKeypad || "Predictive"
    readonly property bool inKeyboard: keyboard.visible && ui.activeFocusItem?.objectName==="tvKeyboardKeys"
    readonly property Item field: {
        if (!ui.tv || preference==="Off") return null
        const f=inKeyboard ? keyboard.field : ui.activeFocusItem
        return f && f.cursorPosition!==undefined && f.selectionStart!==undefined &&
               f.visible && f.enabled && !f.readOnly ? f : null
    }
    readonly property bool literal: !!field && (
        (field.echoMode!==undefined && field.echoMode!==TextInput.Normal) ||
        (field.inputMethodHints & (Qt.ImhSensitiveData | Qt.ImhHiddenText | Qt.ImhNoPredictiveText |
                                   Qt.ImhDigitsOnly | Qt.ImhFormattedNumbersOnly | Qt.ImhDialableCharactersOnly)) ||
        ["loginMfa","voicePin"].includes(field.objectName))
    readonly property bool allowWords: !!field && !literal &&
        ["composer","finderQuery","expressionQuery"].includes(field.objectName)
    readonly property var modes: allowWords ? ["T9","abc","ABC","123"] : ["abc","ABC","123"]
    readonly property var taps: [" ", ".,?!'@:/-#1", "abc2", "def3", "ghi4", "jkl5",
                                 "mno6", "pqrs7", "tuv8", "wxyz9"]
    property string mode: ""
    property string sequence: ""
    property var choices: []
    property int index: 0
    property int end: -1
    property bool editing: false
    readonly property string current: choices[index] || ""
    readonly property bool predicting: mode==="T9" && sequence!=="" && sequence!=="1"
    readonly property bool pending: end>=0 && current.length>0
    readonly property bool shown: !!field && !literal && (pending || linger.running)
    Timer { id: cycle; interval: 1100; onTriggered: pad.finish() }
    Timer { id: linger; interval: 2600 }
    function finish() {
        cycle.stop()
        end=-1
        sequence=""
        choices=[]
        index=0
    }
    function reset() {
        finish()
        mode=""
        linger.stop()
    }
    onFieldChanged: reset()
    onLiteralChanged: reset()
    onPreferenceChanged: reset()
    Connections {
        target: ui
        function onActiveChanged() { if (!ui.active) pad.reset() }
    }
    Connections {
        target: client
        function onSessionEnded() { pad.reset() }
        function onOpenChat() { pad.reset() }
    }
    Connections {
        target: pad.field
        ignoreUnknownSignals: true
        function onTextChanged() { if (!pad.editing) pad.finish() }
        function onCursorPositionChanged() { if (!pad.editing) pad.finish() }
        function onSelectionChanged() { if (!pad.editing) pad.finish() }
    }

    function put(text, length) {
        const f=field
        if (!f) return false
        editing=true
        try {
            if (inKeyboard && keyboard.rangeEnd>keyboard.cursor)
                f.select(keyboard.cursor,keyboard.rangeEnd)
            const start=f.selectionStart-length
            if (start<0) return false
            remotePad.replace(f,text,length)
            if (f!==field) return false
            if (inKeyboard) keyboard.cursor=keyboard.rangeEnd=f.cursorPosition
            if (literal) return false
            return f.cursorPosition===start+text.length && f.getText(start,f.cursorPosition)===text
        } finally { editing=false }
    }
    function apply(digits, options, selected=0) {
        const previous=pending ? current.length : 0
        finish()
        if (!put(options[selected],previous) || !field || !options[selected]) return
        sequence=digits
        choices=options
        index=selected
        end=field.cursorPosition
        if (!predicting) cycle.restart()
        linger.restart()
    }
    function tap(digit) {
        if (mode==="123" || digit==="0") {
            finish()
            put(mode==="123" ? digit : " ",0)
            linger.restart()
        } else if (mode==="T9" && digit!=="1") {
            if (!predicting || sequence.length>=20) finish()
            const next=sequence+digit
            apply(next,remotePad.words(next))
        } else {
            if (sequence!==digit) finish()
            const letters=taps[Number(digit)]
            const options=(mode==="ABC" ? letters.toUpperCase() : letters).split("")
            apply(digit,options,pending ? (index+1)%options.length : 0)
        }
    }
    function handle(action,repeat) {
        const button=action.length===1
        if (button && preference!=="Off" && chat.onTimeline && chat.visible && !ui.popupFocused && !repeat) {
            if (!chat.remoteWrite()) return false
        }
        if (field && (button || ["clear","delete","erase","right","accept"].includes(action))) {
            if (pending && (field.cursorPosition!==end || field.selectionStart!==end ||
                            field.getText(end-current.length,end)!==current)) finish()
            if (!pending && (action==="delete" || action==="clear")) {
                if (inKeyboard) keyboard.choose(4,3)
                else remotePad.backspace(field)
                return true
            }
            if (literal) {
                if (button && inKeyboard && !repeat) put(action,0)
                return button && (inKeyboard || repeat)
            }
            if (!mode) mode=preference==="Digits" ? "123" :
                            preference==="Predictive" && allowWords ? "T9" : "abc"
            if (button) {
                if (repeat) return true
                if (action==="#") {
                    finish()
                    mode=modes[(modes.indexOf(mode)+1)%modes.length]
                    linger.restart()
                } else if (action==="*") {
                    if (pending) apply(sequence,choices,(index+1)%choices.length)
                    else { put("*",0); linger.restart() }
                } else tap(action)
                return true
            }
            if (action==="accept" || action==="right") {
                if (pending) { finish(); linger.stop(); return true }
                if (repeat && action==="accept") return true
            } else if (pending) {
                if (predicting && sequence.length>1) {
                    const shorter=sequence.slice(0,-1)
                    apply(shorter,remotePad.words(shorter))
                } else {
                    const n=current.length
                    finish()
                    put("",n)
                }
                return true
            }
        }
        finish()
        linger.stop()
        if (ui.popupFocused || !client.signedIn || ui.focusInActivity || chat.galleryOpen ||
                playback.expanded || keyboard.visible || chat.menuOpen || sidebar.menuOpen) return false
        if (!["home","guide","previous","next","search","info","write","emoji"].includes(action)) return false
        if (repeat) return true
        if (action==="home") ui.openHome()
        else if (action==="guide") ui.openChannels()
        else if (action==="search") ui.search("search")
        else if (action==="previous" || action==="next") {
            const rows=client.sidebarRows.filter(row=>row.id && row.type!=="H" && row.type!=="V")
            if (!rows.length) return false
            const i=rows.findIndex(row=>row.id===client.channelId)
            const next=i<0 ? 0 : (i+rows.length+(action==="next" ? 1 : -1))%rows.length
            client.selectChannel(rows[next].id)
        } else if (!chat.visible) return false
        else if (action==="write") chat.remoteWrite()
        else if (action==="emoji") chat.remoteEmoji()
        else if (action==="info") chat.remoteInfo()
        return true
    }

    Rectangle {
        id: strip
        objectName: "keypadSuggestions"
        visible: pad.shown
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(pad.width-2*ui.tvSafe, 790*pad.u)
        height: 94*pad.u
        y: {
            if (pad.field?.objectName==="composer")
                return pad.inKeyboard ? 12*pad.u : pad.height-pad.field.draftSpace-height-12*pad.u
            const top=pad.field && !pad.inKeyboard ? pad.field.mapToItem(pad,0,0).y : 0
            return top>pad.height/2 ? Math.max(12*pad.u,top-height-18*pad.u) : pad.height-height-18*pad.u
        }
        radius: 13*pad.u
        color: ui.panel
        border.color: ui.accent
        border.width: Math.max(1,Math.round(1.5*pad.u))
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12*pad.u
            spacing: 6*pad.u
            RowLayout {
                Layout.fillWidth: true
                spacing: 13*pad.u
                C.Label {
                    text: pad.mode
                    font.pixelSize: 20*pad.u
                    font.bold: true
                    color: ui.accent
                }
                C.Label {
                    text: pad.sequence
                    font.pixelSize: 17*pad.u
                    color: ui.muted
                    visible: !!text
                }
                Item {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.preferredHeight: 34*pad.u
                    clip: true
                    Row {
                        spacing: 11*pad.u
                        Repeater {
                            model: pad.choices.length ? Math.min(7,pad.choices.length) : 1
                            delegate: Rectangle {
                                required property int index
                                readonly property bool selected: index===0 && pad.pending
                                height: 34*pad.u
                                width: candidate.implicitWidth+18*pad.u
                                radius: 7*pad.u
                                color: selected ? ui.accent : "transparent"
                                C.Label {
                                    id: candidate
                                    anchors.centerIn: parent
                                    textFormat: Text.PlainText
                                    text: pad.choices.length ? pad.choices[(pad.index+parent.index)%pad.choices.length] :
                                          pad.mode==="T9" ? qsTr("One press per letter") :
                                          pad.mode==="123" ? qsTr("Enter numbers") : qsTr("Tap repeatedly for each letter")
                                    color: parent.selected ? (ui.accent.hslLightness>.55 ? "#09172a" : "white") : ui.fg
                                    font.pixelSize: 19*pad.u
                                    font.weight: parent.selected ? Font.Bold : Font.Normal
                                }
                            }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                TvHint { button: "#"; action: qsTr("Mode") }
                Item { Layout.fillWidth: true }
                TvHint { button: "*"; action: pad.predicting ? qsTr("Next word") : qsTr("Next") }
                Item { Layout.fillWidth: true }
                TvHint { button: "1"; action: qsTr("Punctuation"); visible: pad.mode!=="123" }
                Item { Layout.fillWidth: true }
                TvHint { button: "0"; action: qsTr("Space"); visible: pad.mode!=="123" }
                Item { Layout.fillWidth: true }
                TvHint { button: qsTr("OK"); action: qsTr("Accept"); visible: pad.pending }
            }
        }
    }
}
