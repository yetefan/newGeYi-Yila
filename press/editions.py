"""Original print designs for the additional editions."""
import math
import re
from PIL import Image, ImageDraw, ImageOps
from .layout import columns, vertical, font, wrap

def stone(title,body,number,date):
    ivory,bronze = '#f1ead8','#c6ab7a'
    title_rows=list(wrap(title,font(82,'SIMLI.TTF'),1450))
    head=208+len(title_rows)*104
    text=re.sub(r'(?m)^## +','',body)
    seq=[]
    verse=False
    for line in text.splitlines():
        if line.startswith('铭曰'):
            verse=True
        for col in columns(line,19):
            seq.append((verse,col))
    count=math.ceil(len(seq)/22)
    step=math.ceil(len(seq)/max(count,1))
    for page in range(count):
        block=seq[page*step:(page+1)*step]
        w,h=1800,head+1390
        base=Image.effect_noise((w,h),13)
        im=ImageOps.colorize(base,'#080909','#464742')
        d=ImageDraw.Draw(im)
        for k,r in [(36,5),(48,1),(102,2),(112,1)]:
            d.rectangle((k,k,w-k,h-k),outline=bronze,width=r)
        for x,y in [(74,74),(w-74,74),(74,h-74),(w-74,h-74)]:
            for i in range(8):
                a=i*math.pi/4
                pts=[(x+rr*math.cos(a+b),y+rr*math.sin(a+b)) for rr,b in
                     ((7,0),(26,.30),(46,0),(26,-.30),(7,0))]
                d.line(pts,bronze,3)
            d.ellipse((x-8,y-8,x+8,y+8),fill=bronze)
        for j,t in enumerate(title_rows):
            d.text((900,195+j*104),t,ivory,font(82,'SIMLI.TTF'),anchor='mm')
        d.line((160,head-43,1640,head-43),bronze,3)
        for x in range(820,985,40):
            d.polygon([(x-14,head-43),(x,head-55),(x+14,head-43),(x,head-31)],bronze)
        gap=min(102,1490/max(len(block),1))
        for i,(verse,col) in enumerate(block):
            x=round(w/2+((len(block)-1)/2-i)*gap)
            y=head+18
            if verse:
                d.polygon([(x,y),(x-7,y+8),(x,y+16),(x+7,y+8)],bronze)
                y+=41
            vertical(im,x,y,col,54,60,ivory if not verse else '#e6c997')
        d.line((163, h-195,1637,h-195),bronze,2)
        d.text((900,h-153),f'金 石 錄    ·    第 {number:03} 號     /     {page+1} 之 {count}',bronze,font(33,'simfang.ttf'),anchor='mm')
        yield im


def edition(title,body,index,number,date):
    if index==5:
        return stone(title,body,number,date)
    return pages(title,body,index,number,date)


from pathlib import Path
from .catalog import ROWS
from dataclasses import dataclass
from random import Random

SONG='simsun.ttc'
KAI='simkai.ttf'
HAND='STXINGKA.TTF'
HEI='msyhbd.ttc'
SANS='msyh.ttc'
BOOK='STZHONGS.TTF'
MONO='consola.ttf'
W=1500
DESIGNS={}
def design(index):
    def register(func):
        DESIGNS[index]=func
        return func
    return register

@dataclass
class Line:
    height:int
    draw:object
    keep:bool=False

def label(d,x,y,s,size=36,color='#212124',face=SONG,anchor='lm',width=None):
    f=font(size,face)
    if width and f.getlength(s)>width:
        f=font(max(18,int(size*width/f.getlength(s))-1),face)
    d.text((x,y),s,color,font=f,anchor=anchor)

def mix(a,b,t):
    from PIL import ImageColor
    return tuple(round(x+(y-x)*t) for x,y in zip(ImageColor.getrgb(a),ImageColor.getrgb(b)))

def hills(d,y,colors,seed=5,high=160):
    r=Random(seed)
    for k,color in enumerate(colors):
        pts=[(0,y)]
        level=high*(1-k/len(colors))
        for x in range(0,W+10,8):
            a=0.58+.28*math.sin(x/131+2*k)+.1*math.cos(x/37+k)+.04*r.random()
            pts.append((x,y-round(level*a)))
        d.polygon(pts+[(W,y)],color)

def star(d,x,y,r,color,n=4):
    pts=[]
    for i in range(2*n):
        a=i*math.pi/n-math.pi/2
        b=r if i%2==0 else r*.31
        pts.append((x+b*math.cos(a),y+b*math.sin(a)))
    d.polygon(pts,color)

def foliage(d,x,y,size,ink,flowers=False):
    rng=Random(87)
    def branch(a,b,angle,length,level):
        u,v=a+length*math.cos(angle),b+length*math.sin(angle)
        d.line((a,b,u,v),ink,level*2+1)
        if level:
            for delta in (-.41,.32):
                branch(u,v,angle+delta+rng.uniform(-.24,.24),length*.75,level-1)
        elif flowers:
            for k in range(5):
                m,n=u+10*math.cos(k*1.257),v+10*math.sin(k*1.257)
                d.ellipse((m-8,n-8,m+8,n+8),'#ae4741')
            d.ellipse((u-5,v-5,u+5,v+5),'#dca95e')
        else:
            d.ellipse((u-5,v-15,u+5,v+15),ink)
    branch(x,y,-1.23,size,4)

