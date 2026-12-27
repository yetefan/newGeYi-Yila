"""Single-column lyrical prose with a procedurally drawn lakeside vignette."""
import math
import random

from PIL import Image, ImageDraw

from .layout import font, wrap

PAPER = '#fbf8ef'
INK = '#283b3c'
TEAL = '#396963'
W = 1290


def lake(im,y):
    rng = random.Random(83)
    d = ImageDraw.Draw(im,'RGBA')
    d.ellipse((944,y-263,1088,y-119),'#e79b75')
    for layer,color in enumerate(('#d9dfcf','#b0c9bd','#82aba1','#4b827b')):
        phase = rng.random()*5
        ridge = []
        rough = 0
        for x in range(W):
            rough = .91*rough+rng.uniform(-2,2)
            v = (0.46*math.sin(x/110+phase)+.23*math.sin(x/57+phase)+
                 .10*math.sin(x/19)+.05*math.cos(x/6))
            high = (200-37*layer)*(.77+.47*v)*(.12+abs(x-620)/640)
            ridge.append((x,y-int(high+rough)))
        d.polygon(ridge+[(W,y),(0,y)],color)
        for k in range(60):
            d.line((0,y-k,W,y-k),(251,248,239,round(90*(1-k/60))))
    for j in range(115):
        d.line((0,y+j,W,y+j),(103,161,152,round(70*(1-j/115))))
    for _ in range(210):
        a,b = rng.randrange(W),rng.randrange(110)
        d.line((a,y+b,a+rng.randrange(9,115),y+b),(255,253,232,140),2)
    for _ in range(55):
        a,b = rng.gauss(1016,26),rng.randrange(78)
        d.line((a,y+b,a+rng.randrange(4,23),y+b),(226,146,91,100),2)
    x = 739
    d.polygon([(x-65,y+21),(x+50,y+25),(x+68,y+19),(x+45,y+35),(x-47,y+34)],INK)
    d.line((x,y-77,x,y+29),INK,3)
    d.polygon([(x+4,y-70),(x+7,y+16),(x+49,y+12)],'#fff3d4')
    d.polygon([(x-5,y-54),(x-5,y+17),(x-39,y+14)],'#e7c194')
    d.line((x-80,y+39,x+68,y+39),TEAL,2)
    for x,dy,r in [(556,-132,16),(610,-161,20),(665,-141,12),(696,-185,10)]:
        d.line([(x-r,y+dy-6),(x-5,y+dy-4),(x,y+dy+2),
                (x+5,y+dy-4),(x+r,y+dy-9)],INK,3)


def essay(title,body,number,date):
    heading = font(84,'STXINGKA.TTF')
    titles = list(wrap(title.removeprefix('《').removesuffix('》'),heading,1085))
    top = 490+104*len(titles)
    face = font(39,'STZHONGS.TTF')
    groups = []
    for p in body.splitlines():
        p=p.strip().removeprefix('## ')
        if p:
            groups.append(list(wrap('　　'+p,face,1054)))
    height = sum(len(g)*66+28 for g in groups)
    count = max(1,math.ceil(height/max(600,3500-top)))
    target = math.ceil(height/count)
    pages = [[]]
    used = 0
    for g in groups:
        size = len(g)*66+28
        if used and (used+size>3500-top or (used+size/2>target and len(pages)<count)):
            pages.append([])
            used=0
        for s in g:
            if used+66>3500-top and pages[-1]:
                pages.append([])
                used=0
            pages[-1].append((s,used))
            used+=66
        used+=28
    for i,block in enumerate(pages,1):
        start = top if i==1 else 185
        h = start+block[-1][1]+208
        im = Image.new('RGB',(W,h),PAPER)
        d = ImageDraw.Draw(im)
        if i==1:
            lake(im,top-166)
            for k,line in enumerate(titles):
                d.text((98,118+k*104),line,INK,heading,anchor='lm')
            d.text((117,top-379),'文  /  伊菈',TEAL,font(32,'STKAITI.TTF'),anchor='lm')
        else:
            d.text((118,94),'伊菈  /  散文',TEAL,font(32,'STKAITI.TTF'),anchor='lm')
            d.line((118,135,W-118,135),'#a1b3a5',2)
        for line,pos in block:
            d.text((118,start+30+pos),line,INK,face,anchor='lm')
        d.line((118,h-102,W-118,h-102),'#a1b3a5',2)
        d.text((118,h-62),f'{date}     No. {number:04}',TEAL,font(26,'georgia.ttf'),anchor='lm')
        d.text((W-118,h-62),f'{i}    /    {len(pages)}',TEAL,font(26,'georgia.ttf'),anchor='rm')
        yield im
