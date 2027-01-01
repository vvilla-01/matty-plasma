pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

// The reader's own Twitch, Steam and Hytale accounts. They sign in with their own browser, which
// brings them back here. A television has no browser to do that with, so there it only shows them.
ExtraSheet {
    id: sheet
    objectName: "connectedAccounts"
    casual: true
    readonly property var own: plugin.linkedAccounts
    readonly property bool tv: client.bigscreen
    // Nothing comes back from another qube.
    readonly property bool away: !!client.settings.disposableLinks
    readonly property bool connects: own.canConnect && !tv && !away
    title: qsTr("Connected accounts")
    page: true
    glyph: "document-share"
    preferred: 500
    flush: true
    error: own.problem
    above: keys.controls(form).pop() ?? null
    function show() {
        own.show()
        if (own.shown) open()
    }
    // The sign-in in the browser goes on without this.
    onClosed: {
        question.close()
        plugin.linkedAccounts.hide()
    }
    Connections {
        target: sheet.own
        function onBrowse(address) { client.launch(address, "Browser") }
        function onReturned() { if (!sheet.opened) sheet.open() }
        // The server or the link to it is gone, and with it everything that was read.
        function onChanged() { if (sheet.visible && !sheet.own.shown) sheet.close() }
    }

    component Press: PanelButton {
        // The row of buttons that it is in, where one makes way for another.
        property Item among: null
        mediaAction: true
        drawn: true
        onVisibleChanged: if (!visible && activeFocus) Qt.callLater(sheet.settle)
    }
    // The focus does not stay on a button that is gone.
    function settle() {
        const at = ui.activeFocusItem
        if (!visible || !at || at.visible) return
        const next = at.among?.children.find(item => item.visible && item instanceof PanelButton)
        ;(next ?? ahead).forceActiveFocus(at.focusReason)
    }
    ColumnLayout {
        id: form
        Layout.fillWidth: true
        spacing: Math.round(12 * ui.scale)
        Keys.onPressed: event => keys.take(event)
        FormKeys { id: keys; area: form; topmost: true; enclosed: sheet.tvPage }
        ExtraText {
            objectName: "accountsIntro"
            visible: sheet.connects
            color: ui.muted
            text: qsTr("People here see the accounts you connect, and when you are live or playing. You sign in with your own browser, so Matty never sees your password.")
        }
        BusyIndicator {
            Layout.alignment: Qt.AlignHCenter
            visible: running
            running: sheet.visible && sheet.own.loading
        }
        Repeater {
            model: sheet.own.lost
            delegate: Rectangle {
                id: notice
                required property var modelData
                Layout.fillWidth: true
                implicitHeight: noticeRow.implicitHeight + Math.round(20 * ui.scale)
                radius: Math.round(12 * ui.scale)
                color: Qt.alpha(Kirigami.Theme.neutralTextColor, .14)
                RowLayout {
                    id: noticeRow
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: Math.round(12 * ui.scale) }
                    spacing: Math.round(12 * ui.scale)
                    ExtraText { objectName: "accountLost-" + notice.modelData.service; text: notice.modelData.words }
                    Press {
                        objectName: "accountSeen-" + notice.modelData.service
                        text: qsTr("OK")
                        onClicked: sheet.own.dismiss(notice.modelData.service)
                    }
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            visible: sheet.own.rows.length > 0
            implicitHeight: rows.implicitHeight
            radius: Math.round(14 * ui.scale)
            color: ui.night && ui.theme === "System" ? ui.panel : ui.subtle
            Column {
                id: rows
                width: parent.width
                Repeater {
                    id: services
                    // Always the same three, so that a button keeps the focus while its words change.
                    model: ["twitch", "steam", "hytale"]
                    delegate: Item {
                        id: line
                        required property int index
                        required property string modelData
                        readonly property string service: modelData
                        readonly property var row: sheet.own.rows.find(r => r.service === service) || null
                        readonly property bool waits: sheet.own.waiting === service
                        readonly property bool working: !!row?.working
                        // It can connect one at a time.
                        readonly property bool offers: row?.step === "connect" && sheet.connects
                        readonly property bool first: !sheet.own.rows.length || sheet.own.rows[0].service === service
                        objectName: "account-" + service
                        visible: !!row
                        width: rows.width
                        height: visible ? Math.max(words.implicitHeight, actions.implicitHeight) + Math.round((sheet.tv ? 28 : 24) * ui.scale) : 0
                        Rectangle {
                            visible: !line.first
                            x: words.x
                            width: parent.width - x
                            height: 1
                            color: ui.line
                        }
                        ServiceGlyph {
                            id: mark
                            x: Math.round(16 * ui.scale)
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.round((sheet.tv ? 30 : 24) * ui.scale)
                            height: width
                            service: line.service
                            ink: line.row?.step === "disconnect" ? ui.fg : ui.muted
                        }
                        ColumnLayout {
                            id: words
                            anchors.verticalCenter: parent.verticalCenter
                            x: mark.x + mark.width + Math.round(14 * ui.scale)
                            width: Math.max(0, actions.x - x - Math.round(12 * ui.scale))
                            spacing: Math.round(2 * ui.scale)
                            ExtraText {
                                text: line.row?.title || ""
                                font.weight: Font.DemiBold
                                wrapMode: Text.NoWrap
                                elide: Text.ElideRight
                            }
                            ExtraText {
                                objectName: "accountAbout-" + line.service
                                color: ui.muted
                                font.pixelSize: Math.round((sheet.tv ? 16 : 13) * ui.scale)
                                text: line.waits ? qsTr("Finish in your browser") :
                                      line.row?.step === "connect" && !line.offers ? qsTr("Not connected") :
                                  line.row?.working || line.row?.about || ""
                                maximumLineCount: 3
                                elide: Text.ElideRight
                            }
                        }
                        Row {
                            id: actions
                            anchors { right: parent.right; rightMargin: Math.round(12 * ui.scale); verticalCenter: parent.verticalCenter }
                            spacing: Math.round(8 * ui.scale)
                            Press {
                                objectName: "accountAgain-" + line.service
                                among: actions
                                visible: line.waits
                                text: qsTr("Open again")
                                onClicked: sheet.own.reopen()
                            }
                            Press {
                                objectName: "accountCancel-" + line.service
                                among: actions
                                visible: line.waits
                                text: qsTr("Cancel")
                                onClicked: sheet.own.cancel()
                            }
                            Press {
                                objectName: "accountConnect-" + line.service
                                among: actions
                                visible: line.offers && !line.waits
                                // While the server is at work it keeps the focus, and does nothing more.
                                opacity: line.working ? .55 : 1
                                text: qsTr("Connect")
                                Accessible.name: qsTr("Connect %1").arg(line.row?.title || "")
                                Accessible.description: sheet.own.shows(line.service)
                                ToolTip.visible: hovered && !sheet.tv
                                ToolTip.delay: 450
                                ToolTip.text: Accessible.description
                                onClicked: sheet.own.start(line.service)
                            }
                            Press {
                                objectName: "accountDisconnect-" + line.service
                                among: actions
                                visible: line.row?.step === "disconnect"
                                opacity: line.working ? .55 : 1
                                text: qsTr("Disconnect")
                                Accessible.name: qsTr("Disconnect %1").arg(line.row?.title || "")
                                onClicked: if (!line.working) question.ask(line.service, line.row.title)
                            }
                        }
                    }
                }
            }
        }
        ExtraText {
            objectName: "accountsTold"
            visible: !!text
            text: sheet.own.told
        }
        ExtraText {
            objectName: "accountsNote"
            visible: !!text
            color: ui.muted
            text: sheet.own.note || (!sheet.own.canConnect ? "" :
                  sheet.tv ? qsTr("To connect one, use Matty on a computer or a phone, or the server’s website. It shows here as well.") :
                  sheet.away ? qsTr("Your links open in another qube, and a sign-in cannot come back from there. Connect accounts on the server’s website. They show here as well.") : "")
        }
        Press {
            objectName: "accountsWebsite"
            visible: sheet.own.shown && (sheet.own.outdated || sheet.away) && !sheet.tv
            text: qsTr("Open the website")
            icon.name: "internet-services"
            onClicked: client.launch(sheet.own.website, "Browser")
        }
    }

    ExtraSheet {
        id: question
        objectName: "accountQuestion"
        property string service: ""
        property string name: ""
        z: sheet.z + 1
        title: qsTr("Disconnect %1?").arg(name)
        primary: qsTr("Disconnect")
        onClosed: Qt.callLater(sheet.settle)
        function ask(which, title) {
            service = which
            name = title
            open()
        }
        onSubmitted: {
            close()
            sheet.own.remove(service)
        }
        ExtraText { objectName: "accountWarning"; text: question.visible ? sheet.own.warning(question.service) : "" }
        ExtraText {
            visible: question.service === "twitch"
            color: ui.muted
            text: qsTr("Twitch also lists this server’s application under Settings, Connections. Remove it there too if you no longer want it.")
        }
    }
    Connections {
        target: client
        function onSessionEnded() { ui.dismissForSwitch(question) }
    }
}
