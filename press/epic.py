"""Illuminated epic with a lyre frontispiece and decorated chapter initials."""
from math import cos, sin, pi
import re
from PIL import Image, ImageDraw

from .layout import font, wrap

NAVY = '#132746'
GOLD = '#dab36a'
OCHRE = '#996c2c'
PAPER = '#fff6df'
INK = '#242333'
W = 1360
LEFT = 122
SPAN = W - 2*LEFT
CHAPTER = re.compile(r'^(?:##\s+|第[一二三四五六七八九十百零〇两0-9]+[章节歌卷幕])')


def star(d,x,y,r,color=GOLD):
    d.polygon([(x+cos(i*pi/4)*s,y+sin(i*pi/4)*s)
               for i in range(8) for s in [r if i%2==0 else r*.31]],color)


def crest(d):
    x = W//2
    for radius in (88,96):
        d.arc((x-radius,32-radius+87,x+radius,119+radius),205,335,GOLD,2)
    for k in range(-4,5):
        d.line((x+k*9,85,x+k*6,151),GOLD,3)
    d.line((x-61,85,x+61,85),GOLD,6)
    for side in (-1,1):
        a = x+side*64
        d.arc((a-14,49,a+14,77),0,360,GOLD,6)
        d.line([(a,76),(x+side*53,110),(x+side*49,146),
                (x+side*30,161),(x,169)],GOLD,9)
        for k in range(9):
            b = x+side*(120+k*53)
            star(d,b,117,13 if k%3==0 else 6)
        for k in range(33):
            b = x+side*(123+k*14)
            d.ellipse((b,76+18*sin(k*.45),b+3,79+18*sin(k*.45)),GOLD)
    d.polygon([(x-40,136),(x+40,136),(x+30,165),(x,178),(x-30,165)],GOLD)
    star(d,x,155,15,NAVY)


def letter(im,x,y,c):
    d=ImageDraw.Draw(im)
    d.rectangle((x,y,x+110,y+110),NAVY,outline=OCHRE,width=3)
    d.rectangle((x+7,y+7,x+103,y+103),outline=GOLD,width=2)
    for i in (12,98):
        for j in (12,98):
            star(d,x+i,y+j,10)
    d.text((x+55,y+53),c,GOLD,font(78,'STZHONGS.TTF'),anchor='mm')


def paragraphs(body):
    groups = []
    f = font(39)
    for p in (s.strip() for s in body.splitlines() if s.strip()):
        if CHAPTER.match(p):
            groups.append([(s,94,0,None) for s in wrap(p.removeprefix('## '),font(46,'STZHONGS.TTF'),SPAN-170)])
            continue
        if not groups:
            groups.append([])
        group = groups[-1]
        initial = not group or group[-1][1]==94
        if initial and len(p)>2 and not p[0].isascii() and p[0] not in '“「《（':
            remaining = p[1:]
            for i in range(2):
                s=next(wrap(remaining,f,SPAN-135),'')
                group.append((s,62,135,p[0] if not i else None))
                remaining=remaining[len(s):]
        else:
            remaining = '　　'+p
        group.extend((s,62,0,None) for s in wrap(remaining,f,SPAN))
        group.append(('',16,0,None))
    return groups


def paginate(groups,limit):
    pages = []
    current = []
    used = 0
    for group in groups:
        length = sum(row[1] for row in group)
        if current and used+length>limit and (length<=limit or used>limit-320):
            pages.append(current)
            current,used = [],0
        for line in group:
            if current and used+line[1]>limit:
                pages.append(current)
                current,used = [],0
            if line[1]==16 and not current:
                continue
            current.append(line)
            used+=line[1]
    if current:
        pages.append(current)
    return pages


def epic(title,body,number,date):
    heading = font(69,'STZHONGS.TTF')
    titles = list(wrap(title.removeprefix('《').removesuffix('》'),heading,SPAN+22))
    top = 315+94*len(titles)
    groups = paragraphs(body)
    limit = max(800,3240-top)
    pages = paginate(groups,limit)
    # Balance entire chapters across the minimum number of pages.
    low = max((sum(row[1] for row in g) for g in groups),default=0)
    while low<limit and len(pages)>1:
        middle = (low+limit)//2
        trial = paginate(groups,middle)
        if len(trial)>len(pages):
            low=middle+1
        else:
            pages=trial
            limit=middle
    for page,block in enumerate(pages,1):
        h = top+sum(row[1] for row in block)+151
        im = Image.new('RGB',(W,h),NAVY)
        d = ImageDraw.Draw(im)
        d.rectangle((32,32,W-32,h-32),outline=GOLD,width=3)
        d.rectangle((44,44,W-44,h-44),outline=GOLD,width=1)
        for x in (38,W-38):
            for y in (38,h-38):
                star(d,x,y,27)
        crest(d)
        for i,s in enumerate(titles):
            d.text((W//2,228+i*94),s,'#ffe5ac',heading,anchor='mm')
        d.text((W//2,top-98),f'伊 菈  著     ·     第 {number:04} 卷',GOLD,font(27),anchor='mm')
        d.rectangle((72,top-50,W-72,h-111),PAPER,outline=GOLD,width=4)
        d.rectangle((82,top-40,W-82,h-121),outline=OCHRE,width=1)
        y = top-14
        for s,step,offset,first in block:
            if step==94:
                f=font(46,'STZHONGS.TTF')
                d.text((W//2,y+41),s,NAVY,f,anchor='mm',stroke_width=1)
                pad=f.getlength(s)/2+38
                for side in (-1,1):
                    a=W//2+side*pad
                    star(d,a,y+42,13,OCHRE)
                    d.line((a+side*20,y+42,W//2+side*(SPAN//2),y+42),OCHRE,2)
            elif step==62:
                if first:
                    letter(im,LEFT,y+6,first)
                d.text((LEFT+offset,y+30),s,INK,font(39),anchor='lm')
            y+=step
        d.text((W//2,h-77),f'{page:02}   /   {len(pages):02}',GOLD,font(29,'georgia.ttf'),anchor='mm')
        yield im
