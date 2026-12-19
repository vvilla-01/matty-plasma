import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.syntaxhighlighting as Highlight

Rectangle {
    id: block
    required property string language
    required property string code
    implicitHeight: column.implicitHeight+16*ui.scale
    radius: 8*ui.scale
    color: "#171c23"
    border.color: "#364252"
    readonly property string syntax: {
        const name = block.language.toLowerCase()
        const aliases = {"js":"JavaScript","ts":"TypeScript","py":"Python","sh":"Bash","bash":"Bash",
            "c++":"C++","cpp":"C++","c":"C","html":"HTML","json":"JSON","java":"Java",
            "rs":"Rust","md":"Markdown","kotlin":"Kotlin","go":"Go","yaml":"YAML","sql":"SQL"}
        const known=Highlight.Repository.definitionForName(aliases[name] || block.language)
        return known.name || Highlight.Repository.definitionForFileName("file."+name).name || ""
    }
    ColumnLayout {
        id: column
        anchors { verticalCenter: parent.verticalCenter; left: parent.left; right: parent.right; margins: 12*ui.scale }
        spacing: 6*ui.scale
        RowLayout {
            C.Label {
                Layout.fillWidth: true; font.bold: true; textFormat: Text.PlainText
                color: "#b1bdcb"; elide: Text.ElideRight
                text: block.syntax || block.language || qsTr("Code")
                font.pixelSize: 12*ui.scale
            }
            ActionIcon { glyph:"edit-copy"; tip: qsTr("Copy code"); ink:"#d8e6f4"; onClicked: client.copyCode(block.code) }
        }
        TextEdit {
            id: source
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.preferredHeight: Math.ceil(contentHeight)
            color: "#deebf8"
            readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
            textFormat: TextEdit.PlainText; text: block.code
            font.family: "monospace"; font.pixelSize: Math.round(14*ui.scale)
            Highlight.SyntaxHighlighter {
                textEdit: source
                definition: block.syntax
                theme: Highlight.Repository.defaultTheme(Highlight.Repository.DarkTheme)
            }
        }
    }
}