def header(d,t,y,left,right,size,ink,face=BOOK,align='center'):
    for row in wrap(t,font(size,face),right-left-8):
        label(d,(left+right)//2 if align=='center' else left,y+size*.64,row,size,ink,face,'mm' if align=='center' else 'lm')
        y+=int(size*1.35)
    return y

def dashed(d,x,y,end,c,step=22):
    for a in range(x,end,step):
        d.line((a,y,min(end,a+step*.55),y),c,2)

class Sheet:
    def __init__(self,title,body,index,number,date):
        self.title,self.i,self.number,self.date=title,index,number,date
        self.name=ROWS[index-1][2]
        self.raw=body
        self.paras=[p.strip() for p in body.splitlines() if p.strip()]
        self.paper,self.ink,self.accent='#fffdf6','#232528','#9a3828'
        self.left,self.right,self.size,self.face=104,1396,40,SONG
        self.step,self.gap,self.maxh=65,22,4160
        self.lines=[]
        self.title_y,self.title_size,self.title_face=158,68,BOOK
        self.title_align='center'
        self.after=64
        self.columns=1
        self.indent=True
        self.mast=self.name
        self.paint=None
        self.edge=None
        self.rule=None
        self.heading='bar'
        self.section=0
        self.tail=120

    def palette(self,paper,ink,accent):
        self.paper,self.ink,self.accent=paper,ink,accent

    def area(self,left,right,size=40,step=65,face=SONG,columns=1):
        self.left,self.right,self.size,self.step,self.face,self.columns=left,right,size,step,face,columns

    @property
    def width(self):
        return (self.right-self.left-64*(self.columns-1))//self.columns

    def text(self,s,*,size=None,face=None,ink=None,indent=None,align='left',pad=0,
             step=None,fill=None,bar=None,lead='',lead_w=0,gap=None,keep=False):
        s=s.removeprefix('## ')
        size,face=size or self.size,face or self.face
        step=step or max(self.step,int(size*1.4))
        gap=self.gap if gap is None else gap
        if indent if indent is not None else self.indent:
            s='　　'+s
        width=self.width-pad*2-lead_w
        rows=list(wrap(s,font(size,face),width-6))
        for j,row in enumerate(rows):
            def draw(d,x,y,r=row,first=j==0):
                if fill:
                    d.rectangle((x,y,x+self.width,y+step),fill)
                if bar:
                    d.rectangle((x,y,x+7,y+step),bar)
                mid=y+step//2
                if lead and first:
                    label(d,x+pad,mid,lead,min(size,34),self.accent,HEI,width=lead_w-12)
                origin=x+pad+lead_w
                if align=='center':
                    origin+=width//2
                if align=='right':
                    origin+=width
                label(d,origin,mid,r,size,ink or self.ink,face,{'left':'lm','center':'mm','right':'rm'}[align])
                if self.rule:
                    d.line((x,y+step-1,x+self.width,y+step-1),self.rule,1)
            self.lines.append(Line(step+(gap if j==len(rows)-1 else 0),draw,keep or j==len(rows)-2))

    def head(self,s):
        self.section+=1
        fmt=dict(size=self.size+4,face=HEI,ink=self.accent,indent=False,gap=20,keep=True)
        if self.heading=='band':
            fmt.update(fill=self.accent,ink=self.paper,pad=23,step=84)
        elif self.heading=='center':
            fmt.update(align='center',face=BOOK,step=94)
        elif self.heading=='index':
            fmt.update(lead=f'{self.section:02}',lead_w=87,step=90)
        elif self.heading=='soft':
            fmt.update(fill=mix(self.paper,self.accent,.11),pad=19,step=86)
        else:
            fmt.update(bar=self.accent,pad=23,step=74)
        self.text(s,**fmt)

    def layout(self):
        probe=ImageDraw.Draw(Image.new('RGB',(1,1)))
        start=header(probe,self.title,self.title_y,self.left,self.right,self.title_size,self.ink,self.title_face,self.title_align)+self.after
        if start>self.maxh-600:
            raise ValueError('title too long')
        n=0
        rows=self.lines
        total=sum(v.height for v in rows)
        while n<len(rows):
            page_start=start if not n else 175
            capacity=self.maxh-page_start-self.tail
            pages_left=max(1,math.ceil(total/(capacity*self.columns)))
            target=min(capacity,math.ceil(total/(pages_left*self.columns))+self.step)
            cols=[]
            for col in range(self.columns):
                i,y=n,0
                while n<len(rows):
                    h=rows[n].height
                    if rows[n].keep and n+1<len(rows):
                        h+=rows[n+1].height
                    if y and y+h>target and (pages_left>1 or col<self.columns-1 or y+h>capacity):
                        break
                    if rows[n].height>capacity:
                        raise ValueError('oversized line')
                    y+=rows[n].height
                    n+=1
                total-=y
                cols.append((rows[i:n],y))
            yield page_start,cols

    def output(self):
        pages=list(self.layout())
        for pg,(start,cols) in enumerate(pages):
            h=max(start+max(y for _,y in cols)+self.tail,840)
            im=Image.new('RGB',(W,h),self.paper)
            d=ImageDraw.Draw(im)
            ink=self.accent
            if self.paint:
                self.paint(d,h,start,pg)
            else:
                d.line((self.left,107,self.right,107),ink,3)
                label(d,self.left,66,self.mast,34,ink,HEI)
                label(d,self.right,66,self.date,29,ink,MONO,'rm')
            if not pg:
                header(d,self.title,self.title_y,self.left,self.right,self.title_size,self.ink,self.title_face,self.title_align)
            else:
                label(d,self.left,114,self.title,33,self.ink,BOOK,width=self.right-self.left-140)
            for k,(rows,_) in enumerate(cols):
                x=self.left+k*(self.width+64)
                y=start
                if k:
                    d.line((x-32,start,x-32,h-self.tail),mix(self.paper,self.ink,.25),2)
                for line in rows:
                    line.draw(d,x,y)
                    y+=line.height
            if self.edge:
                self.edge(d,h,pg,len(pages))
            else:
                label(d,self.right,h-57,f'№ {self.number:04}     /     {pg+1:02} · {len(pages):02}',28,ink,SONG,'rm')
            yield im

def pages(title,body,index,number,date):
    sheet=Sheet(title,body,index,number,date)
    if index>=70:
        from .new_editions import typeset
        typeset(sheet)
    else:
        DESIGNS[index](sheet)
    return sheet.output()

def ribbon(s,tag,eng):
    def paint(d,h,start,pg):
        if pg:
            return
        d.rectangle((0,0,W,100),s.accent)
        label(d,s.left,50,tag,38,s.paper,HEI)
        label(d,s.right,50,eng,31,s.paper,MONO,'rm')
    s.paint=paint

@design(6)
def poems(s):
    s.palette('#f6f1df','#292c27','#9b3529')
    s.area(265,1235,49,78,KAI)
    s.title_face='SIMLI.TTF'
    s.title_size=90
    s.title_y=110
    s.gap=2
    s.tail=260
    def paint(d,h,start,pg):
        d.rectangle((50,48,W-50,h-50),outline='#a29472',width=3)
        d.ellipse((1150,210,1300,360),'#e7c5a6')
        hills(d,h-54,['#dfddc8','#bcbeaa','#909e8e'],high=226)
        foliage(d,80,h-82,173,'#585646',True)
        d.rectangle((91,130,158,285),outline=s.accent,width=4)
        for k,c in enumerate('詩鈔'):
            label(d,124,170+k*68,c,52,s.accent,KAI,'mm')
    s.paint=paint
    for p in s.paras:
        if p in ('【题记】','【落款】'):
            continue
        if p.startswith(('其','## ')) and len(p)<28:
            s.text(p.removeprefix('## '),face=BOOK,size=46,step=120,ink=s.accent,align='center',indent=False,keep=True)
        elif len(p)>24:
            s.text(p,size=36,step=61,face='simfang.ttf',gap=32)
        else:
            s.text(p,align='right' if p.startswith(('伊菈','岁在')) else 'center',indent=False)

@design(12)
def confession(s):
    s.palette('#f4ece2','#31282a','#853735')
    s.area(245,1320,42,73,BOOK)
    s.title_align='left'
    s.title_y=250
    s.gap=37
    def paint(d,h,start,pg):
        d.rectangle((0,0,113,h),s.accent)
        d.line((140,0,140,h),'#b89b8c',2)
        if not pg:
            label(d,222,144,'“',202,s.accent,'georgia.ttf')
            label(d,365,136,'自   白     /     CONFESSIONS',32,s.accent,SANS)
        d.line((s.left,start-34,s.left+180,start-34),s.accent,8)
    s.paint=paint
    for j,p in enumerate(s.paras):
        s.text(p,indent=False,ink=s.accent if not j else s.ink,face=KAI if not j else BOOK)

@design(13)
def letter(s):
    s.palette('#fff9ec','#183453','#a83d35')
    s.area(137,1363,48,82,KAI)
    s.title_face=HAND
    s.title_y=286
    s.rule='#d3cdbf'
    s.gap=0
    s.tail=175
    def paint(d,h,start,pg):
        for x in range(-50,W,95):
            for y in (0,h-24):
                d.polygon([(x,y+24),(x+18,y),(x+67,y),(x+49,y+24)],s.ink if x%190==45 else s.accent)
        if not pg:
            for j in range(6):
                d.rectangle((130+j*74,112,192+j*74,186),outline=s.accent,width=3)
            for j in range(3):
                d.arc((902,90+j*14,1230,190+j*14),180,352,'#847966',3)
            d.ellipse((1158,63,1342,247),outline='#847966',width=4)
            d.ellipse((1171,76,1329,234),outline='#847966',width=2)
            label(d,1250,130,'遠  信',33,'#847966',KAI,'mm')
            label(d,1250,175,s.date,22,'#847966',MONO,'mm')
    s.paint=paint
    for j,p in enumerate(s.paras):
        end=j>=len(s.paras)-3 and len(p)<24
        s.text(p,indent=bool(j) and not end,align='right' if end else 'left',face=HAND if end else KAI)

@design(14)
def theatre(s):
    s.palette('#fffaf1','#23212a','#7f2341')
    s.area(108,1392,39,62)
    s.gap=10
    s.heading='band'
    ribbon(s,'剧场本    /    舞台剧','STAGE   •   ACTS  &  SCENES')
    for p in s.paras:
        if p=='【人物表】' or re.match(r'^(?:第.{1,5}[幕场]|## )',p):
            s.head(p.strip('【】# '))
        elif p.startswith(('【','（')):
            s.text(p.strip('【】'),size=36,ink=s.accent,face=KAI,pad=95,indent=False,align='center')
        elif re.match(r'^[^：]{1,14}：',p):
            who,t=p.split('：',1)
            s.text(t,lead=who,lead_w=254,indent=False)
        else:
            s.text(p,indent=False)

@design(15)
def travel(s):
    s.palette('#fffaf0','#143b44','#b65724')
    s.area(151,1370,41,69)
    s.title_y=489
    s.title_align='left'
    s.heading='index'
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,421),'#d6e5df')
            d.ellipse((1087,54,1320,287),'#ee9a5c')
            hills(d,422,['#92b8b2','#528784','#27565e'],1,310)
            label(d,106,98,'山 海 之 间',56,s.ink,BOOK)
            label(d,109,172,'FIELD NOTES    /    '+s.date,29,s.ink,MONO)
        d.line((83,start,83,h-99),s.accent,3)
        for y in range(start+30,h-99,480):
            d.ellipse((71,y-12,95,y+12),s.paper,s.accent,4)
    s.paint=paint
    for p in s.paras:
        if p.startswith('## ') or re.match(r'^.{1,5}月.{1,5}日',p) and len(p)<32:
            s.head(p.removeprefix('## '))
        else:
            s.text(p)


