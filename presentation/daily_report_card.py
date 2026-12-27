# -*- encoding: utf-8 -*-
"""每日群聊日报的离线 PNG 渲染；不加载 main、不调用模型或发送接口。

正常正文完整换行。异常输入超出字段/条目/总高度上限时返回空串，交给调用方
文字回退，绝不悄悄截断正文或编造缺失的话题、引语。
"""
from __future__ import annotations

from datetime import date
import logging
from pathlib import Path
import unicodedata

from . import theme

logger = logging.getLogger('newGeYi.daily_report_card')
W = 1080
MAX_HEIGHT = 12000
MAX_TOPICS, MAX_PEOPLE, MAX_QUOTES = 6, 6, 5


def _text(value, limit):
    if value is None:
        return ''
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError('日报文字类型错误或超过长度上限')
    value = value.replace('\r\n', '\n').replace('\r', '\n').replace('\t', '  ')
    return ''.join(c for c in value if c == '\n' or unicodedata.category(c) != 'Cc').strip()


def _count(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 10**12:
        raise ValueError('日报统计必须为非负整数')
    return value


def _score(value):
    if type(value) not in (int, float) or not 0 <= value <= 100:
        raise ValueError('闲人榜分数应在 0 到 100 之间')
    return value


def _items(value, limit):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit or any(not isinstance(x, dict) for x in value):
        raise ValueError('日报条目类型错误或超过数量上限')
    return value


def _normalize(report):
    if not isinstance(report, dict):
        raise ValueError('日报必须为对象')
    day = _text(report.get('date'), 10)
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError('日期应为 YYYY-MM-DD')
    stats = report.get('stats', {})
    if not isinstance(stats, dict):
        raise ValueError('统计必须为对象')
    hourly = stats.get('hourly', [0] * 24)
    if not isinstance(hourly, list) or len(hourly) != 24:
        raise ValueError('小时统计应有 24 项')
    result = {
        'date': day, 'group_name': _text(report.get('group_name'), 100),
        'narrator_avatar_path': _text(report.get('narrator_avatar_path'), 2048),
        'overview': None,
        'closing': _text(report.get('closing'), 600),
        'stats': {key: _count(stats.get(key, 0)) for key in ('messages', 'participants', 'images', 'characters')},
        'hourly': [_count(x) for x in hourly], 'topics': [], 'people': [], 'quotes': [],
    }
    if 'rankings' in report:
        result['rankings'] = {}
        for metric in ('pictures', 'characters', 'messages', 'leisure'):
            result['rankings'][metric] = [
                {'name': _text(item.get('name'), 60), 'count': (_score if metric == 'leisure' else _count)(item.get('count')),
                 'avatar_path': _text(item.get('avatar_path'), 2048)}
                for item in _items(report['rankings'].get(metric), 5)]
    for item in _items(report.get('topics'), MAX_TOPICS):
        names = item.get('participants') or []
        if not isinstance(names, list) or len(names) > 12:
            raise ValueError('话题参与者超过数量上限')
        result['topics'].append({
            'title': _text(item.get('title'), 120), 'summary': _text(item.get('summary'), 900),
            'participants': [_text(x, 60) for x in names],
            'comment': _text(item.get('comment'), 300),
        })
    for item in _items(report.get('people'), MAX_PEOPLE):
        keywords = item.get('keywords')
        if keywords is None:
            keywords = [item['label']] if item.get('label') else []
        if not isinstance(keywords, list) or len(keywords) > 6:
            raise ValueError('群友关键词应为最多六项的列表')
        person = {k: _text(item.get(k), limit) for k, limit in
                  (('name', 60), ('label', 80), ('description', 240),
                   ('comment', 300), ('avatar_path', 2048))}
        person['keywords'] = [_text(x, 40) for x in keywords]
        result['people'].append(person)
    for item in _items(report.get('quotes'), MAX_QUOTES):
        result['quotes'].append({k: _text(item.get(k), limit) for k, limit in
                                 (('sender', 60), ('text', 360), ('comment', 300), ('avatar_path', 2048))})
    overview = report.get('overview')
    if overview is not None:
        if not isinstance(overview, dict):
            raise ValueError('群聊总评应为对象')
        overview_result = {k: _text(overview.get(k), limit) for k, limit in
                           (('headline', 120), ('subtitle', 240), ('comment', 600))}
        overview_result['categories'] = []
        for category in _items(overview.get('categories'), 6):
            weight = _count(category.get('weight', 0))
            if weight > 100:
                raise ValueError('话题印象权重应在0至100之间')
            overview_result['categories'].append({
                'label': _text(category.get('label'), 60), 'weight': weight,
                'comment': _text(category.get('comment'), 300)})
        result['overview'] = overview_result
    return result


def _wrap(draw, value, font, width):
    """保留显式换行，中文和无空格长串均按实际像素宽度换行。"""
    rows = []
    for part in value.split('\n'):
        current = ''
        for ch in part:
            trial = current + ch
            if current and draw.textlength(trial, font=font) > width:
                if ch in '，。！？；：、）》」』”’～' and len(current) > 1:
                    rows.append(current[:-1])
                    current = current[-1] + ch
                else:
                    rows.append(current)
                    current = ch
            else:
                current = trial
        rows.append(current)
    return rows


def _layout(report):
    """先测量所有文字，再分配画布，避免固定卡片高度裁掉正文。"""
    from PIL import Image, ImageDraw
    probe = ImageDraw.Draw(Image.new('RGB', (1, 1)))
    fonts = {}
    ops = []

    def font(size, bold=False):
        key = (size, bold)
        if key not in fonts:
            fonts[key] = theme.font(size, bold)
        return fonts[key]

    def text(x, y, value, size=24, color=theme.CREAM, bold=False, width=940):
        face = font(size, bold)
        # 字体实际包围框参与行高，避免 Windows 字体基线造成相邻行重叠。
        box = face.getbbox('国Ag')
        leading = max(size + 12, box[3] - min(0, box[1]) + 8)
        rows = _wrap(probe, value, face, width)
        for i, row in enumerate(rows):
            ops.append(('text', (x, y + i * leading), row, face, color))
        return y + len(rows) * leading

    def card(x, y, width, height):
        ops.append(('card', (x, y, x + width, y + height)))

    def section(y, number, label):
        text(72, y, number, 22, theme.RUBY, True, 45)
        text(122, y - 3, label, 30, theme.SILVER, True, 880)
        ops.append(('line', (70, y + 55, 1010, y + 55)))
        return y + 82

    text(92, 86, 'YILA / DAILY CHRONICLE', 20, theme.SILVER, True)
    text(72, 146, '伊菈 · 群聊日记', 54, theme.CREAM, True, 780)
    y = text(74, 234, report['date'] + '  /  ' + (report['group_name'] or '群聊日报'), 24, theme.SILVER)
    y += 26
    for i, (key, label) in enumerate((('messages', '群聊消息'), ('participants', '活跃群友'),
                                     ('images', '图片与表情'), ('characters', '文字总量'))):
        x = 70 + i * 239
        card(x, y, 222, 130)
        value = format(report['stats'][key], ',')
        size = 38
        while size > 16 and probe.textlength(value, font=font(size, True)) > 184:
            size -= 1
        text(x + 19, y + 18, value, size, theme.CREAM, True, 184)
        text(x + 19, y + 79, label, 22, theme.SILVER, width=184)
    y = section(y + 177, '01', '群聊的昼与夜')
    ops.append(('chart', y, report['hourly']))
    y += 260
    hourly = report['hourly']
    peak = max(hourly)
    peak_text = ('最热闹时段：' + '、'.join(f'{i:02}:00' for i, n in enumerate(hourly) if n == peak)
                 + f' 起的一个小时 · {peak:,} 条消息') if peak else '当前记录中没有可统计的小时消息。'
    y = text(74, y, peak_text, 21, theme.SILVER) + 47
    if report.get('rankings'):
        panel = _ranking_panel(report['rankings'])
        ops.append(('rankings', y, panel))
        y += panel.height + 38
    y = section(y, '02', '今天，大家在聊什么')
    topics = report['topics']
    if not topics:
        y = text(94, y + 10, '暂无可整理的话题回顾。', 24, theme.MUTED) + 26
    for i, item in enumerate(topics):
        start, index = y, len(ops)
        text(92, y + 20, f'{i + 1:02}', 27, theme.RUBY, True, 50)
        y = text(153, y + 20, item['title'] or '话题', 27, theme.CREAM, True, 825)
        names = '、'.join(n for n in item['participants'] if n)
        if names:
            y = text(153, y + 6, '参与者：' + names, 18, theme.MUTED, width=825)
        y = text(153, y + 14, item['summary'] or '暂无话题摘要。', 24, width=825)
        if item['comment']:
            y = text(153, y + 14, '伊菈：' + item['comment'], 21, theme.MUTED, width=825)
        ops.insert(index, ('card', (70, start, 1010, y + 23)))
        y += 43
    if report['people']:
        y = section(y + 26, '03', '今天的群友切片')
        for offset in range(0, len(report['people']), 2):
            bottoms = []
            for i, item in enumerate(report['people'][offset:offset + 2]):
                x = 70 + i * 480
                start, index = y, len(ops)
                ops.append(('avatar', (x + 24, y + 22, 68), item['avatar_path'], item['name']))
                end = text(x + 110, y + 19, item['name'] or '昵称未记录', 27, theme.SILVER, True, 326)
                if item['keywords']:
                    end = text(x + 110, end + 4, ' · '.join(item['keywords']), 21, theme.RUBY, width=326)
                end = max(end, y + 100)
                if item['description']:
                    end = text(x + 24, end + 14, item['description'], 23, width=412)
                if item['comment']:
                    end = text(x + 24, end + 14, '伊菈：' + item['comment'], 21, theme.MUTED, width=412)
                bottoms.append((index, x, start, end + 24))
            bottom = max(item[3] for item in bottoms)
            for index, x, start, _ in reversed(bottoms):
                ops.insert(index, ('card', (x, start, x + 460, bottom)))
            y = bottom + 20
    y = section(y + 26, '04', '值得留住的一句话')
    if not report['quotes']:
        y = text(94, y + 10, '暂无可引用的群聊原话。', 24, theme.MUTED) + 26
    for item in report['quotes']:
        start, index = y, len(ops)
        ops.append(('avatar', (94, y + 20, 60), item['avatar_path'], item['sender']))
        end = text(173, y + 27, item['sender'] or '发送者未记录', 24, theme.SILVER, True, 800)
        end = max(end, y + 85)
        end = text(103, end + 12, item['text'] or '原话未提供', 26, width=874)
        if item['comment']:
            end = text(103, end + 15, '伊菈：' + item['comment'], 21, theme.MUTED, width=874)
        ops.insert(index, ('card', (70, start, 1010, end + 23)))
        y = end + 43
    overview = report['overview']
    if overview is not None:
        y = section(y + 26, '05', '伊菈的群聊总评')
        start, index = y, len(ops)
        y = text(96, y + 22, overview['headline'] or '今晚的热闹，记下了', 32, theme.CREAM, True, 888)
        if overview['subtitle']:
            y = text(96, y + 10, overview['subtitle'], 23, theme.SILVER, width=888)
        categories = overview['categories']
        if categories:
            y = text(96, y + 19, '话题印象', 20, theme.MUTED, width=888)
            ops.append(('proportions', (96, y + 9, 888, 24), [c['weight'] for c in categories]))
            y += 59
            for offset in range(0, len(categories), 2):
                bottoms = []
                for i, category in enumerate(categories[offset:offset + 2]):
                    x = 96 + i * 454
                    top, at = y, len(ops)
                    end = text(x + 18, y + 15, category['label'] or '话题', 24, theme.SILVER, True, 400)
                    end = text(x + 18, end + 5, str(category['weight']) + '% · 话题印象', 20, theme.RUBY, width=400)
                    if category['comment']:
                        end = text(x + 18, end + 12, category['comment'], 21, theme.MUTED, width=400)
                    bottoms.append((at, x, top, end + 21))
                bottom = max(row[3] for row in bottoms)
                for at, x, top, _ in reversed(bottoms):
                    ops.insert(at, ('card', (x, top, x + 434, bottom)))
                y = bottom + 19
        if overview['comment']:
            y += 12
            ops.append(('avatar', (96, y + 7, 80), report['narrator_avatar_path'], '伊菈'))
            top, at = y, len(ops)
            y = text(218, y + 18, overview['comment'], 24, theme.CREAM, width=739)
            y = max(y + 20, top + 102)
            ops.insert(at, ('bubble', (198, top, 984, y)))
        ops.insert(index, ('card', (70, start, 1010, y + 27)))
        y += 57
    elif report['closing']:
        y = section(y + 26, '05', '伊菈的晚间手记')
        y = text(94, y, report['closing'], 24, width=892) + 30
    y += 30
    ops.append(('line', (70, y, 1010, y)))
    text(74, y + 22, '伊菈 · 每日群聊总结  /  ' + report['date'], 18, theme.SILVER)
    height = y + 115
    if height > MAX_HEIGHT:
        raise ValueError('日报总高度超过上限')
    return int(height), ops


def _avatar(img, xy, path, name):
    """只打开本地缓存；等比居中裁剪，不拉伸，不发起下载。"""
    from PIL import Image, ImageDraw, ImageOps
    x, y, size = (int(v) for v in xy)
    tile = None
    try:
        # UNC/URL 不作本地头像处理，避免网络文件系统访问。
        if path and '://' not in path and not path.startswith(('\\\\', '//')):
            source = Path(path)
            if source.is_file() and source.stat().st_size <= 16 * 1024 * 1024:
                with Image.open(source) as opened:
                    if opened.width * opened.height > 20_000_000:
                        raise ValueError('头像尺寸过大')
                    tile = ImageOps.fit(ImageOps.exif_transpose(opened).convert('RGBA'),
                                        (size, size), method=Image.Resampling.LANCZOS,
                                        centering=(.5, .5))
    except (OSError, ValueError, Image.DecompressionBombError):
        tile = None
    mask = Image.new('L', (size, size), 0)
    ImageDraw.Draw(mask).ellipse((1, 1, size - 2, size - 2), fill=255)
    if tile is None:
        tile = Image.new('RGBA', (size, size), (49, 30, 42, 255))
        draw = ImageDraw.Draw(tile)
        initial = next((c for c in name if not c.isspace()), '?')
        face = theme.font(max(20, size // 2), True)
        box = draw.textbbox((0, 0), initial, font=face)
        draw.text(((size - box[2] + box[0]) / 2 - box[0],
                   (size - box[3] + box[1]) / 2 - box[1]),
                  initial, font=face, fill=theme.SILVER)
    img.paste(tile, (x, y), mask)
    ImageDraw.Draw(img).ellipse((x, y, x + size - 1, y + size - 1),
                               outline=theme.SILVER_DIM, width=2)


def _ranking_panel(boards):
    """闲人榜领奖台和三列单项榜，共用同一张透明画布测量、排版。"""
    from functools import lru_cache
    from PIL import Image, ImageDraw, ImageFont

    leaders = boards['leisure']
    columns = [('pictures', '斗图榜', '张'), ('characters', '字数榜', '字'), ('messages', '消息榜', '条')]
    top = (522 if len(leaders) > 3 else 416) if leaders else 142
    height = 88 + 79 * max(1, *(len(boards[key]) for key, _, _ in columns))
    panel = Image.new('RGBA', (940, top + height + 65))
    draw = ImageDraw.Draw(panel)
    white, pink, muted = '#f7f0ec', '#ff7894', '#afa5b3'
    card, edge = '#1c1821', '#3c333e'
    medals = ('#f2ca88', '#c4cce1', '#e1a58b')

    @lru_cache(None)
    def face(size, style):
        if style == 'score':
            try:
                return ImageFont.truetype('georgiab.ttf', size)
            except OSError:
                pass
        return theme.font(size, bool(style))

    def label(x, y, value, size, color=white, style=False, align='l', limit=0):
        value = ' '.join(str(value).split())
        font = face(size, style)
        if limit:
            while size > 19 and draw.textlength(value, font=font) > limit:
                size -= 1
                font = face(size, style)
            if draw.textlength(value, font=font) > limit:
                while value and draw.textlength(value + '…', font=font) > limit:
                    value = value[:-1]
                value += '…'
        draw.text((x, y), value, font=font, fill=color, anchor=align + 'm')

    def avatar(x, y, size, item):
        _avatar(panel, (x-size//2, y-size//2, size), item['avatar_path'], item['name'])

    label(0, 31, '闲人榜', 46, white, True)
    label(158, 36, 'TOP  05', 22, pink, True)
    label(938, 34, '消息 50%    /    字数 30%    /    图片 20%', 21, muted, False, 'r')
    if not leaders:
        label(470, 98, '暂无综合排名', 23, muted, False, 'm')
    centers = (470, 152, 788) if len(leaders) != 2 else (311, 629)
    for rank, item in enumerate(leaders[:3]):
        x, color = centers[rank], medals[rank]
        y = (104, 139, 161)[rank]
        radius = 62 if not rank else 48
        draw.rounded_rectangle((x-151, y, x+151, 386), 19,
                               fill=card if rank else '#30202b', outline=edge if rank else color, width=2)
        cy = y + 22
        r = radius + 4
        draw.ellipse((x-r, cy-r, x+r, cy+r), fill=color)
        avatar(x, cy, radius * 2, item)
        badge = cy + radius + 4
        draw.rounded_rectangle((x-32, badge-15, x+32, badge+15), 15, fill=color)
        label(x, badge, f'{rank+1:02}', 19, '#100e15', True, 'm')
        label(x, 285, item['name'] or '群友', 26 if rank else 31, white, True, 'm', 280)
        label(x, 337, f"{item['count']:.2f}", 39 if rank else 48, color, 'score', 'm')

    for i, item in enumerate(leaders[3:]):
        x = 239 if len(leaders) == 4 else i*478
        draw.rounded_rectangle((x, 402, x+461, 490), 16, fill=card, outline=edge, width=2)
        label(x+17, 446, f'{i+4:02}', 22, muted, 'score')
        avatar(x+87, 446, 54, item)
        label(x+131, 446, item['name'] or '群友', 23, white, True, 'l', 177)
        label(x+441, 446, f"{item['count']:.2f} 分", 23, pink, True, 'r', 127)

    for j, (key, title, unit) in enumerate(columns):
        x = 318*j
        draw.rounded_rectangle((x, top, x+303, top+height), 17, fill=card, outline=edge, width=2)
        label(x+20, top+42, title, 28, white, True)
        label(x+282, top+43, 'TOP 5', 18, muted, True, 'r')
        draw.line((x+20, top+78, x+282, top+78), fill=edge, width=2)
        if not boards[key]:
            label(x+152, top+119, '暂无记录', 21, muted, False, 'm')
        for i, item in enumerate(boards[key]):
            y = top + 119 + 79*i
            label(x+17, y, i+1, 20, pink if not i else muted, 'score')
            avatar(x+65, y, 46, item)
            label(x+103, y-15, item['name'] or '群友', 21, white, True, 'l', 187)
            label(x+103, y+15, f"{item['count']:,} {unit}", 20, pink if not i else muted, False, 'l', 187)
    label(470, top+height+40, '综合分按各项与本群当日最高值的比例折算，满分 100 分。', 20, muted, False, 'm')
    return panel


_PALETTE = (theme.RUBY, (138, 72, 94), theme.SILVER_DIM,
            (157, 145, 168), (101, 67, 92), theme.SILVER)


def render_daily_report(report: dict, dest: Path) -> str:
    """渲染成功返回绝对 PNG 路径；异常/超限返回空串，不截断主要正文。

    最多 6 话题、6 群友、5 引语；摘要 900 字、引语 360 字、结语 600 字。
    不依赖网络、模型、OlivOS 运行时，调用方负责数据真实性及日期覆盖范围。
    """
    try:
        from PIL import ImageDraw
        normalized = _normalize(report)
        height, ops = _layout(normalized)
        img = theme.background(W, height)
        theme.notched_frame(img, 42, 42, W - 42, height - 42)
        theme.moon(img, 935, 183, 32)
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((24, 24, W - 24, height - 24), radius=18,
                               outline=theme.LINE + (255,), width=1)
        draw.rectangle((71, 86, 76, 120), fill=theme.RUBY)
        for op in ops:
            kind = op[0]
            if kind == 'text':
                _, xy, value, face, color = op
                draw.text(xy, value, font=face, fill=color)
            elif kind == 'rankings':
                img.paste(op[2], (70, op[1]), op[2])
            elif kind == 'card':
                draw.rounded_rectangle(op[1], radius=16, fill=theme.CARD, outline=theme.LINE, width=1)
            elif kind == 'avatar':
                _avatar(img, op[1], op[2], op[3])
            elif kind == 'bubble':
                x0, y0, x1, y1 = op[1]
                draw.rounded_rectangle(op[1], radius=12, fill=(34, 27, 36), outline=theme.SILVER_DIM, width=1)
                draw.polygon(((x0, y0 + 28), (x0 - 15, y0 + 40), (x0, y0 + 52)),
                             fill=(34, 27, 36), outline=theme.SILVER_DIM)
                draw.line((x0, y0 + 29, x0, y0 + 51), fill=(34, 27, 36), width=2)
            elif kind == 'proportions':
                x, y, width, height = op[1]
                weights = op[2]
                total = sum(weights)
                draw.rounded_rectangle((x, y, x + width, y + height), radius=5, fill=theme.LINE)
                if total:
                    used = 0
                    for i, weight in enumerate(weights):
                        start = x + round(width * used / total)
                        used += weight
                        end = x + round(width * used / total)
                        if weight:
                            draw.rectangle((start, y, end, y + height), fill=_PALETTE[i % len(_PALETTE)])
            elif kind == 'line':
                draw.line(op[1], fill=theme.LINE, width=1)
            elif kind == 'chart':
                _, y, hours = op
                maximum = max(hours) or 1
                baseline = y + 210
                for fraction in (0, .5, 1):
                    yy = baseline - 180 * fraction
                    draw.line((90, yy, 990, yy), fill=theme.LINE)
                for i, count in enumerate(hours):
                    x = 92 + i * 37.3
                    bar_height = count / maximum * 180
                    if count:
                        draw.rounded_rectangle((x, baseline - max(2, bar_height), x + 25, baseline),
                                               radius=3, fill=theme.RUBY if count == maximum else theme.SILVER_DIM)
                    if i % 3 == 0 or i == 23:
                        draw.text((x - 1, baseline + 12), f'{i:02}', font=theme.font(16), fill=theme.MUTED)
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        img.convert('RGB').save(dest, format='PNG', optimize=True)
        return str(dest.resolve())
    except Exception:  # noqa: BLE001 - 图形或输入错误交由调用方做文字回退
        logger.exception('每日群聊日报图片生成失败')
        return ''


def render_board(data, dest):
    """Daily top five or one member's seven calendar days, local assets only."""
    from PIL import ImageDraw
    from .shrimp_replay import sheet, put, short, WHITE, PINK, DIM, EDGE, CARD

    title, unit = data['title'], data['unit']
    if 'leaders' in data:
        leaders = data['leaders']
        height = 425 + 112 * len(leaders)
        img, draw = sheet(title, '本群前五    /    '+data['label'], height,
                          f'发「我的{title}」或「{title} @某人」看近七天')
        for i, item in enumerate(leaders):
            y = 224 + 112*i
            draw.rounded_rectangle((76,y,1024,y+98),16,fill=CARD,outline=theme.RUBY if not i else EDGE,width=2)
            put(draw,105,y+26,f'{i+1:02}',32,PINK)
            _avatar(img,(187,y+16,66),item.get('avatar_path',''),item['name'])
            put(draw,285,y+26,short(item['name'],30,435),30,WHITE)
            put(draw,990,y+23,f"{item['count']:,} {unit}",34,PINK,align='right')
        hint = ('各项按本群当日最高值折算    ·    消息 50%    字数 30%    图片 20%'
                if unit == '分' else '每天 23:30 重新统计    ·    发「昨日'+title+'」看上期')
        put(draw,550,height-177,hint,21,DIM,align='center')
    else:
        values, days = data['values'], data['days']
        peak = max((v or 0 for v in values), default=0)
        total = round(sum(v or 0 for v in values), 2)
        footer = '空缺表示当天没有群消息记录' if None in values else '每天 23:30 换期    ·    北京时间'
        img, draw = sheet(title+'  ·  个人趋势', '近七天    /    '+data['label'], 1000, footer)
        draw.rounded_rectangle((76,223,1024,359),16,fill='#211720',outline=EDGE,width=2)
        _avatar(img,(105,250,82),data.get('avatar_path',''),data['name'])
        put(draw,212,267,short(data['name'],32,305),32,WHITE)
        for x,label,n in [(660,'累计',total),(892,'单日最高',peak)]:
            draw.line((x-118,254,x-118,327),fill=EDGE,width=2)
            put(draw,x,243,short(f'{n:,} {unit}',30,208),30,PINK,align='center')
            put(draw,x,298,label,21,DIM,align='center')
        put(draw,91,397,{'张':'每日图片张数','字':'每日字数','条':'每日消息条数','分':'每日综合得分'}[unit],25,WHITE)
        put(draw,1000,400,days[0][5:].replace('-','/')+'  —  '+days[-1][5:].replace('-','/'),22,DIM,align='right')
        baseline=762
        for j in range(5):
            y=baseline-j*66
            draw.line((96,y,1004,y),fill=EDGE,width=1)
        last=None
        for i,(day,v) in enumerate(zip(days,values)):
            x=160+i*130
            put(draw,x,787,day[5:].replace('-','/'),22,DIM,align='center')
            if v is None:
                put(draw,x,708,'—',26,DIM,align='center')
                last=None
                continue
            y=baseline-round(v*264/max(1,peak))
            if v:
                y=min(y,baseline-4)
                draw.rounded_rectangle((x-34,y,x+34,baseline),radius=4,fill=theme.RUBY if v==peak else '#72515f')
            if last:
                draw.line((last,(x,y)),fill=PINK,width=4)
            last=(x,y)
        for i,v in enumerate(values):
            if v is None:
                continue
            x=160+i*130
            y=baseline-(max(4,round(v*264/max(1,peak))) if v else 0)
            draw.ellipse((x-7,y-7,x+7,y+7),fill=WHITE,outline=theme.RUBY,width=2)
            put(draw,x,y-46,f'{v:,}',23,WHITE,align='center')
    dest = Path(dest)
    dest.parent.mkdir(parents=True,exist_ok=True)
    img.convert('RGB').save(dest,'PNG')
