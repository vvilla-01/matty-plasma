import QtQuick
import QtQuick.Controls as C

// A picture in a card. In a link it is a button. Until it is there, and wherever Matty does not load it, its
// words stand in for it.
Item {
    id: shown
    // {url, link, name, width, height}: the last two as its writer wants it, or 0.
    required property var picture
    // {width, height} of the file, where the server has measured it.
    property var measured
    property real room: 0
    property real most: (client.bigscreen ? 480 : 622)*ui.scale
    property bool inView: true
    readonly property string sentLink: picture.link || picture.url
    readonly property string key: {
        // Each of them changes what may be loaded.
        const settings = client.settings
        const proxy = client.imageProxyEnabled
        const copies = plugin.keepsPictures
        return client.isDemo || settings.disposableLinks ? "" : media.cardKey(picture.url)
    }
    property bool gone: false
    onKeyChanged: gone=false
    readonly property bool drawn: !!key && !gone
    readonly property bool there: drawn && art.status===Image.Ready
    readonly property real aspect: Math.max(.3, Math.min(8,
        there ? Math.max(1,art.sourceSize.width)/Math.max(1,art.sourceSize.height) :
        picture.width && picture.height ? picture.width/picture.height :
        measured?.width>0 && measured?.height>0 ? measured.width/measured.height : 16/9))
    readonly property real wanted: picture.width ? picture.width*ui.scale :
        picture.height ? picture.height*aspect*ui.scale :
        there ? art.sourceSize.width*ui.scale : measured?.width>0 ? measured.width*ui.scale : most
    readonly property real across: Math.max(1, Math.floor(Math.min(room, most, 350*ui.scale*aspect, Math.max((picture.link ? 48 : 1)*ui.scale,wanted))))
    signal opened()
    function open() { opened(); client.openPostLink(sentLink) }
    implicitWidth: drawn ? across : Math.min(room, words.implicitWidth)
    implicitHeight: drawn ? Math.round(across/aspect) : words.implicitHeight
    activeFocusOnTab: !!picture.link || !drawn
    Keys.onReturnPressed: open()
    Keys.onEnterPressed: open()
    Keys.onSpacePressed: open()
    Accessible.role: picture.link || !drawn ? Accessible.Link : Accessible.Graphic
    Accessible.name: picture.name
    Accessible.focusable: activeFocusOnTab
    Accessible.onPressAction: if (activeFocusOnTab) open()

    Connections {
        target: media
        enabled: shown.drawn && !shown.there
        function onImageFailed(key) { if (key===shown.key) shown.gone=true }
        function onUnreadable(key) { if (key===shown.key) shown.gone=true }
    }
    Rectangle {
        anchors.fill: parent
        visible: shown.drawn && !shown.there
        radius: 8*ui.scale
        color: Qt.alpha(ui.fg,.06)
    }
    Picture {
        id: art
        anchors.fill: parent
        path: shown.drawn ? shown.key : ""
        marked: true
        onStatusChanged: if (status===Image.Error) shown.gone=true
        mipmap: true
        playing: client.settings.autoplayGifs!==false
        paused: !shown.inView
    }
    C.Label {
        id: words
        width: shown.width
        height: shown.drawn ? shown.height : implicitHeight
        visible: !shown.there
        text: shown.picture.name
        textFormat: Text.PlainText
        color: ui.accent
        font.pixelSize: Math.round((client.bigscreen ? 17 : 14)*ui.scale)
        font.underline: pointer.hovered || shown.activeFocus
        wrapMode: Text.Wrap
        elide: Text.ElideRight
        horizontalAlignment: shown.drawn ? Text.AlignHCenter : Text.AlignLeft
        verticalAlignment: Text.AlignVCenter
    }
    Rectangle {
        anchors { fill: parent; margins: -2*ui.scale }
        visible: shown.activeFocus && shown.drawn
        radius: 10*ui.scale
        color: "transparent"
        border { width: Math.ceil(2*ui.scale); color: ui.accent }
    }
    HoverHandler { id: pointer; enabled: shown.activeFocusOnTab; cursorShape: Qt.PointingHandCursor }
    TapHandler { enabled: shown.activeFocusOnTab; onTapped: shown.open() }
}