@design(16)
def diary(s):
    s.palette('#fbf5dc','#4d3b31','#a55037')
    s.area(187,1380,46,74,KAI)
    s.gap=0
    s.title_face=HAND
    s.title_align='left'
    s.rule='#d3c4ac'
    def paint(d,h,start,pg):
        d.rectangle((0,0,85,h),'#8f5d42')
        d.line((160,0,160,h),'#dc9994',3)
        for y in range(90,h-20,129):
            d.ellipse((75,y-14,108,y+15),'#48352a')
            d.rounded_rectangle((7,y-9,97,y+5),7,'#c7ab78')
        if not pg:
            d.polygon([(1230,0),(1310,0),(1310,198),(1270,162),(1230,198)],s.accent)
            label(d,188,77,'DIARY   /   私人笔记',32,s.accent,BOOK)
    s.paint=paint
    for p in s.paras:
        if len(p)<36 and re.search(r'月.{1,5}日|星期|周[一二三四五六日]',p):
            s.text(p,indent=False,size=42,ink=s.accent,face=HAND,step=110,keep=True)
        else:
            s.text(p)

@design(17)
def freeverse(s):
    s.palette('#f1f3f5','#24344b','#46587b')
    s.area(213,1254,44,78,BOOK)
    s.indent=False
    s.title_y=257
    s.title_align='left'
    s.tail=280
    s.gap=0
    def paint(d,h,start,pg):
        d.rectangle((95,0,109,h),s.accent)
        if not pg:
            label(d,215,119,'P O É S I E      /      诗 页',29,s.accent,SANS)
        for k in range(6):
            d.arc((530+k*50,h-218+k*19,1712,h+131),174,348,mix('#91a4b9',s.paper,k/8),4)
        d.ellipse((1134,h-322,1215,h-241),'#d89779')
    s.paint=paint
    for line in s.raw.strip().splitlines():
        if line.strip():
            s.text(line.strip())
        elif s.lines:
            s.lines[-1].height+=52

@design(18)
def memoir(s):
    s.palette('#f4f0e9','#34312c','#715744')
    s.area(174,1326,45,79,BOOK)
    s.title_y=208
    s.gap=34
    def paint(d,h,start,pg):
        if not pg:
            label(d,750,92,'往  事    /    拾  遗',32,s.accent,SONG,'mm')
            d.line((177,92,523,92),s.accent,2)
            d.line((977,92,1323,92),s.accent,2)
            star(d,750,start-35,19,s.accent)
        d.line((176,h-86,1323,h-86),'#b2a292',2)
    s.paint=paint
    for j,p in enumerate(s.paras):
        s.text(p,indent=j>0)

@design(20)
def nun(s):
    s.palette('#f9fcff','#234974','#286098')
    s.area(163,1337,47,78,KAI)
    s.title_y=300
    s.title_face=HAND
    s.title_size=64
    s.rule='#b6d2e8'
    s.gap=0
    s.tail=160
    def paint(d,h,start,pg):
        for x in (0,W-60):
            d.rectangle((x,0,x+60,h),'#a4cbe4')
            for y in range(0,h,54):
                d.ellipse((x+15,y-14,x+45,y+16),s.paper)
        for x in (96,1404):
            d.line((x,0,x,h),'#6498bd',2)
        if not pg:
            for a in range(3):
                d.arc((650+a*11,48+a*11,850-a*11,248-a*11),180,360,'#679dc3',3)
                for x in (650+a*11,850-a*11):
                    d.line((x,148,x,221),'#679dc3',3)
            d.rectangle((740,105,760,229),'#b68942')
            d.rectangle((706,145,794,165),'#b68942')
            for sign in (-1,1):
                d.line((750+sign*142,193,750+sign*505,193),'#759ebd',3)
                for i in range(4):
                    star(d,750+sign*(205+i*75),150,19-i*3,'#b68942')
        d.line((370,h-90,1130,h-90),'#8eb6d1',2)
        for x in (334,1166):star(d,x,h-90,16,'#b68942')
    s.paint=paint
    for j,p in enumerate(s.paras):
        signature=p.startswith(('检讨人','歌伊','署名'))
        note=p.startswith('附记')
        s.text(p,indent=j>0 and not signature and not note,align='right' if signature else 'left',
               face=HAND if signature else KAI,ink=s.accent if signature else s.ink,size=42 if note else 47)

@design(21)
def school(s):
    s.palette('#fffef6','#303847','#b13d34')
    s.area(110,1390,46,78,KAI)
    child=str(Path(__file__).with_name('Xiaolai-Regular.ttf').absolute())
    s.title_face=child
    s.title_y=177
    s.maxh=3990
    def paint(d,h,start,pg):
        if not pg:
            label(d,110,89,'一年级  ·  作文练习',43,s.accent,KAI)
            label(d,1390,89,'姓名  __________    日期  __________',34,s.accent,KAI,'rm')
            d.line((110,132,1390,132),s.accent,3)
        d.rectangle((100,start-10,1400,h-s.tail+1),outline=s.accent,width=4)
    s.paint=paint
    from .school_text import units
    for p in s.paras:
        cells=[]
        offset=2

        def flush():
            def row(d,x,y,entries=tuple(cells)):
                rng=Random(y+sum(ord(t[0]) for _,_,t in entries))
                for i in range(20):
                    a=x+i*64
                    for k in range(4,64,9):
                        d.line((a+k,y+32,a+k+4,y+32),'#efd5c9',1)
                        d.line((a+32,y+k,a+32,y+k+4),'#efd5c9',1)
                    d.rectangle((a,y,a+64,y+65),outline='#c96859',width=2)
                for col,span,t in entries:
                    cx=x+64*col+32*span+rng.randint(-2,2)
                    cy=y+33+rng.randint(-2,2)
                    if len(t)>1:
                        # Keep a whole syllable in one cell. Size by glyph bounds,
                        # centring the ink including the tone above the vowel.
                        size=42 if span>1 else 40
                        face=font(size,child)
                        left,up,right,down=face.getbbox(t)
                        size=min(size,int(size*(64*span-6)/max(1,right-left)))
                        face=font(max(12,size),child)
                        left,up,right,down=face.getbbox(t)
                        d.text((cx-(left+right)//2,cy-(up+down)//2),t,font=face,fill=s.ink)
                    else:
                        label(d,cx,cy,t,rng.randint(46,52),s.ink,child,'mm',58)
            s.lines.append(Line(78,row))
            cells.clear()

        for token,count in units(p):
            for start in range(0,len(token),40):
                t=token[start:start+40]
                span=1 if count==1 else (len(t)+1)//2
                if offset+span>20:
                    if cells:
                        flush()
                    offset=0
                cells.append((offset,span,t))
                offset+=span
        if cells:
            flush()


def heading(t):
    return t.startswith('## ') or bool(re.fullmatch(
        r'【[^】]{1,34}】|[一二三四五六七八九十百]+、.{1,36}|第.{1,6}(?:章节|章|部分|节|条|卷|幕|篇|歌|编|项|场|课|案)(?:[　 ：、].{1,40})?',t))

def normal(s,p):
    if heading(p):
        s.head(p.removeprefix('## ').strip('【】'))
    elif p.startswith('——'):
        s.text(p,ink=s.accent,face=KAI,indent=False,align='center')
    else:
        s.text(p)

@design(22)
def diner(s):
    s.palette('#fffae7','#231617','#b02619')
    s.area(187,1313,43,70,'simhei.ttf')
    s.title_y=366
    s.title_face=HEI
    s.title_size=64
    s.tail=257
    def paint(d,h,start,pg):
        for x in range(0,W,61) if not pg else ():
            for j in range(2):
                k=61*j
                if (x//61+j)%2==0:
                    d.rectangle((x,k,x+60,k+60),s.accent)
                    d.rectangle((x,h-k-61,x+60,h-k-1),s.accent)
        if not pg:
            label(d,750,224,'6 7   餐 厅',93,s.accent,HEI,'mm')
            label(d,750,317,'KITCHEN COPY   /   NO REWARDS',32,s.ink,MONO,'mm')
        dashed(d,138,start-36,1362,s.ink)
        dashed(d,138,h-226,1362,s.ink)
        label(d,172,h-172,'堂食    ·    取餐号   '+str(s.number),35,s.ink,HEI)
        rng=Random(s.number)
        for x in range(938,1324,7):
            d.line((x,h-198,x,h-150),s.ink,rng.choice([1,3,5]))
    s.paint=paint
    s.edge=lambda *args:None
    for p in s.paras:
        if '领域展开' in p:
            s.text(p,ink=s.accent,face=HEI,indent=False)
        else:
            s.text(p)

@design(23)
def noir(s):
    s.palette('#17191c','#e7e1d7','#d78976')
    s.area(247,1330,42,76)
    s.title_y=378
    s.title_align='left'
    s.title_size=86
    def paint(d,h,start,pg):
        rng=Random(s.number)
        d.rectangle((101,0,124,h),'#642a29')
        if not pg:
            for i in range(145):
                x=rng.randrange(150,W)
                y=rng.randrange(0,320)
                d.line((x,y,x-30,y+55),'#464447',2)
            d.ellipse((1115,79,1323,287),'#aa483b')
            for x in range(167,1500,15):
                d.rectangle((x,rng.randrange(187,335),x+14,355),'#292d31')
        d.rectangle((240,h-90,372,h-80),s.accent)
    s.paint=paint
    for p in s.paras:
        s.text(p,indent=False,gap=32)

@design(24)
def dispatch(s):
    s.palette('#fffdf7','#312b27','#ad2e22')
    s.area(95,1405,36,60,SONG,2)
    s.title_face=HEI
    s.title_size=67
    s.title_y=196
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,128),s.accent)
            for x in range(952,1500,48):
                d.polygon([(x,0),(x+18,0),(x-85,128),(x-103,128)],'#bd4531')
            label(d,98,63,'一 线 纪 实    /    众志成城',52,s.paper,HEI)
        d.line((95,start-34,1405,start-34),s.accent,5)
        d.line((95,start-22,1405,start-22),s.accent,1)
    s.paint=paint
    for p in s.paras:
        if len(p)<26 and p[-1] not in '。！”':
            s.head(p.strip('# '))
        else:
            normal(s,p)

@design(27)
def advert(s):
    s.palette('#fff3df','#383028','#b2352c')
    s.area(132,1368,40,67,SANS)
    s.title_size=85
    s.title_face=HEI
    s.title_y=376
    s.indent=False
    s.heading='center'
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,308),'#f9c572')
            for x,col in ((673,s.accent),(825,'#ba592d')):
                d.ellipse((x-114,43,x+114,271),outline=col,width=27)
            for x,y in [(442,86),(1046,218),(1100,132),(381,192)]:
                star(d,x,y,32,s.paper)
        d.rectangle((0,h-31,W,h),s.accent)
    s.paint=paint
    for p in s.paras:
        if p=='【宣传标语】':continue
        if re.match(r'\d+[｜|]',p):
            s.text(p,face=HEI,ink=s.paper,fill=s.accent,pad=30,step=94,keep=True)
        elif p.startswith('——') or len(p)<23 and not heading(p):
            s.text(p,align='center',face=HEI,ink=s.accent)
        else:
            normal(s,p)


