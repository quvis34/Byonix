"""Small procedural landscapes drawn once for each profile."""
from PyQt6.QtCore import Qt,QRectF,QPointF
from PyQt6.QtGui import QPixmap,QPainter,QPainterPath,QColor,QPolygonF,QPen,QLinearGradient,QRadialGradient
import random, math

def _rings(p, front):
    # Both halves use the same projected ellipse. Paint the far half first.
    start = 180 if front else 0
    def arc(radius):
        return QRectF(-radius, -radius*.225, 2*radius, radius*.45)

    for inner, outer, opacity in ((112,117,166), (121,141,245),
                                  (146,153,190), (159,162,200)):
        band = QPainterPath()
        band.arcMoveTo(arc(outer), start)
        band.arcTo(arc(outer), start, 180)
        band.arcTo(arc(inner), start+180, -180)
        band.closeSubpath()
        light = QLinearGradient(-162, 0, 162, 0)
        for t, color in ((0,'#83d2e0'), (.18,'#8bdadf'), (.53,'#c7fff2'),
                         (.82,'#d4fff4'), (1,'#edfff5')):
            c = QColor(color)
            c.setAlpha(opacity if front or t in (0,1) else int(.62*opacity))
            light.setColorAt(t,c)
        p.fillPath(band,light)


def _planet(p, x, y, radius):
    p.save()
    p.translate(x,y)
    p.rotate(-16)
    _rings(p,False)
    globe = QPainterPath()
    globe.addEllipse(QPointF(0,0),radius,radius)
    surface = QRadialGradient(-30,-12,radius+36)
    for t, color in ((0,'#111f46'), (.48,'#193460'), (.74,'#235484'),
                     (.91,'#318ba7'), (.97,'#64d6cc'), (1,'#c7ffed')):
        surface.setColorAt(t,QColor(color))
    p.fillPath(globe,surface)

    # The cloud belts and the rings' shadow follow the tilt of the equator.
    p.save()
    p.setClipPath(globe,Qt.ClipOperation.IntersectClip)
    for y0, thickness, color in ((-59,4,'#148adfea'),(-46,11,'#1267d4ee'),
                                 (-32,2,'#218fe3ef'),(-19,7,'#23112a57'),
                                 (-6,3,'#1522c7dc'),(16,6,'#2205163b'),
                                 (42,9,'#17122148'),(56,2,'#255edbd4')):
        belt=QPainterPath(QPointF(-radius,y0))
        belt.quadTo(0,y0+31,radius,y0)
        belt.lineTo(radius,y0+thickness)
        belt.quadTo(0,y0+31+thickness,-radius,y0+thickness)
        belt.closeSubpath()
        p.fillPath(belt,QColor(color))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor('#57071835'),6))
    p.drawArc(QRectF(-141,-40,282,80),180*16,180*16)
    rim=QLinearGradient(-radius,0,radius,0)
    rim.setColorAt(0,QColor('#004bb9e7'))
    rim.setColorAt(.65,QColor('#438cfaf3'))
    rim.setColorAt(1,QColor('#f2cdfff0'))
    p.setPen(QPen(rim,2))
    p.drawEllipse(QPointF(0,0),radius-1,radius-1)
    p.restore()
    _rings(p,True)
    p.restore()


def banner_picture(mode, height, dpr):
    # Pre-filter narrow rings once, including at fractional display scales.
    source = scene(mode)
    pixels = round(height*dpr)
    if pixels >= source.height():
        return source
    image = source.toImage().scaledToHeight(pixels,Qt.TransformationMode.SmoothTransformation)
    image.setDevicePixelRatio(dpr)
    return QPixmap.fromImage(image)


def draw_scene(p, rect, picture):
    # Keep one scale for both axes. Extend the dark side behind the labels
    # on wide windows instead of stretching the celestial bodies.
    width = rect.height() * picture.width() / picture.height()
    dest = QRectF(rect.x()+rect.width()-width, rect.y(), width, rect.height())
    p.fillRect(rect,QColor('#11141e'))
    p.drawPixmap(dest,picture,QRectF(picture.rect()))


