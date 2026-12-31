import QtQuick
import QtQuick.Controls as C

Loader {
    id: holder
    property string title
    property string glyph
    property string about  // For a screen reader.
    property bool primary: false
    // Filled on the desktop, where the native button hardly shows that it is the way on.
    property bool filled: false
    property Item tvUp: null
    property Item tvDown: null
    property Item tvLeft: null
    property Item tvRight: null
    signal triggered()
    function takeFocus() { if (item) item.forceActiveFocus(Qt.TabFocusReason) }
    function loadStyle() {
        if (client.bigscreen) source = "TvButton.qml"
        else sourceComponent = filled ? full : standard
    }
    onStatusChanged: if (status === Loader.Error) sourceComponent = standard
    Component.onCompleted: loadStyle()
    Connections {
        target: client
        function onPrefs() {
            if (client.bigscreen !== holder.source.toString().endsWith("TvButton.qml")) holder.loadStyle()
        }
    }
    Component {
        id: standard
        C.Button {
            objectName: holder.objectName ? holder.objectName + "Button" : ""
            readonly property Item tvUp: holder.tvUp
            readonly property Item tvDown: holder.tvDown
            readonly property Item tvLeft: holder.tvLeft
            readonly property Item tvRight: holder.tvRight
            text: ui.plain(holder.title)
            Accessible.description: holder.about
            icon.name: holder.glyph
            highlighted: holder.primary
            implicitHeight: client.bigscreen ? Math.round(44 * ui.scale) : 36
            font.pixelSize: Math.round((client.bigscreen ? 17 : 14) * ui.scale)
            onClicked: holder.triggered()
        }
    }
    Component {
        id: full
        PanelButton {
            objectName: holder.objectName ? holder.objectName + "Button" : ""
            text: holder.title
            Accessible.description: holder.about
            filled: true
            drawn: true
            implicitHeight: 36
            onClicked: holder.triggered()
        }
    }
}
