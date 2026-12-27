from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .core import check
if __package__ == "cards":  # standalone card console
    from presentation.fonts import resolve
else:
    from ..presentation.fonts import resolve


@lru_cache(maxsize=64)
def font(size, f="微软雅黑"):
    return ImageFont.truetype(
        resolve({
            "微软雅黑": "msyh.ttc",
            "中宋": "STZHONGS.TTF",
            "楷体": "simkai.ttf",
            "英文": "georgia.ttf",
            "粗体": "msyhbd.ttc",
            "符号": "seguisym.ttf",
        }[f]),
        size,
    )


def lines(text, f, width):
    result = []
    for para in text.split("\n"):
        line = ""
        for ch in para:
            if f.getlength(line + ch) > width:
                if ch in "，。、；：！？】）》”" and len(line) > 1:
                    result.append(line[:-1])
                    line = line[-1:]
                else:
                    result.append(line)
                    line = ""
            line += ch
        result.append(line)
    return result


def decode(data):
    check(len(data) <= 16 * 1024**2, "图片不能超过16MB")
    with Image.open(BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as im:
        check(
            0 < im.width * im.height <= 24000000
            and not getattr(im, "is_animated", False),
            "请用静态图片，最多2400万像素",
        )
        return ImageOps.exif_transpose(im).convert("RGBA")


def gem(d, x, y, r, color):
    d.polygon(
        [(x, y - r), (x + r * 0.65, y), (x, y + r), (x - r * 0.65, y)],
        color,
        "#e1cdd4",
        2,
    )
    d.polygon([(x, y - r * 0.65), (x, y), (x - r * 0.38, y)], "#fff0df")


def border(d, W, H, color):
    for n, t in [(12, 3), (20, 1), (29, 1)]:
        b = 35 - n // 2
        w, h = W - n, H - n
        d.line(
            [
                (n + b, n),
                (w - b, n),
                (w, n + b),
                (w, h - b),
                (w - b, h),
                (n + b, h),
                (n, h - b),
                (n, n + b),
                (n + b, n),
            ],
            color,
            t,
        )
    for x, s in [(22, 1), (W - 22, -1)]:
        for y, v in [(22, 1), (H - 22, -1)]:
            for j in [0, 8]:
                d.line(
                    [
                        (x + s * 7, y + v * (92 + j)),
                        (x + s * (22 + j), y + v * (22 + j)),
                        (x + s * (92 + j), y + v * 7),
                    ],
                    color,
                    2,
                )
            gem(d, x + 14 * s, y + 14 * v, 16, "#a02243")


def token_face(a, cfg, data):
    return face(a, cfg, data, battle=True, token=True)


def validate_design(cfg):
    from .collection import upgrade

    l = upgrade(cfg)["fullArt"]
    for key, lo, hi in (
        ("width", 760, 1800),
        ("height", 1100, 2600),
        ("wideWidth", 1280, 2600),
        ("wideHeight", 840, 1800),
        ("edge", 2, 14),
        ("radius", 0, 90),
        ("opacity", 170, 255),
        ("bodySize", 26, 44),
        ("titleSize", 40, 84),
        ("screen", 1920, 3600),
        ("compression", 0, 9),
    ):
        check(type(l[key]) is int and lo <= l[key] <= hi, f"{key} 范围为 {lo}–{hi}")
    check(
        l["width"] < l["height"] and l["wideWidth"] > l["wideHeight"],
        "普通卡应为竖版，奇点应为横版",
    )
    check(l["font"] in ["微软雅黑", "中宋", "楷体"], "请选择正文字体")
    return l


def fit_font(text, width, size, family="微软雅黑"):
    face = font(size, family)
    if face.getlength(text) > width:
        face = font(max(18, int(size * width / face.getlength(text))), family)
    return face


def fade(im, start, solid, opacity):
    start = max(0, start)
    ramp = Image.new("L", (1, im.height))
    ramp.putdata(
        [
            round(opacity * min(1, max(0, (y - start) / max(1, solid - start))) ** 0.84)
            for y in range(im.height)
        ]
    )
    im.paste("#080e1a", (0, 0, *im.size), ramp.resize(im.size))


def spectrum(size):
    import colorsys

    bar = Image.new("RGB", (size[0], 1))
    bar.putdata(
        [
            tuple(
                int(v * 255)
                for v in colorsys.hsv_to_rgb((i / size[0] + 0.5) % 1, 0.54, 1)
            )
            for i in range(size[0])
        ]
    )
    return bar.resize(size)


def face(
    a,
    cfg,
    data=None,
    strict=False,
    template=None,
    *,
    battle=False,
    token=False,
    code="",
    badge="",
    compact=False,
    note="",
):
    import re

    from PIL import ImageFilter

    from .modes import skill_blocks

    l = validate_design(cfg)
    star = None if token else a["star"]
    level = (
        {"name": "衍生随从", "color": "#d0b680"} if token else cfg["levels"][star - 1]
    )
    wide = star == 6
    w, h = (l["wideWidth"], l["wideHeight"]) if wide else (l["width"], l["height"])
    ink = "#fffaf1"
    text_size = l["bodySize"]
    heading = a.get("name") or "未命名草稿"
    kind = a.get("type", "角色")
    if kind == "事件" and (a.get("sticker") or "贴纸" in a.get("source", "")):
        kind += " · 贴纸"
    tags = [cfg["battle"]["tags"].get(t, {}).get("name", "") for t in a.get("tags", [])]
    if battle:
        stats = (
            f"攻击 {a.get('atk', 0)}   生命 {a.get('hp', 0)}" if kind == "角色" else ""
        )
        meta = "   /   ".join(filter(None, [kind, stats, " · ".join(tags)]))
        body = ""
        skills = skill_blocks(a, cfg) if not compact else []
    else:
        series = " · ".join(
            cfg["series"].get(k, {}).get("name", "") for k in a.get("series", [])
        )
        meta = "   /   ".join(filter(None, [kind, series, a.get("source", "")]))
        body = a.get("desc", "")
    pad = round(w * 0.055)
    room = w - 2 * pad
    rows = []

    def add(txt, size, family, color, gap, center=False):
        if not txt:
            return
        f = font(size, family)
        wrapped = lines(str(txt), f, room)
        if battle and not center and len(wrapped) > 1 and len(wrapped[-1]) < 6:
            pair = wrapped[-2] + wrapped[-1]
            cuts = [
                i + 1
                for i, c in enumerate(pair)
                if c in "，。 、"
                and i >= 4
                and i < len(pair) - 6
                and f.getlength(pair[i + 1 :]) <= room
                and f.getlength(pair[: i + 1]) <= room
            ]
            if cuts:
                cut = cuts[-1]
                wrapped[-2:] = [pair[:cut], pair[cut:]]
        for row in wrapped:
            rows.append((row, f, color, gap, center))
            gap = 0

    add(heading, l["titleSize"] + (10 if compact else 0), "粗体", ink, 0, True)
    if not compact:
        add(meta, text_size, "微软雅黑", "#ffe0a2", 15, True)
        if battle:
            for name, description, rules in skills:
                add(name, text_size + 8, "粗体", "#ffdb91", 26)
                for rule in rules:
                    add(rule, text_size + 4, "微软雅黑", "#fffaf1", 9)
                add(description, max(24, text_size - 4), "楷体", "#b9ccd6", 7)
            if not skills:
                add("无特殊效果", text_size, "微软雅黑", "#cbd8e3", 20, True)
        for row in body.splitlines():
            special = row.startswith("【")
            add(
                row,
                text_size + 2 if special else text_size,
                "粗体" if special else l["font"],
                "#ffe6ac" if special else ink,
                14 if special else 7,
            )
        add(note, text_size, l["font"], "#ffe6ac", 14, True)
    elif battle and stats:
        add(stats, 40, "粗体", "#ffdf98", 4, True)
    block = sum(f.size + 12 + gap for _, f, _, gap, _ in rows) + 42
    if block > h * 0.55:
        # Keep text at a readable size. Widen long landscape cards, extend portrait cards.
        h = max(h, block + int(0.48 * h))
        if wide:
            w = max(w, h + max(220, h // 3))
    check(w * h <= 18000000, "卡面文字过长，请缩短描述或技能文字")
    start = h - block
    im = Image.new("RGB", (w, h), "#243149")
    if data:
        src = decode(data)
        back = ImageOps.fit(
            src.convert("RGB"), (max(1, w // 20), max(1, h // 20))
        ).filter(ImageFilter.GaussianBlur(5))
        im = (
            ImageOps.fit(decode(template).convert("RGB"), (w, h))
            if template
            else back.resize((w, h), Image.Resampling.BICUBIC)
        )
        # One resample of the foreground, preserving the entire source by default.
        bound = min(h, start + round(h * 0.135))
        scale = min(w / src.width, bound / src.height)
        if a.get("fullCrop") and not wide:
            scale = max(w / src.width, bound / src.height) * max(
                0.05, min(3, a.get("zoom", 100) / 100)
            )
        size = (max(1, round(scale * src.width)), max(1, round(scale * src.height)))
        if size[0] * size[1] > 20000000:
            size = (
                max(1, round(src.width * min(w / src.width, bound / src.height))),
                max(1, round(src.height * min(w / src.width, bound / src.height))),
            )
        pic = src.resize(size, Image.Resampling.LANCZOS)
        x = (
            round((w - pic.width) * a.get("panX", 50) / 100)
            if a.get("fullCrop") and not wide
            else (w - pic.width) // 2
        )
        y = (
            round((bound - pic.height) * a.get("panY", 0) / 100)
            if a.get("fullCrop") and not wide
            else max(0, (bound - pic.height) // 2)
        )
        if not template and not a.get("fullCrop"):
            # Extend edge colours into spare space without cropping or enlarging the subject.
            if y and pic.width == w:
                for top, bottom, sy in ((0, y, 0), (y + pic.height, h, pic.height - 1)):
                    if bottom > top:
                        band = (
                            pic.crop((0, sy, w, sy + 1))
                            .resize((w, bottom - top))
                            .filter(ImageFilter.GaussianBlur(24))
                        )
                        im.paste(band, (0, top), band)
            elif x and pic.width < w:
                for left, right, sx in ((0, x, 0), (x + pic.width, w, pic.width - 1)):
                    band = (
                        pic.crop((sx, 0, sx + 1, pic.height))
                        .resize((right - left, pic.height))
                        .filter(ImageFilter.GaussianBlur(16))
                    )
                    im.paste(band, (left, y), band)
        im.paste(pic, (x, y), pic)
    if token and not data:
        gem(ImageDraw.Draw(im), w // 2, start // 2, w // 5, cfg["sheet"]["accent"])
    fade(im, start - round(h * 0.14), start + 45, l["opacity"])
    d = ImageDraw.Draw(im)
    y = start
    for value, f, color, gap, center in rows:
        y += gap
        if battle and color == "#ffdb91":
            left = pad + int(f.getlength(value)) + 24
            if left < w - pad - 16:
                d.line(
                    (left, y + f.size // 2, w - pad - 10, y + f.size // 2),
                    fill="#927f61",
                    width=2,
                )
                gem(d, w - pad - 8, y + f.size // 2, 8, "#efcc8d")
        if battle and not center and color == "#fffaf1":
            x = pad
            for part in re.split(
                r"(^[^，。]{1,14}(?:时|后|前|期间)(?=，)|[0-9]+(?:点|张|次|%|回合)|「[^」]+」)",
                value,
            ):
                if not part:
                    continue
                accent = (
                    "#7de4dc"
                    if part[0].isdigit() or part.startswith("「")
                    else "#ffdb91"
                    if x == pad and value.startswith(part + "，")
                    else color
                )
                d.text(
                    (x, y + f.size),
                    part,
                    fill=accent,
                    font=f,
                    anchor="ls",
                    stroke_width=1,
                    stroke_fill="#101621",
                )
                x += f.getlength(part)
            y += f.size + 12
            continue
        d.text(
            (w // 2 if center else pad, y),
            value,
            fill=color,
            font=f,
            anchor="mt" if center else "lt",
            stroke_width=1,
            stroke_fill="#101621",
        )
        y += f.size + 12
    rainbow = wide and l["iridescent"]
    edge = level["color"]
    radius = l["radius"]
    stroke = l["edge"]
    mask = Image.new("L", im.size)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, w - 1, h - 1), radius, outline=255, width=stroke
    )
    im.paste(spectrum(im.size) if rainbow else edge, (0, 0, w, h), mask)

    def pill(txt, x, y, right=False, accent=False):
        f = fit_font(txt, w // 2 - 100, 47 if compact else 38, "粗体")
        width = round(f.getlength(txt)) + 50
        if right:
            x -= width
        rect = (x, y, x + width, y + 68)
        d.rounded_rectangle(
            rect,
            20,
            fill="#0b1322",
            outline="#d0b680" if not accent else "#e2e8fa",
            width=2,
        )
        if accent:
            if rainbow:
                im.paste(spectrum((width - 28, 6)), (x + 14, y + 60))
            else:
                d.line((x + 15, y + 61, x + width - 15, y + 61), edge, 6)
        d.text(
            (x + width // 2, y + 32),
            txt,
            font=f,
            anchor="mm",
            fill=ink if accent else "#ffe0a1",
        )

    pill(level["name"], 30, 30, accent=True)
    if code:
        pill(code, w - 30, 30, True)
    if badge and l["badges"]:
        pill(badge, 30, 110)
    alpha = Image.new("L", im.size)
    ImageDraw.Draw(alpha).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=255)
    im.putalpha(alpha)
    return im


def canvas(cfg, title, w, h):
    theme = cfg["sheet"]
    im = Image.new("RGB", (w, h), theme["bg"])
    d = ImageDraw.Draw(im)
    accent = theme["accent"]
    d.rectangle((0, 0, w, 9), accent)
    d.text(
        (60, 65),
        title,
        font=fit_font(title, w - 510, 57, "中宋"),
        anchor="lm",
        fill=theme["ink"],
    )
    d.text(
        (w - 58, 65),
        "YILA    /    CARD ARCHIVE",
        font=font(27, "英文"),
        anchor="rm",
        fill="#ddc59c",
    )
    d.line((58, 118, w - 58, 118), "#4c4655", 2)
    return im, d


def menu(cfg, title, text):
    from pathlib import Path

    _, *groups, _ = text.split("\n\n")
    battle = title == "战斗菜单"
    with Image.open(Path(__file__).parent / "assets" / "astrolabe.png") as art:
        im = ImageOps.fit(art.convert("RGB"), (2400, 1440))
    d = ImageDraw.Draw(im, "RGBA")
    ink, gold, accent = "#e6edf0", "#f4ce88", "#6ce0d4"

    def put(x, y, word, size, color=ink, family="微软雅黑", limit=712, center=False):
        d.text(
            (x, y),
            word,
            font=fit_font(word, limit, size, family),
            fill=color,
            anchor="mm" if center else "lm",
        )

    d.rectangle((0, 0, 2400, 1440), fill=(4, 13, 28, 58))
    for x in [0, 1580]:
        d.rectangle((x, 0, x + 820, 1440), fill=(3, 16, 34, 223))
        edge = 819 if not x else x
        d.line((edge, 0, edge, 1440), gold, 3)
    for i, part in enumerate(groups):
        x = 54 if i < 3 else 1632
        y = 124 + i % 3 * 446
        heading, *rows = part.splitlines()
        name = heading.split("｜")[0]
        put(x, y, f"{i + 1:02d}", 39, accent, "英文")
        put(x + 82, y, name, 52, gold, "中宋")
        end = x + 100 + len(name) * 52
        d.line((end, y, x + 702, y), gold, 2)
        d.polygon(
            [(x + 697, y), (x + 704, y - 7), (x + 711, y), (x + 704, y + 7)], gold
        )
        for j, row in enumerate(rows):
            put(x, y + 78 + j * min(68, 310 // max(1, len(rows) - 1)), row, 40)
    for y in range(1440):
        d.line(
            (822, y, 1578, y),
            fill=(2, 16, 30, int(240 * max(0, 1 - y / 380, (y - 980) / 460))),
        )
    put(1200, 103, "伊菈卡牌", 108, "#fff4d5", "中宋", center=True)
    put(
        1200,
        216,
        ("战 斗" if battle else "收 藏") + "   ·   指 令 手 册",
        43,
        gold,
        center=True,
    )
    put(
        1200,
        1170,
        "直接发送「" + ("我的卡组" if battle else "卡牌包 001") + "」",
        48,
        "#ffedc5",
        "粗体",
        center=True,
    )
    put(1200, 1263, "A 查系列，001 查单卡", 37, center=True)
    put(
        1200,
        1340,
        "抽卡收藏请发「卡牌菜单」" if battle else "组卡与对战请发「战斗菜单」",
        37,
        accent,
        center=True,
    )
    return im


def directory_sheet(cfg, title, text):
    w = validate_design(cfg)["screen"]
    heading, *records = text.splitlines()
    intro = records.pop(0) if records and records[0].startswith("今日") else ""
    stats = records.pop(0) if intro and records else ""
    hint = records.pop() if records else ""
    if records and records[0] in ("我的系列", "公开系列"):
        records.pop(0)
    h = max(1060, round(w * 0.5), 400 + len(records) * 79)
    im, d = canvas(cfg, title, w, h)
    ink = cfg["sheet"]["ink"]
    left = round(w * 0.38)
    d.rounded_rectangle((62, 190, left - 50, h - 106), 32, fill="#302d40")
    for j, value in enumerate(
        [
            heading,
            intro,
            stats,
            "查看系列    卡牌包 A",
            "查看单卡    卡牌包 001",
            "查看原图    卡牌原图 001",
            "查看属性    卡牌属性 001",
        ]
    ):
        d.text(
            (106, 280 + j * 101),
            value,
            fill="#ffe2ad" if j == 0 else ink,
            font=fit_font(value, left - 215, 43 if not j else 34),
            anchor="lm",
        )
    d.text(
        (left + 24, 235), "系列目录", fill="#ffe2ad", font=font(46, "粗体"), anchor="lm"
    )
    for i, value in enumerate(records or ["获得第一张卡后，系列会出现在这里"]):
        y = 310 + i * 79
        d.line((left + 22, y - 33, w - 95, y - 33), fill="#4b4354", width=2)
        d.text(
            (left + 24, y),
            value,
            font=fit_font(value, w - left - 145, 40),
            fill=ink,
            anchor="lm",
        )
    d.text((w // 2, h - 56), hint, fill="#d8c693", font=font(32), anchor="mm")
    return im


def sheet(cfg, title, text="", images=(), scene=None, **_):
    from .artwork import asset

    if title in ("卡牌菜单", "战斗菜单") and text.count("\n\n") >= 2:
        return menu(cfg, title, text)
    w = validate_design(cfg)["screen"]
    f = font(max(32, cfg["sheet"]["size"]))
    ink = cfg["sheet"]["ink"]
    # Balanced text columns for reports, a separate top band for galleries.
    rows = lines(text, f, w - 140) if text else []
    columns = 2 if not images and len(rows) > 7 else 1
    if columns == 2:
        rows = lines(text, f, w // 2 - 106)
    pitch = f.size + 17
    nr = (len(rows) + columns - 1) // columns
    top = 160 + pitch * nr
    slots = sum(2 if p and p.width > p.height else 1 for p, _ in images)
    cols = min(6, max(3, slots))
    if title.startswith("抽卡结果") and slots <= 10:
        cols = min(5, max(3, slots))
    if title.startswith("抽卡结果") and slots > 10:
        cols = max(6, (slots + 1) // 2)
    if title == "卡牌包" and not images and text and "\n" in text:
        return directory_sheet(cfg, title, text)
    gap = 24
    cw = (w - 120 - gap * (cols - 1)) // cols
    ch = min(840, round(cw * 1.5))
    groups = []
    for pic, label in images:
        span = 2 if pic and pic.width > pic.height else 1
        if not groups or groups[-1][0] + span > cols:
            groups.append([0, []])
        size = span * (cw + gap) - gap
        caption = lines(label, font(30), size) if label else []
        groups[-1][1].append((pic, caption, size))
        groups[-1][0] += span
    heights = [ch + 32 + max(len(c) * 40 for _, c, _ in group) for _, group in groups]
    if images and len(groups) == 1:
        ch = min(ch, round(w * 0.32))
        heights = [ch + 32 + max(len(c) * 40 for _, c, _ in groups[0][1])]
    h = max(
        round(w * 0.54) if images else min(round(w * 0.54), max(520, top + 90)),
        top + sum(heights) + 38,
    )
    # Tall reports grow horizontally as well. Never stretch a card to fill its slot.
    width = max(w, h + max(160, h // 6))
    check(width * h <= 32000000, "展示内容过长，请缩短单页内容")
    im, d = canvas(cfg, title, width, h)
    offset = (width - w) // 2
    for i, line in enumerate(rows):
        d.text(
            (offset + 64 + (i // nr) * (w // columns), 148 + (i % nr) * pitch),
            line,
            font=f,
            anchor="lt",
            fill=ink,
        )
    top += (h - top - sum(heights) - 38) // 2 if images else 0
    for (used, group), height in zip(groups, heights):
        x = (width - used * (cw + gap) + gap) // 2
        for pic, caption, size in group:
            card = ImageOps.contain(
                pic if pic else asset(3), (size, ch), Image.Resampling.LANCZOS
            )
            pos = (x + (size - card.width) // 2, top + (ch - card.height) // 2)
            im.paste(card, pos, card if card.mode == "RGBA" else None)
            for i, line in enumerate(caption):
                d.text(
                    (x + size // 2, top + ch + 10 + i * 40),
                    line,
                    font=font(30),
                    fill="#ffe3ad",
                    anchor="mt",
                )
            x += size + gap
        top += height
    return im
