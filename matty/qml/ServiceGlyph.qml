import QtQuick
import QtQuick.Shapes

// A service's own mark in the color of the words beside it. Steam's and Twitch's are Simple Icons'
// (CC0-1.0, github.com/simple-icons/simple-icons 16.42.0), Hytale's is drawn for Matty after its
// emblem. The marks belong to Valve, Twitch and Hypixel Studios, who neither made nor endorse Matty.
Item {
    id: mark
    required property string service
    required property color ink
    implicitWidth: Math.round(16 * ui.scale)
    implicitHeight: implicitWidth
    Shape {
        preferredRendererType: Shape.CurveRenderer
        antialiasing: true
        anchors.centerIn: parent
        width: 24
        height: 24
        scale: Math.min(mark.width, mark.height) / 24
        ShapePath {
            strokeColor: "transparent"
            strokeWidth: -1
            fillColor: mark.ink
            fillRule: ShapePath.OddEvenFill
            PathSvg {
                path: ({
                    steam: "M11.979 0C5.678 0 .511 4.86.022 11.037l6.432 2.658c.545-.371 1.203-.59 1.912-.59.063 0 .125.004.188.006l2.861-4.142V8.91c0-2.495 2.028-4.524 4.524-4.524 2.494 0 4.524 2.031 4.524 4.527s-2.03 4.525-4.524 4.525h-.105l-4.076 2.911c0 .052.004.105.004.159 0 1.875-1.515 3.396-3.39 3.396-1.635 0-3.016-1.173-3.331-2.727L.436 15.27C1.862 20.307 6.486 24 11.979 24c6.627 0 11.999-5.373 11.999-12S18.605 0 11.979 0zM7.54 18.21l-1.473-.61c.262.543.714.999 1.314 1.25 1.297.539 2.793-.076 3.332-1.375.263-.63.264-1.319.005-1.949s-.75-1.121-1.377-1.383c-.624-.26-1.29-.249-1.878-.03l1.523.63c.956.4 1.409 1.5 1.009 2.455-.397.957-1.497 1.41-2.454 1.012H7.54zm11.415-9.303c0-1.662-1.353-3.015-3.015-3.015-1.665 0-3.015 1.353-3.015 3.015 0 1.665 1.35 3.015 3.015 3.015 1.663 0 3.015-1.35 3.015-3.015zm-5.273-.005c0-1.252 1.013-2.266 2.265-2.266 1.249 0 2.266 1.014 2.266 2.266 0 1.251-1.017 2.265-2.266 2.265-1.253 0-2.265-1.014-2.265-2.265z",
                    twitch: "M11.571 4.714h1.715v5.143H11.57zm4.715 0H18v5.143h-1.714zM6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0zm14.571 11.143l-3.428 3.428h-3.429l-3 3v-3H6.857V1.714h13.714Z",
                    hytale: "M2.6 3 6 1.2 7 2.5 12 1.5 17 2.5 18 1.2 21.4 3 20.5 6.4 19.3 7.4V17L12 23.2 4.7 17V7.4L3.5 6.4ZM7 4.7 10.9 4V9.7H13.1V4L17 4.7 15.9 7V16.4L13.1 18.8V12.5H10.9V18.8L8.1 16.4V7Z"
                })[mark.service] || ""
            }
        }
    }
}
