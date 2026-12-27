"""Stitched notebook with an indigo title slip and a vermilion end note."""
import math
import re

from PIL import Image, ImageDraw

from .layout import columns, font, vertical

BLUE = '#223d4d'
RUST = '#ad4432'
PAPER = '#f6eed8'


def bamboo(d):
    def leaf(x,y,dx,dy):
        radius = math.hypot(dx,dy)
        a,b = -dy*10/radius,dx*10/radius
        d.polygon([(x,y),(x+dx*.38+a,y+dy*.38+b),(x+dx*.72+a*.65,y+dy*.72+b*.65),
                   (x+dx,y+dy),(x+dx*.54-a*.45,y+dy*.54-b*.45)],'#61766c')
    d.line([(0,14),(92,42),(164,55),(250,62),(321,57)],'#52695f',5)
    d.line([(80,38),(120,16),(193,0)],'#52695f',3)
    for x,y in [(92,42),(170,55),(254,62)]:
        leaf(x,y,40,65)
        leaf(x,y,82,35)
        leaf(x,y,64,-39)
        leaf(x,y,-14,50)
    leaf(311,58,102,-20)
    leaf(311,58,78,40)


def binding(d,w,h):
    d.rectangle((w-82,0,w,h),BLUE)
    d.line((w-90,0,w-90,h),'#b2a586',2)
    for delta,color in [(3,'#121d23'),(0,'#e1cf9f')]:
        x = w-56+delta
        d.line((x,0,x,h),color,6)
        for y in (70,h//3,h*2//3,h-70):
            d.line((x,y+delta,w,y+delta),color,6)
            d.ellipse((x-5,y-5,x+5,y+5),color)


def write_column(im,x,top,col,note):
    size,step,color = (39,46,RUST) if note else (46,54,BLUE)
    d = ImageDraw.Draw(im)
    for tok,n in col:
        if tok in '“”‘’':
            sign = 1 if tok in '“‘' else -1
            a,b = x+sign*14,top+step//2-sign*11
            d.line([(a-sign*19,b),(a,b),(a,b+sign*19)],color,4)
        elif tok in '。，、':
            y = top+6
            if tok=='。':
                d.ellipse((x+9,y,x+19,y+10),outline=RUST,width=3)
            else:
                d.line((x+17,y,x+11,y+10),RUST,4)
        else:
            vertical(im,x,top,[(tok,n)],size,step,color)
        top += step*n


def spreads(body):
    groups = []
    for para in body.splitlines():
        p = para.strip().removeprefix('## ')
        if p:
            note = bool(re.match(r'^(?:录者按|按语|笔者按|编者按|按)[：:]',p))
            groups.append([(c,note) for c in columns(p,28 if note else 25)])
    pages = []
    current = []
    for group in groups:
        if len(current)>=15 and len(current)+len(group)>19:
            pages.append(current)
            current = []
        current.extend(group)
        while len(current)>=19:
            pages.append(current[:19])
            current = current[19:]
    if current:
        pages.append(current)
    return pages


def anecdotes(title,body,number,date):
    title = title.removeprefix('《').removesuffix('》')
    series,_,story = title.rpartition('·')
    if len(series)>8 or len(story)>10:
        series,story = '',title
    heads = list(columns(story or title,16))
    pages = spreads(body)
    count = max(10,max(map(len,pages)))
    w,h = 416+count*78+(len(heads)-1)*78,1610
    right = w-334-(len(heads)-1)*78
    for page,block in enumerate(pages,1):
        im = Image.new('RGB',(w,h),PAPER)
        d = ImageDraw.Draw(im)
        bamboo(d)
        binding(d,w,h)
        d.line((65,137,right,137),BLUE,4)
        d.line((65,150,right,150),BLUE,1)
        d.line((65,1515,right,1515),BLUE,3)
        d.text((right,86),f'第 {number:04} 卷     ·     伊菈 辑录',BLUE,font(34,'STKAITI.TTF'),anchor='rm')
        d.text((65,1559),f'{page}  /  {len(pages)}',BLUE,font(32,'georgia.ttf'),anchor='lm')
        d.rectangle((right+36,80,w-133,1492),BLUE)
        d.rectangle((right+46,90,w-143,1482),outline='#c7b78b',width=2)
        if series:
            small = next(columns(series,10))
            vertical(im,w-216,149,small,41,52,'#dfcca0')
            rule = 195+52*sum(n for _,n in small)
            d.line((w-257,rule,w-175,rule),'#dfcca0',2)
        for i,col in enumerate(heads):
            vertical(im,w-216-i*78,rule+60 if series else 145,col,65,75,PAPER)
        spacing = min(94,(right-65)/len(block))
        for k,(col,note) in enumerate(block):
            x = round(right-(k+0.5)*spacing)
            if k:
                edge = round(right-k*spacing)
                d.line((edge,164,edge,1500),'#d9c7ab',1)
            write_column(im,x,199 if note else 158,col,note)
        yield im
