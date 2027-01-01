import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC

// Keep the native button, focus chain and accessibility roles. On TV the
// action label and icon share a high-contrast face even with a light KDE theme.
QQC.Button {
    id: control
    property bool mediaAction: false
    // In a window as high as every other button of Plasma's.
    property bool slim: false
    readonly property bool mediaFace: mediaAction && client.bigscreen
    // One of several below each other. On TV its words are at its start, as in the lists there.
    property bool row: false
    readonly property bool lined: row && mediaFace
    // Also draw the button on the desktop, where the native one hardly shows that it is chosen.
    property bool drawn: false
    // The one thing to do here. On TV only the focus fills a button, and this one is tinted.
    property bool filled: false
    // Of words that are drawn without a face, where the button is not what matters.
    property color words: ui.fg
    readonly property bool full: filled && !client.bigscreen
    readonly property bool face: drawn || client.bigscreen
    readonly property bool quiet: flat && !highlighted && !client.bigscreen
    readonly property bool nativeKeys: true
    readonly property bool lit: down || (activeFocus && client.bigscreen)
    readonly property color ink: lit ? ui.dark ? "#07182a" : "white" :
                                 full ? ui.accent.hslLightness > .56 ? "#09172a" : "white" :
                                 highlighted ? ui.accent : quiet ? words : ui.fg
    font.pixelSize: (mediaFace ? 18 : client.bigscreen ? 16 : 14) * ui.scale
    implicitHeight: slim && !face ? Math.max(implicitBackgroundHeight + topInset + bottomInset, implicitContentHeight + topPadding + bottomPadding) :
                    Math.max((mediaFace ? 50 : client.bigscreen ? 43 : 34) * ui.scale, implicitContentHeight + 10)
    focusPolicy: Qt.StrongFocus
    // OK held on something else can bring the remote here. Do not press this one as well.
    Keys.onReturnPressed: event=>{ if (!event.isAutoRepeat) click() }
    Keys.onEnterPressed: event=>{ if (!event.isAutoRepeat) click() }
    Keys.onSelectPressed: event=>{ event.accepted=event.isAutoRepeat }
    Binding { target: control.background; property: "visible"; value: !control.face }
    Binding { target: control.contentItem; property: "opacity"; value: 0; when: control.face }
    Binding {
        target: control
        property: "implicitWidth"
        value: Math.max(control.implicitHeight, label.implicitWidth + (control.mediaFace ? 32 : 26) * ui.scale)
        when: control.face
    }
    Rectangle {
        anchors.fill: parent
        visible: control.face
        radius: client.bigscreen ? control.mediaFace ? 11*ui.scale : height/2 : 6*ui.scale
        color: control.lit || control.full ? control.full && control.hovered ? Qt.lighter(ui.accent, 1.08) : ui.accent :
               control.quiet ? (control.hovered ? ui.subtle : "transparent") : control.mediaFace || (control.drawn && control.highlighted) ?
            (control.highlighted ? Qt.tint(ui.panel,ui.tint) : control.lined && !control.hovered ? ui.panel : ui.subtle) : control.hovered ? ui.subtle : ui.panel
        border.color: control.lit || (control.drawn && control.visualFocus) ? ui.fg :
                      control.flat && !client.bigscreen ? "transparent" : control.highlighted ? ui.accent : ui.line
        border.width: control.lit || (control.drawn && control.visualFocus) ? Math.ceil(2*ui.scale) : 1
        opacity: control.enabled ? 1 : .55
        RowLayout {
            id: label
            anchors.verticalCenter: parent.verticalCenter
            x: control.lined ? 16*ui.scale : Math.round((parent.width - width)/2)
            width: control.lined ? parent.width - 2*x : Math.min(implicitWidth, parent.width - 12*ui.scale)
            spacing: (control.lined ? 15 : 8)*ui.scale
            MediaGlyph {
                objectName: "panelGlyph"
                tv: control.mediaFace
                glyph: control.icon.name
                visible: !!control.icon.name
                Layout.preferredHeight: Math.round((control.mediaFace ? control.text ? 26 : 30 : 20)*ui.scale)
                Layout.preferredWidth: Layout.preferredHeight
                ink: control.lit || control.full || control.lined ? control.ink : ui.accent
            }
            QQC.Label {
                visible: !!control.text
                Layout.fillWidth: true
                text: control.text
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.family: control.font.family
                font.pixelSize: control.font.pixelSize
                font.weight: Font.DemiBold
                // On its tint an accent of the desktop can be too light to read.
                color: control.highlighted && control.drawn && !control.full && !client.bigscreen ? ui.fg : control.ink
            }
        }
    }
}
