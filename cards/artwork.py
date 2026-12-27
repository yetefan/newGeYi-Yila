"""Original supplied WEBP resources, with safe print areas measured in source pixels."""

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from .core import check

ROOT = Path(__file__).with_name("assets")
WINDOWS = [
    (61, 81, 449, 669),
    (96, 120, 415, 651),
    (98, 94, 414, 675),
    (106, 97, 408, 669),
    (105, 147, 416, 625),
    (84, 190, 429, 591),
]
ACCENTS = ["#635034", "#415670", "#745014", "#812838", "#345766", "#84602b"]
PAPER = {
    1: (79, 169, 433, 595),
    2: (73, 84, 438, 687),
    12: (114, 99, 618, 424),
    13: (118, 113, 651, 414),
    14: (83, 111, 429, 661),
    15: (108, 106, 660, 402),
}
SCENES = {
    "卡牌包": 1,
    "系列收藏册": 2,
    "收藏卡面": 2,
    "卡牌菜单": 2,
    "战斗菜单": 2,
    "战斗信息": 2,
    "抽卡结果": 11,
    "首次发现": 11,
    "我的卡组": 15,
}
COMMANDS = {
    "交换卡牌": 12,
    "赠送卡牌": 12,
    "确认交换": 12,
    "确认赠送": 12,
    "拒绝交换": 12,
    "拒绝赠送": 12,
    "收藏成就": 13,
    "对战成就": 13,
    "收藏排行榜": 14,
    "收藏榜": 14,
    "珍藏榜": 14,
    "探索榜": 14,
    "寻秘榜": 14,
    "图鉴榜": 14,
    "仓库榜": 14,
    "卡组列表": 15,
    "竞技场": 19,
    "竞技排行": 19,
    "无尽之塔": 20,
    "卡牌市场": 21,
    "市场查询": 21,
    "市场登记": 21,
    "市场撤销": 21,
}


@lru_cache(maxsize=21)
def asset(n):
    check(isinstance(n, int) and 1 <= n <= 21)
    with Image.open(ROOT / f"{n:02}.webp") as im:
        return im.convert("RGB")


