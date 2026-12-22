import QtQuick

// A small vector nightscape, drawn at the panel's native device resolution.
Item {
    id: art
    clip: true
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#101733" }
            GradientStop { position: .40; color: "#203464" }
            GradientStop { position: .74; color: "#428ed0" }
            GradientStop { position: 1; color: "#73d9ce" }
        }
    }
    Canvas {
        anchors.fill: parent
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            const c=getContext("2d")
            c.reset()
            const w=width,h=height
            function dot(x,y,r,fill) {
                c.beginPath(); c.arc(x*w,y*h,r,0,Math.PI*2); c.fillStyle=fill; c.fill()
            }
            for(let i=1;i<78;i++)
                dot((i*0.618033)%1,((i*i*0.21873)%1)*.72,i%9===1?1.5:.85,"#9ec9e9")
            dot(.745,.605,w*.142,"#538dca")
            dot(.745,.605,w*.123,"#80b3db")
            dot(.745,.605,w*.109,"#dfebfc")
            function ridge(points,fill) {
                c.beginPath(); c.moveTo(0,h)
                for(let p of points) c.lineTo(p[0]*w,p[1]*h)
                c.lineTo(w,h); c.closePath(); c.fillStyle=fill; c.fill()
            }
            ridge([[0,.62],[.15,.665],[.29,.615],[.46,.703],[.55,.671],[.59,.685],[.74,.61],[.83,.655],[1,.54]],"#3866a5")
            ridge([[0,.59],[.21,.69],[.32,.725],[.45,.694],[.67,.76],[.91,.65],[1,.68]],"#274b86")
            ridge([[0,.75],[.19,.79],[.37,.732],[.56,.795],[.72,.736],[.75,.747],[1,.66]],"#1a3567")
            ridge([[0,.713],[.16,.748],[.39,.836],[.61,.861],[.91,.794],[1,.755]],"#142548")
            ridge([[0,.89],[.24,.867],[.5,.922],[.8,.85],[1,.824]],"#0f1c38")
            for(let i=0;i<36;i++) {
                let x=(i*.618)%1, y=.93-Math.abs(x-.5)*.165+Math.sin(i)*.027
                let height=(.04+.06*(i%4)/3)*h
                for(let j=0;j<3;j++) {
                    let wh=height*(.10+.035*j), ty=y*h-height*(1-j*.24)
                    c.fillStyle="#0f1c38"; c.beginPath(); c.moveTo(x*w,ty)
                    c.lineTo(x*w-wh,ty+height*.48);c.lineTo(x*w+wh,ty+height*.48);c.fill()
                }
            }
        }
    }
    // The bright moon never leaves its corner.
    Rectangle { anchors.fill: parent; color: "black"; opacity: .6; visible: ui.sparePanel }
}
