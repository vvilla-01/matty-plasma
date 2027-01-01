pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

// Everybody's stream, for an admin: who looks after its bearer token, and the one thing that can be
// done about it. Every press asks first.
ExtraSheet {
    id: sheet
    objectName: "streamPeople"
    readonly property var service: extras.streamPeople
    readonly property bool tv: client.bigscreen
    // Whom the focus was on before the rows were made anew, and where that was. The first row is
    // the one for everybody.
    property string who: ""
    property int at: 0
    title: qsTr("Streams and bearer tokens")
    page: true
    glyph: "document-share"
    preferred: 680
    flush: tv
    busy: service.busy
    error: service.error ? [service.note, service.error].filter(Boolean).join(" ") : ""
    hint: service.error ? "" : service.note

    function start() {
        who = ""
        at = 0
        service.refresh()
        open()
    }
    function dismissAll() {
        for (const popup of [question, sheet]) ui.dismissForSwitch(popup)
    }
    function handle(person) { return person.username ? "@" + person.username : person.name || qsTr("Somebody") }
    function verb(person) { return person.canTake ? qsTr("Take over") : person.canReset ? qsTr("Reset token") : "" }
    function heading(person) { return [person.name, person.username ? "@" + person.username : "", person.state].filter(Boolean).join(" · ") }
    function about(person) {
        return [person.stream, person.made ? qsTr("Token looked after by %1").arg(plugin.name) : qsTr("Token set up by hand")].join(" · ")
               + (person.why ? ". " + person.why : person.ends ? ". " + qsTr("Taking it over ends their other stream, %1.").arg(person.ends) : "")
    }
    function ask(person) {
        if (busy || person && !verb(person)) return
        const all = service.takeable
        question.person = person ? person.id : ""
        question.resets = !!person && !person.canTake
        if (question.resets) {
            question.title = qsTr("Reset the bearer token of %1?").arg(handle(person))
            question.reason = qsTr("They get a new one, and the one in their OBS stops working. A stream that is running goes on until it stops.")
        } else if (person) {
            question.title = qsTr("Take over the stream of %1?").arg(handle(person))
            const keeps = person.ends
                ? qsTr("The stream stays theirs for good, and keeps its name, its hours and the token it has. Their other stream, %1, ends: its token stops working.").arg(person.ends)
                : qsTr("The stream stays theirs for good, and keeps its name, its hours and the token it has, so nothing changes in their OBS.")
            question.reason = qsTr("%1 looks after its bearer token from then on: %2 can look at it, and gets another one when their password changes.").arg(plugin.name).arg(handle(person)) + " " + keeps
        } else {
            question.title = all === 1 ? qsTr("Take over 1 stream?") : qsTr("Take over %1 streams?").arg(all)
            question.reason = qsTr("%1 looks after their bearer tokens from then on: their owners can look at them, and get another one when their password changes. The streams keep their names, their hours and their tokens, so nothing changes in anybody’s OBS. Each stays for good with whoever has it linked now.").arg(plugin.name)
        }
        question.open()
    }
    function held(id, row) {
        who = id
        at = row
    }
    // Rows that are made anew take the focus along with them. It goes back to the same person, or
    // to what took that place, or else to what is nearest after or before it.
    function back() {
        const item = ui.activeFocusItem
        if (!opened || question.visible || !activeFocus || item?.visible && item.activeFocusOnTab) return
        const same = service.people.findIndex(person => person.id === who)
        const from = same >= 0 ? same : Math.max(0, Math.min(at, rows.count) - 1)
        const near = [...Array(rows.count).keys()].sort((a, b) => (a < from) - (b < from) || Math.abs(a - from) - Math.abs(b - from))
        const row = !who && all.visible ? all : near.map(i => rows.itemAt(i)).find(row => tv || row.action)
        row?.focusOn()
    }
    Connections {
        target: sheet.service
        function onPeopleChanged() {
            // Another account, or a server that says no more of it. What came of a press is said on
            // the page below then (stream_people.py).
            if (sheet.service.people.length) Qt.callLater(sheet.back)
            else sheet.dismissAll()
        }
        function onChanged() {
            const said = sheet.error || sheet.hint
            if (said && sheet.opened) sheet.contentItem.Accessible.announce(said)
        }
    }

    Connections {
        // What was said takes some of the room.
        target: sheet.flick
        function onHeightChanged() { sheet.reveal(ui.activeFocusItem) }
    }

    // One row: on the desktop its words and a button, for a remote all of it is the button.
    component Row: RowLayout {
        id: line
        property string heading
        property string words
        property string action
        property string verb: action  // Beside OK, where the words of the row may have said it.
        property string name
        property string spoken
        property bool leading: false
        property var user: null
        signal pressed()
        signal reached()
        function focusOn() { wide.visible ? wide.forceActiveFocus(Qt.TabFocusReason) : button.visible ? button.takeFocus() : undefined }
        Layout.fillWidth: true
        spacing: Math.round(10 * ui.scale)
        // A new one has the focus before it has its place.
        onYChanged: if (wide.activeFocus || button.item?.activeFocus) sheet.reveal(this)
        TvRow {
            id: wide
            objectName: line.name
            visible: sheet.tv
            leading: line.leading
            text: line.heading
            about: line.words
            verb: line.verb
            onActiveFocusChanged: if (activeFocus) line.reached()
            onClicked: line.pressed()
        }
        Avatar {
            visible: !sheet.tv && !!line.user
            presence: false
            size: Math.round(36 * ui.scale)
            Layout.preferredWidth: size
            Layout.preferredHeight: size
            user: line.user || ({})
        }
        ColumnLayout {
            visible: !sheet.tv
            Layout.fillWidth: true
            spacing: 1
            ExtraText { objectName: line.name + "Name"; text: line.heading }
            ExtraText {
                objectName: line.name + "About"
                visible: !!text
                color: ui.muted
                font.pixelSize: Math.round(13 * ui.scale)
                text: line.words
            }
        }
        AdaptiveButton {
            id: button
            objectName: line.name
            visible: !sheet.tv && !!line.action
            title: line.action
            about: line.spoken
            onTriggered: line.pressed()
            Connections {
                target: button.item
                function onActiveFocusChanged() { if (button.item.activeFocus) line.reached() }
            }
        }
    }

    ExtraText {
        color: ui.muted
        text: qsTr("%1 looks after the bearer tokens it makes: their owners can look at them, and get another one when their password changes. A stream you set up by hand can be taken over. It keeps its name, its hours and the token it has, so nobody has to change anything in OBS.").arg(plugin.name)
    }
    Row {
        id: all
        name: "takeAll"
        visible: sheet.service.takeable > 1
        enabled: !sheet.busy
        leading: true
        heading: sheet.tv ? action : ""
        action: qsTr("Take over all %1").arg(sheet.service.takeable)
        verb: qsTr("Take over")
        onReached: sheet.held("", 0)
        onPressed: sheet.ask(null)
    }
    Repeater {
        id: rows
        model: sheet.service.people
        delegate: Row {
            id: row
            required property var modelData
            required property int index
            name: "stream-" + modelData.username
            user: ({ id: modelData.id, username: modelData.username, nickname: modelData.name })
            heading: sheet.heading(modelData)
            words: sheet.about(modelData)
            action: sheet.verb(modelData)
            spoken: heading
            onReached: sheet.held(modelData.id, index + 1)
            onPressed: sheet.ask(modelData)
        }
    }
    ExtraSheet {
        id: question
        objectName: "streamQuestion"
        property string person
        property string reason
        property bool resets: false
        primary: resets ? qsTr("Reset") : qsTr("Take over")
        // The answer may be there before this has faded.
        onClosed: Qt.callLater(sheet.back)
        onSubmitted: {
            close()
            if (resets) sheet.service.resetToken(person, plugin.name)
            else sheet.service.takeOver(person, plugin.name)
        }
        ExtraText { objectName: "streamQuestionReason"; text: question.reason }
    }
}
