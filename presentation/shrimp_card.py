"""House Wren menu and weekly ranking cards."""

from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageOps

from . import theme as t
from .daily_report_avatars import AvatarCache
from .. import config


def avatar(uid):
    try:
        folder = config.get_state_dir() / 'daily_reports' / 'avatars'
        path = AvatarCache(folder, timeout=8).get(uid)
        if not path:
            path = AvatarCache(folder, timeout=6, alternate=True).get(uid)
        if path:
            with Image.open(path) as img:
                return ImageOps.fit(img.convert('RGB'), (62, 62))
    except Exception:  # noqa: BLE001 - avatar failure falls back to the initial
        return None


def render(path, title, ranks, best, notices, menu=None, period_text=''):
    if menu:
        from .menu_card import render_sections

        render_sections(path, '伊 菈  ·  虾头榜', menu, '北京时间每周一中午结算  ·  积分不影响好感度')
        return
    w = 1100
    count = max(3, len(ranks))
    bottom = 274 + count * 92
    h = bottom + 380 + 36 * len(notices)
    img = t.background(w, h)
    t.notched_frame(img, 38, 38, w - 38, h - 38)
    t.crest(img, 144, 135, 49)
    t.moon(img, w - 151, 135, 42)
    t.gradient_text(img, title, t.title_font(52), 234, 86, (236, 240, 246), (150, 156, 168))
    d = ImageDraw.Draw(img)

    def label(x, y, text, size, width, color=t.CREAM):
        font = t.font(size)
        text = ' '.join(text.split())
        if font.getlength(text) > width:
            while text and font.getlength(text + '…') > width:
                text = text[:-1]
            text += '…'
        d.text((x, y), text, font=font, fill=color)

    label(240, 166, period_text or '伊 菈    /    H O U S E    W R E N', 19, 600, t.SILVER_DIM)
    for x, s in zip([103, 225, 554, 735, 863], ['名次', '群成员', '累计虾头值', '次数', '历史最高']):
        label(x, 220, s, 23, 160, t.SILVER)
    with ThreadPoolExecutor(max_workers=5) as pool:
        photos = list(pool.map(avatar, [r[0] for r in ranks]))
    mask = Image.new('L', (62, 62))
    ImageDraw.Draw(mask).ellipse((0, 0, 61, 61), 255)
    for i, (_, total, n, peak, name) in enumerate(ranks):
        y = 274 + i * 92
        d.rounded_rectangle((88, y, 1012, y + 81), 12, t.CARD, t.RUBY if i < 3 else t.LINE)
        if i < 3:
            t.ruby_diamond(d, 121, y + 41, 18 - i * 3)
        label(148, y + 19, str(i + 1), 28, 60)
        if photos[i]:
            img.paste(photos[i], (222, y + 10), mask)
        else:
            d.ellipse((222, y + 10, 284, y + 72), fill=t.RUBY_DEEP)
            label(239, y + 19, name[:1], 27, 34)
        label(305, y + 20, name, 26, 225)
        for x, v in zip([565, 744, 883], [total, n, peak]):
            label(x, y + 18, str(v), 30, 145, t.SILVER)
    if not ranks:
        label(230, 366, '还没有人上榜，今天的海面很平静。', 33, 740)
    if best:
        e = best[0]
        label(
            100,
            bottom + 24,
            f'本期最高   ·   #{e.get("number", e["id"])}《{e["title"]}》  {max(e["scores"].values())} 分',
            29,
            900,
        )
        label(100, bottom + 78, '伊菈   /   ' + e['comment'], 24, 900, t.SILVER)
    for i, s in enumerate(notices):
        label(100, bottom + 129 + i * 36, s, 22, 885)
    t.divider(img, h - 169, w // 2)
    t.paper_plane(img, 226, h - 180)
    t.tarot_fan(img, w - 188, h - 149)
    label(405, h - 125, '伊 菈    /    H O U S E    W R E N', 20, 356, t.MUTED)
    img.convert('RGB').save(path, 'PNG')
