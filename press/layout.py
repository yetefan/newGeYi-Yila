"""Print layouts. Each page is rendered from public fields only."""
from functools import lru_cache
from pathlib import Path
import math
from ..presentation.fonts import resolve
import re

from PIL import Image, ImageDraw, ImageFont

INK = '#24231f'
RED = '#cc3525'
PAPER = '#fff8e6'


@lru_cache(64)
def font(size, face='simsun.ttc'):
    for name in (face, 'msyh.ttc', 'simhei.ttf'):
        path = Path(resolve(name))
        if path.exists():
            return ImageFont.truetype(str(path), size)
    from ..presentation.theme import font as fallback
    return fallback(size)


def wrap(text, f, width):
    line = ''
    for token in re.findall(r'[A-Za-z0-9]+|.', text):
        if f.getlength(token) > width:
            for c in token:
                if f.getlength(line+c) > width:
                    yield line
                    line = ''
                line += c
            continue
        if line and f.getlength(line+token) > width:
            cut = len(line)
            while cut > 1 and (line[cut-1] in '（《【“‘「『' or
                               (line[cut:] + token)[0] in '，。！？、：；）》】”’」』…,.!?'):
                cut -= 1
            yield line[:cut]
            line = line[cut:]
        line += token
    if line:
        yield line


def orbit(im, x, y):
    # A small two-ink, screen-printed planet.
    badge = Image.new('RGBA', (600, 480))
    d = ImageDraw.Draw(badge)
    d.ellipse((140, 80, 460, 400), RED)
    for i in range(120, 400, 16):
        for j in range(140, 460, 16):
            if (j-300)**2 + (i-240)**2 < 150**2 and i+j > 535:
                d.ellipse((j, i, j+6, i+6), INK)
    d.arc((25, 167, 575, 313), 0, 180, PAPER, 30)
    d.arc((25, 167, 575, 313), -55, 235, INK, 10)
    for a,b,r in [(90,115,38),(495,355,23),(500,120,14)]:
        d.polygon([(a+r*u,b+r*v) for u,v in [(0,-1),(.2,-.2),(1,0),(.2,.2),
                                               (0,1),(-.2,.2),(-1,0),(-.2,-.2)]],INK)
    badge = badge.rotate(24, Image.Resampling.BICUBIC).resize((280,224), Image.Resampling.LANCZOS)
    im.paste(badge, (x,y), badge)


def magazine(title, body, number, date):
    bold = 'msyhbd.ttc'
    heading = font(64, bold)
    width = 810
    lines = list(wrap(title, heading, width))
    start = 218 + len(lines)*90
    pages = [[]]
    y = start
    for para in body.splitlines():
        if not para.strip():
            continue
        f = font(38)
        rows = list(wrap('　　' + para.strip(), f, 1050))
        for i, line in enumerate(rows):
            if y + (128 if i==0 and len(rows)>1 else 64) > 3240:
                pages.append([])
                y = 158
            pages[-1].append((y, line, f))
            y += 63
        y += 18
    for page, block in enumerate(pages, 1):
        h = block[-1][0]+215
        im = Image.new('RGB',(1220,h),PAPER)
        d = ImageDraw.Draw(im)
        d.rectangle((0,0,1220,15), RED)
        d.rectangle((78,52,312,115), RED)
        d.text((195,81),'星 外 来 信',PAPER,font(36,bold),anchor='mm')
        d.text((340,82),'文  /  伊菈',INK,font(28,bold),anchor='lm')
        d.text((1142,82),f'{date}     № {number:04}',INK,font(28,bold),anchor='rm')
        d.line((78,136,1142,136),INK,4)
        if page == 1:
            orbit(im,880,148)
            for i,line in enumerate(lines):
                d.text((74,202+i*90),line,INK,heading,anchor='lm')
            d.line((80,start-26,1140,start-26),RED,3)
        for pos,line,f in block:
            d.text((84,pos+30),line,INK,f,anchor='lm')
        d.line((78,h-103,1142,h-103),INK,3)
        d.text((1142,h-61),f'{page:02}   /   {len(pages):02}',RED,font(28,bold),anchor='rm')
        yield im


