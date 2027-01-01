import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.kirigami as K
Item {
    id: row
    readonly property bool nativeKeys: true
    required property var post
    // Where it stands: the conversation, or the chat of a stream, which is narrow and has no threads.
    property var room: client
    readonly property bool aside: room!==client
    readonly property real rim: (aside ? 12 : 17)*u
    property bool first
    property bool selected
    readonly property real u: ui.scale
    readonly property bool tv: client.bigscreen
    readonly property bool compact: !!client.settings.compactMessages
    readonly property bool grouped: !first && !post.newDivider && !!post.grouped
    readonly property string myMention: "@"+(client.me.username || "").toLowerCase()
    readonly property bool mentionsMe: post.user_id!==client.myId &&
        !!post.mentionNames?.some(name=>name===myMention || broadcast(name))
    readonly property color mentionColor: ui.dark ? "#ffc266" : "#915300"
    function broadcast(name) { return ["@all","@channel","@here"].includes(name) }
    function styleMention(match,name,style) {
        const group=broadcast(name.toLowerCase())
        const mine=group || name.toLowerCase()===myMention
        const tint=Qt.alpha(mine ? mentionColor : ui.accent, ui.dark ? .21 : .14)
        const chip='<span style="'+style+'background-color:'+tint+'; color:'+(mine ? ui.fg : ui.accent)+
            '; font-weight:600; text-decoration:none;">'+name+'</span>'
        return group ? chip : '<a href="matty:'+name+'">'+chip+'</a>'
    }
    signal menuRequested(var button)
    // The same menu where the pointer or finger is, with the link below it.
    signal contextRequested(point at, string link)
    signal reactionRequested()
    signal saveRequested(var file)
    // With cross-qube viewing enabled, offer an explicit transfer instead
    // of feeding the original attachment to a decoder in the chat qube.
    readonly property bool qubeFiles: client.settings.disposableLinks && !client.isDemo
    readonly property var galleryFiles: !qubeFiles && post.files?.length ? media.galleryFiles(post.files) : []
    function viewerFiles() {
        if (galleryFiles.length) return galleryFiles
        // Reuse only already decoded inline GIFs and their approved cache
        // keys. Opening the viewer must never fetch an arbitrary chat URL.
        const files=[]
        for (let i=0; i<inlineImages.count; ++i) {
            const image=inlineImages.itemAt(i)
            if (image?.decoded)
                files.push({inlineKey:image.key, preview:image.key, name:qsTr("GIF"), gif:true})
        }
        return files
    }
    // Buffered delegates can already have decoded frames. Only track the
    // viewport for animated content, and pause when pooled or minimized.
    property bool pooled: false
    ListView.onPooled: pooled=true
    ListView.onReused: {
        pooled=false
        settle()
    }
    // Layouts work out their height shortly before they are drawn. The list
    // needs it now. With the height of the previous post in this delegate it
    // can move, drop and reuse the rows around the view for ever.
    function settle() {
        items.ensurePolished()
        for (let i=0; i<cards.count; ++i) cards.itemAt(i)?.settle()
        reactions.ensurePolished()
        items.ensurePolished()
    }
    readonly property bool inView: !!(post.inlineGifs?.length || post.files?.length || post.attachments?.length || post.clip || post.plan) &&
        !pooled && visible && ui.visible && ui.visibility!==Window.Minimized &&
        !!ListView.view && (y+height>ListView.view.contentY && y<ListView.view.contentY+ListView.view.height)
    property var readyGifs: []
    // Defer a media update until the delegates exist, cancel it when the
    // post is discarded, and avoid scheduling work on text-only posts.
    Timer { id: gifUpdate; interval: 0; onTriggered: row.refreshGifText() }
    function scheduleGifUpdate() {
        if (gifUpdate && (post?.inlineGifs?.length || readyGifs?.length)) gifUpdate.restart()
    }
    Component.onCompleted: {
        scheduleGifUpdate()
        settle()
    }
    function refreshGifText() {
        if (!inlineImages || !galleryTiles || !readyGifs) return
        const ready = []
        for (let i=0; i<inlineImages.count; ++i) {
            const image = inlineImages.itemAt(i)
            if (!image) continue
            if (image.decoded || (image.tileIndex >= 0 && galleryTiles.itemAt(image.tileIndex)?.gifReady))
                ready.push(image.modelData.url)
        }
        if (ready.length !== readyGifs.length || ready.some((url, i) => readyGifs[i] !== url))
            readyGifs = ready
    }
    signal viewRequested(var files, int position)
    readonly property real edges: (compact ? (grouped ? 3 : 7) : grouped ? (tv ? 12 : 5) : (tv ? 22 : aside ? 12 : 18))*u
    implicitHeight: items.implicitHeight+edges

    // A picture that makes its post slightly taller than the timeline on a TV
    // costs an extra press on the remote. Make it just small enough to fit,
    // down to half its size. Pictures of much taller posts stay as they are.
    // Between the two they grow back little by little, or a single reaction
    // could double a picture.
    readonly property real smallest: .5
    property real shrink: 1
    readonly property real wantedShrink: {
        // Hidden children do not count, so ignore a hidden post altogether.
        if (!visible || pooled) return 0
        const room = tv && ListView.view ? ListView.view.postRoom || 0 : 0
        if (!room) return 1
        let pictures = galleryTiles.item?.fullHeight ?? 0
        for (let i=0; i<inlineImages.count; ++i) {
            const image = inlineImages.itemAt(i)
            if (image?.visible) pictures += image.fullHeight
        }
        if (!pictures) return 1
        // Add up the others here. The height of the whole post would make the
        // size of the pictures depend on itself.
        const rest = edges + stacked(items) + stacked(body) + (first ? dateLine.Layout.bottomMargin : 0) +
            (galleryTiles.item?.gaps ?? 0)
        // Layouts round to whole pixels.
        const fit = (room-1-rest)/pictures
        return Math.min(1, fit >= smallest ? fit : smallest+3*(smallest-fit))
    }
    onWantedShrinkChanged: if (wantedShrink) shrink=wantedShrink
    // The height of a column without its pictures or a further column.
    function stacked(column) {
        let sum = 0, count = 0
        for (const child of column.children) {
            if (!child.visible || child instanceof Repeater) continue
            ++count
            if (child !== galleryTiles && child !== main && child.fullHeight === undefined)
                sum += Math.ceil(child.implicitHeight)
        }
        return sum + Math.max(0, count-1)*Math.ceil(column.spacing)
    }
    // The address behind the text, card or picture at this point, or "".
    // childAt() would stop at a background that was added after its content.
    function linkBelow(at, item=row) {
        const link=item.sentLink || item.linkAt?.(at.x,at.y) || ""
        if (link) return link.startsWith("matty") ? "" : link
        for (const child of Array.from(item.children).reverse()) {
            const place=item.mapToItem(child,at)
            const found=child.visible && child.contains(place) ? linkBelow(place,child) : ""
            if (found) return found
        }
        return ""
    }
    HoverHandler { id: hover }
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: point=>row.contextRequested(point.position,row.linkBelow(point.position))
    }
    TapHandler {
        onDoubleTapped: if (!row.post.localOnly) row.room.quickReact(row.post.id)
        onLongPressed: if (!linkPreview.item?.pressed) row.contextRequested(point.position,row.linkBelow(point.position))
    }
    Rectangle {
        anchors.fill: parent
        anchors.margins: row.selected ? Math.round(row.u) : 0
        radius: row.selected ? 9*row.u : 0
        border.color: ui.accent
        border.width: row.selected ? Math.ceil(2*row.u) : 0
        color: row.selected ? ui.tint : row.mentionsMe ? Qt.alpha(row.mentionColor,hover.hovered ? .16 : .09) :
               hover.hovered ? Qt.alpha(ui.fg,.04) : "transparent"
        Rectangle {
            visible: row.mentionsMe
            width: Math.ceil(3*row.u); radius: width/2
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: row.selected ? 4*row.u : 0 }
            color: row.mentionColor
        }
    }
    ColumnLayout {
        id: items
        anchors { left: parent.left; right: parent.right; leftMargin: row.rim; rightMargin: row.rim; verticalCenter: parent.verticalCenter }
        spacing: (row.compact ? 2 : 5)*row.u
        RowLayout {
            id: dateLine
            visible: row.first
            Layout.fillWidth: true
            Layout.bottomMargin: 10*row.u
            Rectangle { Layout.fillWidth: true; color: ui.line; implicitHeight: 1 }
            C.Label {
                textFormat: Text.PlainText
                font.pixelSize: (row.tv ? 14 : 12)*row.u; color: ui.muted
                text: new Date().toDateString()===new Date(row.post.create_at).toDateString() ? qsTr("Today") : Qt.formatDate(new Date(row.post.create_at),"ddd, d MMM yyyy")
            }
            Rectangle { Layout.fillWidth: true; color: ui.line; implicitHeight: 1 }
        }
        RowLayout {
            visible: !!row.post.newDivider
            Layout.fillWidth: true
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: ui.accent }
            C.Label { text: qsTr("New messages"); font.bold: true; color: ui.accent; font.pixelSize: (row.tv ? 15 : 12)*row.u }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: ui.accent }
        }
        RowLayout {
            id: main
            spacing: (row.aside ? 9 : 12)*row.u; Layout.fillWidth: true
            Item {
                readonly property real face: (row.aside ? 30 : 39)*row.u
                Layout.preferredWidth: face; Layout.preferredHeight: row.grouped ? 1 : face; Layout.alignment: Qt.AlignTop
                visible: !row.compact
                Avatar { user: row.post.author; size: parent.face; ground: ui.bg; visible: !row.grouped }
                TapHandler { onTapped: ui.profile(row.post.author,row.aside) }
            }
            ColumnLayout {
                id: body
                Layout.fillWidth: true; spacing: (row.compact ? 1 : 4)*row.u
                RowLayout {
                    visible: !row.grouped
                    spacing: 9*row.u; Layout.fillWidth: true
                    C.Label {
                        Layout.maximumWidth: Math.max(70,row.width*.45)
                        text: ui.fullname(row.post.author); font.pixelSize: (row.tv ? 17 : 14.5)*row.u; font.weight: Font.DemiBold
                        elide: Text.ElideRight; textFormat: Text.PlainText
                        color: ui.nameColor(row.post.user_id, ui.bg, client.settings.colorNames ? ui.personColor(row.post.user_id) : ui.fg)
                        TapHandler { onTapped: ui.profile(row.post.author,row.aside) }
                    }
                    C.Label {
                        textFormat: Text.PlainText
                        readonly property int level: ui.levelOf(row.post.author)
                        objectName: "postLevel"
                        visible: level >= 0
                        text: qsTr("Lv %1").arg(level)
                        color: ui.muted
                        font.pixelSize: (row.tv ? 14 : 11.5)*row.u
                        font.weight: Font.DemiBold
                    }
                    C.Label { textFormat: Text.PlainText; text: Qt.formatTime(new Date(row.post.create_at),"hh:mm")+(row.post.edit_at ? qsTr("  edited") : ""); font.pixelSize: (row.tv ? 14 : 12)*row.u; color: ui.muted }
                    K.Icon { source: "pin"; visible: !!row.post.is_pinned; implicitWidth: row.tv ? 23*row.u : ui.smallIcon; implicitHeight: implicitWidth; isMask: row.tv; color: ui.accent }
                    K.Icon { source: "bookmarks"; visible: !!row.post.saved; implicitWidth: row.tv ? 23*row.u : ui.smallIcon; implicitHeight: implicitWidth; isMask: row.tv; color: ui.accent }
                    Item { Layout.fillWidth: true }
                }
                RowLayout {
                    visible: row.post.replyTo!==undefined
                    Layout.fillWidth: true
                    Rectangle { implicitWidth: 3*row.u; Layout.fillHeight: true; color: ui.accent }
                    C.Label {
                        objectName: "replyTo-"+row.post.id
                        Layout.fillWidth: true
                        text: row.post.replyTo || qsTr("View original message")
                        textFormat: Text.PlainText
                        font.pixelSize: (row.tv ? 15 : 13)*row.u; color: ui.muted
                        // Quoted words are not repeated in the message below.
                        wrapMode: row.post.quotedPost ? Text.Wrap : Text.NoWrap
                        maximumLineCount: row.post.quotedPost ? 3 : 1
                        elide: Text.ElideRight
                    }
                    TapHandler { onTapped: client.thread(row.post.root_id,row.post.quotedPost || "") }
                }
                Repeater {
                    // Retain editors across recycled rows. A list of JS
                    // objects would recreate each rich text document on
                    // every change, including reactions on the same post.
                    model: row.post.parts?.length || 0
                    Loader {
                        id: segment
                        required property int index
                        readonly property var modelData: row.post.parts?.[index] || ({})
                        Layout.fillWidth: true
                        Layout.preferredWidth: 0
                        visible: !item?.emptyText
                        sourceComponent: modelData.code !== undefined ? snippet : prose
                        Component {
                            id: snippet
                            CodeBlock {
                                language: segment.modelData.language
                                code: segment.modelData.code
                                syntax: segment.modelData.syntax
                            }
                        }
                        Component {
                            id: prose
                            TextEdit {
                                id: bodyText
                                objectName: "postText-"+row.post.id
                                property int revision: 0
                                readonly property string rendered: segment.modelData.gifText && row.readyGifs.length ?
                                    media.gifHtml(segment.modelData.gifText, row.post.custom, row.readyGifs) : (segment.modelData.html || "")
                                readonly property bool emptyText: !rendered
                                font.pixelSize: (row.post.largeEmoji ? 32 : row.tv ? 20 : 15)*row.u
                                readOnly: true; selectByMouse: true
                                Connections {
                                    target: row
                                    function onPostChanged() { bodyText.deselect() }
                                }
                                // It has a width only after its text. Broken for none, each letter would be a line.
                                textFormat: TextEdit.RichText; wrapMode: width>0 ? TextEdit.Wrap : TextEdit.NoWrap
                                text: {
                                    const rev=revision
                                    const content=rendered.replace(/<a href="matty:([@~][\w.-]+)"><span style="([^"]*)">\1<\/span><\/a>/g,row.styleMention)
                                        .replace(/color:#0000ff;/g,"color:"+ui.accent+";")
                                    return row.post.custom.length ? emojiEditor.inlineBody(content,row.post.custom,Math.round(1.3*font.pixelSize)) : content
                                }
                                color: ui.fg; selectionColor: ui.accent
                                onLinkActivated: link=>{if (!link.startsWith("matty-emoji:")) client.openPostLink(link,row.aside)}
                                Connections {
                                    target: emojiEditor
                                    enabled: !!row.post.custom.length
                                    function onImageAvailable(key) { if (row.post.custom.some(e=>e.id===key)) bodyText.revision++ }
                                }
                            }
                        }
                    }
                }
                Repeater {
                    id: inlineImages
                    model: row.qubeFiles ? [] : row.post.inlineGifs || []
                    onCountChanged: row.scheduleGifUpdate()
                    delegate: Picture {
                        required property var modelData
                        readonly property string sentLink: modelData.url
                        readonly property string key: {
                            const settings = client.settings
                            const proxy = client.imageProxyEnabled
                            const copies = plugin.keepsPictures
                            return client.isDemo ? "" : media.gifKey(modelData.source)
                        }
                        readonly property int tileIndex: key ? row.galleryFiles.findIndex(f => f.gif && f.preview === key) : -1
                        path: tileIndex < 0 ? key : ""
                        marked: true
                        readonly property bool decoded: !!path && gifReady
                        onDecodedChanged: row.scheduleGifUpdate()
                        onTileIndexChanged: row.scheduleGifUpdate()
                        visible: decoded
                        playing: decoded && client.settings.autoplayGifs !== false
                        paused: decoded && !row.inView
                        readonly property real aspect: Math.max(1, sourceSize.width) / Math.max(1, sourceSize.height)
                        readonly property real fullHeight:
                            Math.max(1, Math.min(290 * row.u, Math.min(380 * row.u, body.width) / aspect))
                        Layout.preferredHeight: Math.max(1, Math.min(fullHeight * row.shrink, width / aspect))
                        Layout.maximumWidth: Math.max(1, Math.min(380, 290 * aspect) * row.u * row.shrink)
                        Layout.minimumWidth: 0
                        Layout.fillWidth: true
                        horizontalAlignment: Image.AlignLeft
                    }
                }
                Loader {
                    active: !!row.post.clip
                    visible: active
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.maximumWidth: (row.tv ? 600 : 445)*row.u
                    sourceComponent: SharedPostCard {
                        post: row.post
                        inView: row.inView
                    }
                }
                Loader {
                    active: !!row.post.plan
                    visible: active
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.maximumWidth: item?.most ?? -1
                    sourceComponent: PlanCard {
                        post: row.post
                        inView: row.inView
                    }
                }
                Loader {
                    id: linkPreview
                    active: !!row.post.linkCard?.url
                    visible: active && !row.readyGifs.includes(row.post.linkCard.url)
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.maximumWidth: (row.post.linkCard?.provider ?
                        Math.max(270,Math.min(540,row.post.linkCard.embedWidth || 540)) : 490)*row.u
                    sourceComponent: LinkCard {
                        card: row.post.linkCard
                        onMenuRequested: at=>row.contextRequested(mapToItem(row,at),sentLink)
                    }
                }
                Repeater {
                    id: cards
                    model: row.post.attachments
                    AttachmentCard {
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.maximumWidth: (row.tv ? 820 : 700)*row.u
                        attachment: modelData
                        postId: row.post.id
                        inView: row.inView
                        measured: row.post.metadata?.images || {}
                    }
                }
                Loader {
                    id: galleryTiles
                    active: row.galleryFiles.length > 0
                    visible: active
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.maximumWidth: (row.galleryFiles.length === 1 ? 360 : 570)*row.u
                    function itemAt(index) { return item?.itemAt(index) }
                    onLoaded: row.scheduleGifUpdate()
                    sourceComponent: GalleryStrip {
                        files: row.galleryFiles
                        inView: row.inView
                        shrink: row.shrink
                        onGifStateChanged: row.scheduleGifUpdate()
                        onOpenRequested: position => row.viewRequested(row.galleryFiles, position)
                        onSaveRequested: file => row.saveRequested(file)
                    }
                }
                Repeater {
                    model: (row.post.files || []).filter(file=>!row.galleryFiles.some(m=>m.id===file.id))
                    RowLayout {
                        id: file
                        required property var modelData
                        readonly property bool audio: /^audio\//i.test(modelData.mime_type || "")
                        Layout.fillWidth: true
                        K.Icon { source: file.audio ? "audio-x-generic" : "mail-attachment"; implicitWidth: (row.tv ? 26 : 16)*row.u; implicitHeight: implicitWidth; isMask: row.tv; color: ui.fg }
                        C.Label {
                            font.pixelSize: row.tv ? Math.round(17*row.u) : ui.font.pixelSize
                            text: file.audio ? (file.modelData.size>0 ? qsTr("Audio · %1").arg(Qt.locale().formattedDataSize(file.modelData.size)) : qsTr("Audio"))
                                             : file.modelData.name || qsTr("Attachment")
                            textFormat: Text.PlainText; color: ui.fg; elide: Text.ElideMiddle; Layout.fillWidth: true
                        }
                        ActionIcon {
                            visible: row.qubeFiles && !row.post.localOnly
                            objectName: "qube-open-"+file.modelData.id
                            glyph: "document-open"
                            tip: qsTr("Open in another qube")
                            onClicked: client.qubes.ask(row.post.id,file.modelData.id)
                        }
                        ActionIcon {
                            mediaAction: true
                            glyph: "document-save"; tip: qsTr("Save file")
                            Accessible.name: file.modelData.name ? qsTr("Save %1").arg(file.modelData.name) : tip
                            onClicked: row.saveRequested(file.modelData)
                        }
                    }
                }
                RowLayout {
                    visible: !!row.post.localOnly
                    Layout.fillWidth: true
                    C.Label {
                        text: row.post.sendError || qsTr("Sending…")
                        color: row.post.sendError ? ui.fg : ui.muted
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        font.pixelSize: (row.tv ? 16 : 13)*row.u
                        maximumLineCount: 2
                        elide: Text.ElideRight
                    }
                    AdaptiveButton {
                        visible: !!row.post.sendError
                        glyph: "view-refresh"
                        title: row.tv ? qsTr("OK · Retry or discard") : qsTr("Retry or discard")
                        onTriggered: row.menuRequested(more)
                    }
                }
                Flow {
                    id: reactions
                    Layout.fillWidth: true; spacing: 5; visible: row.post.reacts.length>0 || (row.post.reply_count>0 && !client.rootId)
                    Repeater {
                        model: row.post.reacts
                        C.Button {
                            id: react
                            leftPadding: 10*row.u; rightPadding: 10*row.u
                            required property var modelData
                            implicitWidth: reactionLabel.implicitWidth+20*row.u; implicitHeight: (row.tv ? 32 : 27)*row.u
                            property bool mine: modelData.ids.includes(client.myId)
                            C.ToolTip.visible: hovered; C.ToolTip.text: modelData.users.join(", ")
                            onClicked: row.room.react(row.post.id,modelData.name)
                            onPressAndHold: row.reactionRequested()
                            background: Rectangle { radius: height/2; color: react.mine ? ui.tint : ui.subtle; border.width: react.mine || react.hovered || react.visualFocus ? 1 : 0; border.color: ui.accent }
                            contentItem: RowLayout {
                                id: reactionLabel
                                spacing: 5*row.u
                                Picture {
                                    visible: !!react.modelData.image
                                    path: visible ? "emoji/"+react.modelData.image+"/image" : ""
                                    Layout.preferredWidth: 17*row.u
                                    Layout.preferredHeight: 17*row.u
                                }
                                C.Label {
                                    color: ui.fg; font.pixelSize: (row.tv ? 17 : 13)*row.u; textFormat: Text.PlainText
                                    horizontalAlignment: Text.AlignHCenter
                                    text: (react.modelData.image ? "" : react.modelData.emoji+"  ")+react.modelData.ids.length
                                }
                            }
                        }
                    }
                    Repeater {
                        model: row.post.faces || []
                        Avatar { required property var modelData; user: modelData; size: 23*row.u; presence: false }
                    }
                    C.AbstractButton {
                        id: replies
                        visible: row.post.reply_count>0 && !client.rootId
                        implicitWidth: replyLabel.implicitWidth+20*row.u
                        implicitHeight: 27*row.u
                        text: row.post.reply_count===1 ? qsTr("1 reply") : qsTr("%1 replies").arg(row.post.reply_count)
                        onClicked: client.thread(row.post.id)
                        background: Rectangle {
                            radius: height/2
                            color: replies.hovered || replies.down || replies.visualFocus ? ui.tint : ui.subtle
                            border.width: replies.visualFocus ? 2 : 0
                            border.color: ui.accent
                        }
                        Row {
                            id: replyLabel
                            anchors.centerIn: parent
                            spacing: 5*row.u
                            K.Icon {
                                anchors.verticalCenter: parent.verticalCenter
                                width: 16*row.u; height: width
                                source: row.tv ? "mail-reply-sender" : "view-conversation-balloon"; isMask: true; color: ui.accent
                            }
                            C.Label {
                                textFormat: Text.PlainText
                                text: replies.text
                                color: ui.fg
                                font.pixelSize: (row.tv ? 15 : 13)*row.u
                            }
                        }
                    }
                }
            }
        }
    }
    Rectangle {
        anchors { top: parent.top; right: parent.right; rightMargin: 10; topMargin: 2 }
        width: tools.implicitWidth; height: tools.implicitHeight; radius: 7; color: ui.panel
        visible: !row.post.localOnly && ((!row.tv && hover.hovered) || tools.activeFocus)
        Row {
            id: tools
            ActionIcon { glyph: "smiley-add"; tip: qsTr("React"); onClicked: row.reactionRequested() }
            ActionIcon { visible: !row.aside; glyph: row.tv ? "mail-reply-sender" : "view-conversation-balloon"; tip: row.tv ? qsTr("Reply") : qsTr("Reply in thread"); onClicked: client.thread(row.post.root_id || row.post.id) }
            ActionIcon { id: more; glyph: "application-menu"; tip: qsTr("Message actions"); onClicked: row.menuRequested(more) }
        }
    }
}