def cellrow(s,cells,first,alternate):
    count=len(cells)
    col=s.width//count
    point=min(s.size,34)
    face=HEI if first else SANS
    rows=[list(wrap(c,font(point,face),col-34)) for c in cells]
    line_h=point+16
    for start in range(0,max(1,max(map(len,rows))),14):
        cellslice=[r[start:start+14] for r in rows]
        h=max(1,max(map(len,cellslice)))*line_h+24
        def draw(d,x,y,cs=cellslice,ht=h):
            bg=s.accent if first else mix(s.paper,s.accent,.09 if alternate else .025)
            for k,lines in enumerate(cs):
                xx=x+k*col
                d.rectangle((xx,y,xx+col,y+ht),bg,mix(s.paper,s.accent,.45),2)
                for j,t in enumerate(lines):
                    label(d,xx+16,y+12+line_h*(j+.5),t,point,s.paper if first else s.ink,face)
        s.lines.append(Line(h,draw,first))

def field(s,key,value,alt=False):
    s.text(value,lead=key,lead_w=min(296,s.width//3),face=SANS,size=min(36,s.size),
           pad=18,indent=False,gap=5,fill=mix(s.paper,s.accent,.09 if alt else .04))

def structured(s,custom=None):
    tab=0
    fields=0
    for j,p in enumerate(s.paras):
        cells=re.split('[｜|]',p.strip('|｜'))
        if 2<=len(cells)<=10:
            if all(re.fullmatch('[-: ]+',c) for c in cells):
                continue
            cellrow(s,cells,tab==0,tab%2)
            tab+=1
            continue
        if tab:
            s.lines[-1].height+=30
        tab=0
        if custom and custom(p,j):
            continue
        if re.fullmatch('【[^】]{1,14}】',p):
            s.head(p[1:-1])
        elif re.fullmatch(r'[^，。！？：]{1,8}：.{1,55}',p):
            field(s,*p.split('：',1),fields%2)
            fields+=1
        elif re.match(r'^.{1,24}[=＝≈≤≥].{1,68}$',p):
            s.text(p,align='center',face=KAI,indent=False,fill=mix(s.paper,s.accent,.09),gap=24)
        else:
            normal(s,p)

@design(28)
def conversation(s):
    s.palette('#f9f6f1','#192f35','#a53329')
    s.title_align='left'
    s.title_y=233
    s.area(140,1360,39,62)
    s.heading='center'
    def paint(d,h,start,pg):
        if not pg:
            label(d,116,124,'Q',123,s.accent,'georgiab.ttf')
            label(d,224,124,'& A',88,s.ink,'georgia.ttf')
            label(d,1360,132,'近距离    /    人物访谈',34,s.ink,HEI,'rm')
        d.line((90,start,90,h-112),s.accent,3)
    s.paint=paint
    for p in s.paras:
        if p in ('【导语】','【副标题】','【访谈人物】'):continue
        if re.match('^[^：]{1,12}：',p):
            who,t=p.split('：',1)
            q=who in ('记者','主持人','采访者','问')
            s.text(t,lead=who,lead_w=201,indent=False,face=HEI if q else SONG,
                   ink=s.accent if q else s.ink,gap=30)
        else:
            normal(s,p)

@design(29)
def forum(s):
    s.palette('#edf3f7','#1b354c','#18628d')
    s.area(77,1423,35,55,SANS)
    s.indent=False
    s.title_size=55
    s.title_face=HEI
    s.title_align='left'
    title='交流社区'
    if s.paras[0]=='【论坛名称】' and len(s.paras)>1:
        title=s.paras[1]
        s.paras=s.paras[2:]
    ribbon(s,title,'BBS   /   THREAD  '+str(s.number))
    s.gap=7
    meta=[]
    for p in s.paras:
        if p in ('【板块】','【帖子信息】'):continue
        if re.match(r'^(发帖人|发布时间|浏览|回复|收藏)：',p):
            meta.append(p)
            continue
        if meta:
            s.text('   ·   '.join(meta),size=30,ink=s.accent)
            meta=[]
        if re.match(r'^(?:楼主|\d+[Ll楼]|第\d+楼)[｜|]',p):
            floor,user=re.split('[｜|]',p,1)
            s.text(user,lead=floor,lead_w=144,pad=23,face=HEI,fill='#d1e4f0',step=70,gap=0,keep=True)
        elif re.match(r'^\d{4}[-/]',p):
            s.text(p,face=SANS,size=26,ink='#51728a',fill='#ffffff',pad=24,gap=0,keep=True)
        elif p.startswith(('回复','↳','引用','└','  ')):
            s.text(p,ink=s.accent,bar=s.accent,pad=80,fill='#e2eef5')
        elif heading(p):
            s.head(p.strip('【】# '))
        else:
            s.text(p,fill='#ffffff',pad=24,step=61,gap=17)
    if meta:s.text('   ·   '.join(meta))

@design(31)
def encyclopedia(s):
    s.palette('#ffffff','#273442','#196598')
    s.area(266,1398,37,61,SANS)
    s.title_align='left'
    s.title_face=HEI
    s.indent=False
    s.heading='bar'
    def paint(d,h,start,pg):
        d.rectangle((0,0,193,h),'#eaf3fa')
        label(d,96,98,'辞',78,s.accent,BOOK,'mm')
        for k,t in enumerate('万象百科'):
            label(d,97,228+69*k,t,48,s.accent,BOOK,'mm')
        for k in range(12):
            d.line((48,569+k*31,146-10*(k%3),569+k*31),'#bfd8e7',4)
        d.line((266,start-30,1398,start-30),s.accent,2)
    s.paint=paint
    structured(s)

@design(32)
def lab(s):
    s.palette('#f8fdfb','#133435','#006963')
    s.area(116,1384,38,64)
    s.title_align='left'
    s.title_y=213
    s.heading='index'
    def paint(d,h,start,pg):
        for x in range(15,W,34):
            for y in range(14,h,34):
                d.point((x,y),'#accec5')
        for x in (53,1447):
            d.line((x,54,x,h-80),s.accent,2)
            for y in range(54,h-80,26):
                d.line((x,y,x+(22 if (y-54)%130==0 else 10),y),s.accent,2)
        if not pg:
            label(d,116,116,'实验记录簿',49,s.accent,HEI)
            label(d,1384,116,f'LAB   /   {s.number:04}',39,s.accent,MONO,'rm')
        d.line((116,start-28,1384,start-28),s.accent,4)
    s.paint=paint
    structured(s)

@design(33)
def textbook(s):
    s.palette('#fffffa','#242e3a','#23649a')
    s.title_y=190
    s.area(110,1390,39,64)
    s.title_align='left'
    s.heading='band'
    ribbon(s,'学习与实践','LESSON    /    '+str(s.number))
    def special(p,j):
        if p.startswith('【'):
            s.text(p.strip('【】'),face=HEI,indent=False,ink='#814722',fill='#ffebbc',pad=26,step=81,keep=True)
            return True
        if j and s.paras[j-1].startswith('【'):
            s.text(p,face=KAI,pad=24,bar='#d09843',fill='#fff7e2',indent=False)
            return True
    structured(s,special)


def extract(s,fieldname,fallback):
    tag='【'+fieldname+'】'
    if tag in s.paras:
        j=s.paras.index(tag)
        if j+1<len(s.paras) and not s.paras[j+1].startswith('【'):
            s.paras.pop(j)
            return s.paras.pop(j)
    if s.paras and s.paras[0].startswith(fieldname+'：'):
        return s.paras.pop(0).split('：',1)[1]
    return fallback

def combine_fields(s,names):
    for j in reversed(range(len(s.paras)-1)):
        line=s.paras[j]
        if line.startswith('【') and line.strip('【】') in names and not s.paras[j+1].startswith('【'):
            s.paras[j]=line.strip('【】')+'：'+s.paras.pop(j+1)

@design(34)
def exam(s):
    s.palette('#ffffff','#101114','#30343c')
    s.area(175,1406,35,54)
    s.gap=12
    s.indent=False
    s.heading='soft'
    s.title_size=55
    s.title_y=116
    def paint(d,h,start,pg):
        for y in range(60,h-60,41):
            d.line((108,y,108,y+20),s.ink,1)
        for k,t in enumerate('装订线内不要答题'):
            label(d,58,h//2-396+k*99,t,31,s.ink,SONG,'mm')
        d.line((162,start-23,1412,start-23),s.ink,3)
    s.paint=paint
    answering=False
    question=False
    last_answer=False
    for j,p in enumerate(s.paras):
        if p.startswith(('【参考答案','## 参考答案','参考答案')):
            answering=True
        if p.startswith(('第一部分','## 第一部分')):question=True
        if p.startswith('答题区域'):
            s.text(p,step=55,size=31)
            if j+1==len(s.paras) or not s.paras[j+1].startswith('_'):
                s.text('______________________________________',gap=30)
        elif heading(p):
            s.head(p.strip('【】# '))
        elif re.match(r'[A-H][.．、]',p) and not answering:
            s.text(p,pad=45,step=54,gap=0)
        elif re.match(r'\d+[.．、]',p) and question and not answering:
            s.text(p,face='simhei.ttf',keep=True)
        elif p.startswith('《'):
            s.text(p,align='center',face=HEI)
        else:
            s.text(p)

@design(35)
def archeology(s):
    s.palette('#faf5e8','#46332b','#80442d')
    s.area(122,1378,39,66,'simfang.ttf')
    s.title_y=321
    s.heading='center'
    def paint(d,h,start,pg):
        if not pg:
            label(d,125,94,'考 古  ·  田 野 简 报',47,s.accent,BOOK)
            label(d,1375,94,s.date,30,s.accent,MONO,'rm')
            rng=Random(81)
            for x in range(122,1376,7):
                for i,c in enumerate(('#b77b50','#dcba87','#aa7654','#79472e')):
                    y=154+i*29+int(10*math.sin(x/54)+rng.random()*7)
                    d.line((x,y,x,y+34),c,8)
        d.line((75,85,75,h-85),s.accent,2)
        for y in range(85,h-86,70):
            d.line((57,y,92,y),s.accent,3)
    s.paint=paint
    combine_fields(s,('项目编号','发掘单位','遗址名称','遗址年代','报告署名'))
    structured(s)

def official(s,agency,mode):
    s.title_y={36:284,37:370,38:306}[mode]
    s.title_size=82 if mode==36 else 59
    s.area(179,1321,43,76,'simfang.ttf')
    s.gap=18
    def paint(d,h,start,pg):
        if pg:
            return
        if mode==36:
            label(d,750,171,agency,68,s.ink,BOOK,'mm',1170)
            for y in (70,79):d.line((181,y,1319,y),s.ink,2)
        elif mode==37:
            for k in range(12):
                a=k*math.pi/6
                star(d,750+76*math.cos(a),144+76*math.sin(a),11,s.accent)
            d.ellipse((710,104,790,184),outline=s.accent,width=3)
            d.ellipse((732,104,768,184),outline=s.accent,width=2)
            d.line((710,144,790,144),s.accent,2)
            label(d,750,278,agency,46,s.accent,BOOK,'mm',1180)
            d.line((176,330,1324,330),s.accent,2)
        else:
            label(d,750,132,agency,78,s.accent,BOOK,'mm',1250)
            label(d,750,222,s.docno,37,s.ink,'simfang.ttf','mm',1150)
            d.line((146,269,1354,269),s.accent,6)
    s.paint=paint
    sign=False
    for j,p in enumerate(s.paras):
        if p in ('【署名】','【落款】','【印章】','## 落款','## 署名'):
            sign=True
            continue
        if p in ('【附注】','## 附注'):sign=False
        if sign or (mode==36 and j==0 and '号' in p):
            s.text(p,align='right',indent=False,face=KAI if sign else SONG)
        elif heading(p):
            s.text(p.strip('【】# '),face='simhei.ttf',keep=True,indent=mode!=37)
        else:
            s.text(p)

@design(36)
def judgment(s):
    s.palette('#fffefa','#171614','#33302d')
    agency=extract(s,'审判机构','星桥特别事务庭')
    s.paras=[v for v in s.paras if v!='【案件编号】']
    official(s,agency,36)

@design(37)
def diplomacy(s):
    s.palette('#f9faf7','#152f49','#977133')
    s.edge=lambda d,h,pg,n:d.line((436,h-76,1064,h-76),s.accent,3)
    official(s,extract(s,'发布机构','群岛联合代表处'),37)

@design(38)
def bulletin(s):
    s.palette('#fffef9','#211f1e','#af2419')
    agency=extract(s,'发布机构','星湾日常事务委员会')
    s.docno=extract(s,'公告编号',f'公告第 {s.number} 号')
    official(s,agency,38)


@design(39)
def front(s):
    s.palette('#f6f2dc','#23362e','#3d5641')
    s.area(105,1395,36,58,'simhei.ttf',2)
    s.heading='band'
    s.title_y=271
    s.title_align='left'
    s.title_face=HEI
    combine_fields(s,('发布单位','战报编号','密级','通讯社署名'))
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,215),s.accent)
            for x in range(0,W,60):d.line((x,0,x,215),'#526e55',2)
            for y in range(0,215,43):d.line((0,y,W,y),'#526e55',2)
            pts=[(794,174),(930,127),(1118,150),(1285,69),(1390,75)]
            d.line(pts,'#e5bf74',5)
            for x,y in pts:d.ellipse((x-10,y-10,x+10,y+10),'#e5bf74')
            label(d,106,108,'前 线 战 报',71,s.paper,HEI)
        d.line((105,start-36,1395,start-36),s.accent,7)
    s.paint=paint
    structured(s)

