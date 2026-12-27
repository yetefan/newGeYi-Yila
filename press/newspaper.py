"""Fictional daily paper. The masthead, dateline and column breaks are local."""
from datetime import datetime
import math
import re
from PIL import Image, ImageDraw

from .layout import font, wrap, INK

RED = '#ac231b'
BOLD = 'msyhbd.ttc'
WIDTH = 1800
LEFT = 78
RIGHT = WIDTH-LEFT
SPAN = RIGHT-LEFT


def masthead(draw, date, number, page, pages):
    stamp = datetime.strptime(date,'%Y.%m.%d')
    weekday = '一二三四五六日'[stamp.weekday()]
    draw.text((LEFT-8,119),'星檐日报',RED,font(146,'STXINGKA.TTF'),anchor='lm',stroke_width=2)
    draw.text((LEFT+291,222),'X I N G Y A N     D A I L Y',INK,font(27,'georgia.ttf'),anchor='mm')
    draw.line((733,65,733,230),INK,2)
    draw.text((804,99),f'{stamp.year}年{stamp.month}月{stamp.day}日   星期{weekday}',
              INK,font(39,'STZHONGS.TTF'),anchor='lm')
    draw.text((805,189),f'总第 {number:04} 期     本期共 {pages} 版',INK,font(32),anchor='lm')
    draw.line((1356,65,1356,230),INK,2)
    draw.text((1430,143),f'{page:02}',RED,font(114,'georgia.ttf'),anchor='lm')
    draw.text((RIGHT,150),'群闻',INK,font(55,'simkai.ttf'),anchor='rm',stroke_width=1)
    draw.line((LEFT,271,RIGHT,271),RED,10)
    draw.line((LEFT,284,RIGHT,284),RED,2)


def headline_lines(text,face):
    width = face.getlength(text)
    if 513 < width <= 1026:
        breaks = []
        for i in range(1,len(text)):
            a,b = text[:i],text[i:]
            if b[0] in '，。：、！？' or (a[-1].isascii() and b[0].isascii()):
                continue
            left,right = face.getlength(a),face.getlength(b)
            if max(left,right)>513:
                continue
            bonus = 240 if a[-1] in '，：、' else 135 if a[-1]=='的' else 0
            breaks.append((abs(left-right)-bonus,a,b))
        if breaks:
            return min(breaks)[1:]
    return wrap(text,face,513)


def typeset(parts):
    rows = []
    for para in parts:
        heading = para.startswith('## ') or (
            len(para)<=24 and not re.search(r'[。！？；：”]$',para))
        face = font(36,BOLD) if heading else font(34)
        text = para.removeprefix('## ') if heading else '　　'+para
        for line in headline_lines(text,face) if heading else wrap(text,face,513):
            rows.append((line,face,heading))
    return rows


def split_columns(rows):
    # Allow one or two spare lines to keep headings with the following text.
    count = max(1,math.ceil(len(rows)/138))*3
    for i in range(count):
        n = math.ceil(len(rows)/(count-i))
        if n<len(rows):
            if n+1<len(rows) and rows[n+1][2] and not rows[n][2]:
                n+=1
            while n>1 and rows[n-1][2]:
                n-=1
        yield rows[:n]
        rows = rows[n:]


def newspaper(title,body,number,date):
    parts = [p.strip() for p in body.splitlines() if p.strip()]
    sub = parts.pop(0) if parts and parts[0].startswith('——') else ''
    lead = parts.pop(0) if parts and len(parts[0])<260 and not parts[0].startswith('## ') else ''
    front = []
    for text,face,step in [(title,font(92,BOLD),128),(sub,font(49,'STZHONGS.TTF'),79)]:
        front.extend((s,face,step) for s in wrap(text,face,SPAN-40))
    leadface = font(38,'simkai.ttf')
    intro = list(wrap(lead,leadface,SPAN-45))
    columns = list(split_columns(typeset(parts)))
    pages = len(columns)//3
    for i in range(pages):
        group = columns[i*3:i*3+3]
        y = 321
        if not i:
            top = y+sum(h for _,_,h in front)+47
            if intro:
                top+=len(intro)*54+44
        else:
            top = y
        bottom = top+max(map(len,group))*52
        im = Image.new('RGB',(WIDTH,bottom+116),'#fcfaf3')
        d = ImageDraw.Draw(im)
        masthead(d,date,number,i+1,pages)
        if not i:
            for line,face,h in front:
                d.text((WIDTH//2,y+h//2),line,INK,face,anchor='mm')
                y+=h
            y+=24
            if intro:
                d.line((LEFT,y,RIGHT,y),INK,3)
                y+=20
                for line in intro:
                    d.text((LEFT+18,y+27),line,INK,leadface,anchor='lm',stroke_width=1)
                    y+=54
                y+=24
            d.line((LEFT,y,RIGHT,y),INK,2)
        for k,col in enumerate(group):
            x = LEFT+565*k
            if k and col:
                d.line((x-26,top,x-26,bottom),'#78736a',2)
            for j,(line,face,heading) in enumerate(col):
                d.text((x+(257 if heading else 0),top+26+j*52),line,INK,face,
                       anchor='mm' if heading else 'lm')
        d.line((LEFT,bottom+15,RIGHT,bottom+15),INK,4)
        d.text((RIGHT,bottom+60),'本报记者  伊菈',INK,font(30,'simkai.ttf'),anchor='rm')
        yield im
