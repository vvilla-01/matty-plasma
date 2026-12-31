pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

// The bearer token that the server made for the reader's own stream. Only a press here asks for
// it, and it is gone from the screen again a moment later.
ColumnLayout {
    id: part
    objectName: "ownToken"
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property var own: plugin.ownToken
    readonly property bool shown: !!own.token
    // From a sofa it is read a few characters at a time and typed somewhere else.
    readonly property int seconds: tv ? 60 : 15
    // On the desktop the token stays while OBS has the keyboard. A television shows one thing at a time.
    readonly property bool away: !ui.visible || ui.visibility === Window.Minimized || (tv && !ui.active)
    readonly property string news: own.news === "unsure" ? qsTr("Your bearer token may have been replaced. Check that OBS has the one you have now.") :
                                   own.news === "made" ? qsTr("You have a new bearer token. The old one no longer works, so put the new one into OBS.") :
                                                         qsTr("You have a new bearer token. The old one no longer works, so put the new one into OBS. This happens when your password or your account changes, or when an admin resets it.")
    // What the arrow keys go through.
    readonly property var controls: [copyAddress, line, show, copy, renew]
    // The question was open as the part went, and what had the focus is gone with it.
    signal gone()
    spacing: 8 * u
    function enter() { show.forceActiveFocus(Qt.TabFocusReason) }
    onAwayChanged: if (away) own.hide()
    onVisibleChanged: {
        if (visible) return
        own.close()
        question.close()  // Its answer would do nothing any more.
    }
    // Each account has one of its own.
    onOwnChanged: if (own) own.watch(ui)

    component Words: Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: ui.muted
        font.pixelSize: (part.tv ? 16 : 13) * part.u
    }
    component Press: PanelButton { mediaAction: true }

    Words {
        visible: address.visible
        text: qsTr("Stream to")
    }
    RowLayout {
        id: address
        visible: !!plugin.streamAddress
        Layout.fillWidth: true
        spacing: 8 * part.u
        Words {
            objectName: "ownStreamAddress"
            color: ui.fg
            font.pixelSize: (part.tv ? 18 : 14) * part.u
            text: plugin.streamAddress
            wrapMode: Text.NoWrap
            elide: Text.ElideMiddle
        }
        Press {
            id: copyAddress
            objectName: "copyOwnAddress"
            text: qsTr("Copy address")
            icon.name: "edit-copy"
            onClicked: client.copyCode(plugin.streamAddress)
        }
    }
    Words { text: qsTr("Bearer token") }
    GridLayout {
        // In a narrow window the buttons go under the token, which needs the width.
        columns: part.width < 520 * part.u ? 1 : 2
        Layout.fillWidth: true
        columnSpacing: 8 * part.u
        rowSpacing: columnSpacing
        Rectangle {
            objectName: "ownTokenBox"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            implicitHeight: show.implicitHeight
            radius: (part.tv ? 11 : 6) * part.u
            color: ui.panel
            border.color: line.activeFocus ? ui.accent : ui.line
            // The dots and the token have the same place and height, so that nothing moves.
            TextInput {
                id: line
                objectName: "ownTokenText"
                readonly property int most: Math.round((part.tv ? 30 : 15) * part.u)
                readonly property bool selects: part.shown && !part.tv
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.margins: (part.tv ? 14 : 10) * part.u
                readOnly: true
                clip: true
                text: part.shown ? part.own.token : "••••••••••••"
                color: part.shown ? ui.fg : ui.muted
                selectionColor: ui.accent
                selectedTextColor: ui.dark ? "#07182a" : "white"
                font.family: "monospace"
                // The whole token, also where there is less room.
                font.pixelSize: Math.max(8, Math.min(most, Math.floor(most * width / Math.max(1, face.advanceWidth(text)))))
                selectByMouse: false
                activeFocusOnPress: false
                // Also when the token goes while the keys are here, so that they can go on from it.
                activeFocusOnTab: selects || activeFocus
                // Dots alone say little when they are read out.
                Accessible.name: part.shown ? qsTr("Bearer token") : qsTr("Bearer token, hidden")
                // A plain copy would stay in the clipboard's history.
                Keys.onPressed: event => {
                    if (!event.matches(StandardKey.Copy) && !event.matches(StandardKey.Cut)) return
                    if (part.shown) part.own.copy()
                    event.accepted = true
                }
                // One click takes the whole token. Qt itself would also put what the mouse selects where a
                // middle click pastes it from, without the mark, and it would stay there.
                MouseArea {
                    anchors.fill: parent
                    cursorShape: line.selects ? Qt.IBeamCursor : Qt.ArrowCursor
                    onPressed: {
                        if (!line.selects) return
                        line.forceActiveFocus(Qt.MouseFocusReason)
                        line.selectAll()
                    }
                }
                FontMetrics {
                    id: face
                    font.family: line.font.family
                    font.pixelSize: line.most
                }
            }
            BusyIndicator {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.margins: 6 * part.u
                visible: running
                running: part.own.busy
                implicitHeight: 24 * part.u
                implicitWidth: implicitHeight
            }
        }
        RowLayout {
            spacing: 8 * part.u
            Press {
                id: show
                objectName: "showOwnToken"
                // As wide with one word as with the other.
                Layout.preferredWidth: Math.max(implicitWidth, (part.tv ? 128 : 88) * part.u)
                text: part.shown ? qsTr("Hide") : qsTr("Show")
                icon.name: part.shown ? "view-hidden" : "view-visible"
                Accessible.name: part.shown ? qsTr("Hide bearer token") : qsTr("Show bearer token")
                onClicked: {
                    if (part.shown) part.own.hide()
                    else part.own.show(part.seconds)
                }
            }
            Press {
                id: copy
                objectName: "copyOwnToken"
                text: qsTr("Copy")
                icon.name: "edit-copy"
                Accessible.name: qsTr("Copy bearer token")
                onClicked: part.own.copy()
            }
        }
    }
    Words {
        objectName: "ownTokenReplaced"
        visible: !!part.own.news
        color: ui.fg
        text: part.news
    }
    Words {
        objectName: "ownTokenHint"
        text: address.visible ? qsTr("In OBS, under Settings → Stream: choose WHIP, then enter the address and this token.") :
                                qsTr("In OBS, under Settings → Stream: choose WHIP, then enter this token.")
    }
    Press {
        id: renew
        objectName: "newOwnToken"
        text: qsTr("Make a new one")
        icon.name: "view-refresh"
        Accessible.name: qsTr("Make a new bearer token")
        onClicked: question.open()
    }
    ExtraSheet {
        id: question
        objectName: "newOwnTokenQuestion"
        property bool agreed: false
        title: qsTr("Make a new token?")
        primary: qsTr("Make a new one")
        onAboutToShow: agreed = false
        onSubmitted: {
            agreed = true
            close()
            part.own.renew(part.seconds)
        }
        onClosed: {
            if (!part.visible) part.gone()
            else if (agreed) part.enter()  // Beside the new token, which has to be in view.
        }
        ExtraText { text: qsTr("The old one stops working, so put the new one into OBS before you stream again.") }
    }
    Connections {
        target: client
        function onSessionEnded() { ui.dismissForSwitch(question) }
    }
}