def columns(text, slots):
    for para in text.splitlines():
        tokens = re.findall(r'[A-Za-z0-9]+|.',para.strip())
        col = []
        used = 0
        for tok in tokens:
            n = math.ceil(font(46,'simkai.ttf').getlength(tok)/54) if tok.isascii() else 1
            if n > slots:
                for c in tok:
                    if used == slots:
                        yield col
                        col,used = [],0
                    col.append((c,1))
                    used += 1
                continue
            if used+n > slots:
                carry = []
                if tok in '。！？、，：；”》）' or col[-1][0] in '“（《':
                    carry.append(col.pop())
                if col:
                    yield col
                col = carry
                used = sum(a[1] for a in col)
            col.append((tok,n))
            used += n
        if col:
            yield col


def vertical(im, x, y, col, size=46, step=54, color='#391c10'):
    d = ImageDraw.Draw(im)
    f = font(size,'simkai.ttf')
    for tok,n in col:
        if len(tok)>1 or tok in '（）《》“”——…':
            tile = Image.new('RGBA',(max(n*step,math.ceil(f.getlength(tok))+6),step))
            ImageDraw.Draw(tile).text((tile.width//2,step//2),tok,color,f,anchor='mm')
            tile = tile.transpose(Image.Transpose.ROTATE_270)
            im.paste(tile,(x-step//2,y),tile)
        elif tok in '，。、':
            d.text((x+10,y+6),tok,color,f,anchor='mm')
        else:
            d.text((x,y+step//2),tok,color,f,anchor='mm')
        y += step*n


def cloud(d,x,y,ink):
    for k in (0,7):
        d.arc((x-19-k,y-22-k,x+19+k,y+16+k),175,360,ink,3)
        d.arc((x+14+k,y-10,x+43+k,y+16+k),220,450,ink,3)
        d.arc((x-41-k,y-10,x-14-k,y+16+k),90,320,ink,3)
        d.line((x-29-k,y+16+k,x+29+k,y+16+k),ink,3)
    d.line((x-66,y+6,x+8,y+6),ink,3)


def silk(w,h):
    import random
    rng = random.Random(14)
    im = Image.new('RGB',(w,h))
    d = ImageDraw.Draw(im)
    for x in range(w):
        a = round(9*math.sin(x/47)+4*math.cos(x/11))+rng.randrange(-5,6)
        d.line((x,0,x,h),(235+a,190+a,87+a))
    d = ImageDraw.Draw(im,'RGBA')
    for y in range(0,h,3):
        d.line((0,y,w,y),(127,65,11,rng.randrange(5,24)))
    for y in range(0,h,135):
        for x in range(70+(y//135%2)*95,w,190):
            cloud(d,x,y,(158,78,11,26))
    for y in (40,h-115):
        d.rectangle((35,y,w-35,y+75),'#926021')
        for x in range(106,w-65,128):
            cloud(d,x,y+37,'#eec566')
        dragon(d,w//2,y+38)
        for off in (4,70):
            d.line((36,y+off,w-36,y+off),'#f9d775',3)
    for x in (10,w-70):
        d.rounded_rectangle((x+6,2,x+54,h-3),9,'#492312')
        for j in range(60):
            a = int(95*math.sin(math.pi*j/60)**2)
            d.line((x+j,30,x+j,h-30),(83+a,37+a//2,18+a//4))
        for y in (32,49,h-56,h-39):
            d.rectangle((x,y,x+59,y+6),'#edbe53')
    return im


def edict(title,body,number,date):
    heads = list(columns(title,11))
    cols = list(decree_lines(body))
    count = math.ceil(len(cols)/29)
    span = math.ceil(len(cols)/count)
    for page in range(count):
        block = cols[page*span:(page+1)*span]
        w = max(1360, 550+len(block)*82+len(heads)*95)
        im = silk(w,1230)
        d = ImageDraw.Draw(im)
        x = w-175
        for col in heads:
            vertical(im,x,185,col,69,76,'#732411')
            x -= 95
        d.line((x+20,168,x+20,1060),'#9f6523',3)
        for col,top in block:
            x -= 82
            vertical(im,x,top,col)
        d.rectangle((160,821,324,985),outline='#a12c15',width=9)
        d.rectangle((173,834,311,972),outline='#a12c15',width=3)
        for i,c in enumerate('伊菈文印'):
            d.text((274-i//2*64,869+i%2*65),c,'#a12c15',font(62,'simkai.ttf'),anchor='mm')
        d.text((193,1039),f'{date}  №{number:04}   {page+1}/{count}',INK,font(23,'msyh.ttc'),anchor='lm')
        yield im

def dragon(d,x,y):
    gold = '#ffdb76'
    d.rectangle((x-222,y-31,x+222,y+31),'#926021')
    d.ellipse((x-9,y-9,x+9,y+9),gold)
    for sign in (-1,1):
        def stroke(coords, width=3):
            d.line([(x+sign*u,y+v) for u,v in coords],gold,width,joint='curve')
        for u in range(66,206,3):
            v = y+int(12*math.sin((u-72)/14))
            r = min(9,(212-u)//3)
            a = x+sign*u
            d.ellipse((a-r,v-r,a+r,v+r),'#926021',gold,2)
        stroke([(23,0),(39,-12),(56,-12),(73,4),(43,7),(30,6),(26,2)],5)
        stroke([(44,-10),(58,-23),(75,-25)])
        stroke([(61,-22),(64,-29)])
        stroke([(23,5),(21,15),(35,20),(51,11)])
        stroke([(27,6),(32,13),(50,11),(54,7)])
        stroke([(83,8),(75,21),(62,22),(55,28)])
        stroke([(65,22),(60,18)])
        stroke([(151,-5),(159,-22),(174,-24)])
        stroke([(163,-23),(168,-29)])
        for k in range(3):
            stroke([(52,-11+k*5),(67,-18+k*6),(82,-17+k*5)])
        a=x+sign*41
        d.ellipse((a-3,y-7,a+3,y-1),gold)


def decree_lines(body):
    """Raise the salutation. Keep clauses together when they fit the column."""
    body = body.strip()
    first,second,body = body.split("\n",2)
    yield next(columns(first,17)),203
    yield next(columns(second,17)),149
    for para in body.splitlines():
        for sentence in re.findall(r'[^。！？]*[。！？]+|[^。！？]+$',para.strip()):
            chunks = [col for clause in re.findall(r'[^，；、：]+[，；、：]*|[，；、：]+',sentence)
                      for col in columns(clause,15)]
            # Minimise ragged ends between clauses, without crossing sentence boundaries.
            best = {len(chunks):(0,[])}
            for i in reversed(range(len(chunks))):
                candidates = []
                line = []
                for j in range(i,len(chunks)):
                    line = line + chunks[j]
                    length = sum(n for _,n in line)
                    if length > 15:
                        break
                    cost,rest = best[j+1]
                    candidates.append((cost+(15-length)**2,[line]+rest))
                best[i] = min(candidates,key=lambda item:item[0])
            for line in best[0][1]:
                yield line,257


def legacy_render(title,body,layout,number,date):
    if layout=='营销号新闻':
        from .feature import feature
        return feature(title,body,number,date)
    if layout=='寓言':
        from .fable import fable
        return fable(title,body,number,date)
    if layout=='檄文':
        from .proclamation import proclamation
        return proclamation(title,body,number,date)
    if layout=='短篇小说':
        from .fiction import fiction
        return fiction(title,body,number,date)
    if layout=='抒情散文':
        from .essay import essay
        return essay(title,body,number,date)
    if layout=='神话史诗':
        from .epic import epic
        return epic(title,body,number,date)
    if layout=='野史':
        from .anecdotes import anecdotes
        return anecdotes(title,body,number,date)
    if layout=='正经新闻':
        from .newspaper import newspaper
        return newspaper(title,body,number,date)
    if layout=='学术论文':
        return journal(title,body,number,date)
    template = {'抽象文学':magazine,'圣旨':edict,'讽刺文学':commentary,'历史传记':biography}[layout]
    return template(title,re.sub(r'^## +','',body,flags=re.M),number,date)

LEGACY = {'抽象文学':'01.3','圣旨':'14.4','讽刺文学':'02.2','学术论文':'03.2','历史传记':'04.1','正经新闻':'05.1','野史':'06.1','神话史诗':'07.1','抒情散文':'08.1','短篇小说':'09.1','檄文':'10.1','寓言':'11.1','营销号新闻':'13.1'}


def nib(im):
    teal = '#114949'
    art = Image.new('RGBA',(300,300))
    d = ImageDraw.Draw(art)
    d.ellipse((35,35,265,265),'#f1bc49')
    for i in range(10):
        d.arc((14+i*6,14+i*6,286-i*6,286-i*6),175,255,teal,3)
    d.polygon([(90,108),(210,108),(220,171),(150,282),(80,171)],'#fffff1',teal,7)
    d.rectangle((95,12,205,100),teal)
    d.rectangle((85,92,215,112),teal)
    d.line((150,172,150,279),teal,6)
    d.ellipse((136,155,164,183),teal)
    d.line((110,21,110,80),'white',5)
    art=art.rotate(-38,Image.Resampling.BICUBIC).resize((160,160),Image.Resampling.LANCZOS)
    im.paste(art,(1220,35),art)


def commentary(title,body,number,date):
    teal = '#114949'
    head = font(71,'STZHONGS.TTF')
    titles = list(wrap(title,head,1288))
    top = 326 + 94*len(titles)
    f = font(36)
    lines = [line for p in body.splitlines() if p.strip()
             for line in wrap('　　'+p.strip(),f,612)]
    pages = math.ceil(len(lines)/100)
    capacity = math.ceil(len(lines)/pages)
    for i in range(pages):
        block = lines[i*capacity:(i+1)*capacity]
        rows = math.ceil(len(block)/2)
        bottom = top+rows*57
        im = Image.new('RGB',(1440,bottom+144),'#f8f6ec')
        d = ImageDraw.Draw(im)
        d.rectangle((68,64,100,152),'#f1bc49')
        d.text((126,106),'纸 背 闲 评',teal,font(74,'simkai.ttf'),anchor='lm',stroke_width=2)
        d.text((1165,109),f'{date}    /    第 {number:04} 期',teal,font(32,'msyhbd.ttc'),anchor='rm')
        nib(im)
        for y,w in [(183,8),(196,2),(top-25,2),(bottom+20,4)]:
            d.line((70,y,1370,y),teal,w)
        for j,t in enumerate(titles):
            d.text((720,263+94*j),t,INK,head,anchor='mm',stroke_width=1)
        d.text((720,top-66),'本 栏 作 者    /    伊 菈',teal,font(30,'msyhbd.ttc'),anchor='mm')
        d.line((720,top,720,bottom),teal,2)
        for j,line in enumerate(block):
            d.text((76+675*(j//rows),top+26+57*(j%rows)),line,INK,f,anchor='lm')
        d.text((1366,bottom+78),f'{i+1:02}  /  {pages:02}',teal,font(30,'msyhbd.ttc'),anchor='rm')
        yield im


def journal(title, body, number, date):
    blue = '#143c60'
    bold = 'msyhbd.ttc'
    parts = [p.strip() for p in body.splitlines() if p.strip()]
    front = []
    def add(text,face,step,color=INK):
        front.extend((s,face,step,color) for s in wrap(text,face,1440))

    add(title.removeprefix('《').removesuffix('》'),font(62,'STZHONGS.TTF'),94,INK)
    if parts and parts[0].startswith('——'):
        add(parts.pop(0),font(38),66)
    meta = []
    while parts and parts[0].startswith(('作者','研究类型')):
        meta.append(parts.pop(0))
    if not any(item.startswith('作者') for item in meta):
        meta.insert(0,'作者：伊菈')
    add('      '.join(meta),font(29,bold),78,blue)
    split = sum(r[2] for r in front)
    from .writing import field_count
    fields = field_count(parts)
    if fields:
        labels,parts = parts[:fields],parts[fields:]
        half = (fields+1)//2
        for j in range(half):
            a = list(wrap(labels[j],font(31),692))
            b = list(wrap(labels[j+half],font(31),692)) if j+half<fields else []
            for k in range(max(len(a),len(b))):
                front.append(((a[k] if k<len(a) else '',b[k] if k<len(b) else ''),
                              font(31),50,blue))
    while parts and parts[0].startswith(('摘要','关键词','【摘要','【关键词')):
        p = parts.pop(0)
        key = '关键词' in p[:5]
        add(p,font(29,bold) if key else font(33),62 if key else 49,blue if key else INK)
    top = 215+sum(r[2] for r in front)
    lines = []
    for para in parts:
        ref = re.match(r'^\[(\d+)\]\s*',para)
        if ref:
            face = font(29)
            for i,line in enumerate(wrap(para[ref.end():],face,604)):
                prefix = f'[{ref[1]}] ' if not i else '　　'
                lines.append((prefix+line,face,INK,False))
            continue
        sub = re.match(r'\d+\.\d+',para.removeprefix('## '))
        heading = para.startswith(('## ','参考文献','结论','引言')) or re.match(r'(?:\d+[.、 ]|[一二三四五六七八九十百]+、)',para)
        if heading:
            face = font(32 if sub else 37,bold)
            text = para.removeprefix('## ')
        else:
            face = font(33)
            text = '　　'+para
        for line in wrap(text,face,692):
            lines.append((line,face,blue if heading and not sub else INK,bool(heading)))
    pages = max(1,math.ceil(len(lines)/104))
    chunks = []
    for i in range(2*pages):
        n = math.ceil(len(lines)/(2*pages-i))
        if n+1<len(lines) and not lines[n][3] and lines[n+1][3]:
            n+=1
        if fields and i+1<2*pages:
            nearby = [j for j in range(max(1,n-2),min(n+3,len(lines))) if lines[j][3]]
            if nearby:
                n = min(nearby,key=lambda j:abs(j-n))
        while n>1 and n<len(lines) and lines[n-1][3]:
            n-=1
        chunks.append(lines[:n])
        lines = lines[n:]
    for i in range(pages):
        pair = chunks[i*2:i*2+2]
        start = top if not i else 150
        bottom = start+max(map(len,pair))*51
        im = Image.new('RGB',(1600,bottom+116),'#fffefd')
        d = ImageDraw.Draw(im)
        d.rectangle((80,45,95,101),blue)
        d.text((115,72),'微观日常研究',blue,font(40,bold),anchor='lm')
        section = 'CASE FILE' if fields else 'RESEARCH ARTICLE'
        d.text((1520,72),f'{section}     /     {date}      •      No. {number:04}',blue,
               font(27,bold),anchor='rm')
        d.line((80,122,1520,122),blue,4)
        if not i:
            y = 148
            for line,face,h,color in front:
                if y==148+split:
                    d.line((80,y,1520,y),blue,2)
                    y+=16
                for k,part in enumerate(line if isinstance(line,tuple) else (line,)):
                    d.text((80+k*746,y+h//2),part,color,face,anchor='lm',stroke_width=int(h==94))
                y+=h
            d.line((80,start-24,1520,start-24),blue,4)
        for k,col in enumerate(pair):
            for j,(line,face,color,heading) in enumerate(col):
                d.text((80+746*k,start+24+j*51),line,color,face,anchor='lm')
        d.line((80,bottom+16,1520,bottom+16),blue,2)
        d.text((1520,bottom+61),f'{i+1}   /   {pages}',blue,font(28,bold),anchor='rm')
        yield im

def biography(title, body, number, date):
    """Two facing half-leaves, read from the right. Keep names in one run."""
    ink = '#231f1a'
    vermilion = '#973c2a'
    title = title.removeprefix('《').removesuffix('》')
    heads = list(columns(title, 12))
    # Allow up to two extra rows when that saves a nearly empty last spread.
    choices = []
    for slots in (18, 19, 20):
        rows = [(col, True) for col in heads]
        for para in body.splitlines():
            for col in columns(para, slots):
                rows.append((col, False))
        # Break at paragraph boundaries when doing so costs no extra spreads.
        count = math.ceil(len(rows)/20)
        aligned = [(col, True) for col in heads]
        for para in body.splitlines():
            group = list(columns(para, slots))
            rest = (-len(aligned))%20
            if 0 < rest < len(group) and rest<=3:
                aligned.extend([([],False)]*rest)
            aligned.extend((col,False) for col in group)
        penalty = int(len(aligned)>20*count)
        choices.append((count, penalty, slots, rows if penalty else aligned))
    total, _, slots, rows = min(choices, key=lambda x:x[:3])
    height = slots*54 + 220
    for page in range(total):
        im = Image.new('RGB',(1740,height),'#f8f2de')
        d = ImageDraw.Draw(im)
        for x in range(90):
            shade = round(24*(1-x/90)**3)
            for sign in (-1,1):
                at = 870+sign*x
                d.line((at,0,at,height),(248-shade,242-shade,222-shade))
        low = height-100
        for left in (75,915):
            d.rectangle((left-9,90,left+759,low+10),outline=ink,width=5)
            d.rectangle((left,99,left+750,low+1),outline=ink,width=2)
            for j in range(1,10):
                x = left+j*75
                d.line((x,100,x,low),'#958870',2)
        for y in (190,low-119):
            d.line((834,y,906,y),ink,4)
            d.polygon([(834,y+7),(906,y+7),(906,y+31),(870,y+17),(834,y+31)],ink)
        d.line((870,90,870,190),ink,6)
        d.line((870,low-88,870,low+10),ink,6)
        vertical(im,870,264,[(c,1) for c in '人物列传'],38,49,ink)
        vertical(im,870,530,[('卷',1),(str(number),max(1,len(str(number))//2+1))],32,42,ink)
        d.text((870,low-182),f'{page+1}/{total}',ink,font(26,'georgia.ttf'),anchor='mm')
        for index,(col,is_title) in enumerate(rows[page*20:(page+1)*20]):
            x = (1627 if index<10 else 787)-75*(index%10)
            if is_title:
                vertical(im,x,145,col,56,66,ink)
                if page*20+index==len(heads)-1:
                    y = low-190
                    d.rectangle((x-27,y,x+27,y+156),outline=vermilion,width=3)
                    vertical(im,x,y+7,[(c,1) for c in '伊菈撰'],38,47,vermilion)
            else:
                y = 111
                for token, span in col:
                    if token in ('“','”'):
                        sign = 1 if token=='“' else -1
                        a = x+sign*16
                        b = y+27-sign*12
                        d.line([(a-sign*20,b),(a,b),(a,b+sign*20)],ink,4)
                    else:
                        vertical(im,x,y,[(token,span)],46,54,ink)
                    y += span*54
        yield im


from .catalog import INDEX, NORMAL
VERSIONS = {g: LEGACY.get(g,f'v2.{INDEX[g]:02}.1') for g in NORMAL}
VERSIONS["儿童文学"]="v2.21.2"


def render(title,body,layout,number,date):
    if layout in LEGACY:
        return legacy_render(title,body,layout,number,date)
    from .editions import edition
    return edition(title,body,INDEX[layout],number,date)
