import QtQuick

// Draw at the current display scale. The silhouettes use the active palette
// and distinguish the navigation keys from the rest of the button outlines.
Canvas {
    id: art
    objectName: "controllerArt"
    required property string device
    required property color ink
    required property color accent
    Accessible.role: Accessible.Graphic
    Accessible.name: device
    onDeviceChanged: requestPaint()
    onInkChanged: requestPaint()
    onAccentChanged: requestPaint()
    onVisibleChanged: if (visible) requestPaint()
    onPaint: {
        const c=getContext("2d")
        c.reset()
        c.clearRect(0,0,width,height)
        const keyboard=device==="Keyboard"
        const hp=device==="HP MCE"
        const scale=Math.min(width/(keyboard ? 220 : 100),height/(keyboard ? 122 : 300))
        c.translate(width/2,height/2)
        c.scale(scale,scale)
        c.lineCap="round"
        c.lineJoin="round"
        function stroke(active=false,size=1.5) {
            c.strokeStyle=active ? art.accent : art.ink
            c.lineWidth=size
            c.stroke()
        }
        function line(points,active=false,size=1.6) {
            c.beginPath()
            c.moveTo(points[0],points[1])
            for (let i=2;i<points.length;i+=2) c.lineTo(points[i],points[i+1])
            stroke(active,size)
        }
        function ring(x,y,r,active=false,size=1.5) {
            c.beginPath()
            c.arc(x,y,r,0,Math.PI*2)
            stroke(active,size)
        }
        function key(x,y,w,h,active=false,r=3) {
            c.beginPath()
            c.roundedRect(x-w/2,y-h/2,w,h,r,r)
            if (active) {
                c.fillStyle=Qt.alpha(art.accent,.19)
                c.fill()
            }
            stroke(active,active ? 1.8 : 1.3)
        }
        function label(x,y,t,size,active=false) {
            c.font="bold "+size+"px sans-serif"
            c.fillStyle=active ? art.accent : art.ink
            c.textAlign="center"
            c.textBaseline="middle"
            c.fillText(t,x,y)
        }
        function pad(y,r) {
            c.save()
            c.translate(0,y)
            ring(0,0,r,true,2.4)
            ring(0,0,r*.5,true,1.8)
            label(0,0,"OK",r*.44,true)
            for (let i=0;i<4;i++) {
                line([-3,-r*.68,0,-r*.8,3,-r*.68],true,2)
                c.rotate(Math.PI/2)
            }
            c.restore()
        }
        function power(x,y) {
            c.beginPath()
            c.arc(x,y,5,-.9,Math.PI+.9)
            stroke(false,1.8)
            line([x,y-6,x,y-1],false,1.8)
        }
        if (keyboard) {
            key(0,0,212,105,false,11)
            for (let row=0;row<5;row++) {
                const y=-38+row*19
                const left=[12,12,17,24,16][row]
                key(-97+left/2,y,left,13,row===0)
                const n=row===4 ? 2 : 9
                for (let j=0;j<n;j++)
                    key(-86+left+j*16,y,12,13,(row===0 && j===4)||(row===4 && j===0))
                const x=-97+left+4+n*16
                if (row!==4) key((x+97)/2,y,97-x,13,row===2)
            }
            key(-12,38,64,13,true)
            for (let j=0;j<4;j++) key(32+j*19,38,14,13,j>0)
            return
        }
        if (!hp) {
            key(0,0,84,290,false,28)
            power(-19,-121)
            line([13,-123,25,-123,25,-116,13,-116,13,-123])
            pad(-62,32)
            for (let j=-1;j<2;j++) key(j*24,-7,18,16,false,7)
            line([-20,-4,-27,-7,-20,-10])
            line([-5,-7,0,-11,5,-7,5,-3,-5,-3,-5,-7])
            for (let j=-1;j<2;j+=2) {
                key(j*22,48,20,58,false,9)
                line([j*22-4,31,j*22+4,31])
                line([j*22,27,j*22,35])
                line([j*22-4,64,j*22+4,64])
            }
            line([-4,43,4,48,-4,53,-4,43],true)
            for (let j=-1;j<2;j++) key(j*24,101,17,11,false,4)
            return
        }
        // HP RC6 outline with flared ends, disc navigation and a dial pad.
        c.beginPath()
        c.moveTo(-44,-127)
        c.quadraticCurveTo(-44,-146,-25,-146)
        c.lineTo(25,-146)
        c.quadraticCurveTo(44,-146,44,-127)
        c.bezierCurveTo(48,-45,35,-14,42,76)
        c.lineTo(44,125)
        c.quadraticCurveTo(44,146,23,146)
        c.lineTo(-23,146)
        c.quadraticCurveTo(-44,146,-44,125)
        c.lineTo(-42,76)
        c.bezierCurveTo(-35,-14,-48,-45,-44,-127)
        c.closePath()
        stroke(false,2.4)
        power(-26,-132)
        line([-5,-134,5,-134],true,2.6)
        ring(26,-132,5)
        for (let j=0;j<4;j++) key(-27+j*18,-114,13,8)
        for (let j=-1;j<2;j++) key(j*24,-98,19,10,true)
        pad(-58,24)
        key(-26,-26,20,11,true)
        label(-26,-26,"DVD",7,true)
        key(26,-26,20,11)
        line([-18,-8,-28,-8,-25,-12])
        ring(23,-8,6)
        label(23,-8,"i",9)
        for (let j=-1;j<2;j+=2) {
            key(26*j,19,15,32,j===1,7)
            line([26*j-3,11,26*j+3,11],j===1)
            line([26*j,8,26*j,14],j===1)
            line([26*j-3,27,26*j+3,27],j===1)
        }
        ring(0,14,10)
        key(0,33,12,6)
        for (let j=-1;j<2;j++) key(24*j,49,18,10)
        line([-2,46,3,49,-2,52,-2,46])
        for (let j=0;j<4;j++) key(-27+j*18,63,13,7)
        for (let i=0;i<12;i++) {
            const x=(i%3-1)*23
            const y=79+Math.floor(i/3)*14
            key(x,y,18,10,false,4)
            label(x,y,"123456789*0#"[i],8)
        }
        key(-23,135,17,6)
        key(23,135,17,6)
    }
}
