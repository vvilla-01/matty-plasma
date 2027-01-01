pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// What the reader decides about their own stream. Everything is read when this opens.
ExtraSheet {
    id: sheet
    objectName: "streamEditor"
    readonly property var stream: plugin.myStream
    property string category: ""
    property string ref: ""
    readonly property var kinds: [{text: qsTr("Nothing"), value: ""}, {text: qsTr("Movie or show"), value: "movie"}, {text: qsTr("Game"), value: "game"}]
    readonly property int kind: Math.max(0, kinds.findIndex(k => k.value === category))
    title: qsTr("Your stream")
    primary: qsTr("Save")
    busy: stream.busy
    canSubmit: !stream.loading && (stream.titleKnown || stream.onKnown || clipsKnown || stream.chatKnown)
    readonly property bool clipsKnown: Object.keys(stream.clips).length > 0
    error: stream.problem
    // A remote starts at the buttons, where a text field would open its keyboard.
    initialFocus: client.bigscreen ? null : titleField
    function edit() {
        stream.show()
        if (stream.shown) open()
    }
    function choose(index) {
        category = kinds[index].value
        // A title that was picked belongs to its kind.
        ref = category === stream.category && playing.text === stream.playing ? stream.playingRef : ""
        find.restart()
    }
    function fill() {
        titleField.text = stream.title
        category = stream.category
        playing.text = stream.playing
        ref = stream.playingRef
        allowed.checked = !!stream.clips.allowed
        downloads.checked = !!stream.clips.downloads
        talk.checked = stream.chat
        find.stop()
    }
    onSubmitted: stream.save({title: titleField.text, category: category, playing: playing.text, ref: ref,
                              allowed: allowed.checked, downloads: downloads.checked, chat: talk.checked})
    onClosed: {
        find.stop()
        plugin.myStream.hide()
    }
    Connections {
        target: sheet.stream
        function onOpened() {
            sheet.fill()
            if (sheet.opened && sheet.initialFocus?.visible) sheet.initialFocus.forceActiveFocus(Qt.TabFocusReason)
        }
        function onSaved() { sheet.close() }
        // The server or the link to it is gone, and with it everything that was read.
        function onChanged() { if (sheet.visible && !sheet.stream.shown) sheet.close() }
    }
    Timer {
        id: find
        interval: 400
        onTriggered: sheet.stream.search(sheet.category, playing.text)
    }
    BusyIndicator {
        Layout.alignment: Qt.AlignHCenter
        visible: running
        running: sheet.visible && sheet.stream.loading
    }
    ExtraText {
        visible: sheet.stream.hidden
        text: qsTr("Broadcast Box has your stream hidden from the list, so nobody here sees you go live. Saving shows it again.")
    }
    ExtraText {
        visible: titleField.visible
        text: qsTr("Title")
        font.weight: Font.DemiBold
    }
    TextField {
        id: titleField
        objectName: "streamTitle"
        visible: sheet.stream.titleKnown && !sheet.stream.loading
        Layout.fillWidth: true
        Layout.minimumHeight: client.bigscreen ? 42*ui.scale : implicitHeight
        font.pixelSize: Math.round((client.bigscreen ? 17 : 14)*ui.scale)
        Accessible.name: qsTr("Stream title")
        placeholderText: qsTr("What are you streaming?")
        // Counted in UTF-16 here, and in characters where it matters.
        maximumLength: 400
        enabled: !sheet.busy
    }
    ExtraText {
        visible: titleField.visible
        text: qsTr("Shown with your stream. Leave it empty for no title.")
        color: ui.muted
    }
    ExtraText {
        visible: sheet.stream.onKnown && !sheet.stream.loading
        text: qsTr("What’s on")
        font.weight: Font.DemiBold
    }
    ComboBox {
        objectName: "streamKind"
        wheelEnabled: false
        visible: !client.bigscreen && sheet.stream.onKnown && !sheet.stream.loading
        Layout.fillWidth: true
        implicitHeight: Math.max(34*ui.scale, implicitContentHeight+8)
        font.pixelSize: Math.round(14*ui.scale)
        Accessible.name: qsTr("What’s on")
        enabled: !sheet.busy
        model: sheet.kinds.map(k => ui.plain(k.text))
        currentIndex: sheet.kind
        onActivated: index => sheet.choose(index)
    }
    AdaptiveButton {
        // A remote cannot open a list. OK steps through the few choices.
        objectName: "streamKindNext"
        visible: client.bigscreen && sheet.stream.onKnown && !sheet.stream.loading
        Layout.fillWidth: true
        title: sheet.kinds[sheet.kind].text
        glyph: "view-refresh"
        enabled: !sheet.busy
        onTriggered: sheet.choose((sheet.kind+1) % sheet.kinds.length)
    }
    TextField {
        id: playing
        objectName: "streamPlaying"
        visible: sheet.stream.onKnown && !sheet.stream.loading && !!sheet.category
        Layout.fillWidth: true
        Layout.minimumHeight: client.bigscreen ? 42*ui.scale : implicitHeight
        font.pixelSize: Math.round((client.bigscreen ? 17 : 14)*ui.scale)
        Accessible.name: qsTr("Its title")
        placeholderText: qsTr("What’s on your stream?")
        maximumLength: 160
        enabled: !sheet.busy
        onTextEdited: {
            sheet.ref = ""
            find.restart()
        }
    }
    Repeater {
        id: found
        model: playing.visible && !sheet.busy ? sheet.stream.suggestions : []
        delegate: ItemDelegate {
            id: suggestion
            required property int index
            required property var modelData
            objectName: "streamSuggestion" + index
            Layout.fillWidth: true
            Layout.minimumHeight: Math.round((client.bigscreen ? 46 : 34)*ui.scale)
            focusPolicy: Qt.StrongFocus
            leftInset: 0; rightInset: 0; topInset: 0; bottomInset: 0
            leftPadding: Math.round(10*ui.scale)
            rightPadding: leftPadding
            text: ui.plain([modelData.title, modelData.about].filter(Boolean).join("  ·  "))
            font.pixelSize: Math.round((client.bigscreen ? 17 : 14)*ui.scale)
            highlighted: sheet.ref === modelData.ref
            contentItem: ExtraText {
                text: suggestion.modelData.title + (suggestion.modelData.about ? "  ·  " + suggestion.modelData.about : "")
                elide: Text.ElideRight
                maximumLineCount: 1
                color: suggestion.activeFocus && client.bigscreen ? (ui.accent.hslLightness > .56 ? "#09172a" : "white") : ui.fg
            }
            background: Rectangle {
                radius: 8*ui.scale
                color: suggestion.activeFocus && client.bigscreen ? ui.accent : suggestion.highlighted ? ui.tint : suggestion.hovered ? ui.subtle : ui.panel
                border.color: suggestion.activeFocus || suggestion.highlighted ? ui.accent : ui.line
            }
            onClicked: {
                playing.text = modelData.title
                sheet.ref = modelData.ref
                playing.forceActiveFocus(Qt.TabFocusReason)
            }
        }
    }
    ExtraText {
        visible: playing.visible
        text: qsTr("It shows with your stream, and clears itself once your stream has been off the air for a moment.")
        color: ui.muted
    }
    ExtraText {
        visible: talk.visible
        text: qsTr("Chat")
        font.weight: Font.DemiBold
    }
    AdaptiveCheckBox {
        id: talk
        objectName: "streamTalk"
        visible: sheet.stream.chatKnown && !sheet.stream.loading
        text: qsTr("Show a chat with my streams")
        enabled: !sheet.busy
    }
    ExtraText {
        visible: talk.visible
        color: ui.muted
        text: qsTr("Whoever watches can read and write there. It’s deleted when your stream ends.")
    }
    ExtraText {
        visible: allowed.visible || downloads.visible
        text: qsTr("Clips of your stream")
        font.weight: Font.DemiBold
    }
    AdaptiveCheckBox {
        id: allowed
        objectName: "streamClips"
        visible: sheet.stream.clips.allowed !== undefined && !sheet.stream.loading
        text: qsTr("Allow clips of my stream")
        enabled: !sheet.busy
    }
    ExtraText {
        visible: allowed.visible && sheet.stream.clips.allowed && !allowed.checked
        text: qsTr("Switching this off drops what is kept, and the drafts made from it.")
    }
    AdaptiveCheckBox {
        id: downloads
        objectName: "streamDownloads"
        visible: sheet.stream.clips.downloads !== undefined && !sheet.stream.loading
        text: qsTr("Let people download clips of my stream")
        enabled: !sheet.busy
    }
    ExtraText {
        visible: downloads.visible
        color: ui.muted
        text: downloads.checked ? qsTr("People who have linked their stream can download clips of yours.") :
                                  qsTr("Nobody can download clips of your stream, those already made or any to come.")
    }
}