@design(40)
def minutes(s):
    s.palette('#ffffff','#253447','#20517c')
    s.area(138,1380,39,65,'simfang.ttf')
    s.title_align='left'
    s.title_y=210
    s.heading='soft'
    combine_fields(s,('会议编号','会议时间','会议地点','主持人','参会人员','记录人','审签','抄送'))
    def paint(d,h,start,pg):
        d.rectangle((0,0,62,h),s.accent)
        if not pg:
            label(d,138,109,'会议纪要',58,s.accent,HEI)
            label(d,1380,108,'MINUTES    /   '+s.date,31,s.accent,MONO,'rm')
        d.line((138,start-33,1380,start-33),s.accent,4)
        for y in range(start,h-80,535):
            d.ellipse((18,y,44,y+26),s.paper)
    s.paint=paint
    structured(s)

@design(41)
def contract(s):
    s.palette('#fffefa','#232324','#4f4940')
    s.area(142,1358,39,64,'simfang.ttf')
    s.title_y=186
    s.title_size=64
    s.indent=False
    def paint(d,h,start,pg):
        for i in [68,78]:d.rectangle((i,i,W-i,h-i),outline=s.accent,width=2)
        if not pg:
            label(d,750,128,'A G R E E M E N T',28,s.accent,MONO,'mm')
        d.line((142,start-30,1358,start-30),s.accent,2)
    s.paint=paint
    s.tail=177
    s.edge=lambda d,h,pg,n:label(d,750,h-125,f'—   {pg+1}  /  {n}   —',28,s.accent,SONG,'mm')
    combine_fields(s,('合同编号',))
    signature=False
    for p in s.paras:
        if heading(p):
            signature='签署' in p
            s.text(p.strip('【】# '),face=HEI,keep=True,step=80,align='center')
        elif signature:
            s.text(p,step=98,pad=54,fill='#f4f1ea',face=KAI)
        elif re.match(r'\d+\.\d+',p):
            num=re.match(r'\d+\.\d+(?:\.\d+)?',p)[0]
            s.text(p[len(num):].strip(),lead=num,lead_w=123)
        else:
            s.text(p)

