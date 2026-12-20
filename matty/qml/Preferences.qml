import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K
C.Dialog {
    id: prefs
    readonly property bool tv: client.bigscreen
    property Item restoreItem
    function reveal() {
        if (!visible || !viewport.contentItem) return
        const item = ui.activeFocusItem
        for (let p = item; p; p = p.parent) {
            if (p !== options) continue
            const view = viewport.contentItem
            const y = item.mapToItem(options, 0, 0).y
            const margin = 12 * ui.scale
            const bound = Math.max(0, options.implicitHeight - viewport.availableHeight)
            if (y - margin < view.contentY)
                view.contentY = item === mode ? 0 : Math.max(0, y - margin)
            else if (y + item.height + margin > view.contentY + viewport.availableHeight)
                view.contentY = Math.min(bound, y + item.height + margin - viewport.availableHeight)
            return
        }
    }
    Connections {
        target: ui
        function onActiveFocusItemChanged() { if (prefs.visible) Qt.callLater(prefs.reveal) }
    }
    padding: 18 * ui.scale
    font.pixelSize: 14 * ui.scale
    anchors.centerIn: parent
    width: Math.min(ui.width-36,(tv ? 650 : 590)*ui.scale)
    height: Math.min(ui.height-36,680*ui.scale)
    title: qsTr("Settings")
    standardButtons: tv ? C.Dialog.NoButton : C.Dialog.Close
    closePolicy: C.Popup.CloseOnEscape
    header: RowLayout {
        C.Label {
            Layout.leftMargin: prefs.padding
            Layout.topMargin: prefs.padding
            Layout.fillWidth: true
            text: prefs.title
            font.pixelSize: Math.round(21 * ui.scale)
            font.weight: Font.DemiBold
        }
        AdaptiveButton {
            objectName: "prefsClose"
            visible: prefs.tv
            Layout.topMargin: prefs.padding
            Layout.rightMargin: prefs.padding
            title: qsTr("Close")
            glyph: "dialog-close"
            onTriggered: prefs.close()
        }
    }
    modal: true
    focus: true
    onAboutToShow: restoreItem = ui.activeFocusItem
    onOpened: {
        viewport.contentItem.contentY = 0
        mode.forceActiveFocus(Qt.TabFocusReason)
    }
    onClosed: if (restoreItem?.visible && restoreItem.enabled) restoreItem.forceActiveFocus(Qt.TabFocusReason)
    component Hint: C.Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        wrapMode: Text.Wrap
        font.pixelSize: Math.round(14 * ui.scale)
    }
    component Section: C.Label {
        Layout.fillWidth: true
        font.bold: true
        font.pixelSize: 16*ui.scale
        Layout.topMargin: 12
    }
    component Option: C.CheckBox {
        id: option
        Binding { target: option.contentItem; property: "visible"; value: false; when: client.bigscreen }
        Binding { target: option.indicator; property: "visible"; value: false; when: client.bigscreen }
        required property string key
        objectName: "option_" + key
        Layout.minimumHeight: prefs.tv ? 39 * ui.scale : 0
        Layout.minimumWidth: 0
        font.pixelSize: Math.round((prefs.tv ? 16 : 14) * ui.scale)
        Rectangle {
            z: 10
            visible: client.bigscreen
            anchors.fill: parent
            color: K.Theme.backgroundColor
            radius: 5 * ui.scale
            border.color: option.activeFocus ? ui.accent : "transparent"
            border.width: Math.ceil(2 * ui.scale)
            RowLayout {
                anchors.fill: parent
                anchors.margins: 7 * ui.scale
                spacing: 10 * ui.scale
                Rectangle {
                    Layout.preferredHeight: 20 * ui.scale
                    Layout.preferredWidth: Layout.preferredHeight
                    radius: 3 * ui.scale
                    border.color: option.checked ? ui.accent : K.Theme.textColor
                    border.width: Math.ceil(ui.scale)
                    color: option.checked ? ui.accent : "transparent"
                    K.Icon {
                        anchors.fill: parent
                        visible: option.checked
                        isMask: true
                        color: ui.accent.hslLightness > 0.55 ? "#15191d" : "white"
                        source: "checkmark"
                    }
                }
                C.Label {
                    text: option.text
                    color: K.Theme.textColor
                    opacity: option.enabled ? 1 : 0.55
                    font.pixelSize: Math.round(16 * ui.scale)
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    wrapMode: Text.Wrap
                }
            }
        }
        checked: !!client.settings[key]
        Layout.fillWidth: true
        onToggled: client.setting(key,checked)
    }
    component Choice: C.ComboBox {
        id: choice
        required property string key
        objectName: "choice_" + key
        readonly property bool handlesDpad: prefs.tv
        Layout.minimumHeight: prefs.tv ? 42 * ui.scale : 0
        font.pixelSize: Math.round((prefs.tv ? 17 : 14) * ui.scale)
        Rectangle {
            anchors.fill: parent
            visible: client.bigscreen
            color: K.Theme.backgroundColor
            radius: 5 * ui.scale
            border.color: choice.activeFocus ? ui.accent : K.Theme.disabledTextColor
            border.width: choice.activeFocus ? Math.ceil(2 * ui.scale) : 1
            RowLayout {
                anchors.fill: parent
                anchors.margins: 7 * ui.scale
                K.Icon { source: "go-previous"; implicitWidth: 18 * ui.scale; implicitHeight: implicitWidth }
                C.Label {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: choice.currentText
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    font.pixelSize: Math.round(17 * ui.scale)
                }
                K.Icon { source: "go-next"; implicitWidth: 18 * ui.scale; implicitHeight: implicitWidth }
            }
        }
        Keys.onPressed: event => {
            if (!prefs.tv || popup.visible) return
            if (event.key === Qt.Key_Up || event.key === Qt.Key_Down)
                nextItemInFocusChain(event.key === Qt.Key_Down).forceActiveFocus(Qt.TabFocusReason)
            else if ([Qt.Key_Left, Qt.Key_Right, Qt.Key_Select, Qt.Key_Enter, Qt.Key_Return].includes(event.key)) {
                const index = (currentIndex + (event.key === Qt.Key_Left ? count - 1 : 1)) % count
                client.setting(key, model[index])
            } else return
            event.accepted = true
        }
        currentIndex: model.indexOf(client.settings[key])
        Layout.fillWidth: true
        onActivated: client.setting(key,currentText)
    }
    contentItem: C.ScrollView {
        id: viewport
        clip: true
        contentWidth: availableWidth
        onAvailableHeightChanged: Qt.callLater(prefs.reveal)
        contentHeight: options.implicitHeight
        C.ScrollBar.horizontal.policy: C.ScrollBar.AlwaysOff
        ColumnLayout {
            id: options
            width: viewport.availableWidth - Math.max(16, viewport.effectiveScrollBarWidth)
            spacing: Math.round(5 * ui.scale)
            Section { text: qsTr("Appearance") }
            Hint { visible: prefs.tv; text: qsTr("Use Left and Right to change a choice. Press OK to toggle a setting.") }
            GridLayout {
                columns: 2; columnSpacing: 14; Layout.fillWidth: true
                C.Label { text: qsTr("Layout") }
                Choice { id: mode; key: "mode"; model: ["Auto","Desktop","Bigscreen"] }
                C.Label { text: qsTr("Theme") }
                Choice { key: "theme"; model: ["System","Light","Dim","OLED"] }
                C.Label { text: qsTr("Accent") }
                Choice { key: "accent"; model: ["System","Blue","Red"] }
            }
            Option { key: "members"; text: qsTr("Show members in wide windows") }
            Option { key: "colorNames"; text: qsTr("Color names in chat") }
            Option { key: "collapsed"; text: qsTr("Group replies in threads") }
            Section { text: qsTr("Notifications") }
            Option { key: "notifications"; text: qsTr("Notify about mentions") }
            Option { key: "notifyAllDms"; enabled: client.settings.notifications; text: qsTr("Also notify for unmuted direct and group messages") }
            Option { key: "previews"; enabled: client.settings.notifications; text: qsTr("Include server, sender and message preview") }
            Option { key: "stayOpen"; text: qsTr("Keep running in the system tray when closed") }
            Section { text: qsTr("Sessions and storage") }
            Option { key: "remember"; text: qsTr("Save sessions in the desktop wallet") }
            Option { key: "autoConnect"; enabled: client.settings.remember; text: qsTr("Reconnect to signed-in servers on startup") }
            Option { key: "cache"; enabled: client.settings.remember; text: qsTr("Encrypt recent messages and viewed chat images on disk") }
            Option { key: "preload"; enabled: client.settings.cache; text: qsTr("Load up to 12 conversations ahead") }
            Hint {
                text: client.template ? qsTr("These defaults apply in the app qube. The editor never opens your wallet.") :
                    qsTr("The wallet stores a session token, never your password. Switching off storage clears cached messages and pictures. Switching off the wallet also removes saved sessions.")
            }
            Section { text: qsTr("Privacy and Qubes OS") }
            Option { key: "confirmLinks"; text: qsTr("Confirm before opening web links") }
            Option { key: "disposableLinks"; text: qsTr("Open web links only in a disposable qube") }
            Option { key: "autoplayGifs"; text: qsTr("Play GIFs automatically") }
            Option { key: "remoteGifs"; text: qsTr("Allow remote GIFs and Giphy searches") }
            Option { key: "allowWebRTC"; text: qsTr("Allow WebRTC for the voice bridge and live video") }
            Hint { text: qsTr("Direct Mumble uses its own TCP connection and works with WebRTC off. Both voice modes need microphone access to speak.") }
            Option { key: "voiceSounds"; text: qsTr("Play voice channel sounds") }
            K.Separator { Layout.fillWidth: true }
            C.Label { text: "Matty Plasma 0.7.0   ·   Qt 6 / KDE"; Layout.bottomMargin: 10 }
        }
    }
}
