import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

Rectangle {
    id: card
    objectName: "verificationCard"
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property var report: plugin.verificationReport
    readonly property color ink: ui.dark ? "#93dbff" : "#135c9f"
    readonly property real inset: (tv ? 17 : 16)*u
    implicitHeight: body.implicitHeight + 2*inset
    radius: 17*u
    border.color: Qt.alpha(ink,.3)
    gradient: Gradient {
        GradientStop { position: 0; color: Qt.tint(ui.panel,Qt.alpha(card.ink,.12)) }
        GradientStop { position: .52; color: ui.panel }
    }

    function badge(state) {
        switch (state) {
        case "verified": return qsTr("Verified")
        case "failed": return qsTr("Not verified")
        case "unsigned": return qsTr("Unsigned")
        case "development": return qsTr("Development")
        case "blocked": return qsTr("Blocked")
        case "outdated": return qsTr("Update needed")
        case "pending": return qsTr("Not checked")
        case "checking": return qsTr("Checking")
        case "off": return qsTr("Off")
        default: return qsTr("Unavailable")
        }
    }

    component Line: C.Label {
        textFormat: Text.PlainText
        color: ui.fg
        font.pixelSize: Math.round((card.tv ? 17 : 14)*card.u)
        Layout.minimumWidth: 0
        Layout.fillWidth: true
        wrapMode: Text.Wrap
    }
    component Divider: Rectangle {
        Layout.fillWidth: true
        implicitHeight: 1
        color: ui.line
    }
    component CheckRow: ColumnLayout {
        id: row
        required property string title
        required property string verdict
        required property string detail
        readonly property color tone: verdict==="verified" ? (ui.dark ? "#7ce6bc" : "#006644") :
            ["failed","blocked","outdated"].includes(verdict) ? (ui.dark ? "#ff9f9e" : "#ab2532") :
            ["unsigned","development","pending"].includes(verdict) ? (ui.dark ? "#ffd28c" : "#854900") :
            verdict==="checking" ? card.ink : ui.muted
        spacing: 4*card.u
        Layout.fillWidth: true
        RowLayout {
            Layout.fillWidth: true
            spacing: 8*card.u
            Line {
                text: row.title
                font.weight: Font.DemiBold
            }
            Rectangle {
                radius: implicitHeight/2
                implicitHeight: pill.implicitHeight + 8*card.u
                implicitWidth: pill.implicitWidth + 20*card.u
                color: Qt.alpha(row.tone,ui.dark ? .12 : .09)
                Row {
                    id: pill
                    anchors.centerIn: parent
                    spacing: 6*card.u
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 7*card.u
                        height: width
                        radius: width/2
                        color: row.tone
                    }
                    C.Label {
                        textFormat: Text.PlainText
                        text: card.badge(row.verdict)
                        font.pixelSize: Math.round((card.tv ? 15 : 12)*card.u)
                        font.weight: Font.DemiBold
                        color: row.tone
                    }
                }
            }
        }
        Line {
            text: row.detail
            color: ui.muted
            font.pixelSize: Math.round((card.tv ? 16 : 13)*card.u)
        }
    }

    ColumnLayout {
        id: body
        width: card.width - 2*card.inset
        anchors.centerIn: parent
        spacing: (card.tv ? 11 : 10)*card.u
        RowLayout {
            spacing: 14*card.u
            Rectangle {
                Layout.preferredHeight: (card.tv ? 56 : 49)*card.u
                Layout.preferredWidth: Layout.preferredHeight
                radius: height/2
                color: Qt.alpha(card.ink,.11)
                border.color: Qt.alpha(card.ink,.36)
                MediaGlyph {
                    anchors.fill: parent
                    anchors.margins: parent.height*.17
                    glyph: "security-medium"
                    ink: card.ink
                    tv: true
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2*card.u
                Line {
                    text: qsTr("Verification")
                    font.pixelSize: Math.round((card.tv ? 24 : 20)*card.u)
                    font.weight: Font.DemiBold
                }
                Line {
                    color: card.ink
                    text: qsTr("Release signatures  ·  RSA-4096 + ML-DSA-87")
                    font.pixelSize: Math.round((card.tv ? 15 : 13)*card.u)
                }
            }
        }
        Divider {}
        CheckRow {
            objectName: "verifyApp"
            title: "Matty Plasma  " + Qt.application.version
            verdict: buildCheck.state
            detail: buildCheck.detail
        }
        Divider {}
        CheckRow {
            objectName: "verifyPlugin"
            title: "Matty Plugin  " + card.report.version
            verdict: card.report.releaseState
            detail: card.report.releaseDetail
        }
        Divider {}
        CheckRow {
            objectName: "verifyServer"
            title: qsTr("Server session")
            verdict: card.report.sessionState
            detail: card.report.sessionDetail
            Line {
                visible: !!text
                color: card.ink
                text: [client.signedIn && !plugin.demoMode ? client.site : "",card.report.policy].filter(Boolean).join("  ·  ")
                font.pixelSize: Math.round((card.tv ? 15 : 13)*card.u)
                maximumLineCount: 2
                elide: Text.ElideRight
            }
            Line {
                objectName: "serverReason"
                visible: !!card.report.serverReason
                text: qsTr("The server says: %1").arg(card.report.serverReason)
                color: ui.muted
                font.pixelSize: Math.round((card.tv ? 16 : 13)*card.u)
            }
            Line {
                objectName: "computerFingerprint"
                visible: !!card.report.fingerprint
                text: qsTr("This computer: %1").arg(card.report.fingerprint)
                wrapMode: Text.WrapAnywhere
                font.pixelSize: Math.round((card.tv ? 15 : 12)*card.u)
            }
        }
    }
}
