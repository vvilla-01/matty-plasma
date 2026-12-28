pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Control {
    id: card
    required property var attachment
    required property string postId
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
    component Section: ExtraText {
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

    contentItem: ColumnLayout {
        spacing: Math.round(5 * ui.scale)
        Section { text: card.attachment.pretext || ""; color: ui.muted }
        Section { text: card.attachment.author_name || ""; link: card.attachment.author_link || "" }
        Section {
            font.bold: true
            text: card.attachment.title || ""
            link: card.attachment.title_link || ""
        }
        ExtraText {
            text: extras.render(card.attachment.text || (!card.attachment.title ? card.attachment.fallback || "" : ""))
            visible: !!text
            textFormat: Text.RichText
            onLinkActivated: link => client.openLink(link)
        }
        Repeater {
            model: card.attachment.fields || []
            delegate: ColumnLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 1
                Section { text: parent.modelData.title || ""; font.bold: true }
                Section {
                    text: typeof parent.modelData.value === "object" ?
                          JSON.stringify(parent.modelData.value) : String(parent.modelData.value ?? "")
                }
            }
        }
        Button {
            readonly property string sentLink: card.attachment.image_url || card.attachment.thumb_url || ""
            visible: !!sentLink
            icon.name: "image-x-generic"
            text: qsTr("Open image")
            onClicked: client.openLink(sentLink)
        }
        Section { text: card.attachment.footer || ""; color: ui.muted }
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
                    sourceComponent: act.type === "select" ? select : button
                    Component {
                        id: select
                        ExtraChoice {
                            field: actionLoader.act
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
