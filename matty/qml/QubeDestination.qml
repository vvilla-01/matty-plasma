import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// Edit a single route without contacting Qubes or changing its parent route.
ExtraSheet {
    id: sheet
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
    function commit() {
        if (!valid) return
        client.setting(origin.key,target)
        accept()
    }

    title: origin?.label ?? ""
    page: true
    glyph: "window-new"
    over: qsTr("Qubes")
    preferred: 490
    primary: qsTr("Save")
    canSubmit: valid
    initialFocus: mode
    arrival: Qt.TabFocusReason
    enter: Transition {}
    exit: Transition {}
    onSubmitted: commit()
    onClosed: {
        const button=origin
        origin=null
        name.clear()
        if (button?.visible && button.enabled) button.forceActiveFocus(Qt.TabFocusReason)
    }
    ExtraText { text: sheet.origin?.description ?? "" }
    EntryChoice {
        id: mode
        objectName: "qubeRouteMode"
        Accessible.name: qsTr("Destination type")
        model: {
            const types=[qsTr("Default disposable"),qsTr("Disposable from a template"),qsTr("Existing qube")]
            if (sheet.inheritFrom) types.unshift(qsTr("Same as %1").arg(sheet.inheritFrom.label))
            return types
        }
    }
    ExtraText {
        color: ui.muted
        text: sheet.inherits ? qsTr("Current destination from %1 is %2.").arg(sheet.inheritFrom.label).arg(sheet.inheritFrom.resolved) :
              sheet.kind===0 ? qsTr("Qubes creates a fresh disposable using the system default.") :
              sheet.kind===1 ? qsTr("Qubes creates a fresh disposable from the template you name.") :
              qsTr("An existing qube can keep files and browsing history after you close them.")
    }
    EntryField {
        id: name
        objectName: "qubeRouteName"
        visible: sheet.named
        placeholderText: sheet.kind===1 ? qsTr("Disposable template name") : qsTr("Qube name")
        Accessible.name: placeholderText
        Accessible.description: guidance.text
        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
        onAccepted: if (!sheet.tvPage) sheet.commit()
    }
    ExtraText {
        id: guidance
        visible: sheet.named && !sheet.valid
        color: ui.muted
        text: (name.text ? qsTr("Invalid or reserved name. ") : "") +
              qsTr("Start with a letter. Use 1–31 characters from A–Z, a–z, 0–9, underscore, dot or hyphen.")
    }
}
