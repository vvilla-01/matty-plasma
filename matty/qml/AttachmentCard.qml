pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Control {
    id: card
    required property var attachment
    required property string postId
    property bool inView: true
    // What the server knows of the pictures in the message, by their address.
    property var measured: ({})
    readonly property string words: attachment.text || (!attachment.title ? attachment.fallback || "" : "")
    readonly property var parts: words ? extras.cardParts(words, attachment.room ?? 0) : []
    // Two short fields that follow each other share a row, as in Mattermost.
    readonly property var rows: {
        const all = attachment.fields || [], rows = []
        for (let i=0; i<all.length; ++i)
            rows.push(all[i].short && all[i+1]?.short ? [all[i],all[++i]] : [all[i]])
        return rows
    }
    // Work out the height now, as Post.settle() needs it. The rows of pictures and buttons do that for themselves.
    function settle() {
        contentItem.ensurePolished()
        for (const child of contentItem.children) (child.item ?? child).ensurePolished()
        contentItem.ensurePolished()
    }
    function drawable(url) {
        // Each of them changes what may be loaded.
        const proxy = client.imageProxyEnabled, copies = plugin.keepsPictures
        return !!url && !client.isDemo && !client.settings.disposableLinks && !!media.cardKey(url)
    }
    font.pixelSize: Math.round(14 * ui.scale)
    padding: Math.round(12 * ui.scale)
    leftPadding: Math.round(16 * ui.scale)
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    implicitWidth: Math.round(370 * ui.scale)
    background: Rectangle {
        color: ui.subtle
        radius: 6
        Rectangle {
            anchors.left: parent.left
            height: parent.height
            width: 4
            radius: 2
            color: {
                const c = card.attachment.color || ""
                if (c === "good") return Kirigami.Theme.positiveTextColor
                if (c === "danger") return Kirigami.Theme.negativeTextColor
                if (c === "warning") return Kirigami.Theme.neutralTextColor
                return /^#[a-fA-F0-9]{6}$/.test(c) ? c : ui.accent
            }
        }
    }
    // A text has a width only after its words. Broken for none, each letter would be a line.
    component Words: ExtraText { wrapMode: width>0 ? Text.Wrap : Text.NoWrap }
    component Section: Words {
        property string link: ""
        readonly property string sentLink: link
        visible: text.length > 0
        color: link ? ui.accent : ui.fg
        font.underline: hovered.hovered
        activeFocusOnTab: !!link
        Keys.onReturnPressed: if (link) client.openLink(link)
        Keys.onSpacePressed: if (link) client.openLink(link)
        TapHandler { enabled: !!parent.link; onTapped: client.openLink(parent.link) }
        HoverHandler { id: hovered; enabled: !!parent.link; cursorShape: Qt.PointingHandCursor }
    }

    component Prose: Words {
        property string html
        visible: !!html
        textFormat: Text.RichText
        text: html.replace(/color:#0000ff;/g,"color:"+ui.accent+";")
        onLinkActivated: link => { if (!link.startsWith("matty-emoji:")) client.openPostLink(link) }
        HoverHandler { cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
    }
    // Only a picture that is there takes any room.
    component Mark: Picture {
        property string address
        property real side: 18
        visible: status===Image.Ready
        path: card.drawable(address) ? media.cardKey(address) : ""
        mipmap: true
        playing: false
        Layout.preferredWidth: Math.round(side*ui.scale)
        Layout.preferredHeight: Layout.preferredWidth
    }

    contentItem: ColumnLayout {
        spacing: Math.round(5 * ui.scale)
        Prose { html: extras.cardWords(card.attachment.pretext || ""); color: ui.muted }
        RowLayout {
            visible: !!card.attachment.author_name
            spacing: Math.round(7 * ui.scale)
            Mark { address: card.attachment.author_icon || "" }
            Section { text: card.attachment.author_name || ""; link: card.attachment.author_link || "" }
        }
        Section {
            font.bold: true
            text: card.attachment.title || ""
            link: card.attachment.title_link || ""
        }
        Repeater {
            model: card.parts
            Loader {
                id: part
                required property var modelData
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.preferredWidth: 0
                sourceComponent: modelData.pictures ? pictures : prose
                Component {
                    id: prose
                    Prose { html: part.modelData.html }
                }
                Component {
                    id: pictures
                    Flow {
                        spacing: Math.round(6 * ui.scale)
                        Repeater {
                            model: part.modelData.pictures
                            CardPicture {
                                required property var modelData
                                picture: modelData
                                measured: card.measured[modelData.url]
                                room: part.width
                                inView: card.inView
                            }
                        }
                    }
                }
            }
        }
        Repeater {
            model: card.rows
            RowLayout {
                id: pair
                required property var modelData
                Layout.fillWidth: true
                spacing: Math.round(14 * ui.scale)
                uniformCellSizes: true
                Repeater {
                    model: pair.modelData
                    ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 0
                        Layout.alignment: Qt.AlignTop
                        spacing: 1
                        Section { text: parent.modelData.title || ""; font.bold: true }
                        Prose { html: extras.cardWords(parent.modelData.value || "") }
                    }
                }
            }
        }
        CardPicture {
            id: large
            visible: card.drawable(card.attachment.image_url)
            picture: ({url: card.attachment.image_url || "", link: card.attachment.image_url || "", name: qsTr("Image"), width: 0, height: 0})
            measured: card.measured[card.attachment.image_url]
            room: card.availableWidth
            inView: card.inView
        }
        Button {
            // A press on the large picture opens it.
            readonly property string sentLink: large.visible ? "" : card.attachment.image_url || card.attachment.thumb_url || ""
            visible: !!sentLink
            icon.name: "image-x-generic"
            text: qsTr("Open image")
            onClicked: client.openLink(sentLink)
        }
        RowLayout {
            visible: !!card.attachment.footer
            spacing: Math.round(6 * ui.scale)
            Mark { address: card.attachment.footer_icon || ""; side: 15 }
            Section { text: card.attachment.footer || ""; color: ui.muted; font.pixelSize: Math.round((client.bigscreen ? 15 : 12.5) * ui.scale) }
        }
        Flow {
            id: actions
            visible: !!card.attachment.actions?.length
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: implicitHeight
            spacing: Math.round(6 * ui.scale)
            Repeater {
                model: card.attachment.actions || []
                delegate: Loader {
                    id: actionLoader
                    required property var modelData
                    readonly property var act: modelData
                    width: Math.min(implicitWidth, actions.width)
                    enabled: !act.disabled && !!act.id && !client.isDemo
                    sourceComponent: act.type === "select" ? select : client.bigscreen ? tall : button
                    Component {
                        id: tall
                        PanelButton {
                            mediaAction: true
                            text: ui.plain(actionLoader.act.name || qsTr("Run"))
                            highlighted: ["good", "primary"].includes(actionLoader.act.style)
                            onClicked: extras.action(card.postId, actionLoader.act.id, "", false)
                        }
                    }
                    Component {
                        id: select
                        ExtraChoice {
                            field: actionLoader.act
                            // Nothing beside it gives a row of the television its size here.
                            Binding on implicitWidth { when: client.bigscreen; value: 340*ui.scale }
                            Binding on implicitHeight { when: client.bigscreen; value: 54*ui.scale }
                            onActivated: extras.action(card.postId, field.id, String(currentValue), true)
                        }
                    }
                    Component {
                        id: button
                        Button {
                            text: ui.plain(actionLoader.act.name || qsTr("Run"))
                            highlighted: ["good", "primary"].includes(actionLoader.act.style)
                            onClicked: extras.action(card.postId, actionLoader.act.id, "", false)
                        }
                    }
                }
            }
        }
    }
}
