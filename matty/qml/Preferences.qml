import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K
C.Dialog {
    id: prefs
    readonly property bool tv: client.bigscreen
    property Item restoreItem
    property string channel: ""
    property int section: 0
    property int distributorIndex: 0
    // A choice has a private preview until the second OK. In particular,
    // browsing past Desktop must not switch modes under the remote user.
    property Item editor: null
    // Let the window paint the selected theme without saving it. Losing
    // focus, Back and closing Settings all discard the same private draft.
    readonly property string themePreview: tv && visible && editor===theme
                                           ? theme.model[theme.draft] : ""
    property Item enteringFromBelow: null
    readonly property real edge: prefs.tv ? Math.min(ui.tvSafe, ui.height * .056) : 18
    readonly property color onAccent: ui.accent.hslLightness > .56 ? "#09172a" : "white"
    readonly property var categories: [
        {title: qsTr("Appearance"), icon: "preferences-desktop-theme", controls: [mode,theme,accent,burnInProtection,members,colorNames]},
        {title: qsTr("Notifications"), icon: "preferences-desktop-notification", controls: [notifications,notifyAllDms,notifyAll,previews,activityBanners,messageSounds,stayOpen,discover,distributors,enablePush,testPush,retryPush]},
        {title: qsTr("Sessions and storage"), icon: "wallet-open", controls: [remember,autoConnect,startMinimized,cache,preload,keepOutbox,review]},
        {title: qsTr("Privacy and Qubes OS"), icon: "security-high", controls: [confirmLinks,disposableLinks,webRoute,mediaRoute,youtubeRoute,documentsRoute,autoplayGifs,remoteGifs]},
        {title: qsTr("Voice and video"), icon: "audio-headphones", controls: [microphone,allowWebRTC,voiceSounds,navigationSounds,normalizeMedia,lockControls,lockMic,embedTwitch,youTubeApp,useOpenTubeX,useSpotify]},
        {title: qsTr("Chat"), icon: "mail-message", controls: [showThreadReplies,compact,previewCards,showTyping,sendTyping,enterSends,gifSend,avifPhotos,favorite,quickReactions]},
        {title: qsTr("Controller"), icon: "input-keyboard", controls: [controllers,keypadMode,vimKeys]},
        {title: qsTr("Verification"), icon: "security-medium", controls: [recheck,prove,copyComputer]}
    ]
    property bool jumpToVerification: false
    function openVerification() {
        jumpToVerification = true
        open()
    }
    function selectSection(index, dir) {
        editor=null
        enteringFromBelow=null
        revealMotion.stop()
        if (tv && section!==index && K.Units.shortDuration>0 && K.Units.longDuration>0) {
            sectionMotion.stop()
            sectionMotion.from=(index>section ? 1 : -1)*Math.round(10*ui.scale)
            sectionMotion.start()
        }
        section = index
        if (dir>=0) viewport.contentItem.contentY = 0
        if (!dir) {
            navigation.itemAt(index)?.forceActiveFocus(Qt.TabFocusReason)
            return
        }
        const items = categories[index].controls.filter(b=>b.enabled && b.visible)
        const target = items[dir>0 ? 0 : items.length-1]
        if (dir<0) enteringFromBelow=target
        target?.forceActiveFocus(Qt.TabFocusReason)
    }
    // With a mouse. The focus stays on the name of the page.
    function turnTo(index) {
        editor=null
        section=index
        viewport.contentItem.contentY=0
    }
    function step(item, dir) {
        editor=null
        enteringFromBelow=null
        const items = categories[section].controls.filter(b=>b.enabled && b.visible)
        const next = items.indexOf(item)+dir
        if (next>=0 && next<items.length) items[next].forceActiveFocus(Qt.TabFocusReason)
        else if (section+dir>=0 && section+dir<categories.length) selectSection(section+dir,dir)
    }
    function settingKey(item, event) {
        if (!tv) return
        const key=event.key
        if (key===Qt.Key_Up || key===Qt.Key_Down)
            step(item,key===Qt.Key_Up ? -1 : 1)
        else if (key===Qt.Key_Left || key===Qt.Key_Right) {
            if (editor===item) {
                item.adjust(key===Qt.Key_Left ? -1 : 1)
                ui.playCue("move")
            }
            else if (key===Qt.Key_Left) selectSection(section,0)
        } else if ([Qt.Key_Select,Qt.Key_Enter,Qt.Key_Return,Qt.Key_Space].includes(key)) {
            if (!event.isAutoRepeat) {
                const editing=editor===item
                item.click()
                if (editing) ui.playCue("confirm")
                else if (editor===item) ui.playCue("open")
            }
        } else if (editor===item && (key===Qt.Key_Escape || key===Qt.Key_Back)) {
            if (!event.isAutoRepeat) { editor=null; ui.playCue("back") }
        } else return
        event.accepted=true
    }
    function reveal() {
        if (!visible || !viewport.contentItem) return
        const item = ui.activeFocusItem
        for (let p = item; p; p = p.parent) {
            if (p !== options) continue
            const view = viewport.contentItem
            const y = item.mapToItem(options, 0, 0).y
            const margin = 12 * ui.scale
            const bound = Math.max(0, options.implicitHeight - viewport.availableHeight)
            // On an upward section crossing the last enabled row can be
            // above disabled rows. Align it using the *new* page geometry.
            if (item===enteringFromBelow) {
                revealMotion.stop()
                view.contentY=Math.min(bound,Math.max(0,y-margin))
                return
            }
            const last = item===burnInProtection ? burnInHint : item===microphone ? microphoneHint : item===youTubeApp ? tubeHint :
                item===useOpenTubeX ? sitesHint : item===useSpotify ? spotifyHint : item===avifPhotos ? avifHint :
                tv && (item===messageSounds || (item===notifications && !client.settings.notifications)) ? pushHint : controllers.activeFocus ? controllers : item
            const bottom = last.mapToItem(options,0,last.height).y + margin
            let target = revealMotion.running ? revealMotion.to : view.contentY
            if (y - margin < target)
                target = item === mode ? 0 : Math.max(0, y - margin)
            else if (bottom > target + viewport.availableHeight)
                target = Math.min(bound, bottom - viewport.availableHeight, Math.max(0,y-margin))
            if (revealMotion.running && Math.abs(revealMotion.to-target)<1) return
            revealMotion.stop()
            if (tv && K.Units.shortDuration>0 && Math.abs(view.contentY-target)>1) {
                revealMotion.from=view.contentY
                revealMotion.to=target
                revealMotion.start()
            } else view.contentY=target
            return
        }
    }
    NumberAnimation {
        id: revealMotion
        target: viewport.contentItem
        property: "contentY"
        duration: Math.min(140,K.Units.shortDuration)
        easing.type: Easing.OutQuad
    }
    Connections {
        target: ui
        function onActiveFocusItemChanged() { if (prefs.visible) Qt.callLater(prefs.reveal) }
    }
    Connections {
        target: client
        // A switch can leave the row that has the focus as the last one to reach.
        function onPrefs() { if (prefs.tv && prefs.visible) Qt.callLater(prefs.reveal) }
    }
    padding: edge
    leftPadding: tv ? edge : 0
    rightPadding: leftPadding
    topPadding: tv ? edge : 0
    bottomPadding: topPadding
    font.pixelSize: 14 * ui.scale
    anchors.centerIn: parent
    width: tv ? ui.width : Math.min(ui.width-36,820)
    height: tv ? ui.height : Math.min(ui.height-36,600)
    title: qsTr("Settings")
    footer: null
    // The names of the pages, on the left. A small window shows their icons only.
    readonly property bool slim: !tv && width<680
    readonly property int column: slim ? 58 : 226
    background: Rectangle {
        color: ui.bg
        radius: prefs.tv ? 0 : 12
        border.color: ui.line
        border.width: prefs.tv ? 0 : 1
        Rectangle {
            visible: !prefs.tv
            x: 1; y: 1
            width: prefs.column-1; height: parent.height-2
            topLeftRadius: parent.radius-1; bottomLeftRadius: topLeftRadius
            color: ui.panel
            Rectangle { x: parent.width; width: 1; height: parent.height; color: ui.line }
        }
    }
    // On a television the page fills the screen. In a window the workspace shows around it.
    closePolicy: editor ? C.Popup.NoAutoClose : tv ? C.Popup.CloseOnEscape : C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    header: RowLayout {
        spacing: prefs.tv ? 14*ui.scale : 0
        Image {
            visible: prefs.tv
            Layout.leftMargin: prefs.padding
            Layout.topMargin: prefs.padding
            Layout.preferredHeight: 40*ui.scale
            Layout.preferredWidth: Layout.preferredHeight
            source: "../matty.svg"
            sourceSize.width: 160
        }
        C.Label {
            textFormat: Text.PlainText
            Layout.leftMargin: prefs.tv ? 0 : prefs.edge
            Layout.topMargin: prefs.edge
            Layout.fillWidth: prefs.tv
            Layout.preferredWidth: prefs.tv ? -1 : prefs.column-prefs.edge
            Layout.bottomMargin: prefs.tv ? 0 : 12
            color: ui.fg
            text: prefs.slim ? "" : prefs.title
            font.pixelSize: Math.round((prefs.tv ? 31 : 19) * ui.scale)
            font.weight: Font.DemiBold
        }
        C.Label {
            objectName: "prefsPage"
            visible: !prefs.tv
            Layout.leftMargin: 22
            Layout.topMargin: prefs.edge
            Layout.bottomMargin: 12
            Layout.fillWidth: true; Layout.minimumWidth: 0
            textFormat: Text.PlainText; elide: Text.ElideRight
            text: prefs.categories[prefs.section].title
            color: ui.fg
            font.pixelSize: 19; font.weight: Font.DemiBold
        }
        SheetCross { objectName: "prefsCross"; edge: prefs.edge; onClicked: prefs.close() }
        C.Label {
            textFormat: Text.PlainText
            objectName: "prefsUnread"
            Layout.topMargin: prefs.padding
            Layout.rightMargin: prefs.padding
            visible: prefs.tv && client.signedIn && client.unreadRows.length>0
            text: (client.unreadMentions ? "@ "+client.unreadMentions+"   ·   " : "") +
                  qsTr("%1 unread").arg(client.unreadRows.length)
            font.pixelSize: 18*ui.scale
            font.weight: Font.DemiBold
            color: client.unreadMentions ? (ui.dark ? "#ff96ac" : "#b82448") : ui.accent
        }
        AdaptiveButton {
            id: closeAction
            objectName: "prefsClose"
            tvDown: navigation.count ? navigation.itemAt(prefs.section) : null
            tvLeft: tvDown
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
    enter: Transition {}
    exit: Transition {}
    onAboutToShow: {
        restoreItem=ui.activeFocusItem
        channel=client.channelId
        if (!tv) client.checkPlayers()
    }
    onOpened: {
        viewport.contentItem.contentY = 0
        if (jumpToVerification) {
            selectSection(7,1)
            Qt.callLater(prefs.reveal)
        } else if (tv) {
            section = 0
            mode.forceActiveFocus(Qt.TabFocusReason)
        } else {
            section = 0
            // The arrow keys work at once, and nothing looks chosen to somebody with a mouse.
            navigation.itemAt(0)?.forceActiveFocus(Qt.PopupFocusReason)
        }
        jumpToVerification = false
    }
    onClosed: {
        if (routePicker.visible) routePicker.reject()
        editor=null
        enteringFromBelow=null
        revealMotion.stop()
        const origin=restoreItem
        restoreItem=null
        channel=""
        if (origin?.visible && origin.enabled) origin.forceActiveFocus(Qt.TabFocusReason)
        else if (tv) Qt.callLater(ui.restoreWorkspaceFocus)
    }
    QubeDestination {
        id: routePicker
        objectName: "qubeDestination"
        z: prefs.z+1
    }
    ExpressionPicker {
        id: favoritePicker
        objectName: "favoritePicker"
        z: prefs.z+1
        emojiOnly: true
        builtInOnly: !client.signedIn
        rememberChoice: false
        property string account: ""
        property string site: ""
        readonly property bool sameAccount: account===client.myId && site===client.site
        exit: Transition {}
        function pickForAccount() {
            account=client.myId
            site=client.site
            pick()
        }
        onPickedEmoji: (name, serverId)=>{ if (sameAccount) client.chooseFavorite(name,serverId) }
        onClosed: if (prefs.visible && sameAccount) favorite.forceActiveFocus(Qt.TabFocusReason)
    }
    component Hint: C.Label {
        textFormat: Text.PlainText
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        wrapMode: Text.Wrap
        font.pixelSize: Math.round((prefs.tv ? 16 : 13) * ui.scale)
        color: ui.muted
        Layout.topMargin: prefs.tv ? 8*ui.scale : 0
        // It belongs to what is above it.
        Layout.bottomMargin: prefs.tv ? 0 : 8
    }
    component Section: C.Label {
        textFormat: Text.PlainText
        Layout.fillWidth: true
        font.bold: true
        color: ui.fg
        font.pixelSize: (prefs.tv ? 23 : 15)*ui.scale
        Layout.topMargin: prefs.tv ? 0 : 14
        Layout.bottomMargin: prefs.tv ? 6*ui.scale : 0
    }
    // What a choice beside it is for.
    component Caption: C.Label {
        textFormat: Text.PlainText
        color: ui.fg
        font.pixelSize: (prefs.tv ? 17 : 14)*ui.scale
        Layout.fillWidth: !prefs.tv
        Layout.minimumWidth: 0
        elide: Text.ElideRight
    }
    component SettingAction: C.Button {
        id: button
        property real trailingWidth: 0
        readonly property bool handlesDpad: prefs.tv
        readonly property bool nativeKeys: prefs.tv
        Layout.fillWidth: prefs.tv
        Layout.maximumWidth: options.width
        Layout.minimumHeight: (prefs.tv ? 50 : 34)*ui.scale
        Keys.onPressed: event=>prefs.settingKey(button,event)
        Binding { target: button.contentItem; property: "opacity"; value: 0; when: prefs.tv }
        Binding { target: button.background; property: "visible"; value: !prefs.tv }
        Rectangle {
            anchors.fill: parent
            visible: prefs.tv
            color: button.activeFocus ? ui.accent : ui.panel
            radius: 9*ui.scale
            border.color: button.activeFocus ? ui.fg : ui.line
            C.Label {
                textFormat: Text.PlainText
                anchors { left: parent.left; leftMargin: 14*ui.scale; verticalCenter: parent.verticalCenter }
                width: parent.width - 28*ui.scale - button.trailingWidth
                elide: Text.ElideRight
                text: button.text
                color: button.activeFocus ? prefs.onAccent : ui.fg
                font.pixelSize: Math.round(17*ui.scale)
            }
        }
    }
    component QubeRoute: SettingAction {
        id: route
        required property string key
        required property string label
        required property string description
        property Item inheritFrom: null
        readonly property string destination: client.settings[key] || ""
        readonly property string resolved: !destination && inheritFrom ? inheritFrom.resolved :
            !destination || destination==="@dispvm" ? qsTr("Default disposable") :
            destination.startsWith("@dispvm:") ? qsTr("Disposable from %1").arg(destination.slice(8)) :
            qsTr("Existing qube %1").arg(destination)
        readonly property string summary: !destination && inheritFrom ?
            qsTr("Same as %1").arg(inheritFrom.label) : resolved
        objectName: "route_"+key
        Layout.minimumWidth: 0
        visible: !!client.settings.disposableLinks && prefs.section===3
        text: qsTr("%1  ·  %2").arg(label).arg(summary)
        Accessible.description: description
        onClicked: routePicker.edit(route)
    }
    component Option: AdaptiveCheckBox {
        id: option
        required property string key
        objectName: "option_" + key
        readonly property bool handlesDpad: prefs.tv
        Keys.onPressed: event=>prefs.settingKey(option,event)
        checked: !!client.settings[key]
        onToggled: {
            client.setting(key,checked)
            ui.playCue(checked ? "on" : "off")
        }
    }
    component Choice: C.ComboBox {
        id: choice
        // The wheel moves the page. It must not change a setting on the way.
        wheelEnabled: false
        Binding { target: choice.background; property: "visible"; value: !prefs.tv }
        Binding { target: choice.indicator; property: "opacity"; value: 0; when: prefs.tv }
        Binding { target: choice.contentItem; property: "opacity"; value: 0; when: prefs.tv }
        required property string key
        objectName: "choice_" + key
        readonly property bool handlesDpad: prefs.tv
        readonly property bool editing: prefs.editor===choice
        property int draft: 0
        property int saved: model.indexOf(client.settings[key])
        property var chosen: index=>client.setting(key,model[index])
        function adjust(dir) {
            if (count) draft=(draft+dir+count)%count
        }
        function click() {
            if (!count) return
            if (!editing) {
                draft=Math.max(0,saved)
                prefs.editor=choice
            } else {
                prefs.editor=null
                if (draft!==saved && draft<count) chosen(draft)
            }
        }
        onActiveFocusChanged: if (!activeFocus && editing) prefs.editor=null
        onModelChanged: {
            if (editing) prefs.editor=null
            // A new list puts the box back on its first entry.
            currentIndex=Qt.binding(()=>saved)
        }
        Accessible.description: !prefs.tv ? "" : editing
            ? qsTr("Left or Right to choose. OK to save. Back to cancel.") : qsTr("Press OK to edit.")
        Layout.minimumHeight: prefs.tv ? 50 * ui.scale : 0
        font.pixelSize: Math.round((prefs.tv ? 17 : 14) * ui.scale)
        Rectangle {
            anchors.fill: parent
            visible: client.bigscreen
            readonly property color ink: choice.editing ? ui.accent : choice.activeFocus ? prefs.onAccent : ui.fg
            color: choice.editing ? ui.tint : choice.activeFocus ? ui.accent : ui.panel
            radius: 9 * ui.scale
            border.color: choice.editing ? ui.accent : choice.activeFocus ? ui.fg : ui.line
            border.width: choice.activeFocus ? Math.ceil(2 * ui.scale) : 1
            RowLayout {
                anchors.fill: parent
                anchors.margins: 11 * ui.scale
                K.Icon { visible: choice.editing; isMask: true; color: parent.parent.ink; source: "go-previous"; implicitWidth: 24 * ui.scale; implicitHeight: implicitWidth }
                C.Label {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    color: parent.parent.ink
                    objectName: "value_"+choice.key
                    text: choice.model[choice.editing ? choice.draft : choice.saved] ?? ""
                    textFormat: Text.PlainText
                    horizontalAlignment: choice.editing ? Text.AlignHCenter : Text.AlignLeft
                    elide: Text.ElideRight
                    font.pixelSize: Math.round(17 * ui.scale)
                }
                K.Icon { visible: choice.editing; isMask: true; color: parent.parent.ink; source: "go-next"; implicitWidth: 24 * ui.scale; implicitHeight: implicitWidth }
                TvHint { visible: choice.activeFocus && !choice.editing; button: "OK"; action: qsTr("Edit"); ink: prefs.onAccent; actionInk: ink }
            }
            MouseArea { anchors.fill: parent; onClicked: { choice.forceActiveFocus(); choice.click() } }
        }
        Keys.onPressed: event=>prefs.settingKey(choice,event)
        currentIndex: saved
        Layout.fillWidth: prefs.tv
        Layout.preferredWidth: prefs.tv ? -1 : 250
        onActivated: index=>{ if (!prefs.tv) chosen(index) }
    }
    Binding { target: prefs; property: "margins"; value: 0; when: prefs.tv }
    contentItem: Item {
        Rectangle {
            visible: prefs.tv
            x: -prefs.leftPadding
            y: prefs.bottomPadding + parent.height - prefs.height
            width: prefs.width
            height: prefs.height
            color: ui.bg
        }
        RowLayout {
            anchors.fill: parent
            spacing: prefs.tv ? 30*ui.scale : 0
            ColumnLayout {
                Layout.fillHeight: true
                Layout.preferredWidth: prefs.tv ? Math.min(290*ui.scale,ui.width*.32) : prefs.column-16
                Layout.leftMargin: prefs.tv ? 0 : 8
                Layout.rightMargin: Layout.leftMargin
                Layout.bottomMargin: prefs.tv ? 0 : prefs.edge
                Layout.minimumWidth: 0
                spacing: prefs.tv ? 4*ui.scale : 2
                Repeater {
                    id: navigation
                    model: prefs.categories
                    delegate: C.ItemDelegate {
                        id: tab
                        required property var modelData
                        required property int index
                        readonly property bool chosen: prefs.section===index
                        readonly property bool handlesDpad: true
                        readonly property bool lit: prefs.tv && activeFocus
                        readonly property color ink: lit ? prefs.onAccent : chosen ? ui.accent : ui.fg
                        objectName: "settingsPage"+index
                        Accessible.name: modelData.title
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredHeight: prefs.tv ? Math.min(44*ui.scale,ui.height*.083) : 36
                        leftPadding: (prefs.tv ? 13 : 12)*ui.scale
                        rightPadding: 10*ui.scale
                        C.ToolTip.visible: prefs.slim && hovered
                        C.ToolTip.text: modelData.title
                        onClicked: if (prefs.tv) prefs.selectSection(index,1); else prefs.turnTo(index)
                        Keys.onPressed: event=>{
                            if (prefs.tv && event.key===Qt.Key_Up && index===0) closeAction.takeFocus()
                            else if (event.key===Qt.Key_Up || event.key===Qt.Key_Down)
                                prefs.selectSection((index+(event.key===Qt.Key_Up ? navigation.count-1 : 1))%navigation.count,0)
                            else if ([Qt.Key_Right,Qt.Key_Return,Qt.Key_Enter,Qt.Key_Select].includes(event.key)) prefs.selectSection(index,1)
                            else return
                            event.accepted=true
                        }
                        background: Rectangle {
                            color: tab.lit ? ui.accent : tab.chosen ? ui.tint : !tab.hovered ? "transparent" : prefs.tv ? ui.panel : Qt.alpha(ui.fg,.065)
                            radius: (prefs.tv ? 9 : 7)*ui.scale
                            border.color: tab.lit ? ui.fg : tab.visualFocus ? ui.accent : "transparent"
                            border.width: Math.ceil(2*ui.scale)
                        }
                        contentItem: RowLayout {
                            spacing: 11*ui.scale
                            MediaGlyph {
                                glyph: tab.modelData.icon
                                ink: tab.ink
                                Layout.preferredHeight: prefs.tv ? 24*ui.scale : ui.smallIcon
                                Layout.preferredWidth: Layout.preferredHeight
                            }
                            C.Label {
                                visible: !prefs.slim
                                textFormat: Text.PlainText
                                text: tab.modelData.title
                                color: prefs.tv ? tab.ink : ui.fg
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                elide: Text.ElideRight
                                font.pixelSize: Math.round((prefs.tv ? 17 : 14)*ui.scale)
                                font.weight: tab.chosen ? Font.DemiBold : Font.Normal
                            }
                        }
                    }
                }
                Item { Layout.fillHeight: true }
                C.Label {
                    objectName: "prefsVersion"
                    visible: !prefs.tv && !prefs.slim
                    Layout.leftMargin: 12
                    textFormat: Text.PlainText
                    text: "Matty Plasma " + Qt.application.version
                    color: ui.muted; font.pixelSize: 12
                }
                Hint {
                    visible: prefs.tv && ui.height > 530*ui.scale
                    text: prefs.section===7 ? qsTr("OK to check again. Left returns to categories.") :
                          prefs.editor ? qsTr("Left or Right to choose. OK to save. Back to cancel.")
                         : qsTr("OK to edit or toggle. Left returns to categories.")
                }
                C.Label {
                    textFormat: Text.PlainText
                    visible: prefs.tv && ui.height > 600*ui.scale
                    color: ui.muted
                    font.pixelSize: Math.round(14*ui.scale)
                    text: qsTr("Back closes settings") + "    ·    " + Qt.application.version
                }
            }
            C.ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                Layout.minimumHeight: 0
                Layout.leftMargin: prefs.tv ? 0 : 22
                Layout.bottomMargin: prefs.tv ? 0 : 1
                id: viewport
                objectName: "prefsView"
                clip: true
                contentWidth: availableWidth
                onAvailableHeightChanged: Qt.callLater(prefs.reveal)
                contentHeight: options.implicitHeight
                C.ScrollBar.horizontal.policy: C.ScrollBar.AlwaysOff
                C.ScrollBar.vertical.policy: prefs.tv ? C.ScrollBar.AlwaysOff : C.ScrollBar.AsNeeded
                WheelScroll { area: viewport }
                ColumnLayout {
                    id: options
                    // Focus can arrive before the newly visible rows are laid out.
                    onImplicitHeightChanged: if (prefs.tv && prefs.visible) Qt.callLater(prefs.reveal)
                    transform: Translate { id: sectionOffset }
                    NumberAnimation {
                        id: sectionMotion
                        target: sectionOffset
                        property: "y"
                        to: 0
                        duration: Math.min(140,K.Units.shortDuration)
                        easing.type: Easing.OutCubic
                    }
                    width: viewport.availableWidth - Math.max(prefs.tv ? 0 : 22, viewport.effectiveScrollBarWidth)
                    spacing: Math.round((prefs.tv ? 8 : 6) * ui.scale)
                    Section { visible: prefs.tv && prefs.section===0; text: prefs.categories[0].title }
                    GridLayout {
                        visible: prefs.section===0
                        columns: 2; columnSpacing: 14*ui.scale; Layout.fillWidth: true
                        rowSpacing: prefs.tv ? 8*ui.scale : 5
                        Caption { text: qsTr("Layout") }
                        Choice { id: mode; key: "mode"; model: ["Auto","Desktop","Bigscreen"] }
                        Caption { text: qsTr("Theme") }
                        Choice { id: theme; key: "theme"; model: ["System","Light","Dim","OLED"] }
                        Caption { text: qsTr("Accent") }
                        Choice { id: accent; key: "accent"; model: ["System","Blue","Red"] }
                    }
                    Option {
                        id: burnInProtection
                        visible: prefs.section===0 && client.settings.theme==="OLED"
                        key: "burnInProtection"
                        text: qsTr("OLED burn-in protection")
                        Accessible.description: burnInHint.text
                    }
                    Hint {
                        id: burnInHint
                        visible: burnInProtection.visible
                        text: prefs.tv ? qsTr("Softens text and artwork and moves the picture slightly every minute. Matty dims after 5 minutes without input and shows a drifting clock after 10. About once an hour the screen also goes dark for a minute, but only after a minute without input and never while a video or stream plays.") :
                              qsTr("Softens text and artwork and moves the picture slightly every minute. Matty dims after 5 minutes without input.")
                    }
                    Option { id: members; visible: prefs.section===0; key: "members"; text: qsTr("Show members in wide windows") }
                    Option { id: colorNames; visible: prefs.section===0; key: "colorNames"; text: qsTr("Color names in chat") }
                    Section { visible: prefs.tv && prefs.section===1; text: prefs.categories[1].title }
                    Option { id: notifications; visible: prefs.section===1; key: "notifications"; text: qsTr("Notify about mentions") }
                    Option { id: notifyAllDms; visible: prefs.section===1; key: "notifyAllDms"; enabled: client.settings.notifications; text: qsTr("Also notify for unmuted direct and group messages") }
                    Option { id: notifyAll; visible: prefs.section===1; key: "notifyAll"; enabled: client.settings.notifications; text: qsTr("Also notify for every message in unmuted channels") }
                    Option { id: previews; visible: prefs.section===1; key: "previews"; enabled: client.settings.notifications; text: qsTr("Include server, sender and message preview") }
                    Option { id: activityBanners; visible: prefs.section===1; key: "activityBanners"; enabled: client.settings.notifications; text: qsTr("Show new message banners inside Matty") }
                    GridLayout {
                        visible: prefs.section===1
                        columns: 2; columnSpacing: 14*ui.scale; Layout.fillWidth: true
                        Caption { text: qsTr("Sound for") }
                        Choice {
                            id: messageSounds
                            readonly property var values: ["All","Mentions","Off"]
                            key: "messageSounds"
                            enabled: client.settings.notifications
                            Accessible.name: qsTr("Sound for new messages")
                            model: [qsTr("All new messages"),qsTr("Mentions and direct messages"),qsTr("No messages")]
                            saved: values.indexOf(client.settings.messageSounds)
                            chosen: index=>{
                                client.setting("messageSounds",values[index])
                                if (values[index]!=="Off" && !client.template) messageSound.play(false)
                            }
                        }
                    }
                    Option { id: stayOpen; visible: !prefs.tv && prefs.section===1; key: "stayOpen"; text: qsTr("Keep running in the system tray when closed") }
                    Section { visible: prefs.section===1; text: qsTr("UnifiedPush · notifications while closed") }
                    Hint { id: pushHint; visible: prefs.section===1; text: pushService.status; textFormat: Text.PlainText }
                    SettingAction {
                        id: discover
                        objectName: "discoverPush"
                        enabled: pushService.available && !pushService.enabled
                        visible: enabled && prefs.section===1
                        text: qsTr("Find desktop distributors")
                        onClicked: { prefs.distributorIndex=0; pushService.discover() }
                    }
                    Choice {
                        id: distributors
                        key: "pushDistributor"
                        enabled: discover.enabled && pushService.choices.length>1
                        visible: enabled && prefs.section===1
                        Accessible.name: qsTr("Push distributor")
                        model: pushService.choices
                        saved: prefs.distributorIndex
                        chosen: index=>prefs.distributorIndex=index
                    }
                    SettingAction {
                        id: enablePush
                        objectName: "togglePush"
                        enabled: pushService.enabled || (pushService.available && pushService.choices.length>prefs.distributorIndex)
                        visible: enabled && prefs.section===1
                        text: pushService.enabled ? qsTr("Turn off push for this server") : qsTr("Enable with %1").arg(pushService.choices[prefs.distributorIndex] || "")
                        onClicked: {
                            if (pushService.enabled) pushService.disable()
                            else pushService.enable(prefs.distributorIndex)
                        }
                    }
                    SettingAction {
                        id: testPush
                        enabled: pushService.available && pushService.enabled
                        visible: enabled && prefs.section===1
                        text: qsTr("Send a test notification")
                        onClicked: pushService.test()
                    }
                    SettingAction {
                        id: retryPush
                        enabled: testPush.enabled
                        visible: enabled && prefs.section===1
                        text: qsTr("Retry registration")
                        onClicked: pushService.retry()
                    }
                    Section { visible: prefs.tv && prefs.section===2; text: prefs.categories[2].title }
                    Option { id: remember; visible: prefs.section===2; key: "remember"; text: qsTr("Save sessions in the desktop wallet") }
                    Option { id: autoConnect; visible: prefs.section===2; key: "autoConnect"; enabled: client.settings.remember; text: qsTr("Reconnect to signed-in servers on startup") }
                    Option {
                        id: startMinimized
                        key: "startMinimized"
                        visible: !client.template && prefs.section===2
                        enabled: !client.template && client.settings.remember && client.settings.autoConnect
                        text: qsTr("Start minimized and reconnect at desktop login")
                    }
                    Hint {
                        visible: startMinimized.visible
                        text: startMinimized.enabled ? qsTr("Uses saved sessions on this device. Open Matty from the launcher to bring it back.") :
                              qsTr("Turn on wallet storage and reconnect to start Matty at login.")
                    }
                    Option { id: cache; visible: prefs.section===2; key: "cache"; enabled: client.settings.remember; text: qsTr("Encrypt recent messages and viewed chat images on disk") }
                    Option { id: preload; visible: prefs.section===2; key: "preload"; enabled: client.settings.cache; text: qsTr("Load up to 12 chats and 60 pictures ahead") }
                    Option { id: keepOutbox; visible: prefs.section===2; key: "keepOutbox"; enabled: client.settings.remember && client.settings.cache; text: qsTr("Keep an encrypted outbox and send queued posts on reconnect") }
                    SettingAction {
                        id: review
                        enabled: client.signedIn && client.unsentCount>0
                        visible: enabled && prefs.section===2
                        objectName: "reviewUnsent"
                        text: qsTr("Review unsent messages (%1)").arg(client.unsentCount)
                        onClicked: { prefs.close(); client.reviewUnsent() }
                    }
                    Hint {
                        visible: prefs.section===2
                        text: client.template ? qsTr("These defaults apply in the app qube. The editor never opens your wallet.") :
                            qsTr("Load ahead runs while Matty is active. After restart, check unsent posts before retrying. Turning off storage clears the saved outbox, messages and pictures.")
                    }
                    Section { visible: prefs.tv && prefs.section===3; text: prefs.categories[3].title }
                    Option { id: confirmLinks; visible: prefs.section===3; key: "confirmLinks"; text: qsTr("Confirm before opening external links") }
                    Option { id: disposableLinks; visible: prefs.section===3; key: "disposableLinks"; text: qsTr("Open links and attachments in other qubes") }
                    QubeRoute {
                        id: webRoute
                        key: "qubesWeb"
                        label: qsTr("Web links")
                        description: qsTr("Use this destination for web links. Media and YouTube follow it unless you choose another destination.")
                    }
                    QubeRoute {
                        id: mediaRoute
                        key: "qubesMedia"
                        label: qsTr("Media")
                        inheritFrom: webRoute
                        description: qsTr("Open Spotify and Twitch links here, along with uploaded images, videos and audio.")
                    }
                    QubeRoute {
                        id: youtubeRoute
                        key: "qubesYouTube"
                        label: qsTr("YouTube")
                        inheritFrom: mediaRoute
                        description: qsTr("Use the Media destination for YouTube links or choose a separate qube.")
                    }
                    QubeRoute {
                        id: documentsRoute
                        key: "qubesDocuments"
                        label: qsTr("Documents")
                        description: qsTr("Open documents and other attachments here. Media uses a separate setting.")
                    }
                    Option { id: autoplayGifs; visible: prefs.section===3; key: "autoplayGifs"; text: qsTr("Play GIFs automatically") }
                    Option { id: remoteGifs; visible: prefs.section===3; key: "remoteGifs"; text: qsTr("Allow remote GIFs and Giphy searches") }
                    Section { visible: prefs.tv && prefs.section===4; text: prefs.categories[4].title }
                    RowLayout {
                        visible: !client.template && prefs.section===4
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 14*ui.scale
                        Caption { text: qsTr("Microphone") }
                        Choice {
                            id: microphone
                            key: "microphone"
                            Layout.minimumWidth: 0
                            Accessible.name: qsTr("Default microphone")
                            readonly property var devices: !client.template && prefs.visible && visible ? microphones.options : []
                            model: devices.map(device=>device.name)
                            saved: devices.findIndex(device=>device.key===client.settings.microphone)
                            chosen: index=>{
                                const device=devices[index]
                                if (device) client.setting("microphone",device.key)
                            }
                            // Do not accept a stale popup index after a device is unplugged.
                            onDevicesChanged: if (!prefs.tv && prefs.visible && popup.visible) popup.close()
                            delegate: C.ItemDelegate {
                                id: inputChoice
                                required property int index
                                required property string modelData
                                width: microphone.width
                                highlighted: microphone.highlightedIndex===index
                                text: ui.plain(modelData)
                                contentItem: C.Label {
                                    text: inputChoice.modelData
                                    textFormat: Text.PlainText
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }
                    Hint {
                        id: microphoneHint
                        visible: microphone.visible
                        text: qsTr("Used for calls and dictation. Changing this setting mutes your mic. If the selected mic is unavailable, Matty won’t record.")
                    }
                    Option { id: allowWebRTC; visible: prefs.section===4; key: "allowWebRTC"; text: qsTr("Allow WebRTC for the voice bridge and live video") }
                    Hint { visible: prefs.section===4; text: qsTr("Direct Mumble uses its own TCP connection and works with WebRTC off. Both voice modes need microphone access to speak.") }
                    Option { id: voiceSounds; visible: prefs.section===4; key: "voiceSounds"; text: qsTr("Play voice channel sounds") }
                    Option { id: navigationSounds; visible: prefs.tv && prefs.section===4; key: "navigationSounds"; text: qsTr("Bigscreen navigation sounds") }
                    Option { id: normalizeMedia; visible: prefs.section===4; key: "normalizeMedia"; text: qsTr("Normalize media volume") }
                    Hint { visible: prefs.section===4; text: qsTr("Soften loud passages in chat videos, clips and live streams. Calls and browser players keep their own volume.") }
                    Option {
                        id: lockControls
                        visible: prefs.section===4
                        key: "lockControls"
                        text: qsTr("Control calls from the Plasma lock screen")
                    }
                    Hint {
                        visible: prefs.section===4 && client.settings.lockControls
                        text: prefs.tv ? qsTr("Pause mutes your mic. Press Next twice to leave. Bigscreen uses the remote’s media keys.") :
                              qsTr("Pause mutes your mic. Press Next twice to leave.")
                    }
                    SettingAction {
                        id: lockMic
                        objectName: "lockMicPermission"
                        visible: prefs.section===4 && enabled
                        enabled: client.settings.lockControls && callControls.available
                        text: callControls.unmuteAllowed ? qsTr("Revoke locked mic access") : qsTr("Allow Play twice to unmute on next lock")
                        onClicked: callControls.togglePermission()
                    }
                    Hint {
                        visible: lockMic.visible
                        text: qsTr("Anyone with the remote or session access could open this call’s microphone. Permission ends on unlock or disconnect.")
                    }
                    Option { id: embedTwitch; visible: prefs.section===4; key: "embedTwitch"; enabled: !client.settings.disposableLinks; text: qsTr("Play Twitch inside Matty when the server allows it") }
                    Hint {
                        visible: prefs.section===4
                        text: client.settings.disposableLinks ? qsTr("Twitch uses the Media destination in Privacy and Qubes OS.") :
                              qsTr("Opening the player connects to Twitch.")
                    }
                    GridLayout {
                        visible: prefs.section===4
                        columns: 2; columnSpacing: 14*ui.scale; Layout.fillWidth: true
                        Caption { text: qsTr("Open YouTube in") }
                        Choice {
                            id: youTubeApp
                            readonly property var apps: ["VacuumTube","OpenTubeX","FreeTube"]
                            readonly property bool elsewhere: client.template || client.isDemo
                            readonly property var there: apps.filter(app=>client.playerStatus[app]==="installed")
                            readonly property bool known: elsewhere || apps.every(app=>!!client.playerStatus[app])
                            readonly property string wanted: client.settings.youTubeApp
                            // Only what can be chosen here, and what was chosen before.
                            readonly property var values: ["Automatic",...apps.filter(app=>elsewhere || there.includes(app) || app===wanted),"Browser"]
                            readonly property string opens: wanted==="Automatic" ? there[0] || "" : there.includes(wanted) ? wanted : ""
                            key: "youTubeApp"
                            enabled: !client.settings.disposableLinks
                            Accessible.name: qsTr("Open YouTube links in")
                            Accessible.description: tubeHint.text
                            model: values.map(value=>value==="Automatic" ? qsTr("Automatic") : value==="Browser" ? qsTr("Browser") : value)
                            saved: values.indexOf(wanted)
                            chosen: index=>client.setting("youTubeApp",values[index])
                            onVisibleChanged: if (visible && prefs.tv) client.checkPlayers()
                        }
                    }
                    Hint {
                        id: tubeHint
                        objectName: "youTubeHint"
                        visible: prefs.section===4
                        onHeightChanged: if (youTubeApp.activeFocus) Qt.callLater(prefs.reveal)
                        text: client.settings.disposableLinks ? qsTr("YouTube uses the destination set in Privacy and Qubes OS.") :
                              youTubeApp.elsewhere ? qsTr("For TV playback, install VacuumTube from Flathub in the viewing environment. OpenTubeX and FreeTube work too.") :
                              youTubeApp.wanted==="Browser" ? qsTr("YouTube links open in your browser.") :
                              youTubeApp.opens ? qsTr("YouTube links open in %1.").arg(youTubeApp.opens)+
                                  (youTubeApp.wanted==="Automatic" && youTubeApp.there.length>1 ? " "+qsTr("Automatic takes the first of VacuumTube, OpenTubeX and FreeTube.") : "") :
                              !youTubeApp.known ? qsTr("Checking for VacuumTube, OpenTubeX and FreeTube…") :
                              youTubeApp.wanted==="Automatic" ? qsTr("For TV playback, install VacuumTube from Flathub in Discover. OpenTubeX and FreeTube work too. Until then, YouTube opens in your browser.") :
                              qsTr("%1 isn’t installed. Until it is, YouTube opens in your browser.").arg(youTubeApp.wanted)
                    }
                    Option {
                        id: useOpenTubeX
                        key: "useOpenTubeX"
                        visible: prefs.section===4 && !client.settings.disposableLinks &&
                                 (youTubeApp.elsewhere || client.playerStatus.OpenTubeX==="installed" ||
                                  // Off, it has to be turned on again before going back to an older version.
                                  client.settings.useOpenTubeX===false)
                        text: qsTr("Open other video links directly in OpenTubeX")
                        Accessible.description: sitesHint.text
                        // The app can be removed while somebody is on this row.
                        onVisibleChanged: if (!visible && activeFocus) youTubeApp.forceActiveFocus(Qt.TabFocusReason)
                    }
                    Hint {
                        id: sitesHint
                        objectName: "openTubeXHint"
                        visible: useOpenTubeX.visible
                        text: prefs.tv ? qsTr("Twitch, Rumble, Kick, Odysee, PeerTube, SoundCloud, TikTok and the other sites it plays. Hold OK on a message to open its link somewhere else.") :
                              qsTr("Twitch, Rumble, Kick, Odysee, PeerTube, SoundCloud, TikTok and the other sites it plays. Right-click a link to open it somewhere else.")
                    }
                    Option {
                        id: useSpotify
                        key: "useSpotify"
                        visible: prefs.section===4
                        enabled: !client.settings.disposableLinks
                        text: qsTr("Open Spotify links directly in Spotify")
                        Accessible.description: spotifyHint.text
                    }
                    Hint {
                        id: spotifyHint
                        objectName: "spotifyHint"
                        visible: prefs.section===4
                        onHeightChanged: if (useSpotify.activeFocus) Qt.callLater(prefs.reveal)
                        text: client.settings.disposableLinks ? qsTr("Spotify uses the Media destination in Privacy and Qubes OS.") :
                              client.template || client.isDemo ? qsTr("Install the Spotify Flatpak in the viewing environment to open music and podcasts.") :
                              client.playerStatus.Spotify==="installed" ? qsTr("Spotify is installed. Turn this off to use your browser.") :
                              client.playerStatus.Spotify==="missing" ? qsTr("Install Spotify from Flathub in Discover. Until then, Spotify links open in your browser.") :
                              qsTr("Checking for Spotify…")
                    }
                    Section { visible: prefs.tv && prefs.section===5; text: prefs.categories[5].title }
                    Option { id: showThreadReplies; visible: prefs.section===5; key: "showThreadReplies"; text: qsTr("Show thread replies in main chat") }
                    Option { id: compact; visible: prefs.section===5; key: "compactMessages"; text: qsTr("Compact messages without avatars") }
                    Option { id: previewCards; visible: prefs.section===5; key: "linkPreviews"; text: qsTr("Show link preview cards") }
                    Option { id: showTyping; visible: prefs.section===5; key: "showTyping"; text: qsTr("Show who’s typing") }
                    Option { id: sendTyping; visible: prefs.section===5; key: "sendTyping"; text: qsTr("Let others see when I’m typing") }
                    Option { id: enterSends; visible: prefs.section===5; key: "enterToSend"; text: qsTr("Press Enter to send") }
                    Option { id: gifSend; visible: prefs.section===5; key: "sendGifsImmediately"; text: qsTr("Send a picked GIF immediately as a separate post") }
                    // Only there while the server's administrators try out AVIF.
                    Option {
                        id: avifPhotos
                        visible: prefs.section===5 && plugin.avifPhotos && !client.template
                        enabled: client.avifReady
                        key: "avifPhotos"
                        text: qsTr("Send photos as AVIF (test)")
                        Accessible.description: avifHint.text
                        // The test can end while somebody is on this row.
                        onVisibleChanged: if (!visible && activeFocus && favorite.visible) favorite.forceActiveFocus(Qt.TabFocusReason)
                    }
                    Hint {
                        id: avifHint
                        objectName: "avifHint"
                        visible: avifPhotos.visible
                        onHeightChanged: if (avifPhotos.activeFocus) Qt.callLater(prefs.reveal)
                        text: !client.avifReady ? qsTr("This computer can’t make AVIF. Install the package kf6-kimageformats and restart Matty.") :
                              [qsTr("Mattermost’s website shows these photos as files without a picture."), client.avifResult].filter(Boolean).join(" ")
                    }
                    SettingAction {
                        id: favorite
                        objectName: "chooseReaction"
                        visible: prefs.section===5
                        readonly property var choice: prefs.visible && visible ? client.favoriteReaction : ({})
                        readonly property string label: choice.missing ? qsTr("Server emoji unavailable") :
                            choice.image ? ":"+choice.name+":" : choice.symbol || qsTr("None")
                        trailingWidth: choice.image ? 42*ui.scale : 0
                        text: (prefs.tv ? qsTr("Double OK reaction") : qsTr("Double-click reaction")) + "    " + label
                        onClicked: favoritePicker.pickForAccount()
                        Binding {
                            when: !prefs.tv && !!favorite.choice.image
                            target: favorite
                            property: "rightPadding"
                            value: favorite.trailingWidth
                        }
                        Picture {
                            objectName: "favoriteImage"
                            anchors { right: parent.right; rightMargin: 12*ui.scale; verticalCenter: parent.verticalCenter }
                            width: (prefs.tv ? 28 : 23)*ui.scale
                            height: width
                            visible: !!favorite.choice.image
                            path: visible && prefs.visible ? "emoji/"+favorite.choice.image+"/image" : ""
                        }
                    }
                    Hint {
                        visible: client.signedIn && prefs.section===5
                        text: qsTr("Server emoji stay on this account. Choosing a built-in emoji clears this account’s override and sets the shared default.")
                    }
                    SettingAction {
                        id: quickReactions
                        objectName: "chooseQuickReactions"
                        visible: prefs.section===5
                        text: qsTr("Quick reactions")
                        onClicked: reactionDefaults.edit(quickReactions,0)
                    }
                    Hint { visible: prefs.section===5; text: qsTr("Pin up to six emoji. Automatic slots use your favorite and recent emoji. Ctrl+Enter sends. Shift+Enter starts a new line.") }
                    Section { visible: prefs.tv && prefs.section===6; text: prefs.categories[6].title }
                    ControllerPanel {
                        id: controllers
                        visible: prefs.section===6
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        editing: prefs.editor===controllers
                        onSettingKey: event=>prefs.settingKey(controllers,event)
                        onChangeEditing: active=>prefs.editor=active ? controllers : null
                    }
                    Option {
                        id: vimKeys
                        enabled: ui.controller==="Keyboard"
                        visible: prefs.section===6 && enabled && controllers.keyboard
                        key: "vimKeys"
                        text: qsTr("Vim shortcuts alongside standard keys")
                        Accessible.description: qsTr("In messages use H J K L to navigate, I to write, slash to search, g twice for the first loaded post and Shift+G for the latest.")
                    }
                    RowLayout {
                        visible: prefs.section===6 && controllers.hp && ui.controller==="HP MCE"
                        Layout.fillWidth: true
                        Caption { text: qsTr("MCE number pad") }
                        Choice { id: keypadMode; enabled: ui.controller==="HP MCE"; key: "tvKeypad"; model: ["Predictive","Multi-tap","Digits","Off"] }
                    }
                    VerificationCard {
                        id: verification
                        visible: prefs.section===7
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                    SettingAction {
                        id: recheck
                        objectName: "recheckVerification"
                        visible: verification.visible
                        readonly property bool checking: buildCheck.state==="checking" || plugin.busy ||
                            plugin.verificationReport.releaseState==="checking"
                        text: checking ? qsTr("Checking…") : qsTr("Check again")
                        onClicked: {
                            if (checking) return
                            buildCheck.refresh()
                            if (client.signedIn && !plugin.demoMode && !client.template) plugin.refresh()
                        }
                    }
                    SettingAction {
                        id: prove
                        objectName: "proveComputer"
                        visible: verification.visible && !!plugin.verificationReport.canProve
                        text: qsTr("Prove this computer again")
                        onClicked: plugin.proveAgain()
                    }
                    SettingAction {
                        id: copyComputer
                        objectName: "copyFingerprint"
                        visible: verification.visible && !!plugin.verificationReport.fingerprint
                        text: qsTr("Copy this computer’s fingerprint")
                        onClicked: client.copyCode(plugin.verificationReport.fingerprint)
                    }
                    Item { visible: !prefs.tv; implicitHeight: 12 }
                }
            }
        }
    }
}