@design(42)
def debate(s):
    s.palette('#fcfaf4','#24312c','#17614b')
    s.area(103,1397,35,57,SONG,2)
    s.indent=False
    s.title_y=236
    combine_fields(s,('议事记录编号','议题','主持人'))
    def paint(d,h,start,pg):
        if not pg:
            for a in range(4):
                r=71+a*19
                d.arc((750-r,-r+48,750+r,r+48),0,180,s.accent,10)
            label(d,110,115,'议会公报',48,s.accent,BOOK)
            label(d,1390,115,'议 事 速 记',34,s.accent,BOOK,'rm')
        d.line((103,start-28,1397,start-28),s.accent,4)
    s.paint=paint
    for p in s.paras:
        if re.match('^[^：]{1,14}：',p):
            who,t=p.split('：',1)
            s.text(who,ink=s.paper if who=='议长' else s.accent,face=HEI,
                   fill=s.accent if who=='议长' else '#e4efe9',pad=18,gap=5,keep=True)
            s.text(t)
        elif p.startswith('【'):
            s.text(p.strip('【】'),face=KAI,ink=s.accent,align='center')
        else:normal(s,p)

@design(43)
def oration(s):
    s.palette('#fff9f0','#2c2230','#972d3e')
    s.area(224,1320,48,85,BOOK)
    s.title_y=221
    s.title_size=72
    s.title_align='left'
    s.indent=False
    s.gap=38
    combine_fields(s,('演讲场合','演讲人'))
    def paint(d,h,start,pg):
        if not pg:
            label(d,224,127,'演讲稿    /    现场',45,s.accent,HEI)
            for x in range(835,1320,16):
                l=12+abs(math.sin(x*.023)*math.cos(x*.17))*54
                d.line((x,118-l,x,118+l),s.accent,7)
        for y in range(start,h-115,170):
            label(d,119,y+38,f'{1+(y-start)//85:02}',26,s.accent,MONO,'mm')
    s.paint=paint
    structured(s)


@design(45)
def scripture(s):
    s.palette('#fff7df','#30271b','#8b3630')
    s.area(135,1365,38,66,BOOK,2)
    s.heading='center'
    s.tail=173
    s.edge=lambda d,h,pg,n:label(d,750,h-111,f'{pg+1} / {n}',28,s.accent,SONG,'mm')
    s.title_y=227
    s.title_size=75
    s.title_face='SIMLI.TTF'
    def paint(d,h,start,pg):
        for k in (42,62):
            d.rectangle((k,k,W-k,h-k),outline='#a37e40',width=3)
        if not pg:
            for x in range(330,1200,84):
                star(d,x,144,36 if x==750 else 18,'#ac7930',8)
        d.line((122,start-26,1378,start-26),'#a37e40',2)
    s.paint=paint
    for p in s.paras:
        if p=='【卷次】':continue
        verse=re.match(r'^(\d+)[.．、]\s*(.+)',p)
        if verse:
            s.text(verse[2],lead=verse[1],lead_w=69,indent=False,gap=15)
        elif heading(p) or p.startswith('第'):
            s.head(p.strip('【】# '))
        else:s.text(p)

@design(46)
def prophecy(s):
    s.palette('#171e38','#f5e6bf','#e3b46d')
    s.area(194,1306,44,74,KAI)
    s.title_y=458
    s.title_face='STXINWEI.TTF'
    s.heading='center'
    s.tail=170
    def paint(d,h,start,pg):
        rng=Random(46)
        for k in range(220):
            x=rng.choice([rng.randrange(25,145),rng.randrange(1355,1475)])
            star(d,x,rng.randrange(h),rng.choice([2,4,9]),s.accent)
        if not pg:
            for r in (90,145,154):
                d.ellipse((750-r,237-r,750+r,237+r),outline=s.accent,width=2)
            for k in range(24):
                a=k*math.pi/12
                star(d,750+145*math.cos(a),237+145*math.sin(a),11,s.accent)
            d.ellipse((688,175,812,299),s.accent)
            d.ellipse((710,154,834,278),s.paper)
            for x in (267,428,1072,1233):star(d,x,237,19,s.accent)
    s.paint=paint
    for p in s.paras:
        if p=='【文献编号】':continue
        if heading(p):s.head(p.strip('【】# '))
        else:s.text(p,align='center',indent=False)

@design(47)
def rumor(s):
    s.palette('#f1eee4','#242924','#455949')
    s.area(115,1385,41,70)
    s.title_y=456
    s.title_align='left'
    s.title_face='simhei.ttf'
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,391),'#293633')
            r=Random(47)
            for x in range(0,W,99):
                y=r.randint(30,300)
                d.rectangle((x,y,x+97,391),'#182121')
                for k in range(y+16,375,37):
                    for j in (14,48):
                        d.rectangle((x+j,k,x+j+25,k+12),r.choice(['#5f7066','#232a29','#232a29','#b99b63']))
            d.rectangle((80,66,560,145),s.paper)
            label(d,106,106,'街 巷 异 闻    /    夜 话',36,s.ink,HEI)
        dashed(d,115,start-33,1385,s.accent)
    s.paint=paint
    for p in s.paras: s.text(p)

@design(48)
def rules(s):
    s.palette('#faf8e9','#212021','#952729')
    s.area(146,1354,40,67,'simhei.ttf')
    s.title_face=HEI
    s.title_size=55
    s.title_y=215
    s.heading='band'
    s.indent=False
    def paint(d,h,start,pg):
        d.rectangle((62,49,W-62,h-60),outline=s.ink,width=4)
        if not pg:
            d.rectangle((63,50,1437,135),'#efc351')
            for x in range(67,1395,74):
                d.polygon([(x,135),(x+34,50),(x+69,50),(x+35,135)],s.ink)
        label(d,750,h-96,'请 逐 条 阅 读 并 严 格 遵 守',29,s.accent,HEI,'mm')
    s.paint=paint
    s.edge=lambda *args:None
    s.tail=174
    pen=False
    for p in s.paras:
        if '补记' in p:pen=True
        if heading(p):
            s.head(p.strip('【】# '))
        elif pen:s.text(p,face=HAND,ink=s.accent,size=48)
        else:
            m=re.match(r'^(\d+)[.、．]\s*(.*)',p)
            if m:s.text(m[2],lead=m[1].zfill(2),lead_w=95)
            else:s.text(p)

@design(49)
def cosmic(s):
    s.palette('#0f2325','#e3debf','#9bc6ad')
    s.area(168,1327,43,78)
    s.title_y=443
    s.title_face=BOOK
    s.gap=35
    def paint(d,h,start,pg):
        if not pg:
            for r in range(5,182,6):
                a=r*.08
                c=mix(s.paper,s.accent,(1+math.sin(a))/3+.12)
                d.arc((750-r,226-r,750+r,226+r),r,300+r,c,2)
            d.ellipse((711,187,789,265),'#040b0c')
        for side in (-1,1):
            for k in range(5):
                pts=[(750+side*(676+math.sin(y/96+k*.21)*24+k*5),y) for y in range(0,h,6)]
                d.line(pts,'#4e7361',2)
    s.paint=paint
    for p in s.paras:normal(s,p)


@design(50)
def containment(s):
    s.palette('#f1f0eb','#191919','#8f221e')
    s.area(122,1378,39,65,'simhei.ttf')
    s.title_y=241
    s.title_align='left'
    s.indent=False
    s.heading='band'
    code=extract(s,'档案编号',f'ARC-{s.number:04}')
    clearance=extract(s,'档案密级','内部阅览')
    combine_fields(s,('负责部门','异常等级','最后更新时间','档案状态'))
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,166),s.ink)
            label(d,114,80,code,58,s.paper,HEI,width=755)
            d.rectangle((926,36,1378,130),s.accent)
            label(d,1152,83,clearance,42,'white',HEI,'mm',430)
        for y in range(start,h-122,45):
            d.rectangle((54,y,72,y+24),s.ink)
        rng=Random(s.number)
        for x in range(120,514,8):
            d.line((x,h-86,x,h-32),s.ink,rng.randint(1,7))
    s.paint=paint
    structured(s)

@design(51)
def detective(s):
    s.palette('#f8f2e1','#362d26','#854432')
    s.area(214,1372,39,64)
    s.title_y=208
    s.title_align='left'
    s.heading='index'
    code=extract(s,'案件编号',f'CASE {s.number}')
    combine_fields(s,('调查机构','负责侦探','结案状态'))
    def paint(d,h,start,pg):
        d.rectangle((0,0,126,h),'#c9ac78')
        for y in (237,h-234):
            d.ellipse((35,y-30,95,y+30),'#806535')
            d.ellipse((45,y-20,85,y+20),'#342719')
        d.line((65,237,65,h-234),'#904c35',6)
        if not pg:
            d.rounded_rectangle((212,51,911,154),20,'#dfc99e')
            label(d,245,102,code,41,s.ink,HEI,width=635)
            label(d,1372,103,'调查笔记',47,s.accent,KAI,'rm')
        d.line((214,start-26,1370,start-26),s.accent,2)
    s.paint=paint
    def evidence(p,j):
        if re.match(r'^E\d+|^\d\d:\d\d',p):
            s.text(p,face=KAI,indent=False,bar=s.accent,fill='#eee2ca',pad=27,gap=5)
            return True
    structured(s,evidence)

