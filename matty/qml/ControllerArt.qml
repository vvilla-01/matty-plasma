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
        // HP 438584-001 (RC1804911/06), viewed from the front.
        c.beginPath()
        c.moveTo(-44,-122)
        c.quadraticCurveTo(-44,-147,-19,-147)
        c.lineTo(19,-147)
        c.quadraticCurveTo(44,-147,44,-122)
        c.bezierCurveTo(47,-44,37,-31,39,4)
        c.lineTo(41,104)
        c.bezierCurveTo(41,136,25,147,0,147)
        c.bezierCurveTo(-25,147,-41,136,-41,104)
        c.lineTo(-39,4)
        c.bezierCurveTo(-37,-31,-47,-44,-44,-122)
        c.closePath()
        stroke(false,2.4)
        power(-28,-133)
        ring(0,-133,1.5)
        for (let j=-1;j<2;j+=2) key(28*j,-119,14,7)
        line([-31,-119,-25,-119,-28,-122,-31,-119])
        line([25,-121,31,-121,31,-117,25,-117,25,-121])
        for (let j=0;j<4;j++) key(-29+j*19.4,-106,16,9)

        // The Record TV and Live TV keys wrap around the square rocker.
        function shoulder(side,y,active) {
            c.save()
            c.translate(29*side,y)
            c.rotate(side*(y<-60 ? .66 : -.66))
            key(0,0,17,9,active)
            c.restore()
        }
        shoulder(-1,-90,true)
        shoulder(1,-90,true)
        key(0,-92,21,8)
        ring(-1,-93,2)
        line([1,-91,3,-89])
        key(0,-65,43,41,true,9)
        key(0,-65,17,15,true,4)
        label(0,-65,"OK",8,true)
        for (let j=0;j<4;j++) {
            c.save()
            c.translate(0,-65)
            c.rotate(j*Math.PI/2)
            line([-3,-13,0,-16,3,-13],true,1.8)
            c.restore()
        }
        key(-32,-65,9,22)
        key(32,-65,9,22,true)
        key(-29,-40,14,12,false,4)
        line([-31,-43,-34,-40,-25,-40,-25,-37])
        key(0,-39,25,10)
        label(0,-39,"i",9)
        shoulder(1,-40,false)

        // Start and mute sit between the volume and channel rockers.
        for (let j=-1;j<2;j+=2) {
            key(26*j,-12,14,34,j===1,5)
            line([26*j-3,-22,26*j+3,-22],j===1)
            line([26*j,-25,26*j,-19],j===1)
            line([26*j-3,-2,26*j+3,-2],j===1)
        }
        line([-28,-12,-24,-15,-24,-9,-28,-12])
        label(26,-12,"CH",7,true)
        ring(0,-18,10)
        for (let j=0;j<4;j++) key(j%2*6-3,-21+Math.floor(j/2)*6,4,4,false,1)
        key(0,0,15,7)
        line([-2,-2,2,2]); line([2,-2,-2,2])
        key(-18,15,26,9,true)
        c.beginPath()
        c.arc(-18,15,2.6,0,Math.PI*2)
        c.fillStyle="#ef5350"
        c.fill()
        key(18,15,26,10,true)
        label(18,15,"DVD",7,true)
        for (let j=-1;j<2;j+=2) {
            key(27*j,30,12,10)
            key(10*j,30,15,14)
            key(22*j,46,19,9)
            line([20*j,44,24*j,46,20*j,48,20*j,44])
            line([26*j,44,26*j,48])
            for (let x of [24,28]) line([x*j,28,(x+3)*j,30,x*j,32,x*j,28])
        }
        line([-12,27,-7,30,-12,33,-12,27])
        line([8,27,8,33]); line([12,27,12,33])
        key(0,46,16,9)
        key(0,46,4,4,false,1)
        for (let i=0;i<12;i++) {
            const x=(i%3-1)*23
            const y=61+Math.floor(i/3)*15
            key(x,y,19,11,false,4)
            label(x,y,"123456789*0#"[i],9)
        }
        key(-12,121,19,10)
        key(12,121,19,10)
        label(-12,121,"C",7)
        label(12,121,"↵",8)
        label(0,136,"hp",10)
        if (width/scale>=191) {
            for (let [x,y,t] of [[-29,-90,"Rec TV"],[29,-90,"Live TV"],[32,-65,"Guide"],[-18,15,"Record"],[18,15,"DVD"]]) {
                const s=x>0 ? 1 : -1
                line([s*39,y,s*51,y],true,1.4)
                label(s*74,y,t,10,true)
            }
        }
    }
}