def scene(mode):
    rng=random.Random(137+mode)
    ri=rng.randint
    width,height=960,300
    pix=QPixmap(width*2,height*2);pix.setDevicePixelRatio(2)
    p=QPainter(pix);p.setRenderHint(QPainter.RenderHint.Antialiasing)
    def rect(x,y,w,h,col):p.fillRect(QRectF(x,y,w,h),QColor(col))
    def poly(pts,c):
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(c));p.drawPolygon(QPolygonF([QPointF(x,y) for x,y in pts]))
    def line(x,y,a,b,w,c):
        p.setPen(QPen(QColor(c),w));p.drawLine(QPointF(x,y),QPointF(a,b))
    def disc(x,y,r,c):
        p.setBrush(QColor(c));p.setPen(Qt.PenStyle.NoPen);p.drawEllipse(QPointF(x,y),r,r)
    night,mid,fire,disk,mount,ink=[('#281f40','#a34452','#ff9355','#ffdf91','#663449','#231d32'),('#09142c','#234472','#268794','#b6fde8','#294160','#131c32'),('#1e1640','#59418c','#d68397','#ffe6ab','#4a3768','#19172d')][mode]
    grad=QLinearGradient(0,0,0,240)
    for k,c in [(0,night),(.64,mid),(1,fire)]:grad.setColorAt(k,QColor(c))
    p.fillRect(0,0,width,height,grad)
    for i in range(140):
        x,y=ri(0,960),ri(0,140)
        if mode==1 and i%23==0 and 588<x<900: y=18+(y%15)
        disc(x,y,rng.uniform(.25,1.05),rng.choice(['#99ffedda','#7dfdfaff','#42ffddff']))
        if i%23==0:line(x-3,y,x+3,y,.8,'#99ffe6de');line(x,y-3,x,y+3,.8,'#99ffe6de')
    x,y,r=(744,128,84) if mode==1 else (716,135,81)
    halo=QRadialGradient(x,y,210);halo.setColorAt(0,QColor(disk));halo.setColorAt(1,QColor('#00ff8c43'));p.fillRect(400,0,560,300,halo)
    if mode==1:
        _planet(p,x,y,r)
    else:
        disc(x,y,r,disk)
    if mode==0:
        for i in range(10):
            yy=128+i*9; span=math.sqrt(max(0,r*r-(yy-y)**2))
            rect(x-span-1,yy,span*2+2,1+i*.36,'#aaff8953')
        for _ in range(45):
            xx,yy=ri(330,975),ri(106,202)
            rect(xx,yy,ri(10,110),rng.uniform(.5,2.1),'#40ffd9a3')
        for layer,col in enumerate((mount,ink)):
            pts=[(x,201+layer*22+13*math.cos(x/44)+ri(-4,4)) for x in range(0,985,16)]
            poly(pts+[(985,280),(0,280)],col)
        for i in range(135):
            xx=ri(120,965); yy=ri(157,214)+int(33*math.sin(xx/51))
            if 593<xx<829:continue
            w=ri(6,23)
            rect(xx,yy,w,252-yy,ink)
            if i%4==0:rect(xx+3,yy-6,5,10,ink)
            for _ in range(ri(1,7)):
                rect(xx+ri(1,w-2),ri(yy+3,253),1.6,2,rng.choice(['#f59852','#794259','#ffc175']))
        rect(0,240,width,61,'#241e36')
        for i in range(435):
            xx,yy=ri(430,963),ri(240,299)
            rect(xx,yy,ri(3,37),.9,rng.choice(['#494060','#78364c','#66384d'] if abs(xx-704)>ri(12,101) else ['#de6151','#ffa963','#974452']))
        # Suspension bridge, suspension cables and six cross beams.
        for cx,t,base,span in ((579,92,245,21),(846,37,278,33)):
            for dx in [-span/2,span/2]:
                rect(cx+dx-3,t,6,base-t,'#281834');rect(cx+dx-3,t,1.7,base-t,'#d8523c')
                rect(cx+dx-1,t-6,2,7,ink);disc(cx+dx,t-6,1.8,'#ffb750')
            for j in range(6):rect(cx-span/2,t+6+j*(base-t-22)/6,span,5,'#301633')
            rect(cx-span*.72,base-10,span*1.44,12,ink)
        for lo,hi,lt,ht,dr in ((350,579,192,93,26),(579,846,93,38,95),(846,1020,38,200,34)):
            for dy in (0,5):
                prev=(lo,lt+dy)
                for xx in range(lo+1,hi+1):
                    f=(xx-lo)/(hi-lo); yy=lt*(1-f)+ht*f+4*f*(1-f)*dr+dy
                    line(*prev,xx,yy,1.7,ink);prev=(xx,yy)
                    if xx%10==0 and dy==0:line(xx,yy,xx,204+(xx-550)*.06,.9,ink)
        line(300,189,965,229,10,ink);line(300,184,965,224,1.4,'#e4794a')
        for xx in range(348,965,21):disc(xx,187+(xx-350)*.06,1.6,'#ffd57b')
    else:
        if mode==2:
            p.save();p.translate(747,145);p.rotate(-17)
            for d in (-1,1):
                for i in range(5):
                    a=d*(37+i*26)
                    rect(a-12,-36,25,72,ink)
                    for j in range(6):rect(a-10,-33+j*11,21,8,mount)
            rect(-170,-6,340,12,ink);rect(-32,-42,64,84,ink);rect(-19,-76,38,152,ink)
            for i in [-1,1]:
                rect(-5,i*94-29,10,58,ink);rect(-30,i*61,60,8,ink)
            disc(0,0,37,ink);disc(0,0,27,fire);disc(0,0,24,night);disc(0,0,10,disk)
            p.restore()
        for i in range(2):
            poly([(x,261+19*i+17*math.sin(x/54)+ri(-7,7)) for x in range(0,980,15)]+[(980,315),(0,315)],mount if i==0 else ink)
    fade=QLinearGradient(0,0,665,0)
    for at,c in [(0,'#ff11141e'),(.38,'#f711141e'),(.69,'#bb11141e'),(1,'#0011141e')]:fade.setColorAt(at,QColor(c))
    p.fillRect(0,0,960,300,fade)
    p.end();return pix