@design(52)
def clinical(s):
    s.palette('#ffffff','#1e3341','#216879')
    s.area(107,1393,37,62,SANS)
    s.title_y=180
    s.title_size=55
    s.indent=False
    s.heading='soft'
    agency=extract(s,'机构名称','月面联合诊所')
    combine_fields(s,('就诊科室','病历编号','接诊医师','病历状态'))
    def paint(d,h,start,pg):
        if not pg:
            label(d,750,92,agency,55,s.accent,BOOK,'mm',1100)
        d.rectangle((80,start-28,1420,h-109),outline=s.accent,width=3)
        d.line((80,start-39,1420,start-39),s.accent,2)
        d.line([(86,h-61),(142,h-61),(161,h-76),(175,h-34),(195,h-92),(218,h-61),(494,h-61)],s.accent,4)
    s.paint=paint
    structured(s)

@design(53)
def assessment(s):
    s.palette('#fbf9ff','#312e4e','#5a418a')
    s.area(122,1378,39,64,SANS)
    s.title_y=236
    s.heading='soft'
    s.title_align='left'
    combine_fields(s,('鉴定机构','报告编号','鉴定对象','鉴定类型','鉴定人','审核机构','报告日期'))
    def paint(d,h,start,pg):
        if not pg:
            for i,size in enumerate((124,91,57)):
                pts=[(1230+size*math.cos(j*math.pi/3),196+size*math.sin(j*math.pi/3)) for j in range(6)]
                d.polygon(pts,outline=s.accent,width=3)
            star(d,1230,196,45,s.accent,6)
            label(d,122,107,'P R O F I L E   /   人物志',35,s.accent,HEI)
        d.line((120,start-31,1378,start-31),s.accent,5)
    s.paint=paint
    def skill(p,j):
        if p.startswith('趣味鉴定项目') or re.match(r'^\d+\.\d+\s',p):
            s.text(p,ink=s.accent,bar=s.accent,pad=30,face=HEI if len(p)<33 else KAI,indent=False)
            return True
    structured(s,skill)

@design(54)
def manual(s):
    s.palette('#f7f8f9','#1a2e3b','#1b5272')
    s.area(118,1310,39,63,SANS)
    s.title_face=HEI
    s.title_align='left'
    s.title_y=228
    s.heading='band'
    s.indent=False
    model=extract(s,'产品型号',f'M-{s.number:03}')
    combine_fields(s,('制造商','产品标语','产品检验'))
    def paint(d,h,start,pg):
        if not pg:
            label(d,118,92,'使用说明书',56,s.accent,HEI)
            label(d,1308,92,model,38,s.ink,SANS,'rm',730)
            d.line((118,162,1308,162),s.ink,4)
        d.rectangle((1378,0,W,h),s.accent)
        for k,c in enumerate('USER GUIDE'):
            label(d,1438,100+52*k,c,40,s.paper,MONO,'mm')
        d.rectangle((1378,h-238,W,h),'#e9b64d')
    s.paint=paint
    def alerts(p,j):
        if p.startswith(('故障代码','注意','警告')):
            s.text(p,pad=20,fill='#ffe3a1',face=HEI,keep=True)
            return True
    structured(s,alerts)


@design(55)
def hiring(s):
    s.palette('#fffcee','#172c42','#004e62')
    s.area(100,1400,39,66,SANS)
    s.title_size=55
    s.title_y=356
    s.title_face=HEI
    s.title_align='left'
    s.indent=False
    s.heading='soft'
    agency=extract(s,'招聘单位','人才招募')
    combine_fields(s,('招聘负责人','招聘状态'))
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,298),s.accent)
            label(d,97,105,'加入我们',96,'#ffde70',HEI)
            label(d,100,225,agency,41,s.paper,SANS,width=1030)
            d.line((1153,236,1339,50),'#ffde70',26)
            d.line([(1177,50),(1339,50),(1339,212)],'#ffde70',26)
        d.rectangle((0,h-34,W,h),'#ffde70')
    s.paint=paint
    for p in s.paras:
        if p=='【招聘标语】':continue
        if p.startswith(('岗位','福利','待遇')):s.text(p,ink=s.accent,face=HEI,pad=20,bar=s.accent)
        else:normal(s,p)

@design(56)
def annual(s):
    s.palette('#ffffff','#132847','#1c4867')
    s.area(103,1397,37,59,SANS)
    s.title_y=315
    s.title_align='left'
    s.title_face=HEI
    s.indent=False
    s.heading='bar'
    combine_fields(s,('报告期间','编制单位','货币单位','审计机构','审计结论'))
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,247),s.ink)
            label(d,100,112,'ANNUAL REPORT',68,s.paper,MONO)
            label(d,103,191,'财 务 报 告',33,'#87d8ce',HEI)
            for x in range(787,W,55):
                y=223-int((x-700)*.19+abs(math.sin(x*.013))*53)
                d.rectangle((x,y,x+29,247),'#4faaac')
        d.line((102,start-27,1397,start-27),'#4faaac',5)
        d.line((102,h-92,1397,h-92),s.ink,1)
    s.paint=paint
    structured(s)

@design(57)
def enterprise(s):
    s.palette('#fffef9','#213834','#116552')
    s.area(204,1398,39,62,SANS)
    s.title_y=212
    s.title_size=78
    s.title_align='left'
    s.heading='index'
    s.indent=False
    combine_fields(s,('项目编号','项目负责人','项目性质','核心口号','项目最终状态'))
    def paint(d,h,start,pg):
        d.rectangle((0,0,131,h),s.accent)
        for k in range(9):
            y=177+k*332
            if y<h-80:
                d.rounded_rectangle((47,y,85,y+39),6,'#a8cd87')
                if y+332<h-80:d.line((66,y+40,66,y+332),'#a8cd87',3)
        if not pg:
            label(d,205,111,'BUSINESS PLAN   /   经营企划',39,s.accent,HEI)
            for i,c in enumerate([s.accent,'#468873','#95bd77','#e8bf58']):
                d.rectangle((1064+i*84,82,1137+i*84,133),c)
        d.line((204,start-35,1398,start-35),s.accent,3)
    s.paint=paint
    structured(s)

@design(59)
def tabletop(s):
    s.palette('#f6f0dc','#372728','#7c2531')
    s.area(102,1398,36,55,SONG,2)
    s.gap=12
    s.title_y=271
    s.heading='band'
    s.title_face=BOOK
    combine_fields(s,('版本','适用人数','游戏类型','所需道具'))
    def paint(d,h,start,pg):
        if not pg:
            cx,cy=750,138
            v=[(cx+101*math.sin(j*math.pi/3),cy-101*math.cos(j*math.pi/3)) for j in range(6)]
            d.polygon(v,s.accent)
            for j in range(6):
                d.line((v[j],v[(j+2)%6]),'#f0c77c',3)
            label(d,cx,cy,'20',44,s.paper,HEI,'mm')
            label(d,105,132,'桌 上 角 色 扮 演',37,s.accent,HEI)
            label(d,1395,132,'RULEBOOK',40,s.accent,MONO,'rm')
        for y in (start-36,h-90):
            d.line((105,y,1395,y),s.accent,2)
            for x in (105,1395):star(d,x,y,15,s.accent)
    s.paint=paint
    def dice(p,j):
        if re.search(r'\d[Dd]\d|检定示例|^[◆◇]',p):
            s.text(p,pad=16,bar='#986628',fill='#eadabd',indent=False,face=KAI)
            return True
    structured(s,dice)

@design(60)
def outline(s):
    s.palette('#f9f8f2','#362843','#694575')
    s.area(192,1394,39,60)
    s.title_y=182
    s.title_align='left'
    s.heading='soft'
    combine_fields(s,('作品类型','预计篇幅','核心卖点','项目评估','主编批注'))
    def paint(d,h,start,pg):
        if not pg:
            label(d,191,94,'编 辑 案 头    /    长 篇 规 划',34,s.accent,HEI)
        d.line((108,0,108,h),s.accent,2)
        for y in range(start,h-80,419):
            d.ellipse((91,y-14,125,y+20),s.paper,s.accent,5)
            d.line((126,y,170,y),s.accent,3)
    s.paint=paint
    def volumes(p,j):
        if re.match(r'^第.{1,5}卷',p):
            s.text(p,face=HEI,ink=s.paper,fill=s.accent,indent=False,pad=20,keep=True)
            return True
        if p.startswith('《') and len(p)<36:
            s.text(p,face=KAI,indent=False,pad=28,ink=s.accent)
            return True
    structured(s,volumes)


