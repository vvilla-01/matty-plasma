pragma ComponentBehavior: Bound
import QtQuick

// The first of those who are in a plan or watch a stream, as small pictures that overlap. Their names
// stand beside them.
Row {
    id: faces
    required property var people
    property int most: 4
    property int size: 24*ui.scale
    // What they lie on.
    property color ground: ui.panel
    // Right behind each of them. Initials are made for the color of a page, not for the one of the remote.
    property color paper: "transparent"
    property int arrivals: 0
    spacing: -Math.round(.29*size)
    Accessible.ignored: true
    Connections { target: client; function onRoster() { faces.arrivals++ } }
    Repeater {
        // A list of objects would make every face anew with each answer of the server.
        model: Math.min(faces.most,faces.people?.length || 0)
        Rectangle {
            id: ring
            required property int index
            readonly property var person: faces.people?.[index] || ({id:"",name:""})
            width: faces.size+2*Math.round(2*ui.scale); height: width; radius: width/2
            color: faces.ground
            Rectangle { anchors.centerIn: parent; width: faces.size; height: width; radius: width/2; color: faces.paper }
            Avatar {
                anchors.centerIn: parent
                size: faces.size
                presence: false
                // Whether somebody is on the air is said beside them.
                extra: ({})
                user: { const told=faces.arrivals; return client.face(ring.person.id,ring.person.name) }
            }
        }
    }
}
