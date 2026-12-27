"""Mobile feature article. Keep the suspense and reveal in the same column."""
import math
from PIL import Image, ImageDraw

from .layout import font, wrap

W = 1216
LEFT = 86
SPAN = W-LEFT*2
BLACK = '#1e2025'
RED = '#ce3825'
BOLD = 'msyhbd.ttc'


def highlights(paras):
    marks = [i for i,p in enumerate(paras) if p.startswith('## ')]
    if marks:
        return set(marks[:4])
    # Unmarked manuscripts: allow one short, emphatic sentence per section.
    result = set()
    for start in range(0,len(paras),max(9,math.ceil(len(paras)/4))):
        end = min(start+max(9,math.ceil(len(paras)/4)),len(paras))
        choices = []
        for i in range(start,end):
            s = paras[i]
            if 5<=len(s)<=23 and s.endswith(('？','！','？”','！”')) and all(i-k>=6 for k in result):
                choices.append((3*('！' in s)+2*s.startswith('“')+int(i==0),-i))
        if choices:
            result.add(-max(choices)[1])
    return result


def article(body):
    paras = [s.strip() for s in body.splitlines() if s.strip()]
    marks = highlights(paras)
    rows = []
    for i,para in enumerate(paras):
        strong = i in marks
        face = font(45,BOLD) if strong else font(40,'msyh.ttc')
        lines = list(wrap(para.removeprefix('## '),face,SPAN-44 if strong else SPAN))
        for j,s in enumerate(lines):
            last = j+1==len(lines)
            h = (72 if strong else 65)+(29 if last else 0)
            rows.append((s,strong,h,last))
    return rows


def pages(rows,header):
    # Balance page lengths; prefer boundaries away from a question or a lead-in.
    total = sum(r[2] for r in rows)+header-165
    count = max(1,math.ceil(total/3060))
    target = total/count
    start = 0
    y = header
    best = None
    for i,(s,strong,h,last) in enumerate(rows):
        if i>start and (y+h>3440 or (count>1 and y>target+370)):
            cut = best[1] if best else i
            yield rows[start:cut]
            start = cut
            count -= 1
            y = 165+sum(r[2] for r in rows[start:i])
            best = None
        y+=h
        penalty = 0 if last else 600
        if strong or s.endswith(('？','：','？”')):
            penalty+=240
        score = abs(y-165-target)+penalty
        if best is None or score<best[0]:
            best=(score,i+1)
    if start<len(rows):
        yield rows[start:]


def feature(title,body,number,date):
    title = title.removeprefix('《').removesuffix('》')
    head = font(71,BOLD)
    titles = list(wrap(title,head,SPAN))
    if len(titles)==2:
        for size in (71,69,67,65):
            candidate=font(size,BOLD)
            cuts=[i for i,c in enumerate(title,1) if c in '，、！？：。' and
                  min(i,len(title)-i)>=len(title)*.28 and
                  max(candidate.getlength(title[:i]),candidate.getlength(title[i:]))<=SPAN]
            if cuts:
                cut=min(cuts,key=lambda i:abs(len(title)-2*i))
                head,titles=candidate,[title[:cut],title[cut:]]
                break
    header = 257+101*len(titles)
    blocks = list(pages(article(body),header))
    for page,block in enumerate(blocks,1):
        y = header if page==1 else 165
        height = y+sum(row[2] for row in block)+95
        im = Image.new('RGB',(W,height),'#ffffff')
        d = ImageDraw.Draw(im)
        if page==1:
            for j,line in enumerate(titles):
                d.text((LEFT,114+101*j),line,BLACK,head,anchor='lm')
            at = header-112
        else:
            at = 69
        d.rounded_rectangle((LEFT,at-28,LEFT+98,at+30),9,'#ffefe9')
        d.text((LEFT+49,at),'原创',RED,font(29,BOLD),anchor='mm')
        d.text((LEFT+125,at),'伊菈', '#425e80',font(34,BOLD),anchor='lm')
        d.text((LEFT+232,at),date.replace('.',' / '),'#71757c',font(30,'msyh.ttc'),anchor='lm')
        d.text((W-LEFT,at),f'第 {number:04} 期', '#71757c',font(30,'msyh.ttc'),anchor='rm')
        d.line((LEFT,y-40,W-LEFT,y-40),'#e3e3e3',2)
        for s,strong,h,last in block:
            if strong:
                f = font(45,BOLD)
                d.rectangle((LEFT,y+7,LEFT+9,y+62),RED)
                d.rectangle((LEFT+36,y+47,LEFT+36+round(f.getlength(s)),y+62),'#ffedac')
                d.text((LEFT+36,y+33),s,BLACK,f,anchor='lm')
            else:
                d.text((LEFT,y+31),s,BLACK,font(40,'msyh.ttc'),anchor='lm')
            y+=h
        d.line((LEFT,y+27,W-LEFT-145,y+27),'#e4e6e9',6)
        d.line((LEFT,y+27,LEFT+(SPAN-145)*page/len(blocks),y+27),RED,6)
        d.text((W-LEFT,y+27),f'{page:02} / {len(blocks):02}',BLACK,font(29,BOLD),anchor='rm')
        yield im
