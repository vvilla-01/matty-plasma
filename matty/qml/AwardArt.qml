import QtQuick

// An award's packaged picture. Gold studs on its rim mark the tiers past the last coin.
Item {
    id: award
    // The backend translates known kinds to packaged basenames only.
    property string art
    property int studs: 0
    height: width
    Image {
        objectName: "awardArtwork"
        anchors.fill: parent
        source: Qt.resolvedUrl(award.art ? "../awards/vn_" + award.art + ".png" : "../awards/medal.svg")
        fillMode: Image.PreserveAspectFit
        mipmap: true
    }
    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        spacing: Math.round(award.width / 28)
        Repeater {
            model: award.studs
            Rectangle {
                width: Math.round(award.width * 6 / 28)
                height: width
                radius: width / 2
                color: "#f6ca52"
                border.color: "#493014"
            }
        }
    }
}
