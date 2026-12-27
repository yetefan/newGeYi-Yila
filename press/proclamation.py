"""A feather dispatch on bound wooden slips."""
import math
import random

from PIL import Image, ImageDraw

from .layout import columns, vertical, font

H = 1490
PITCH = 88
DARK = '#291a12'
BONE = '#ffe4a3'


def slip(im,x,width,rng,red=False):
    d = ImageDraw.Draw(im)
    y0,y1 = 24+rng.randint(-6,6),H-24+rng.randint(-6,6)
    left,right = x-width//2,x+width//2
    base = (143,39,23) if red else (233,191,126)
    tone = rng.randint(-7,7)
    d.rounded_rectangle((left,y0,right,y1),radius=8,fill='#975e32',outline='#341d11',width=2)
    for i in range(3,width-2):
        v = tone+int(5*math.sin(i/9))+rng.randint(-4,4)
        v -= int(46*math.exp(-min(i,width-i)/5))
        d.line((left+i,y0+4,left+i,y1-5),tuple(c+v for c in base))
    d=ImageDraw.Draw(im,'RGBA')
    for _ in range(105):
        a,b=rng.randint(left+6,right-6),rng.randint(y0+4,y1-24)
        length=min(y1-6-b,rng.randint(35,560))
        d.line([(a+2*math.sin(j/60),b+j) for j in range(0,length,6)],
               (71,29,4,rng.randint(5,22)),1)
    d.line((left+5,y0+9,left+5,y1-7),(255,233,180,118),2)
    d.line((left+6,y0+5,right-6,y0+5),(255,236,190,120),2)


def cords(im,joins):
    d=ImageDraw.Draw(im)
    for y in (82,H-82):
        for off in (-9,9):
            b=y+off
            d.line((0,b+4,im.width,b+4),'#40291e',17)
            d.line((0,b,im.width,b),'#765032',15)
            for x in range(-10,im.width,8):
                d.line((x,b+6,x+6,b-6),'#b98650',5)
                d.line((x,b+4,x+5,b-5),'#d0a266',2)
        for x in joins:
            for a in (-1,1):
                d.line((x-10,y+a*18,x+10,y-a*18),'#412815',10)
                d.line((x-10,y+a*18,x+10,y-a*18),'#ab793e',6)


def feather(d,x,y):
    # Cut barbs and a bent shaft.
    for i in range(132):
        a=x+int(17*math.cos(i/63))
        spread=math.sin(i*math.pi/132)**.65
        for sign in (-1,1):
            if (i+sign*7)%41 in (0,1,2):
                continue
            d.line((a,y+i,a+sign*spread*29,y+i-36*spread),BONE,2)
    d.line([(x+int(17*math.cos(i/63)),y+i) for i in range(160)],'#522014',4)
    d.line([(x+int(17*math.cos(i/63))+2,y+i) for i in range(160)],BONE,2)


def paragraph_slips(text):
    """Keep punctuation with its clause and avoid nearly empty final slips."""
    tokens = [t for line in columns(text,22) for t in line]
    best = {len(tokens):(0,0,None)}
    for i in reversed(range(len(tokens))):
        length=0
        options=[]
        for j in range(i,len(tokens)):
            tok,n=tokens[j]
            length+=n
            if length>22:
                break
            if j+1 not in best:
                continue
            count,cost,_=best[j+1]
            penalty=0
            if j+1<len(tokens):
                if tokens[j+1][0] in '。！？、，：；”》）' or tok in '“（《':
                    penalty=1000
                elif tok not in '。！？、，：；”》）':
                    penalty=32
            options.append((count+1,cost+(22-length)**2+penalty,j+1))
        best[i]=min(options)
    start=0
    while start<len(tokens):
        end=best[start][2]
        yield tokens[start:end]
        start=end


def proclamation(title,body,number,date):
    title = title.removeprefix('《').removesuffix('》')
    heads = list(columns(title,14))
    cols = [line for p in body.splitlines() for line in paragraph_slips(p.removeprefix('## '))]
    pages = math.ceil(len(cols)/25)
    span = math.ceil(len(cols)/pages)
    for page in range(pages):
        block = cols[page*span:(page+1)*span]
        start = 138
        rail = start+len(block)*PITCH
        w = rail+len(heads)*126+28
        im = Image.new('RGB',(w,H),DARK)
        d = ImageDraw.Draw(im)
        rng = random.Random(10+page)
        slip(im,81,106,rng)
        joins=[start+i*PITCH for i in range(len(block)+1)]
        for i,col in enumerate(block):
            x = rail-i*PITCH-PITCH//2
            slip(im,x,84,rng)
            vertical(im,x,138,col,47,55,'#23170e')
        for i,col in enumerate(heads):
            x=w-91-i*126
            slip(im,x,122,rng,True)
            feather(d,x,143)
            vertical(im,x,324,col,64,73,BONE)
        vertical(im,81,154,[(c,1) for c in '伊菈撰'],46,57,DARK)
        d.rectangle((43,374,119,523),outline='#962b18',width=5)
        d.rectangle((50,381,112,516),outline='#962b18',width=2)
        vertical(im,81,389,[('传',1),('檄',1)],53,60,'#962b18')
        vertical(im,81,1000,[(c,1) for c in '第'+str(number)+'号'],29,35,DARK)
        d.text((81,H-172),f'{page+1}/{pages}',DARK,font(29,'georgia.ttf'),anchor='mm')
        cords(im,joins)
        yield im