def place(im, pic, rect):
    x, y, w, h = rect
    fitted = ImageOps.contain(pic, (w, h), Image.Resampling.LANCZOS)
    pos = (x + (w - fitted.width) // 2, y + (h - fitted.height) // 2)
    im.paste(fitted, pos, fitted if fitted.mode == "RGBA" else None)


def cover(data=None):
    from .render import decode

    im = asset(10).copy()
    if data:
        place(im, decode(data), (85, 85, 598, 342))
    return im


def card(a, cfg, data, strict):
    from .render import face

    return face(a, cfg, data, strict)


def legacy_card(a, cfg, data, strict):
    from .render import decode, font, lines

    l = cfg["layout"]
    W, H = l["width"], l["height"]
    j = a["star"] - 1
    level = cfg["levels"][j]
    check(
        abs(W / H - 2 / 3) < 0.005,
        "配套卡框使用 2:3 比例。其他比例请切换为自定义模板。",
    )
    im = asset(j + 4).resize((W, H), Image.Resampling.LANCZOS)
    d = ImageDraw.Draw(im)
    scale = W / 512

    def px(v):
        return round(v * scale)

    x, y, r, b = map(px, WINDOWS[j])
    w = r - x
    cx = (x + r) // 2
    ink = "#16253c"
    accent = level.get("frameInk") or ACCENTS[j]
    title = a.get("name") or "卡名占位"
    info = "  ·  ".join(filter(None, [level["name"], a.get("type"), a.get("source")]))
    stars = " ".join((level.get("icon") or "★") for _ in range(j + 1))
    desc = a.get("desc", "")

    def fit(txt, size, family, width):
        while size > px(10) and font(size, family).getlength(txt) > width:
            size -= 1
        f = font(size, family)
        if strict:
            check(f.getlength(txt) <= width, "卡名、星标或来源超出卡框")
        return f

    tf = fit(title, min(px(27), l["titleSize"]), "中宋", w - px(28))
    sf = fit(info, px(13), "微软雅黑", w - px(30))
    starfont = fit(stars, px(16), "符号", w - px(120))
    size = min(px(16), l["bodySize"])
    while True:
        body = font(size, l["font"])
        rows = lines(desc, body, w - px(32)) if desc else []
        pitch = size + px(5)
        footer = px(76) + max(2, len(rows)) * pitch
        if footer <= (b - y) * 0.46 or size <= px(11):
            break
        size -= 1
    if strict:
        check(footer <= (b - y) * 0.5, "卡框正文过长，请缩短描述或调小字号")
    end = b - min(footer, (b - y) // 2)
    top = y + px(34)
    h = end - top
    d.text(
        (x + px(14), y + px(17)),
        "№ " + (a.get("num") or "000000"),
        font=font(px(13), "英文"),
        fill=ink,
        anchor="lm",
    )
    d.text((r - px(14), y + px(16)), stars, font=starfont, fill=accent, anchor="rm")
    if data:
        src = decode(data)
        zoom = a.get("zoom", 100) / 100
        check(0.05 <= zoom <= 10, "缩放为 5% 到 1000%")
        ratio = (min if a.get("fit") else max)(w / src.width, h / src.height) * zoom
        dx = (w - src.width * ratio) * a.get("panX", 50) / 100
        dy = (h - src.height * ratio) * a.get("panY", 0) / 100
        pic = src.transform(
            (w, h),
            Image.Transform.AFFINE,
            (1 / ratio, 0, -dx / ratio, 0, 1 / ratio, -dy / ratio),
            Image.Resampling.BICUBIC,
        )
        im.paste(pic, (x, top), pic)
    else:
        d.rectangle((x, top, r - 1, end - 1), "#d7dce2")
        d.text(
            (cx, top + h // 2),
            "立 绘 占 位",
            font=font(px(16)),
            fill="#636e80",
            anchor="mm",
        )
    d.line((x, top, r - 1, top), accent, px(1))
    d.line((x, end, r - 1, end), accent, px(1))
    d.text((cx, end + px(24)), title, font=tf, fill=ink, anchor="mm")
    d.text((cx, end + px(50)), info, font=sf, fill=accent, anchor="mm")
    for i, row in enumerate(rows):
        cy = end + px(68) + i * pitch
        if cy + size > b:
            break
        center = l["align"] == "中"
        d.text(
            (cx if center else x + px(16), cy),
            row,
            font=body,
            fill=ink,
            anchor="mt" if center else "lt",
        )
    return im


def menu_rows(d, rect, text, ink, accent):
    from .render import font

    x, y, right, bottom = rect
    width = right - x
    intro, *groups, footer = text.split("\n\n")
    groups = [part.splitlines() for part in groups]
    pitch = (bottom - y - 142) / (sum(map(len, groups)) + len(groups) * 0.53)
    size = min(45, int(pitch * 0.72))
    center = (x + right) // 2

    def put(left, cy, value, face, color, anchor="lm"):
        d.text((left, round(cy)), value, font=face, fill=color, anchor=anchor)

    put(center, y + 23, intro, font(41), ink, "mm")
    y += 59
    for index, (heading, *rows) in enumerate(groups, 1):
        title, _, hint = heading.partition("｜")
        y += pitch * 0.32
        cy = round(y + pitch / 2)
        d.rounded_rectangle((x, cy - 28, right, cy + 28), 8, fill="#e6dccb")
        put(x + 16, cy, f"{index:02}", font(33, "英文"), accent)
        put(x + 84, cy, title, font(41, "粗体"), ink)
        put(right - 16, cy, hint, font(32), accent, "rm")
        y += pitch * 1.21
        for row in rows:
            cells = row.split("　")
            cell_width = width / len(cells)
            for i, cell in enumerate(cells):
                left = x + 12 + i * cell_width
                cmd, _, arg = cell.partition(" ")
                if cell.endswith("。"):
                    cmd, arg = cell, ""
                face = font(size)
                if face.getlength(cell) > cell_width - 24:
                    face = font(int(size * (cell_width - 24) / face.getlength(cell)))
                put(left, y + pitch / 2, cmd, face, ink)
                if arg:
                    put(
                        left + face.getlength(cmd + " "),
                        y + pitch / 2,
                        arg,
                        face,
                        accent,
                    )
            y += pitch
    d.line((x, bottom - 51, right, bottom - 51), accent, 2)
    put(center, bottom - 18, footer, font(35), accent, "mm")


def pack_rows(d, rect, directory, has_pics, ink, accent):
    from .render import font

    x, y, r, bottom = rect
    width = r - x
    profile, title, items, hint = directory

    def write(left, cy, value, size, limit, color=ink, family="微软雅黑", anchor="lm"):
        value = " ".join(value.splitlines())
        face = font(size, family)
        if face.getlength(value) > limit:
            face = font(max(30, int(size * limit / face.getlength(value))), family)
            if face.getlength(value) > limit:
                value = value[: limit // face.size * 2]
                while value and face.getlength(value + "…") > limit:
                    value = value[:-1]
                value += "…"
        d.text((left, cy), value, font=face, fill=color, anchor=anchor)

    for i, line in enumerate(profile):
        write(
            (x + r) // 2,
            y + 30,
            line,
            46 if not i else 37,
            width,
            ink,
            "粗体" if not i else "微软雅黑",
            "mm",
        )
        y += 66 if not i else 56
    y += 18
    heading, _, pages = title.partition("   ")
    write(x, y + 30, heading, 45, width, ink, "粗体")
    write(r, y + 30, pages, 36, width, accent, anchor="rm")
    y += 73
    d.line((x, y, r, y), accent, 2)
    y += 17
    cols = 2 if has_pics and len(items) > 6 else 1
    rows = (len(items) + cols - 1) // cols
    pitch = min(105, (bottom - y - 94 - (393 if has_pics else 0)) // max(1, rows))
    cw = (width + 26) // cols - 26
    for i, (index, name, count, total) in enumerate(items):
        left = x + (i % cols) * (cw + 26)
        cy = y + (i // cols) * pitch + pitch // 2
        radius = min(34, pitch // 2 - 5)
        d.rounded_rectangle(
            (left, cy - radius, left + 78, cy + radius), 12, fill="#283955"
        )
        write(left + 39, cy, str(index), 39, 70, "#fff2d6", "粗体", "mm")
        write(
            left + 99,
            cy,
            name,
            44 if cols == 1 else 38,
            cw - (540 if cols == 1 else 270),
        )
        write(left + cw, cy, f"{count}/{total}", 38, 155, accent, "粗体", "rm")
        if cols == 1 and cw > 900:
            d.rounded_rectangle(
                (left + cw - 422, cy - 7, left + cw - 180, cy + 7), 7, fill="#d3c7b4"
            )
            if count:
                d.rounded_rectangle(
                    (
                        left + cw - 422,
                        cy - 7,
                        left + cw - 422 + max(14, round(242 * count / total)),
                        cy + 7,
                    ),
                    7,
                    fill="#967042",
                )
    y += pitch * rows + 10
    write((x + r) // 2, y + 34, hint, 36, width, accent, anchor="mm")
    if not has_pics and bottom - y >= 500:
        y += 144
        write(x, y, "常用指令", 44, width, ink, "粗体")
        d.line((x, y + 41, r, y + 41), accent, 2)
        for command, help_text in [
            ("卡牌包 全部", "查看全部卡牌和实例号"),
            ("卡牌包 重复", "只看拥有多张的卡牌"),
            ("卡牌包 3星", "按星级筛选"),
            ("展示卡牌 实例号", "在这里展示最多三张卡"),
        ]:
            y += 78
            write(x, y, command, 39, 480)
            write(r, y, help_text, 36, 480, accent, anchor="rm")
    return y + 76


def page(cfg, scene, title, text, pics, directory=None, stars=None):
    """Route old gallery calls through the same landscape layout."""
    from .render import sheet

    return sheet(cfg, title, text, pics, scene=scene)
