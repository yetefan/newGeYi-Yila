"""Editions 70–112. Graphics are drawn locally. The source text remains intact."""
import math,re
from random import Random
from .editions import (label,mix,Line,SONG,HEI,BOOK,SANS,MONO,HAND,KAI,star,hills,
                       foliage,dashed,font,wrap)
from pathlib import Path
from PIL import Image
DESIGNS={}

def insignia(d,name,x,y,w,h):
    with Image.open(Path(__file__).with_name(name)) as source:
        im=source.convert('RGBA')
    r=min(w/im.width,h/im.height)
    im=im.resize((round(r*im.width),round(r*im.height)),Image.Resampling.LANCZOS)
    d._image.paste(im,(x-im.width//2,y-im.height//2),im)

def design(i):
    def register(f):
        DESIGNS[i]=f
        return f
    return register

def typeset(s):
    s.maxh=4780
    s.tail=155
    s.title_face=HEI
    s.title_size=64
    s.gap=23
    s.heading='soft'
    DESIGNS[s.i](s)
    def footer(d,h,pg,total):
        y=h-88
        c=mix(s.ink,s.paper,.22)
        d.line((s.left,y-26,s.right,y-26),mix(s.accent,s.paper,.45),2)
        label(d,s.left,y+13,'伊菈出版社   /   文学创作',25,c,SANS)
        label(d,s.right,y+13,f'N° {s.number:04}     {pg+1:02} / {total:02}',25,c,MONO,'rm')
    s.edge=footer

def ring(d,x,y,r,n,c,phase=0,width=3,skip=1):
    points=[(x+r*math.cos(phase+2*math.pi*j*skip/n),y+r*math.sin(phase+2*math.pi*j*skip/n)) for j in range(n+1)]
    d.line(points,c,width)
def circle(d,x,y,r,c,width=2):
    d.ellipse((x-r,y-r,x+r,y+r),outline=c,width=width)
def rail(d,x,h,c):
    d.line((x,53,x,h-53),c,3)
    for y in range(72,h-52,91):
        d.rectangle((x-6,y-6,x+6,y+6),c)
def crest(d,x,y,r,c):
    for sign in (-1,1):
        for j in range(5):
            a=x+sign*.25*r
            b=x+sign*(1.55-.18*j)*r
            v=y+(.2*j-.4)*r
            d.polygon([(a,v),(b,v-r*.34),(b-sign*r*.18,v-r*.12),(a,v+r*.13)],c)
    ring(d,x,y,r*.54,4,c,0,5)
    star(d,x,y,r*.32,c)
def band(s,t,**kw):
    opts=dict(indent=False,face=SANS,size=35,pad=24,fill=mix(s.paper,s.accent,.13),gap=16)
    opts.update(kw)
    s.text(t,**opts)
def section(t):
    return (t.startswith('【') and t.endswith('】')) or t.startswith('## ')
def flow(s,custom=None):
    for j,t in enumerate(s.paras):
        if custom and custom(t,j):
            continue
        if section(t):
            s.head(t.removeprefix('## ').strip('【】'))
        else:
            s.text(t)

@design(70)
def resonance(s):
    s.palette('#0d102b','#e2e5ff','#83e4ff')
    s.area(162,1338,39,66,SANS)
    s.title_y=315
    s.heading='center'
    def paint(d,h,start,pg):
        for side in (-1,1):
            for j in range(10):
                pts=[(750+side*(659+j*5+21*math.cos(y/83+j*.31)),y) for y in range(20,h-20,6)]
                d.line(pts,mix('#40357d','#81dbea',j/12),2)
        if pg:return
        for j in range(11):
            pts=[(x,165+math.sin(x/58+j*.26)*(18+35*math.cos(x/153+j*.18))) for x in range(157,1345,3)]
            d.line(pts,mix('#543390','#9cafff',j/13),2)
        d.ellipse((609,24,891,306),s.paper)
        circle(d,750,165,133,'#6a5abd')
        circle(d,750,165,122,'#96b2ff')
        insignia(d,'illuminate.webp',750,164,162,162)
    s.paint=paint
    def meta(t,j):
        if t.startswith(('发讯','受讯')):
            band(s,t,align='center',ink=s.accent,size=30)
            return True
    flow(s,meta)

@design(71)
def swarm(s):
    s.palette('#241a14','#f7e9bc','#f9b34c')
    s.area(208,1292,43,70,KAI)
    s.title_face='SIMLI.TTF'
    s.title_y=218
    s.indent=False
    def paint(d,h,start,pg):
        rng=Random(s.number)
        for side in (-1,1):
            for j in range(4):
                x=750+side*(618+j*44)
                for y in range(-60+j%2*34,h+60,73):
                    r=rng.randint(19,34)
                    a=x+rng.randint(-6,6)
                    d.ellipse((a-r*.57,y-r,a+r*.57,y+r),rng.choice(['#52321c','#3d2518','#70421e']),outline='#a05e26',width=3)
                    d.arc((a-10,y-r+5,a+10,y+r-4),150,260,'#db9439',3)
        if pg:return
        insignia(d,'terminids.webp',750,117,166,166)
    s.paint=paint
    for j,t in enumerate(s.paras):
        if len(t)<26:
            s.text(t,face='SIMLI.TTF',ink=s.accent,size=52,step=86,pad=36,bar='#b47638',gap=27)
        else:s.text(t)

@design(72)
def foundry(s):
    s.palette('#110f12','#e6ded6','#ff5546')
    s.area(123,1377,38,64,SANS)
    s.title_align='left'
    s.heading='band'
    s.title_y=192
    s.indent=False
    def paint(d,h,start,pg):
        for x in [46,1454]:
            rail(d,x,h,'#692d2e')
        for x in range(108,1400,43):
            d.polygon([(x,36),(x+22,36),(x,66),(x-22,66)],s.accent)
        if pg:return
        insignia(d,'automaton.webp',182,128,100,86)
        label(d,254,119,'CYBERSTAN   //   COLLECTIVE   TX',29,s.accent,MONO)
        for j in range(54):
            x=951+j*8
            d.line((x,93,x,130),s.accent,2+j%5)
        d.line((123,start-36,1377,start-36),s.accent,4)
    s.paint=paint
    def log(t,j):
        if '｜' in t or re.match(r'^.{1,12}：',t):
            band(s,t,ink='#ff9986',bar=s.accent if '｜' in t else None,step=60)
            return True
    flow(s,log)

@design(73)
def federation(s):
    s.palette('#f9f7e9','#132e56','#1659a5')
    s.area(119,1381,39,64,BOOK)
    s.title_size=76
    s.title_y=380
    def paint(d,h,start,pg):
        height=63 if pg else 335
        d.rectangle((0,0,1500,height),'#103373')
        if not pg:
            with Image.open(Path(__file__).with_name('super_earth.jpg')) as flag:
                blue=flag.getpixel((0,0))
            d.rectangle((0,0,1500,height),blue)
            insignia(d,'super_earth.jpg',750,168,600,335)
            for x in (180,320,1180,1320):star(d,x,156,30,'#fee065',5)
        d.rectangle((0,height,1500,height+18),'#e7b831')
        d.rectangle((0,h-28,1500,h),s.accent)
    s.paint=paint
    for j,t in enumerate(s.paras):
        if j<2 and len(t)<50:
            s.text(t,align='center',indent=False,ink=s.accent,face=HEI if not j else KAI,gap=5)
        elif t.startswith(('请牢记','公民们')):band(s,t,fill=s.accent,ink=s.paper,face=HEI)
        elif t.startswith('批准发布'):s.text(t,align='right',indent=False,face=KAI)
        else:s.text(t)

@design(74)
def tithe(s):
    s.palette('#eee0bd','#362719','#842c20')
    s.area(180,1350,40,67,'simfang.ttf')
    s.title_y=284
    s.title_face=BOOK
    def paint(d,h,start,pg):
        for x,w in [(48,6),(62,2)]:d.rectangle((x,x,1500-x,h-x),outline='#866037',width=w)
        for y in range(135,h-90,220):
            d.ellipse((87,y-13,113,y+13),'#4d3724',outline='#b7854c',width=4)
        if pg:return
        insignia(d,'aquila.png',750,164,458,169)
        for x in (185,1000):
            for y in (134,144):d.line((x,y,x+330,y),s.accent,3)
        label(d,188,198,'ADMINISTRATUM',26,s.accent,MONO)
        label(d,1330,198,f'FOLIO   {s.number:05}',26,s.accent,MONO,'rm')
    s.paint=paint
    for j,t in enumerate(s.paras):
        if j<2 and len(t)<45:band(s,t,face=BOOK,ink=s.accent,gap=4)
        elif t.startswith(('抄送','附录')):s.text(t,face=KAI,indent=False,bar=s.accent,pad=20)
        elif j==len(s.paras)-1:s.text(t,align='right',face=KAI,ink=s.accent,indent=False)
        else:s.text(t)

def mark(s,d,x,y,w,h,c=None):
    with Image.open(Path(__file__).with_name(f'mark{s.i}.png')) as f:
        mask=f.convert('RGBA').getchannel('A')
    mask=mask.crop(mask.getbbox())
    mask.thumbnail((w,h),Image.Resampling.LANCZOS)
    d._image.paste(c or s.accent,(x-mask.width//2,y-mask.height//2,x-mask.width//2+mask.width,y-mask.height//2+mask.height),mask)

def archive(s,n,center=False):
    def front(t,j):
        if j<n and len(t)<55 and not section(t):
            s.text(t,face=KAI if center else SANS,size=35,ink=s.accent,indent=False,
                   align='center' if center else 'left',gap=10)
            return True
    flow(s,front)

@design(75)
def liturgy(s):
    s.palette('#1b1013','#f4e3bf','#ffac64')
    s.area(188,1312,40,66,BOOK)
    s.title_y=323
    s.title_face=BOOK
    s.heading='center'
    def paint(d,h,start,pg):
        for side in (-1,1):
            x=750+side*660
            d.rectangle((x-64,0,x+64,h),'#771b1b')
            for j in range(3):
                for y in range(20+j*67,h-120,260):
                    a=x+side*(j-1)*35
                    d.line([(a,y),(a,y+70),(a+side*24,y+94),(a+side*24,y+160)],'#df8851',3)
                    circle(d,a+side*24,y+170,10,'#eeaa61',4)
        if pg:return
        d.rectangle((160,0,1340,280),'#771b1b')
        for x in (190,919):
            for j in range(7):
                y=74+j*22
                d.line((x,y,x+390,y),'#c97642',2)
                circle(d,x+(55*j+32)%359,y,8,s.accent,4)
        mark(s,d,750,142,245,245,'#ffe9be')
    s.paint=paint
    archive(s,2,True)

@design(76)
def chapter(s):
    s.palette('#ede8d7','#1b2c47','#274a72')
    s.area(164,1336,41,70,BOOK)
    s.title_y=353
    s.title_face='SIMLI.TTF'
    s.heading='band'
    def paint(d,h,start,pg):
        for x in (58,1442):
            d.line((x,0,x,h),s.accent,64)
            d.line((x,0,x,h),'#c7a466',5)
        if pg:return
        d.polygon([(90,0),(1410,0),(1410,162),(750,320),(90,162)],s.accent)
        d.line([(90,145),(750,302),(1410,145)],'#dabe81',6)
        for x in (254,389,1111,1246):star(d,x,94,32,'#dec084',4)
        mark(s,d,750,146,465,202,'#fff6ce')
    s.paint=paint
    archive(s,2,True)

@design(77)
def inquest(s):
    s.palette('#171719','#eee9db','#ff6c5a')
    s.area(237,1396,37,59,SANS)
    s.title_align='left'
    s.indent=False
    s.gap=16
    def paint(d,h,start,pg):
        d.rectangle((0,0,164,h),'#971f22')
        mark(s,d,81,184,114,264,'#fff1c8')
        for j,c in enumerate('审判庭机密卷宗'):
            label(d,82,421+j*79,c,48,'#ffe6c8',HEI,'mm')
        d.rectangle((211,45,1396,88),'#77181c')
        for j in range(62):
            x=248+j*7
            d.line((x,50,x,83),'#f69a88',2+j%5)
        label(d,1369,66,'ORDO   /   RESTRICTED',25,'#ffffff',MONO,'rm')
    s.paint=paint
    def record(t,j):
        if j<3 and len(t)<50:band(s,t,gap=3,step=54)
        elif re.match('^[甲乙丙丁戊己庚辛壬癸]：',t):band(s,t,bar=s.accent,fill='#28272a')
        elif re.match('^.{1,6}：',t):s.text(t,ink=s.accent if '？' in t else s.ink,pad=40,gap=5)
        else:return False
        return True
    flow(s,record)

@design(78)
def scrap(s):
    s.palette('#242922','#f6edce','#efc748')
    s.area(142,1358,46,74,KAI)
    s.title_face=HAND
    s.title_y=335
    s.title_size=80
    s.indent=False
    def paint(d,h,start,pg):
        r=Random(90)
        for x in [57,1443]:
            for y in range(-65,h,265):
                d.polygon([(x-62,y),(x+50,y+25),(x+59,y+286),(x-47,y+270)],r.choice(['#554e3e','#515b44','#764234']),outline='#120f0a',width=6)
                for yy in (y+48,y+228):
                    circle(d,x,yy,15,'#aea184',6)
                    d.line((x-8,yy+8,x+8,yy-8),'#aea184',4)
        if pg:return
        for j in range(2):
            for k in range(26):
                if (j+k)%2:
                    x=125+48*k
                    d.rectangle((x,92+j*48,x+48,140+j*48),s.ink)
        d.polygon([(520,59),(934,18),(970,252),(578,295)],'#8d2418',outline='#110f0b',width=6)
        mark(s,d,750,151,262,213,'#fff0c4')
        for x in (568,916):circle(d,x,115,9,'#171510',7)
    s.paint=paint
    for j,t in enumerate(s.paras):
        if len(t)<26 or j==len(s.paras)-1:s.text(t,face=HAND,ink=s.accent,size=50,step=78,bar=s.accent,pad=25)
        else:s.text(t)

@design(79)
def tomb(s):
    s.palette('#091715','#cae2d5','#75ef9d')
    s.area(194,1306,42,70,BOOK)
    s.title_face='SIMLI.TTF'
    s.title_y=293
    def paint(d,h,start,pg):
        for side in (-1,1):
            for y in range(0,h,340):
                for k in range(6):
                    x=750+side*(703-k*13)
                    d.line([(x,y),(x,y+95),(x-side*47,y+142),(x-side*47,y+198),(x,y+245),(x,y+340)],'#294e41' if k!=3 else '#65dc8b',3)
                ring(d,750+side*672,y+168,26,4,'#9b9554',0,4)
        if pg:return
        for x in (197,892):
            for j in range(3):d.line((x,122+j*16,x+410,122+j*16),'#a4995d',2)
        for r in range(116,142,8):ring(d,750,144,r,6,'#355d49',math.pi/2)
        mark(s,d,750,143,150,192)
    s.paint=paint
    archive(s,1,True)

@design(80)
def brass(s):
    s.palette('#320e0c','#f6dfb4','#efad54')
    s.area(153,1347,43,71,BOOK)
    s.title_y=291
    s.title_face='SIMLI.TTF'
    def paint(d,h,start,pg):
        for x in (70,1430):
            d.line((x,0,x,h),'#7a311b',47)
            for y in range(25,h,106):
                ring(d,x,y,29,8,'#d7a051',.4,8)
                ring(d,x,y+53,30,4,'#a5592a',0,6)
        if pg:return
        for sign in (-1,1):
            for j in range(4):
                x=750+sign*(172+j*117)
                d.polygon([(x-54,0),(x+54,0),(x+54,222-j*26),(x,272-j*26),(x-54,222-j*26)],'#8b241a',s.accent,3)
                ring(d,x,124-j*17,29,4,s.accent,0,6)
        mark(s,d,750,142,210,220)
    s.paint=paint
    for j,t in enumerate(s.paras):
        if j==len(s.paras)-1 and len(t)<82:band(s,t,fill='#8b241a',ink=s.accent,align='center',face=HEI,size=46)
        else:s.text(t)

@design(81)
def change(s):
    s.palette('#10234d','#e2edfb','#f2ca78')
    s.area(177,1323,39,65,SONG)
    s.title_y=346
    s.title_face=BOOK
    def paint(d,h,start,pg):
        for x in (82,1418):
            for k in range(4):
                d.line([(x+42*math.sin(y/66+k*math.pi/2),y) for y in range(30,h-30,5)],'#5480b0',2)
            for y in range(76,h-64,205):
                star(d,x,y,19,s.accent)
        if pg:return
        for r in range(9):
            ring(d,750,179,164-r*4,9,mix('#3273b3',s.accent,r/9),r*.11,2,2)
        for x in (300,476,1024,1200):
            circle(d,x,178,38,'#5892bd')
            ring(d,x,178,63,9,s.accent,.35,2,4)
        mark(s,d,750,178,168,173)
    s.paint=paint
    for j,t in enumerate(s.paras):
        if len(t)<22:s.text(t,align='center',indent=False,ink=s.accent,face=KAI,size=48)
        else:s.text(t)

@design(82)
def garden(s):
    s.palette('#e6dfb7','#393818','#536222')
    s.area(192,1308,43,74,KAI)
    s.title_y=257
    s.title_face=HAND
    s.title_size=80
    def paint(d,h,start,pg):
        rng=Random(s.number)
        for sign in (-1,1):
            for j in range(h//6):
                x=750+sign*(750-rng.randrange(122))
                y=rng.randrange(h)
                r=rng.randint(4,51)
                c=rng.choice(['#ac914f','#999b48','#596638','#706434','#c6bd72'])
                d.ellipse((x-r,y-r,x+r,y+r),c,outline='#847436',width=2)
                if r>24:circle(d,x-r*.3,y-r*.25,r*.4,'#d2bf73',4)
        if pg:return
        for x in (390,1110):foliage(d,x,228,81,'#7f7633')
        mark(s,d,750,132,205,186)
    s.paint=paint
    flow(s)

@design(83)
def excess(s):
    s.palette('#2e112f','#fae2ef','#ffc6d9')
    s.area(208,1292,42,71,BOOK)
    s.title_face=KAI
    s.title_y=280
    def paint(d,h,start,pg):
        for x in [55,1445]:
            d.line((x,45,x,h-45),'#ce9e66',3)
            for y in range(111,h-20,232):
                for w in range(20,114,14):
                    d.ellipse((x-w,y-131,x+w,y+131),outline=mix('#672264','#d09b64',w/120),width=2)
                star(d,x,y,22,'#ffdea2',6)
        if pg:return
        for x in (515,985):
            for j in range(6):
                d.ellipse((x-112-j*6,110-10*j,x+112+j*6,173+10*j),outline='#a75b86',width=3)
            star(d,x,142,42,'#e1b77c',6)
        mark(s,d,750,136,188,196,'#ffc890')
    s.paint=paint
    s.gap=36
    flow(s)

@design(84)
def concord(s):
    s.palette('#f1f8fb','#183245','#066a91')
    s.area(142,1358,39,66,SANS)
    s.indent=False
    s.title_align='left'
    s.title_y=273
    s.heading='index'
    def paint(d,h,start,pg):
        d.rectangle((0,0,43,h),s.accent)
        for y in range(95,h-75,190):
            d.rounded_rectangle((62,y,77,y+99),7,'#8dc7d4')
        if pg:return
        d.rounded_rectangle((129,47,1364,226),87,'#d6ecf2')
        mark(s,d,249,136,146,146)
        label(d,382,137,'上 上 善 道    /    T A U',41,s.accent,HEI)
        for x in range(1040,1300,52):circle(d,x,136,18,s.accent,5)
    s.paint=paint
    def agency(t,j):
        if j<3 and len(t)<60 and not section(t):
            band(s,t,gap=3,fill='#dfedf1',bar=s.accent)
            return True
    flow(s,agency)

@design(85)
def strands(s):
    s.palette('#faf6e9','#293948','#226875')
    s.area(190,1310,43,72,KAI)
    s.title_face=BOOK
    s.title_y=291
    def paint(d,h,start,pg):
        for sign in (-1,1):
            for j in range(6):
                d.line([(750+sign*(661+48*math.sin(y/222+j*.48)),y) for y in range(0,h,6)],mix('#c2a15c','#418293',j/6),2)
            for y in range(165,h,342):star(d,750+sign*663,y,26,'#9b7941')
        if pg:return
        for sign in (-1,1):
            for j in range(4):
                x=750+sign*300
                d.arc((x-254,56+j*12,x+254,212+j*12),0,180,s.accent,2)
                star(d,x,144,36,'#bd8b44',4)
        mark(s,d,750,154,176,224)
    s.paint=paint
    flow(s)

@design(86)
def uprising(s):
    s.palette('#dcd0ac','#302736','#6b314c')
    s.area(116,1384,42,66,'simhei.ttf')
    s.title_y=275
    s.title_size=75
    s.heading='band'
    def paint(d,h,start,pg):
        for j in range(32):
            x=j*49
            d.polygon([(x,h-36),(x+31,h-36),(x+11,h),(x-20,h)],s.ink)
        if pg:return
        d.rectangle((0,0,1500,230),s.ink)
        for x in (94,927):
            for j in range(6):
                a=x+j*75
                d.polygon([(a,170),(a+55,56),(a+99,56),(a+44,170)],'#8d626a')
        mark(s,d,750,116,188,188,s.paper)
    s.paint=paint
    archive(s,2,True)

@design(87)
def reliquary(s):
    s.palette('#fff3d4','#392126','#8a2330')
    s.area(190,1310,41,69,BOOK)
    s.title_y=332
    s.title_face=KAI
    s.heading='center'
    def paint(d,h,start,pg):
        for x in (71,1429):
            d.rectangle((x-64,0,x+64,h),'#571d2c')
            for y in range(58,h,172):
                ring(d,x,y,49,4,'#dbad60')
                d.line((x,y-30,x,y+34),'#fce5a4',6)
                d.line((x-17,y-11,x+17,y-11),'#fce5a4',5)
        if pg:return
        for r in (126,133,145):circle(d,750,166,r,'#ae7b3b',4)
        d.ellipse((628,44,872,288),s.accent)
        mark(s,d,750,164,132,180,s.paper)
        for x in (254,392,530,970,1108,1246):
            d.polygon([(x-48,245),(x-48,152),(x,85),(x+48,152),(x+48,245)],'#d6b77c',s.accent,3)
            star(d,x,185,29,s.accent)
    s.paint=paint
    archive(s,1,True)

@design(88)
def vigil(s):
    s.palette('#250e14','#f7e8ce','#eac779')
    s.area(176,1324,41,73,BOOK)
    s.title_y=305
    s.title_face='SIMLI.TTF'
    def paint(d,h,start,pg):
        for x in (77,1423):
            for j in range(9):d.line((x-35+j*9,0,x-35+j*9,h),mix('#805432','#f0cd76',math.sin(j*.38)),7)
            for y in (58,h-70):d.rectangle((x-59,y-24,x+59,y+24),'#995d29',s.accent,5)
        if pg:return
        for k in range(56):
            a=k*math.pi/28
            d.line([(750+r*math.cos(a),144+r*.277*math.sin(a)) for r in (244,500 if k%2 else 371)],'#a87838',3)
        mark(s,d,750,149,240,240)
    s.paint=paint
    archive(s,1,True)

@design(89)
def field_post(s):
    s.palette('#e4dfc4','#2d3628','#495831')
    s.area(147,1353,44,75,KAI)
    s.title_face='simhei.ttf'
    s.title_align='left'
    s.title_y=225
    s.rule='#bfbda5'
    s.gap=12
    def paint(d,h,start,pg):
        d.line((99,0,99,h),'#b67160',2)
        for y in range(120,h,276):d.ellipse((30,y-15,60,y+15),'#81765c')
        if pg:return
        mark(s,d,302,107,300,142)
        label(d,512,109,'野 战 邮 件    /    FIELD POST',38,s.accent,HEI)
        d.rectangle((1130,64,1354,154),outline='#a64e38',width=5)
        label(d,1242,106,f'NO. {s.number:05}',32,'#a64e38',MONO,'mm')
        d.line((147,193,1353,193),s.accent,4)
    s.paint=paint
    for j,t in enumerate(s.paras):
        short=len(t)<30
        s.text(t,indent=not short,align='right' if short and j>0 else 'left',face=HAND if short else KAI,step=75)

@design(90)
def spire(s):
    s.palette('#130f22','#e7dff7','#cd93fe')
    s.area(155,1345,42,67,BOOK)
    s.title_y=309
    s.title_face='SIMLI.TTF'
    def paint(d,h,start,pg):
        for sign in (-1,1):
            for y in range(-40,h,315):
                x=750+sign*730
                d.polygon([(x,y),(x-sign*92,y+200),(x-sign*20,y+390),(x-sign*42,y+180)],'#56356a',s.accent,2)
        if pg:return
        for sign in (-1,1):
            for k in range(8):
                x=750+sign*(154+k*54)
                d.polygon([(x,258),(x+sign*71,37+k%3*58),(x+sign*42,258)],mix('#381b53','#925fc6',k/10))
        mark(s,d,750,148,220,218)
    s.paint=paint
    archive(s,1,True)

def button(s,t,chosen=False):
    first=len(s.lines)
    arrow=t.startswith('▶')
    if arrow:t=t[1:].lstrip()
    band(s,t,pad=65 if arrow else 24,fill=s.accent if chosen else mix(s.paper,s.accent,.21),
         ink=s.paper if chosen else s.ink,bar=None if chosen else s.accent,
         face=HEI,step=71,gap=12)

    if arrow and first<len(s.lines):
        original=s.lines[first].draw
        def draw(d,x,y):
            original(d,x,y)
            d.polygon([(x+25,y+21),(x+25,y+51),(x+49,y+36)],s.paper if chosen else s.accent)
        s.lines[first].draw=draw

def sky(d,box,colors,seed=19):
    x,y,r,b=box
    for v in range(y,b):
        d.line((x,v,r,v),mix(*colors,(v-y)/(b-y)))
    rng=Random(seed)
    for _ in range((r-x)*(b-y)//1900):
        u,v=rng.randint(x+3,r-3),rng.randint(y+3,b-3)
        star(d,u,v,rng.choice([2,2,3,5]),'#fff8d8')

def planet(d,x,y,r,a,b):
    for j in range(-r,r+1):
        w=int((r*r-j*j)**.5)
        d.line((x-w,y+j,x+w,y+j),mix(a,b,((j+r)/(2*r))**.45))
    circle(d,x,y,r,a,2)

def bar(s,n):
    def draw(d,x,y):
        d.rectangle((x,y,x+s.width,y+16),mix(s.paper,s.accent,.16))
        d.rectangle((x,y,x+int(s.width*min(n,100)/100),y+16),s.accent)
    s.lines.append(Line(32,draw))

@design(91)
def rim(s):
    s.palette('#1a1e22','#f2efde','#8cc8ef')
    s.area(86,1328,36,55,SANS)
    s.title_align='left'
    s.indent=False
    s.gap=12
    s.maxh=5350
    s.title_y=132
    s.after=36
    def paint(d,h,start,pg):
        d.rectangle((1357,0,1500,h),'#101318')
        for k,c in enumerate(['#c68025','#a8342c','#467b92','#8d7442']):
            y=234+124*k
            d.rectangle((1378,y,1477,y+88),c,'#aca899',3)
            d.rectangle((1393,y+21,1461,y+65),outline='#ffffff',width=4)
            d.line([(1394,y+22),(1428,y+48),(1460,y+22)],'#ffffff',4)
        if pg:return
        for k,t in enumerate(('历史','社交','需求','事件信件')):
            x=85+k*288
            d.rectangle((x,40,x+280,102),'#45617a' if k==0 else '#323d47')
            label(d,x+140,70,t,30,s.ink,SANS,'mm')
    s.paint=paint
    state=''
    for t in s.paras:
        if t.startswith('【'):
            state=t.split('】')[0][1:]
            alert=any(w in state for w in ('崩溃','紧急','袭击'))
            band(s,t.replace('【','').replace('】','    '),fill='#8a3428' if alert else '#344f63',face=HEI,gap=9,step=64,keep=True)
        elif t.startswith('红色警报'):band(s,t,fill='#982f26',face=HEI)
        elif re.search(r'心情[：:]\s*(\d+)/100',t):
            s.text(t,ink=s.accent)
            bar(s,int(re.search(r'心情[：:]\s*(\d+)/100',t)[1]))
        elif len(t)<72 and ('｜' in t or any(w in state for w in ('信件','状态','记录','结算'))):
            band(s,t,fill='#242c32',size=33,step=52,gap=4)
        else:s.text(t)

@design(92)
def galaxy(s):
    s.palette('#0a2028','#e3f5ef','#74e2c6')
    s.area(132,1368,41,69,SANS)
    s.title_y=485
    s.indent=False
    def paint(d,h,start,pg):
        d.rectangle((45,45,1455,h-45),outline='#478c81',width=3)
        if pg:return
        sky(d,(66,65,1434,442),('#040e22','#28545f'))
        planet(d,1080,244,154,'#ffd9a1','#171531')
        d.arc((740,185,1420,295),0,180,'#d7b591',5)
        planet(d,645,190,49,'#b3cde5','#102841')
        for x,y,z in [(309,275,126),(207,334,57),(278,361,42)]:
            d.polygon([(x-z,y),(x,y-z*.2),(x+z,y),(x,y+z*.2)],'#95b6c8')
            d.polygon([(x-z,y),(x+z,y),(x,y+z*.2)],'#203345')
            d.line((x-z,y,x-z*1.35,y),'#69e7ff',6)
        d.line((68,444,1432,444),s.accent,5)
    s.paint=paint
    sciences(s)
    for j,t in enumerate(s.paras):
        if t.startswith('【选项'):band(s,t.strip('【】'),size=30,step=48,gap=0,ink=s.accent,keep=True)
        elif t.startswith(('（','(','效果','获得','消耗','收益','奖励')):effect(s,t)
        elif j and s.paras[j-1].startswith('【选项'):button(s,t)
        else:s.text(t)

@design(93)
def visual_novel(s):
    s.palette('#fff6fb','#38324f','#94446f')
    s.area(107,1393,37,56,SANS)
    s.maxh=4270
    s.gap=17
    s.title_y=363
    s.title_face=KAI
    s.indent=False
    def paint(d,h,start,pg):
        if not pg:
            sky(d,(0,0,1499,316),('#504692','#ffc9b6'))
            d.ellipse((968,69,1176,277),'#fff3d3')
            rng=Random(38)
            for x in range(0,1510,68):
                y=rng.randint(178,304)
                d.rectangle((x,y,x+72,315),'#4a4264')
                for k in range(y+16,308,22):
                    for a in range(3):
                        if rng.random()<.54:d.rectangle((x+7+20*a,k,x+17+20*a,k+9),'#ffdfb1')
        for x in (47,1453):
            for y in range(399,h-65,188):star(d,x,y,16,'#e4adca')
        label(d,750,h-72,'LOG      AUTO      SAVE      LOAD',23,s.accent,MONO,'mm')
    s.paint=paint
    for t in s.paras:
        if t.startswith('▶'):button(s,t)
        elif t.startswith('【'):
            if t.startswith(('【场景','【章节','【选择','【存档','【当前')):
                band(s,t,fill=s.accent,ink=s.paper,face=HEI,keep=True)
            else:band(s,t,size=32,ink=s.accent,gap=8)
        elif re.match(r'^.{1,12}：「',t):
            who,speech=t.split('：',1)
            s.text(speech,lead=who+'：',lead_w=222,fill='#f3deef',pad=23,step=70,bar=s.accent)
        elif t.startswith('「'):band(s,t,fill='#edeafa',ink='#554d84',step=67,bar='#8075bd')
        elif re.match(r'^.{1,12}：',t):band(s,t,size=32,step=49,gap=6)
        else:s.text(t)

@design(94)
def frontier(s):
    s.palette('#f6e2b9','#42271c','#833a22')
    s.area(130,1370,42,70,BOOK)
    s.title_face='SIMLI.TTF'
    s.title_size=84
    s.title_y=370
    def paint(d,h,start,pg):
        for x in (50,1450):d.line((x,25,x,h-25),'#a66c43',5)
        if pg:return
        d.rectangle((56,0,1444,320),'#e6954a')
        d.ellipse((548,49,952,453),'#f8cb67')
        d.rectangle((56,317,1444,460),s.paper)
        for x,y in [(56,88),(1010,182),(285,155),(1230,50)]:
            d.polygon([(x,313),(x+53,y+64),(x+61,y),(x+138,y),(x+173,y+145),(x+212,313)],'#9b4828')
        d.polygon([(56,241),(420,268),(610,300),(945,273),(1444,216),(1444,325),(56,325)],'#563222')
        for x in (200,1140):
            d.line((x,143,x,321),'#321811',14)
            d.line((x-62,166,x+62,166),'#321811',10)
        d.arc((199,50,1141,230),0,180,'#321811',4)
        dashed(d,131,start-37,1369,s.accent)
    s.paint=paint
    for t in s.paras:
        if t.startswith('「') and len(t)<65:s.text(t,face=KAI,ink=s.accent,pad=43,indent=False)
        else:s.text(t)

RESOURCES=(('物理学','physics_research'),('社会学','society_research'),('工程学','engineering_research'),
           ('食物','food'),('凝聚力','unity'),('能量币','energy'),('合金','alloys'),('影响力','influence'),('矿物','minerals'))

def sciences(s):
    def draw(d,x,y):
        for j,(name,key) in enumerate(RESOURCES[:3]):
            a=x+j*420
            d.rounded_rectangle((a,y,a+393,y+82),8,'#14383e',outline='#347779',width=2)
            insignia(d,'stellaris_'+key+'.png',a+98,y+41,53,53)
            label(d,a+148,y+41,name+'研究',34,s.ink,SANS)
    s.lines.append(Line(124,draw,True))

def effect(s,t):
    keys=[key for name,key in RESOURCES if name in t]
    if not keys:
        band(s,t,ink='#bdeda2',fill='#113039',gap=25)
        return
    line=len(s.lines)
    band(s,t,ink='#bdeda2',fill='#113039',gap=25,lead_w=62*len(keys))
    original=s.lines[line].draw
    def draw(d,x,y):
        original(d,x,y)
        for j,key in enumerate(keys):
            insignia(d,'stellaris_'+key+'.png',x+48+62*j,y+34,48,48)
    s.lines[line].draw=draw

@design(95)
def neon(s):
    s.palette('#111124','#e3edf8','#56f9ee')
    s.area(123,1377,38,61,SANS)
    s.title_y=302
    s.title_align='left'
    s.indent=False
    def paint(d,h,start,pg):
        for x,c in [(46,'#ff497e'),(1454,s.accent)]:
            for y in range(120,h-94,260):
                d.line([(x,y),(x,y+97),(x+18,y+115),(x+18,y+195)],c,3)
        if pg:return
        sky(d,(0,0,1499,257),('#250939','#e24e75'))
        r=Random(72)
        for x in range(0,1500,56):
            y=r.randint(25,190)
            d.rectangle((x,y,x+56,257),r.choice(['#241632','#102742','#0d0e25']))
            for v in range(y+12,250,15):
                if r.random()<.54:d.line((x+10,v,x+43,v),r.choice([s.accent,'#d23e99']),3)
        for j in range(16):
            x=r.randint(0,1180)
            d.rectangle((x,250+j*2,x+220,252+j*2),r.choice([s.paper,'#fa356b',s.accent]))
        d.line((122,start-36,1378,start-36),s.accent,3)
    s.paint=paint
    terminal=False
    for t in s.paras:
        if section(t):s.head(t.strip('【】'));terminal=True
        elif t.startswith('用户选择'):button(s,t,True)
        elif terminal and len(t)<65:band(s,t,ink=s.accent,bar='#ff497e',gap=3)
        else:s.text(t)

@design(96)
def contract(s):
    s.palette('#e9ebed','#18212a','#ab1224')
    s.area(125,1375,39,62,SANS)
    s.title_align='left'
    s.title_y=233
    s.indent=False
    s.heading='band'
    def paint(d,h,start,pg):
        d.rectangle((0,0,49,h),'#151c25')
        if pg:return
        d.rectangle((0,0,1500,174),'#151c25')
        for j,t in enumerate(('BRIEFING','OBJECTIVES','INTEL','CHALLENGES')):
            x=120+j*319
            if not j:d.rectangle((x,65,x+300,147),s.accent)
            label(d,x+150,106,t,37,'#ffffff',MONO,'mm')
        d.rectangle((0,174,1500,190),s.accent)
    s.paint=paint
    def fields(t,j):
        if j<3 and len(t)<60:band(s,t,fill='#d1d6dc',gap=3)
        elif t.startswith('「') or t.startswith('任务：'):band(s,t,fill='#ffffff',bar=s.accent,face=HEI,gap=9)
        else:return False
        return True
    flow(s,fields)

@design(97)
def twist(s):
    s.palette('#eee9df','#201f22','#893832')
    s.area(126,1374,37,62,BOOK,2)
    s.title_size=81
    s.title_align='left'
    s.title_y=352
    s.title_face=BOOK
    def paint(d,h,start,pg):
        if pg:return
        d.rectangle((0,0,1500,300),s.ink)
        for k in range(9):
            x=838+k*65
            d.polygon([(x,0),(x+143,0),(x-28,300),(x-178,300)],mix('#74181a','#eea382',k/10))
        label(d,126,126,'悬 疑 手 记',66,s.paper,BOOK)
        label(d,131,222,'M Y S T E R Y      /      FICTION',25,s.paper,MONO)
        d.line((126,start-31,1374,start-31),s.accent,5)
    s.paint=paint
    flow(s)

@design(98)
def status(s):
    s.palette('#191927','#eeeefa','#c2b9fc')
    s.area(146,1354,42,71,KAI)
    s.title_face=HAND
    s.title_align='left'
    s.title_y=428
    s.title_size=72
    s.indent=False
    def paint(d,h,start,pg):
        d.line((81,60,81,h-87),'#6b618a',2)
        if pg:return
        sky(d,(0,0,1499,286),('#0d0d20','#74639e'))
        d.ellipse((1115,32,1323,240),'#fff4d7')
        d.ellipse((1081,14,1289,222),'#332c50')
        for x in range(54,780,19):
            hh=12+int(42*abs(math.sin(x/47)*math.sin(x/128)))
            d.line((x,160-hh,x,160+hh),'#ebdeff',7)
        label(d,144,357,'我的空间  /  动态',36,s.accent,HEI)
        label(d,1350,357,'访客    ·    留言板    ·    更多',29,s.accent,SANS,'rm')
        d.line((146,399,1354,399),'#685974',2)
    s.paint=paint
    for j,t in enumerate(s.paras):
        if t.startswith(('「','群友回复')):band(s,t,bar=s.accent,face=KAI,size=42)
        elif len(t)<26:s.text(t,face=HAND,ink=s.accent,size=53)
        else:s.text(t)

@design(99)
def charter(s):
    s.palette('#f3e5bf','#362a22','#7e4221')
    s.area(137,1363,40,65,BOOK)
    s.title_face='SIMLI.TTF'
    s.title_y=340
    s.heading='bar'
    def paint(d,h,start,pg):
        for x in (53,1447):
            d.line((x,0,x,h),s.accent,7)
            d.line((x+14,0,x+14,h),s.accent,2)
        if pg:return
        sky(d,(0,0,1499,283),('#101727','#234454'))
        for points in [[(0,228),(173,73),(264,180),(397,109),(574,210)],[(949,112),(1050,182),(1231,68),(1348,218),(1500,132)]]:
            d.line(points,'#dabb80',3)
            for x,y in points:star(d,x,y,18,'#fce3a2')
        mark(s,d,750,142,362,193,'#f5d490')
    s.paint=paint
    def ledger(t,j):
        if j<2 and len(t)<56:s.text(t,face=KAI,indent=False,align='center',ink=s.accent)
        elif re.match('^.{2,7}：',t):band(s,t,bar=s.accent,gap=4)
        else:return False
        return True
    flow(s,ledger)

@design(100)
def encounter(s):
    s.palette('#fbf6e5','#30362e','#3a6258')
    s.area(132,1368,39,62,KAI)
    s.indent=False
    s.title_face=HAND
    s.title_y=336
    s.title_size=83
    def paint(d,h,start,pg):
        if not pg:
            d.ellipse((239,31,379,171),'#d68261')
            hills(d,301,['#d5d9c9','#a3b6ac','#67847e','#304e4d'],high=258)
            insignia(d,'guigu.png',1062,119,630,360)
            for x in range(470,714,57):d.arc((x,65+x%39,x+40,92+x%39),198,338,'#3f4537',3)
        for x in (59,1441):
            d.line((x,0,x,h),s.accent,3)
            for y in range(315,h-20,400):
                ring(d,x,y,32,4,s.accent)
                ring(d,x,y,19,4,s.accent)
    s.paint=paint
    for t in s.paras:
        if t.startswith(('【已选择','【后天气运')):band(s,t,fill='#86402d',ink=s.paper,face=KAI,keep=True)
        elif t.startswith('【'):band(s,t,fill=s.accent,ink=s.paper,face=KAI,size=42,keep=True)
        elif re.match('^[一二三四五六七八九十]+、',t):band(s,t,face=KAI,size=39,align='center',gap=0,keep=True)
        elif t.startswith('（'):s.text(t,align='center',size=33,ink=s.accent,step=56)
        elif re.match('^.{1,8}：',t):band(s,t,face=KAI,gap=5)
        else:s.text(t)

@design(101)
def cultivation(s):
    s.palette('#f6f2df','#313e39','#8a4635')
    s.area(181,1319,42,71,KAI)
    s.title_face='SIMLI.TTF'
    s.title_size=84
    s.title_y=145
    s.tail=400
    def paint(d,h,start,pg):
        for x in (65,82,1418,1435):d.line((x,66,x,h-80),'#697a72',4)
        hills(d,h-153,['#e2dfcb','#c1ccbc','#879e8e','#5b766b'],high=306)
        if pg:return
        d.rectangle((1231,93,1314,262),outline=s.accent,width=4)
        for j,c in enumerate('仙錄'):label(d,1273,136+j*77,c,54,s.accent,'SIMLI.TTF','mm')
        d.line((128,start-27,1372,start-27),'#859687',2)
    s.paint=paint
    flow(s)

@design(102)
def ascendant(s):
    s.palette('#171426','#f6ebd9','#ffb568')
    s.area(121,1379,41,69,SANS)
    s.title_face=HAND
    s.title_size=90
    s.title_y=365
    def paint(d,h,start,pg):
        if pg:return
        sky(d,(0,0,1499,322),('#351224','#ff813f'))
        for j in range(14):
            x=280+j*61
            d.polygon([(x,0),(x+31,0),(750,318)],'#ffaf53')
        hills(d,326,['#642037','#42182c',s.paper],high=176)
        d.polygon([(750,293),(724,98),(750,17),(776,98)],'#fffdd1')
        d.line((676,237,824,237),'#fee6a7',12)
        d.line((120,start-27,1380,start-27),s.accent,3)
    s.paint=paint
    for j,t in enumerate(s.paras):
        if t.startswith('「') or len(t)<51:band(s,t,ink=s.accent,face=HEI,bar=s.accent,size=41)
        else:s.text(t)

@design(103)
def occult(s):
    s.palette('#ebdbbc','#33263b','#713e43')
    s.area(141,1359,37,61,BOOK)
    s.title_y=345
    s.title_face=BOOK
    s.heading='band'
    s.maxh=4620
    def paint(d,h,start,pg):
        for x in (52,1448):
            d.line((x,0,x,h),'#412a39',48)
            for y in range(70,h,159):
                circle(d,x,y,17,'#dbaf6d')
                star(d,x,y,13,'#dbaf6d')
        if pg:return
        for r in (113,130,148):circle(d,750,171,r,s.accent,3)
        d.ellipse((642,63,858,279),'#30243e')
        insignia(d,'fool.png',750,171,217,217)
        for j in range(12):
            a=math.pi*j/6
            label(d,750+130*math.sin(a),171-130*math.cos(a),str(j or 12),18,s.accent,MONO,'mm')
        for x in (374,1126):
            d.line((x-177,171,x+177,171),s.accent,3)
            ring(d,x,171,57,4,s.accent)
            circle(d,x,171,31,s.accent)
    s.paint=paint
    def field(t,j):
        if re.match('^.{1,8}：',t):band(s,t,face='simfang.ttf',bar=s.accent,gap=5);return True
    flow(s,field)

@design(104)
def routes(s):
    s.palette('#101b28','#f2f0de','#f6c361')
    s.area(138,1382,36,55,SANS)
    s.title_align='left'
    s.title_y=218
    s.gap=12
    s.maxh=4970
    s.indent=False
    def paint(d,h,start,pg):
        d.line((79,70,79,h-74),'#53626c',2)
        if pg:return
        label(d,139,112,'TEXT   /   ADVENTURE',37,s.accent,MONO)
        for y in [66,168]:
            d.line([(654,116),(785,116),(839,y),(1150,y),(1205,116),(1378,116)],s.accent,4)
            for x in (839,1001,1150):
                d.ellipse((x-12,y-12,x+12,y+12),s.accent)
        for x in (654,1378):ring(d,x,116,24,4,s.accent,0,4)
    s.paint=paint
    for t in s.paras:
        if re.match(r'^\d+[｜|]',t):
            first=len(s.lines)
            band(s,t,fill=s.accent,ink=s.paper,face=HEI,step=70,keep=True)
            def node(d,x,y,orig=s.lines[first].draw):
                orig(d,x,y)
                ring(d,79,y+35,20,4,s.accent,0,6)
            s.lines[first].draw=node
        elif re.match(r'^[A-Z][．.、]',t):band(s,t,bar='#7abce7',fill='#1d3043',step=58,gap=7)
        elif t.startswith('【结局'):band(s,t,bar='#88e2b1',fill='#143b38',ink='#b7fbd3',step=66)
        elif section(t):s.head(t.strip('【】'))
        elif '｜' in t or t.startswith(('物品','规则','路线','获得线索')):band(s,t,ink=s.accent,step=56,fill='#202935')
        else:s.text(t)

@design(105)
def storyteller(s):
    s.palette('#f9e9c8','#422318','#892a20')
    s.area(153,1347,40,67,KAI)
    s.title_y=287
    s.title_size=81
    s.title_face='SIMLI.TTF'
    def paint(d,h,start,pg):
        for x in (50,1450):
            d.rectangle((x-25,0,x+25,h),s.accent)
            for y in range(63,h,85):ring(d,x,y,20,4,'#e6b565')
        if pg:return
        for x in range(75,1425,150):
            d.pieslice((x,-69,x+150,83),0,180,s.accent,outline='#c29356',width=5)
        for x in (208,1292):
            d.line((x,33,x,249),'#bc822d',6)
            d.ellipse((x-59,78,x+59,215),s.accent,outline='#dcb367',width=6)
            for w in (22,41):d.ellipse((x-w,78,x+w,215),outline='#e0b65f',width=3)
        label(d,750,142,'茶  楼  说  书',49,s.accent,KAI,'mm')
        d.polygon([(592,221),(620,196),(882,196),(911,221)],'#ad5c2d')
        d.rectangle((592,221,911,254),'#592418')
        d.line((144,start-22,1356,start-22),s.accent,3)
    s.paint=paint
    for t in s.paras:
        if t.startswith(('欲知','且听','啪！','【')):band(s,t,align='center',face=KAI,ink=s.paper,fill=s.accent,size=46)
        else:s.text(t,ink=s.accent if t.startswith(('列位','诸位')) else s.ink)

@design(106)
def deadpan(s):
    s.palette('#18191c','#eeeae2','#ff604b')
    s.area(152,1348,47,83,SANS)
    s.title_y=322
    s.title_size=102
    s.title_align='left'
    s.indent=False
    s.gap=51
    s.after=80
    def paint(d,h,start,pg):
        if pg:return
        d.rectangle((151,108,308,265),s.accent)
        for x in (203,254):d.rectangle((x,148,x+8,173),s.paper)
        d.line((193,217,265,217),s.paper,9)
        label(d,1348,189,'DARK   COMEDY',38,s.accent,MONO,'rm')
        d.line((151,start-43,1348,start-43),'#7a7772',2)
    s.paint=paint
    for t in s.paras[:-1]:s.text(t)
    if s.paras:band(s,s.paras[-1],fill='#261f20',ink=s.accent,face=HEI,size=51,step=99,bar=s.accent)

@design(107)
def swords(s):
    s.palette('#f4f2e9','#212d30','#962e22')
    s.area(141,1359,42,72,KAI)
    s.title_face=HAND
    s.title_size=90
    s.title_y=347
    def paint(d,h,start,pg):
        if pg:return
        d.ellipse((998,39,1200,241),'#b14430')
        hills(d,321,['#d5dad4','#9daba6','#536463','#222f32'],high=267)
        d.polygon([(447,182),(1342,157),(1259,186),(447,201)],'#e5e9e3',outline=s.ink,width=3)
        d.line((167,201,450,191),s.ink,27)
        for x in range(194,434,24):d.line((x,186,x+13,211),'#bd9b60',4)
        d.line((442,132,451,245),'#9a7744',16)
        d.line([(172,201),(109,237),(47,233)],s.accent,10)
        for x in (141,1359):ring(d,x,start-24,12,4,s.accent)
        d.line((152,start-24,1348,start-24),s.accent,3)
    s.paint=paint
    flow(s)

@design(108)
def system_panel(s):
    s.palette('#08152e','#e7f2ff','#55dafa')
    s.area(113,1387,36,55,SANS)
    s.gap=14
    s.title_y=162
    s.title_align='left'
    s.maxh=5260
    def paint(d,h,start,pg):
        for x in (56,1444):d.line((x,43,x,h-38),'#236396',3)
        if pg:return
        label(d,114,94,'SYSTEM   /   QUEST LOG',34,s.accent,MONO)
        for x in range(1040,1370,42):d.polygon([(x,111),(x+18,75),(x+47,75),(x+29,111)],s.accent)
    s.paint=paint
    for t in s.paras:
        if t.startswith('【'):band(s,t,fill='#154576',bar=s.accent,ink=s.accent,face=HEI,keep=True,gap=5)
        elif re.match('^.{1,9}：',t):
            ink='#ffda7c' if '奖励' in t else '#ff9391' if '惩罚' in t else s.ink
            band(s,t,ink=ink,fill='#102849',gap=4)
            m=re.search(r'(?:进度|本轮)：?(\d+)/(\d+)',t)
            if m and int(m[2]):bar(s,100*int(m[1])/int(m[2]))
        else:s.text(t)

@design(109)
def focus(s):
    s.palette('#262e2e','#efe9d4','#e4c47f')
    s.area(136,1364,36,55,SANS)
    s.title_y=245
    s.gap=10
    def paint(d,h,start,pg):
        for x in (55,1445):
            d.rectangle((x-14,0,x+14,h),'#424c48')
            for y in range(47,h,215):circle(d,x,y,8,'#929081',3)
        if pg:return
        insignia(d,'game109.png',750,117,470,261)
        for x in (306,1194):
            d.line((x-179,116,x+179,116),'#9f9576',4)
            for a in (x-90,x+90):star(d,a,116,32,s.accent)
    s.paint=paint
    news=False
    for t in s.paras:
        if t.startswith('【'):
            news=t.startswith('【世界新闻')
            band(s,t,fill='#dcd2b6' if news else '#4c5646',ink=s.paper if news else s.accent,face=HEI,step=72,keep=True,align='center')
        elif news:band(s,t,fill='#ebe2ce',ink='#302f29',face=SONG,gap=1,indent=True)
        elif t.startswith('选项'):button(s,t)
        elif t.startswith(('国策：','前置国策：','完成时间：')):
            j=len(s.lines)
            band(s,t,fill='#343f3b',ink=s.accent,pad=77,gap=0,keep=True)
            def branch(d,x,y,orig=s.lines[j].draw):
                orig(d,x,y)
                d.line((x+38,y,x+38,y+55),s.accent,3)
                ring(d,x+38,y+27,15,4,s.accent)
            s.lines[j].draw=branch
        elif re.match('^.{1,9}：',t) or '＋' in t or t.startswith('解锁'):
            band(s,t,ink='#bddea9' if '＋' in t else s.ink,bar='#82907a',gap=6)
        else:s.text(t)

@design(110)
def market(s):
    from .editions import cellrow
    s.palette('#f1e7d0','#292c28','#24594e')
    s.area(135,1365,37,59,BOOK)
    s.gap=16
    s.title_y=291
    s.title_face=BOOK
    def paint(d,h,start,pg):
        for x in (51,1449):
            d.line((x,0,x,h),s.accent,50)
            d.line((x,0,x,h),'#c4a268',3)
        if pg:return
        insignia(d,'game110.png',750,146,622,306)
        for x in (279,1221):
            for y in (144,156):d.line((x-140,y,x+140,y),'#937046',3)
            ring(d,x,150,33,4,s.accent,0,6)
    s.paint=paint
    row=0
    for t in s.paras:
        if '｜' in t and not t.startswith('【'):
            cellrow(s,t.split('｜'),row==0,row%2)
            row+=1
            continue
        row=0
        if t.startswith('【'):band(s,t,fill=s.accent,ink=s.paper,face=BOOK,align='center',keep=True,step=71)
        elif re.match('^[A-Z][．.、]',t):button(s,t)
        elif re.match('^.{1,10}：',t):
            band(s,t,bar='#937046',gap=5)
            m=re.search(r'进度：(\d+)/(\d+)',t)
            if m and int(m[2]):bar(s,int(m[1])*100/int(m[2]))
        else:s.text(t)

@design(111)
def dynasty(s):
    s.palette('#e7d7b6','#372922','#653243')
    s.area(163,1337,38,61,BOOK)
    s.gap=14
    s.title_y=321
    s.title_face='SIMLI.TTF'
    s.title_size=75
    def paint(d,h,start,pg):
        for x in (61,1439):
            d.rectangle((x-35,0,x+35,h),'#352630')
            for y in range(50,h,131):
                ring(d,x,y,27,4,'#ba975a')
                star(d,x,y,12,'#ba975a')
        if pg:return
        insignia(d,'game111.png',750,160,511,296)
        for x in (262,1238):
            d.polygon([(x-75,80),(x+75,80),(x+63,198),(x,249),(x-63,198)],s.accent,outline='#b8924a',width=7)
            star(d,x,151,47,'#e1c687')
    s.paint=paint
    block=''
    for t in s.paras:
        if t.startswith('【'):
            block=t.split('】')[0][1:]
            band(s,t,fill=s.accent,ink=s.paper,align='center',keep=True,face=BOOK,step=72)
        elif re.match('^[A-Z][．.、]',t):band(s,t,fill='#304953',ink='#fff2d6',face=KAI,size=42,keep=True)
        elif block in ('人物','事件结果') or t.startswith(('地点：','已选择')):
            band(s,t,bar='#986638',gap=7)
        elif block.endswith('选项'):s.text(t,ink=s.accent,size=35,indent=False)
        else:s.text(t)

@design(112)
def forum(s):
    s.palette('#fff9f7','#26273b','#914065')
    s.area(122,1378,37,60,SANS)
    s.title_y=210
    s.title_align='left'
    s.gap=16
    s.indent=False
    def paint(d,h,start,pg):
        if pg:return
        d.rectangle((0,0,1500,154),'#302840')
        label(d,122,77,'连载追更   /   讨论版',44,'#fff6f1',HEI)
        for i,c in enumerate(('#f39ca6','#9fc6ff','#f6d991')):
            x=1110+i*94
            d.rounded_rectangle((x,45,x+77,98),16,c)
            d.polygon([(x+20,94),(x+20,114),(x+45,94)],c)
            for dx in (21,39,57):d.ellipse((x+dx-4,69,x+dx+4,77),'#302840')
        d.line((122,start-24,1378,start-24),'#dfc4ce',3)
    s.paint=paint
    j=0
    for t in s.paras:
        if t.startswith('【') or t.startswith('## '):
            band(s,t.strip('【】').removeprefix('## '),fill='#473855',ink=s.paper,face=HEI,keep=True,step=75)
        elif re.match(r'^\d{1,2}[:：]\d\d',t):
            band(s,t,fill=('#edf1fc','#faeaf0')[j%2],gap=8,step=62,bar=('#6385bb','#c26687')[j%2])
            j+=1
        elif t.startswith(('角色：','《','下一话')):band(s,t,ink=s.accent,gap=6)
        else:s.text(t)
