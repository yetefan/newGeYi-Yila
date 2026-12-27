"""Short fiction, with a two-ink frontispiece and paragraph-aware pagination."""
from PIL import Image, ImageDraw
from .layout import font, wrap

INK = '#242124'
RED = '#ae3927'
PAPER = '#fffaf0'
W = 1280
L = 111
SPAN = W-2*L


def woodcut(im, y):
    art = Image.new('RGB',(640,500),PAPER)
    d = ImageDraw.Draw(art)
    d.ellipse((202,71,495,364),RED)
    for i in range(10):
        d.line((160,224+i*13,510,224+i*13),PAPER,2+i)
    for sign in (-1,1):
        def shape(coords, color):
            d.polygon([(318+sign*x,b) for x,b in coords],color)
        shape([(0,392),(257,323),(300,420),(12,466),(0,456)],INK)
        for k in range(5):
            shape([(1,403),(238,293-k*19),(270,400-k*11),(91,414-k*9),(1,446)],PAPER)
            shape([(1,397),(237,285-k*19),(267,392-k*11),(91,407-k*9),(1,440)],INK)
        shape([(2,394),(52,316),(147,225),(227,190),(255,330),(150,341),(69,376),(2,435)],PAPER)
        for k in range(7):
            x = 56+k*23
            d.line([(318+sign*x,337-k*15),(318+sign*(x+16),375-k*7)],INK,3)
    for x,b,r in [(318,305,65),(385,189,48),(473,106,35),(558,53,22)]:
        pts=[(x-r,b),(x-r*.44,b-r),(x+r,b-r*.62),(x+r*.25,b+r*.38)]
        d.polygon(pts,PAPER,INK,5)
        for j in range(1,4):
            d.line((x-r*.36-j*r*.1,b-r*.81+j*r*.23,x+r*.65-j*r*.14,b-r*.54+j*r*.23),INK,3)
    im.paste(art.resize((320,250),Image.Resampling.LANCZOS),(W-L-306,y))


def blocks(body):
    f = font(40)
    for p in body.splitlines():
        p=p.strip()
        if not p:
            continue
        heading=p.startswith('## ')
        text=p[3:] if heading else '　　'+p
        face=font(43,'STZHONGS.TTF') if heading else f
        lines=list(wrap(text,face,SPAN))
        while lines:
            take=len(lines) if len(lines)<=35 else min(35,len(lines)-2)
            yield lines[:take],heading,take==len(lines)
            lines=lines[take:]


def paginate(items,first):
    # Choose the fewest pages, then minimise uneven page lengths and split dialogue.
    best={len(items):(0,0,[])}
    for i in reversed(range(len(items))):
        choices=[]
        height=0
        for j in range(i,len(items)):
            lines,heading,end=items[j]
            height+=len(lines)*65+(14 if end else 0)
            limit=3370-(first if not i else 150)
            if height>limit and j>i:
                break
            count,cost,rest=best[j+1]
            penalty=0
            if j+1<len(items):
                following=items[j+1][0][0].strip()
                if heading or lines[-1].endswith(('？','？”','：')):
                    penalty=1500000
                elif following.startswith(('“','「')) and len(lines)<=2:
                    penalty=500000
            choices.append((count+1,cost+(limit-height)**2+penalty,[items[i:j+1]]+rest))
        best[i]=min(choices,key=lambda a:a[:2])
    return best[0][2]


def fiction(title,body,number,date):
    title=title.removeprefix('《').removesuffix('》')
    face=font(82,'STZHONGS.TTF')
    titles=list(wrap(title,face,730))
    first=370+104*len(titles)
    pages=paginate(list(blocks(body)),first)
    for page,group in enumerate(pages,1):
        top=first if page==1 else 150
        h=top+sum(len(lines)*65+(14 if end else 0) for lines,_,end in group)+120
        im=Image.new('RGB',(W,h),PAPER)
        d=ImageDraw.Draw(im)
        d.rectangle((0,0,20,h),RED)
        d.line((30,0,30,h),INK,2)
        d.rectangle((L,0,L+196,94),INK)
        d.text((L+98,46),'短 篇 小 说',PAPER,font(30,'msyhbd.ttc'),anchor='mm')
        d.text((L+224,51),'F I C T I O N',RED,font(25,'georgia.ttf'),anchor='lm')
        d.text((W-L,51),f'{date}     /     No. {number:04}',INK,font(26,'georgia.ttf'),anchor='rm')
        if page==1:
            woodcut(im,(first-195)//2)
            for i,line in enumerate(titles):
                d.text((L-4,212+104*i),line,RED,face,anchor='lm',stroke_width=2)
            d.text((L,first-133),'文  ／  伊菈',INK,font(36,'STKAITI.TTF'),anchor='lm')
        d.line((L,top-39,W-L,top-39),INK,4)
        d.line((L,top-30,W-L,top-30),INK,1)
        y=top
        for lines,heading,end in group:
            for line in lines:
                if heading:
                    d.text((W//2,y+31),line,RED,font(43,'STZHONGS.TTF'),anchor='mm')
                else:
                    d.text((L,y+31),line,INK,font(40),anchor='lm')
                y+=65
            if end:
                y+=14
        d.line((L,h-94,W-L,h-94),INK,2)
        d.text((L,h-52),next(wrap(title,font(24),860)),INK,font(24),anchor='lm')
        d.text((W-L,h-52),f'{page:02}   /   {len(pages):02}',RED,font(28,'georgia.ttf'),anchor='rm')
        yield im
