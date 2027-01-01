pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

// A plan that somebody posted, as Android and the browser draw it: the picture of the movie or game
// across the top, and below it what is planned, when, by whom, and the way to be there. On a TV the
// picture stands at the side, or the post would be higher than the screen.
Item {
    id: card
    objectName: "planCard"
    required property var post
    required property bool inView
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property var info: share.details
    readonly property bool pictured: !!info.ref
    readonly property bool beside: pictured && tv && width>=480*u
    readonly property real most: (!tv ? 360 : pictured ? 640 : 430)*u
    readonly property real edge: Math.round((tv ? 16 : 14)*u)
    readonly property real corner: (tv ? 14 : 12)*u
    implicitHeight: beside ? Math.max(words.implicitHeight+2*edge,Math.round(picture.width*9/16)) :
                             picture.height+words.implicitHeight+2*edge

    SharedPostState { id: share; post: card.post }
    Timer {
        // Also for one that is off the list: whether it is over or was cancelled is a matter of time.
        interval: 15000; repeat: true; triggeredOnStart: true
        running: card.inView && !share.locked && card.info.state!=="ended"
        onTriggered: share.ticks++
    }

    Rectangle {
        anchors.fill: parent
        color: primary.hovered ? ui.subtle : ui.panel
        radius: card.corner
    }
    C.AbstractButton {
        id: primary
        objectName: "planCardOpen"
        anchors.fill: parent
        enabled: share.canOpen
        Accessible.name: [share.primary, title.text, when.text].filter(Boolean).join(" · ")
        focusPolicy: card.tv ? Qt.NoFocus : Qt.StrongFocus
        onClicked: share.open()
        Keys.onReturnPressed: click()
        Keys.onEnterPressed: click()
    }
    TitlePicture {
        id: picture
        objectName: "planPicture"
        visible: card.pictured
        // Its room is there before it is, and stays when the server has none to give.
        width: Math.round(parent.width*(card.beside ? .46 : 1))
        height: card.beside ? parent.height : card.pictured ? Math.round(width/2) : 0
        ref: card.info.ref || ""
        category: card.info.category || ""
        wanted: card.inView
        radius: card.corner
        topRight: card.beside ? 0 : radius
        bottomLeft: card.beside ? radius : 0
        bottomRight: 0
        iconSize: (card.tv ? 48 : 36)*card.u
        WayMark {
            anchors { left: parent.left; bottom: parent.bottom; margins: 6*card.u }
            visible: picture.loaded
            way: "server"
            room: Math.min(picture.width,picture.height)
        }
    }
    component Words: C.Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        textFormat: Text.PlainText
        elide: Text.ElideRight
        font.pixelSize: (card.tv ? 16 : 13)*card.u
        color: ui.muted
    }
    ColumnLayout {
        id: words
        x: (card.beside ? picture.width : 0)+card.edge
        y: card.beside ? Math.round((parent.height-height)/2) : picture.height+card.edge
        width: parent.width-x-card.edge
        spacing: Math.round((card.tv ? 5 : 4)*card.u)
        RowLayout {
            spacing: 8*card.u
            Words {
                text: qsTr("%1 plan").arg(plugin.name)
                font.pixelSize: (card.tv ? 15 : 12)*card.u
                font.weight: Font.DemiBold
            }
            LiveMark { objectName: "planLive"; visible: card.info.state==="live" }
        }
        RowLayout {
            spacing: 9*card.u
            PlanIcon {
                category: card.info.category || ""
                visible: share.ready
                Layout.preferredWidth: Math.round((card.tv ? 24 : 19)*card.u)
                Layout.preferredHeight: Layout.preferredWidth
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: Math.round((title.lineHeightOfOne-height)/2)
                color: ui.muted
            }
            Words {
                id: title
                objectName: "planTitle"
                readonly property real lineHeightOfOne: contentHeight/Math.max(1,lineCount)
                color: share.ready || share.locked ? ui.fg : ui.muted
                font.pixelSize: (card.tv ? 22 : 16)*card.u
                font.weight: share.ready || share.locked ? Font.DemiBold : Font.Normal
                wrapMode: Text.Wrap
                maximumLineCount: 2
                text: share.locked ? qsTr("Open %1 to view this plan").arg(plugin.name) : card.info.title || card.info.say || ""
            }
        }
        Words {
            id: when
            objectName: "planWhen"
            visible: !!text
            color: ui.accent
            font.weight: Font.DemiBold
            font.pixelSize: (card.tv ? 17 : 14)*card.u
            text: card.info.line || ""
        }
        RowLayout {
            visible: share.ready
            spacing: 9*card.u
            Layout.topMargin: 4*card.u
            PlanFaces {
                people: card.info.people
                size: Math.round((card.tv ? 32 : 24)*card.u)
            }
            Words {
                objectName: "planPeople"
                wrapMode: Text.Wrap
                maximumLineCount: 2
                text: [card.info.host, card.info.company].filter(Boolean).join(" ")
            }
        }
        Flow {
            visible: share.ready || (share.locked && share.canOpen)
            spacing: 8*card.u
            Layout.fillWidth: true
            Layout.topMargin: 5*card.u
            component Press: PanelButton {
                drawn: true
                focusPolicy: card.tv ? Qt.NoFocus : Qt.StrongFocus
            }
            Press {
                id: watch
                objectName: "planWatch"
                visible: share.canWatch
                filled: true
                highlighted: card.tv
                text: qsTr("Watch")
                icon.name: "media-playback-start"
                Accessible.name: share.watching
                onClicked: share.watch()
            }
            Press {
                id: join
                objectName: "planJoin"
                visible: share.ready && (share.standing==="join" || share.standing==="in")
                filled: !watch.visible && share.standing==="join"
                highlighted: share.standing==="in" || (card.tv && filled)
                text: share.standing==="in" ? qsTr("Leave") : qsTr("Join")
                icon.name: share.actionIcon
                Accessible.name: share.secondary
                onClicked: share.change()
            }
            Press {
                id: unlock
                objectName: "planUnlock"
                visible: share.locked && share.canOpen
                text: share.primary
                icon.name: "object-locked"
                onClicked: share.open()
            }
            Item {
                visible: !!standing.text
                width: standing.width
                height: watch.visible ? watch.height : standing.height
                C.Label {
                    id: standing
                    objectName: "planStanding"
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    color: ui.muted
                    font.pixelSize: (card.tv ? 16 : 13)*card.u
                    font.weight: Font.DemiBold
                    text: ({mine: qsTr("Your plan"), full: qsTr("Full"),
                            going: qsTr("%n going","",card.info.people?.length || 0)})[share.standing] || ""
                }
            }
        }
    }
    Rectangle {
        anchors.fill: parent
        radius: card.corner
        color: "transparent"
        border.color: primary.activeFocus ? ui.accent : ui.line
        border.width: primary.activeFocus ? Math.ceil(2*card.u) : 1
    }
}