@design(61)
def patch_notes(s):
    s.palette('#141d2e','#e7effc','#77eada')
    s.area(104,1396,38,61,SANS)
    s.title_y=289
    s.title_size=75
    s.title_align='left'
    s.title_face=HEI
    s.indent=False
    s.heading='bar'
    version=extract(s,'版本号',f'UPDATE {s.number}')
    game=extract(s,'游戏名称','游戏更新日志')
    combine_fields(s,('更新日期',))
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,211),'#222e4e')
            label(d,106,108,game,52,s.ink,HEI,width=893)
            d.polygon([(1061,55),(W,55),(W,162),(1005,162)],s.accent)
            label(d,1270,109,version,50,s.paper,HEI,'mm',380)
        for k in range(7):
            x=106+k*43
            d.polygon([(x,h-73),(x+18,h-46),(x+45,h-46),(x+27,h-73)],s.accent)
    s.paint=paint
    for p in s.paras:
        if heading(p):
            s.head(p.strip('【】# '))
        elif re.match(r'\d+[.．、]',p):
            s.text(p,pad=23,fill='#203553',ink=s.accent,face=HEI,keep=True)
        else:s.text(p)

@design(62)
def dialectic(s):
    s.palette('#fffaf1','#332c25','#9c281f')
    s.area(150,1350,40,67,'simfang.ttf')
    s.title_face='simhei.ttf'
    s.title_y=225
    s.heading='center'
    def paint(d,h,start,pg):
        if not pg:
            d.polygon([(0,62),(563,62),(608,116),(563,170),(0,170)],s.accent)
            d.polygon([(W,62),(937,62),(892,116),(937,170),(W,170)],s.ink)
            label(d,750,116,'辩  证',56,s.accent,BOOK,'mm')
        d.line((150,start-38,1350,start-38),s.ink,2)
    s.paint=paint
    for p in s.paras:normal(s,p)

@design(63)
def markets(s):
    s.palette('#ffebdc','#2e2827','#853d2a')
    s.area(79,1421,37,61,SONG,2)
    s.title_y=242
    s.title_align='left'
    s.title_size=77
    subtitle=s.paras.pop(0) if s.paras[0].startswith('——') else ''
    if subtitle:s.after=147
    def paint(d,h,start,pg):
        if not pg:
            label(d,79,112,'市 场 观 察',83,s.ink,BOOK)
            label(d,1421,130,'THE LEDGER    /    '+s.date,31,s.accent,MONO,'rm')
            for offset in (177,188):d.line((79,offset,1421,offset),s.ink,3)
            if subtitle:label(d,79,start-86,subtitle,41,s.accent,KAI,width=1342)
        d.line((79,start-33,1421,start-33),s.accent,3)
    s.paint=paint
    structured(s)

@design(64)
def heritage(s):
    s.palette('#f8f2de','#362918','#705337')
    s.area(216,1284,42,76,BOOK)
    s.title_y=325
    s.title_face='SIMLI.TTF'
    s.title_size=86
    s.tail=170
    def paint(d,h,start,pg):
        d.rectangle((99,48,W-99,h-57),outline='#a38c64',width=2)
        if not pg:
            for x in range(555,980,60):
                d.line((x,160,x,251),s.accent,13)
                d.line((x-13,160,x+13,160),s.accent,5)
            d.polygon([(507,147),(750,72),(993,147)],outline=s.accent,width=6)
            d.line((509,254,992,254),s.accent,10)
        for x in (161,1339):
            for y in range(start,h-136,129):
                d.polygon([(x-11,y),(x,y-20),(x+11,y),(x,y+20)],'#b9a887')
    s.paint=paint
    s.edge=lambda d,h,pg,n:label(d,750,h-111,f'旧章   ·   {pg+1} / {n}',30,s.accent,KAI,'mm')
    for p in s.paras:normal(s,p)

@design(65)
def liberty(s):
    s.palette('#f6faff','#112948','#266699')
    s.area(251,1374,42,73,SANS)
    s.title_size=72
    s.title_y=321
    s.title_face=HEI
    s.title_align='left'
    s.indent=False
    s.gap=35
    def paint(d,h,start,pg):
        if not pg:
            label(d,244,122,'自由论丛',52,s.accent,HEI)
            label(d,246,202,'D I A L O G U E',31,s.accent,MONO)
            for x,y,z in [(1060,156,62),(1290,92,42),(1181,226,32)]:
                d.line([(x-z,y-z*.4),(x,y),(x+z,y-z*.7)],s.accent,8)
        d.line((155,start,155,h-120),'#88b2d8',3)
        d.ellipse((128,start-27,182,start+27),s.accent)
        d.ellipse((139,start-16,171,start+16),s.paper)
    s.paint=paint
    for j,p in enumerate(s.paras):
        s.text(p,ink=s.accent if not j else s.ink,face=HEI if not j else SANS)


@design(66)
def system_plan(s):
    s.palette('#f5fbfd','#142f45','#005d84')
    s.area(128,1372,38,61,SANS)
    s.heading='index'
    s.indent=False
    s.title_y=250
    s.title_face=HEI
    s.title_align='left'
    def paint(d,h,start,pg):
        if not pg:
            label(d,128,134,'系统工程',60,s.accent,HEI)
            d.line((724,131,1326,131),s.accent,5)
            for x in range(722,1331,150):
                d.rounded_rectangle((x-30,101,x+30,161),7,s.paper,s.accent,4)
                d.rectangle((x-14,117,x+14,145),s.accent)
        for x in (61,W-61):
            d.line((x,start-19,x,h-96),s.accent,2)
            for y in range(start,h-100,215):
                d.rectangle((x-8,y,x+8,y+16),s.accent)
    s.paint=paint
    structured(s)

@design(67)
def existential(s):
    s.palette('#f4f2ec','#16171a','#5b5652')
    s.area(247,1339,42,76,BOOK)
    s.title_y=418
    s.title_size=84
    s.title_align='left'
    s.gap=38
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,350),'#1c1e20')
            d.rectangle((972,65,1128,350),s.paper)
            d.polygon([(972,350),(1128,350),(914,404),(589,404)],'#c6c5bf')
            d.ellipse((1027,216,1059,248),s.ink)
            d.polygon([(1028,252),(1058,252),(1068,325),(1018,325)],s.ink)
            for x in (1034,1052):d.line((x,320,x,355),s.ink,8)
            label(d,240,172,'存 在    /    随 笔',40,s.paper,SONG)
        d.line((164,start,164,h-110),s.ink,2)
    s.paint=paint
    for p in s.paras:s.text(p,indent=False)

@design(68)
def lyric(s):
    s.palette('#fcf4ec','#433345','#8a3c50')
    s.area(171,1329,44,74,KAI)
    s.title_y=470
    s.title_face=HAND
    s.title_size=89
    s.tail=213
    def paint(d,h,start,pg):
        if not pg:
            d.rectangle((0,0,W,408),'#f4d0b6')
            d.ellipse((569,43,891,365),'#fff3d4')
            hills(d,409,['#cd8f7e','#a36264','#734b58'],7,226)
            for x,y in [(260,92),(401,149),(1045,103),(1110,81)]:
                d.arc((x-26,y,x,y+21),190,351,s.ink,3)
                d.arc((x,y,x+26,y+21),197,350,s.ink,3)
        hills(d,h,['#ead3c6','#c78e83','#845763'],5,133)
        foliage(d,47,h-36,71,'#844d59',True)
    s.paint=paint
    s.edge=lambda d,h,pg,n:label(d,750,h-144,f'{pg+1}   /   {n}',28,s.accent,BOOK,'mm')
    for p in s.paras:s.text(p)

@design(69)
def enlightenment(s):
    s.palette('#fffae8','#282323','#723b28')
    s.area(114,1386,39,65,SONG,2)
    s.title_y=249
    s.title_face=BOOK
    s.title_size=57
    if len(s.paras)>1 and s.paras[0]=='【副标题】':
        s.paras.pop(0)
        s.paras[0]='——'+s.paras[0]
    def paint(d,h,start,pg):
        if not pg:
            for i in range(24):
                a=i*math.pi/12
                d.line((750+56*math.cos(a),131+56*math.sin(a),
                        750+94*math.cos(a),131+94*math.sin(a)),s.accent,3)
            d.ellipse((708,89,792,173),outline=s.accent,width=4)
            label(d,112,130,'公开论说',45,s.ink,BOOK)
            label(d,1386,130,'理性与批评',42,s.ink,BOOK,'rm')
        for dy in (21,30):d.line((114,start-dy,1386,start-dy),s.ink,3)
    s.paint=paint
    for p in s.paras:normal(s,p)

