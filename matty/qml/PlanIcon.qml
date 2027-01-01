import QtQuick
import org.kde.kirigami as K

// What kind of thing a plan is: a movie, a game, or nobody said.
K.Icon {
    property string category
    height: width
    source: Qt.resolvedUrl("plan-"+(category || "stream")+".svg")
    isMask: true
    // Or it is drawn at the next smaller size of KDE's own icons, with empty space around it.
    roundToIconSize: false
}
