"""House Wren highlights and paginated transcripts, rendered only from saved facts."""

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO

from PIL import Image, ImageDraw

from ..storage.shrimp import BJ
from . import theme
from .text_layout import fitted, footer_art, put, wrap, write_lines
from .shrimp_card import avatar

W = 1100
PINK = '#e0b5bf'
DIM = '#b7afbb'
WHITE = '#eee8e6'
EDGE = '#574550'
CARD = '#16121b'


def date(ts, fmt='%Y-%m-%d  %H:%M'):
    return datetime.fromtimestamp(ts, BJ).strftime(fmt) if ts else '时间未知'


def short(text, size, width):
    return fitted(' '.join(str(text).split())[:150], size, width, 1)[0]


def sheet(title, subtitle, height, footer):
    im = theme.background(W, height)
    theme.notched_frame(im, 30, 30, W - 30, height - 30)
    theme.crest(im, 120, 112, 39)
    theme.moon(im, 966, 112, 36)
    theme.gradient_text(
        im, short(title, 46, 690), theme.title_font(46), 192, 62, (245, 237, 244), (180, 175, 190)
    )
    d = ImageDraw.Draw(im)
    put(d, 193, 131, short(subtitle, 22, 710), 22, DIM)
    d.line((78, 192, 1022, 192), fill=EDGE, width=2)
    theme.divider(im, height - 122, W // 2)
    for x, art in [(82, theme.paper_plane), (870, theme.tarot_fan)]:
        icon = footer_art(art)
        im.alpha_composite(icon, (x, height - 49 - icon.height))
    put(d, W // 2, height - 95, footer, 21, DIM, align='center')
    return im, d


def photos(uids):
    ids = list(dict.fromkeys(u for u in uids if u.isdecimal()))[:20]
    with ThreadPoolExecutor(max_workers=5) as pool:
        return dict(zip(ids, pool.map(avatar, ids)))


def portrait(im, d, cache, uid, name, x, y):
    image = cache.get(uid)
    if image:
        mask = Image.new('L', (62, 62))
        ImageDraw.Draw(mask).ellipse((0, 0, 61, 61), 255)
        im.paste(image, (x, y), mask)
    else:
        d.ellipse((x, y, x + 62, y + 62), fill=theme.RUBY_DEEP, outline=EDGE)
        put(d, x + 31, y + 14, (name or '?')[:1], 27, WHITE, align='center')


def highlights(events):
    people = [
        sorted((u for u, v in e['scores'].items() if v), key=e['scores'].get, reverse=True) for e in events
    ]
    cache = photos(u for team in people for u in team[:3])
    im, d = sheet(
        '虾头名场面',
        '本群历史  /  按单次最高分排序',
        398 + 224 * len(events),
        '发「虾头名场面 1」回看第一名的对话',
    )
    for rank, (event, team) in enumerate(zip(events, people), 1):
        y = 220 + (rank - 1) * 224
        d.rounded_rectangle(
            (76, y, 1024, y + 205), 16, fill=CARD, outline=theme.RUBY if rank <= 3 else EDGE, width=2
        )
        put(d, 102, y + 19, f'{rank:02d}', 33, PINK if rank <= 3 else DIM)
        put(d, 170, y + 18, short('《' + event['title'] + '》', 32, 630), 32, WHITE)
        put(d, 986, y + 15, f'+{event["scores"][team[0]]}', 37, PINK, align='right')
        for i, u in enumerate(team[:3]):
            portrait(im, d, cache, u, event['names'][u], 104 + i * 43, y + 76)
        left = 185 + 43 * (min(3, len(team)) - 1)
        names = '、'.join(event['names'][u] for u in team)
        put(d, left, y + 64, short(names, 23, 620 - left), 23, PINK)
        put(d, 986, y + 65, f'#{event["number"]}    {date(event["time"])}', 21, DIM, align='right')
        put(d, left, y + 106, short(event['summary'], 24, 983 - left), 24, WHITE)
        put(d, 105, y + 155, short('伊菈  /  ' + event['comment'], 23, 870), 23, DIM)
    return im.convert('RGB')


def blocks(event, scene):
    # Mark only scoring evidence, never a bystander's nearby messages.
    rows = scene or [dict(r, core=True) for r in event['rows']]
    evidence = {(r['uid'], r['mid'], r['ts'], r['text']) for r in event['rows'] if r.get('scoring', True)}
    for r in rows:
        key = (r['uid'], r['mid'], r['ts'], r['text'])
        points = event['scores'].get(r['uid'], 0) if key in evidence and r.get('core') else 0
        lines = wrap(r['text'], 26, 767)
        for pos in range(0, len(lines), 28):
            chunk = lines[pos : pos + 28]
            yield 95 + 36 * len(chunk), r, points, chunk, None
        for encoded in r.get('pictures', []):
            picture = Image.open(BytesIO(base64.b64decode(encoded))).convert('RGB')
            yield 94 + picture.height, r, points, [], picture
    totals = '   '.join(f'{event["names"][u]} +{v}' for u, v in event['scores'].items() if v)
    for heading, text in [
        ('得分', totals),
        ('评分理由', event['reason']),
        ('伊菈当时的评价', event['comment']),
    ]:
        lines = wrap(text, 25, 862)
        for pos in range(0, len(lines), 30):
            chunk = lines[pos : pos + 30]
            yield 93 + 35 * len(chunk), None, heading, chunk, None


def cards(events, detail, scene):
    if not detail:
        yield highlights(events)
        return
    e = events[0]
    pages = [[]]
    used = 0
    for block in blocks(e, scene):
        if used + block[0] > 2010 and pages[-1]:
            pages.append([])
            used = 0
        pages[-1].append(block)
        used += block[0]
    cache = photos(b[1]['uid'] for page in pages for b in page if b[1])
    for n, page in enumerate(pages, 1):
        height = 405 + sum(b[0] for b in page)
        subtitle = f'#{e["number"]}    {date(e["time"])}    /    ' + (
            '现场回放' if scene else '仅存评分原文'
        )
        im, d = sheet(
            '《' + e['title'] + '》', subtitle, height, f'伊 菈    /    虾头事件      {n}  ·  {len(pages)}'
        )
        y = 222
        for h, r, badge, lines, picture in page:
            if r:
                portrait(im, d, cache, r['uid'], r['name'], 80, y + 8)
                d.rounded_rectangle(
                    (164, y, 1022, y + h - 14),
                    16,
                    fill='#24151e' if badge else CARD,
                    outline=theme.RUBY if badge else EDGE,
                    width=2,
                )
                put(d, 192, y + 13, short(r['name'], 24, 438), 24, PINK if badge else DIM)
                if badge:
                    put(d, 825, y + 13, '计分发言', 21, PINK, align='right')
                put(d, 991, y + 13, date(r['ts'], '%H:%M:%S'), 21, DIM, align='right')
                if picture:
                    im.paste(picture, (192, y + 58))
                else:
                    write_lines(d, lines, 192, y + 54, 26, 36, WHITE)
            else:
                d.rounded_rectangle((78, y, 1022, y + h - 14), 14, fill=CARD, outline=EDGE)
                theme.ruby_diamond(d, 116, y + 32, 9)
                put(d, 143, y + 13, badge, 24, PINK)
                write_lines(d, lines, 110, y + 52, 25, 35, WHITE)
            y += h
        yield im.convert('RGB')


def report_sections(events, comment):
    totals, names = {}, {}
    sections = []
    for i, e in enumerate(events, 1):
        names.update(e['names'])
        people = []
        for u, v in e['scores'].items():
            totals[u] = totals.get(u, 0) + v
            people.append(f'{names[u]} +{v}')
        number = f'  #{e["number"]}' if any(e['scores'].values()) else ''
        sections.append(
            (
                f'{i:02d}   《{e["title"]}》{number}',
                '   /   '.join(people) or ('已撤销' if e.get('revoked') else '仅点评，未计分'),
                e['comment'],
            )
        )
    total = '   /   '.join(f'{names[u]} +{v}' for u, v in sorted(totals.items(), key=lambda x: -x[1]))
    sections.append(('本次合计', total or '未计分', comment))
    return sections


def verdict(title, sections):
    blocks = []
    height = 385
    for heading, points, comment in sections:
        parts = [
            (wrap(' '.join(t.split()), size, 864), size, color)
            for t, size, color in [(heading, 30, WHITE), (points, 26, PINK), (comment, 24, DIM)]
            if t
        ]
        h = 38 + sum(len(lines) * (size + 10) + 10 for lines, size, _ in parts)
        height += h + 18
        blocks.append((h, parts))
    if height > 16000:
        raise ValueError('报告过长，改发文字')
    im, d = sheet('虾头鉴定报告', title, height, '引用原记录发「伊菈复审 第2件」可单独复审')
    y = 220
    for i, (h, parts) in enumerate(blocks):
        d.rounded_rectangle(
            (76, y, 1024, y + h),
            16,
            fill=CARD,
            outline=theme.RUBY if i == len(blocks) - 1 else EDGE,
            width=2,
        )
        top = y + 19
        for lines, size, color in parts:
            write_lines(d, lines, 112, top, size, size + 10, color)
            top += len(lines) * (size + 10) + 10
        y += h + 18
    return im.convert('RGB')


def history_card(data):
    page, pages = data['page'], data['pages']
    order = '单次虾头值从高到低' if data['by_score'] else '最近记录在前'
    entries = data['events']
    lines = [wrap(' '.join(e['comment'].split()), 24, 880) for e in entries]
    height = 565 + sum(158 + 33 * (len(ls) - 1) for ls in lines)
    nav = []
    if page > 1:
        nav.append('上一页')
    if page < pages:
        nav.append('下一页')
    footer = '发「虾头事件 编号」查看现场'
    if nav:
        footer = '引用本图回复「' + ' / '.join(nav) + '」或「第N页」'
    im, d = sheet(
        '虾头记录', f'{order}    /    第 {page} / {pages} 页    ·    共 {data["count"]} 条', height, footer
    )
    d.rounded_rectangle((76, 219, 1024, 361), 18, fill='#211720', outline=EDGE, width=2)
    uid = data['uid']
    portrait(im, d, {uid: avatar(uid)}, uid, data['name'], 108, 259)
    put(d, 194, 246, short(data['name'], 33, 210), 33, WHITE)
    put(d, 194, 299, '本群历史', 22, DIM)
    for x, v, t in [
        (512, data['total'], '累计虾头值'),
        (704, data['count'], '正分事件'),
        (897, data['peak'], '单次最高'),
    ]:
        d.line((x - 99, 252, x - 99, 327), fill=EDGE, width=2)
        put(d, x, 238, short(v, 43, 185), 43, PINK, align='center')
        put(d, x, 300, t, 22, DIM, align='center')
    y = 390
    for e, comment in zip(entries, lines):
        extra = 33 * (len(comment) - 1)
        best = e['points'] == data['peak']
        d.rounded_rectangle(
            (76, y, 1024, y + 143 + extra),
            15,
            fill='#24151f' if best else CARD,
            outline=theme.RUBY if best else EDGE,
            width=2,
        )
        put(d, 102, y + 15, f'#{e["number"]:02}', 27, PINK)
        put(d, 220, y + 13, short(e['title'], 30, 525), 30, WHITE)
        if best:
            put(d, 765, y + 20, '个人最高', 21, PINK)
        put(d, 990, y + 9, f'+{e["points"]}', 35, PINK, align='right')
        write_lines(d, comment, 102, y + 60, 24, 33, DIM)
        put(d, 102, y + 103 + extra, date(e['time'] or e['stamp'], '%Y.%m.%d   %H:%M'), 19, '#aa9dac')
        y += 158 + extra
    return im.convert('RGB')
