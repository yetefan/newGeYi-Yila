"""Illustrated storybook. The owl is a fixed ornament, independent of the plot."""
import math
import re
from PIL import Image, ImageDraw

from .layout import font, wrap

W = 1280
PAPER = '#fff9e9'
INK = '#30291d'
GREEN = '#22483d'
RUST = '#a44623'
OCHRE = '#d89a43'


def vignette(im):
    art=Image.new('RGB',(1800,680),PAPER)
    d=ImageDraw.Draw(art)
    def disk(x,y,r,fill):
        d.ellipse((x-r,y-r,x+r,y+r),fill)
    def leaf(x,y,dx,dy,color):
        scale=math.hypot(dx,dy)
        a,b=-dy/scale,dx/scale
        pts=[]
        for side in (-1,1):
            for i in range(21):
                u=i/20 if side>0 else 1-i/20
                v=scale*math.sin(math.pi*u)*(.20*side+.06)
                pts.append((x+u*dx+a*v,y+u*dy+b*v))
        d.polygon(pts,color)
        d.line((x,y,x+.83*dx,y+.83*dy),PAPER,2)

    disk(900,325,286,GREEN)
    disk(1052,198,57,'#ffdb85')
    disk(1071,178,49,GREEN)
    for x,y,r in [(732,213,15),(960,127,11),(806,131,8),(1100,320,9),
                  (714,396,9),(1038,288,6),(685,291,6),(877,94,5)]:
        d.polygon([(x+math.cos(i*math.pi/4)*s,y+math.sin(i*math.pi/4)*s)
                   for i in range(8) for s in [r if i%2==0 else r*.26]],'#fbe5ae')
    for sign in (-1,1):
        def branch(x):
            return 557-0.00029*x*x
        d.line([(900+sign*i,branch(i)) for i in range(0,751,3)],'#70512c',13)
        for k in range(6):
            x=320+k*76
            at=900+sign*x
            y=branch(x)
            leaf(at,y,sign*27,-136+k*7,'#53735a' if k%2 else '#386048')
            leaf(at,y,sign*108,65-k*4,'#78925c' if k%2 else GREEN)
        for x in (404,557,694):
            a=900+sign*x
            y=branch(x)
            d.line((a,y,a-sign*19,y-154),'#67502d',5)
            for dx,dy in [(-18,-144),(4,-169),(-40,-176)]:
                disk(a+sign*dx,y+dy,17,'#bf572e')
                disk(a+sign*dx-4,y+dy-5,4,'#ffce94')
        leaf(900+sign*738,branch(738),sign*110,-87,GREEN)
    # Perched owl, with layered mantle, facial disks and scalloped breast feathers.
    d.ellipse((765,242,1035,565),'#a34c29')
    d.ellipse((795,296,1005,555),'#f8d58d')
    for row in range(4):
        for i in range(3-row%2):
            x=842+42*i+(row%2)*21
            y=391+row*31
            d.arc((x,y,x+30,y+22),0,180,'#ae5727',5)
    for sign in (-1,1):
        leaf(900+sign*106,316,sign*23,211,'#7b351d')
        d.polygon([(900+sign*x,y) for x,y in [(0,234),(142,162),(120,304),(0,362)]],'#bd612b')
    d.ellipse((765,216,1035,401),'#bd612b')
    for sign in (-1,1):
        x=900+sign*60
        disk(x,302,70,'#fff0c2')
        disk(x,301,43,'#df9f36')
        disk(x,301,33,'#202e29')
        disk(x-8,292,9,'white')
        for k in (-1,0,1):
            a=900+sign*57+k*14
            d.rounded_rectangle((a-5,540,a+5,568),5,OCHRE)
    d.polygon([(882,329),(918,329),(900,367)],INK)
    im.paste(art.resize((810,306),Image.Resampling.LANCZOS),((W-810)//2,56))


def fable(title,body,number,date):
    parts=[s.strip().removeprefix('## ') for s in body.splitlines() if s.strip()]
    moral=''
    match=re.fullmatch(r'寓意[：:]\s*(.+)',parts[-1])
    if match and len(match[1])<=180:
        moral=match[1]
        parts.pop()
    face=font(42,'STKAITI.TTF')
    head=font(69,'STZHONGS.TTF')
    caption=font(37,'STZHONGS.TTF')
    titles=list(wrap(title.removeprefix('《').removesuffix('》'),head,1060))
    last=list(wrap(moral,caption,872))
    end=96+len(last)*57 if last else 0
    start=487+92*len(titles)
    pages=[[]]
    y=start
    for i,para in enumerate(parts):
        lines=list(wrap('　　'+para,face,1014))
        extra=end if i==len(parts)-1 else 0
        if pages[-1] and y+len(lines)*66+extra>3310 and len(lines)*66+extra<3000:
            pages.append([])
            y=177
        for j,s in enumerate(lines):
            if y+66+(extra if len(lines)-j<=2 else 0)>3310 and pages[-1]:
                pages.append([])
                y=177
            pages[-1].append((s,y))
            y+=66
        y+=20
    for page,block in enumerate(pages,1):
        bottom=block[-1][1]+108 if block else start
        h=bottom+134+(end if page==len(pages) else 0)
        im=Image.new('RGB',(W,h),PAPER)
        d=ImageDraw.Draw(im)
        if page==1:
            vignette(im)
            for i,line in enumerate(titles):
                d.text((W//2,391+92*i),line,GREEN,head,anchor='mm',stroke_width=1)
            d.text((W//2,start-71),'伊 菈  著',RUST,font(31,'STKAITI.TTF'),anchor='mm')
            for x in (W//2-191,W//2+191):
                d.line((x-77,start-71,x+77,start-71),OCHRE,2)
        else:
            d.text((W//2,101),'寓 言    ·    伊 菈',RUST,caption,anchor='mm')
        for s,pos in block:
            d.text((133,pos+28),s,INK,face,anchor='lm')
        if last and page==len(pages):
            d.rounded_rectangle((108,bottom,W-108,bottom+end),30,'#f3ead0')
            d.line((248,bottom+26,248,bottom+end-26),OCHRE,2)
            for j,c in enumerate('寓意'):
                d.text((180,bottom+end//2-26+52*j),c,RUST,font(42,'STZHONGS.TTF'),anchor='mm')
            for j,s in enumerate(last):
                d.text((282,bottom+75+j*57),s,GREEN,caption,anchor='lm')
        d.text((W//2,h-69),f'❧   {page:02}  /  {len(pages):02}   ❧',GREEN,font(27,'seguisym.ttf'),anchor='mm')
        yield im
