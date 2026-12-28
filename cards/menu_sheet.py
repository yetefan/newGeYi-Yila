"""横版群菜单。共用品牌版式，保留原画，文字来自群指令。"""
from pathlib import Path
from math import cos, sin, pi
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from .render import font, fit_font

W, H = 2880, 1840


def _spark(d, x, y, radius, color):
    d.polygon([(x + r * cos(i * pi / 4), y + r * sin(i * pi / 4))
               for i, r in enumerate([radius, radius * .32] * 4)], fill=color)


def _paper(battle):
    folder = Path(__file__).with_name("assets")
    picture = folder / ("menu-duel.png" if battle else "menu-collection.png")
    shade = "#080d28" if battle else "#04192c"
    # Preserve the moon and the armillary sphere in the reading area.
    offset = 136 if battle else 110
    try:
        with Image.open(picture if picture.is_file() else folder / "astrolabe.png") as original:
            page = ImageOps.fit(original.convert("RGB"), (W+offset, H), centering=(.5, .15))
            page = page.crop((offset, 0, W+offset, H))
    except OSError:
        page = Image.new("RGB", (W, H), shade)
    fade = Image.new("L", (1, H))
    fade.putdata([round(max(138 * max(0, 1-y/340),
                            227 * min(1, max(0, (y-840)/835))**.86)) for y in range(H)])
    # Keep the heavy bottom fade underneath the white title only.
    cover = Image.new("L", (W, 1))
    cover.putdata([round(255*min(1, max(0, (1270-x)/410))) for x in range(W)])
    title_mask = ImageChops.multiply(cover.resize(page.size), fade.resize(page.size))
    page.paste(shade, (0, 0, W, H), title_mask)
    left, foot = 1110, 1020
    edge = Image.new("L", page.size)
    ImageDraw.Draw(edge).polygon([(left, 0), (W, 0), (W, H), (foot, H)], fill=255)
    # A single transparent tint. Let the original art carry all the detail.
    glass = Image.blend(page.filter(ImageFilter.GaussianBlur(1.7)),
                        Image.new("RGB", page.size, shade), .42 if battle else .50)
    page.paste(glass, (0, 0), edge.filter(ImageFilter.GaussianBlur(67)))
    return page


def _hero(d, title, subtitle, tips, battle):
    pale = "#fbcad4" if battle else "#a5f8e6"
    white = "#ffffff"
    # Small orbital monogram. Keep the card and the character's hands uncovered.
    d.ellipse((87, 83, 163, 159), outline=(255,255,255,198), width=3)
    _spark(d, 125, 121, 52, white)
    _spark(d, 159, 87, 11, pale)
    d.text((197, 119), "I L D A", font=font(48, "英文"), fill=white, anchor="lm")
    d.text((90, 207), subtitle, font=font(38, "粗体"), fill=white, anchor="lm")
    d.line((91, 1241, 191, 1241), pale, 6)
    d.text((222, 1241), "D U E L    G U I D E" if battle else "C A R D    G U I D E",
           font=font(33, "粗体"), anchor="lm", fill=pale)
    for i, char in enumerate(title):
        d.text((79 + i*201, 1400), char, font=font(182, "中宋"), anchor="lm",
               fill=white, stroke_fill=white, stroke_width=2)
    for i, tip in enumerate(tips):
        d.text((91, 1600 + 78*i), tip, font=fit_font(tip, 798, 46),
               fill=white if not i else pale, anchor="lm")


def _quick(d, x, y, name, action, ink, accent, battle):
    # Slender indexed tabs, all aligned on the same baseline.
    d.text((x, y), name, font=fit_font(name, 377, 67, "粗体"), anchor="lm", fill=ink)
    if battle:
        d.text((x+1, y+82), action, font=font(42), fill=accent, anchor="lm")
    else:
        d.line((x+3, y+80, x+67, y+80), fill=accent, width=6)


def _commands(d, x, y, width, row, ink, accent, quiet, website):
    if row.startswith("· "):
        d.text((x, y), row[2:], fill=quiet, font=fit_font(row[2:], width, 42), anchor="lm")
        return
    if website:
        tag, _, action = row.partition(" ")
        d.text((x, y), tag, fill=accent, font=font(45, "粗体"), anchor="lm")
        d.text((x+133, y), action, fill=ink, font=fit_font(action, width-133, 48), anchor="lm")
        return
    cells = row.split("　")
    # Commands sharing a row always have a visible gap, even with multi-digit arguments.
    gap = 62 if len(cells) == 2 else 34
    step = (width + gap) / len(cells)
    for i, cell in enumerate(cells):
        left = round(x+i*step)
        cmd, space, args = cell.partition(" ")
        size = min(50, fit_font(cell, step-gap, 50).size)
        face = font(size)
        d.text((left, y), cmd, fill=ink, font=face, anchor="lm")
        if space:
            d.text((round(left+face.getlength(cmd+" ")), y), args, fill=accent,
                   font=face, anchor="lm")


def draw_menu(title, text):
    battle = title == "战斗菜单"
    intro, summary, *sections, footer = text.split("\n\n")
    subtitle, *tips = intro.splitlines()
    page = _paper(battle)
    letters = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(letters)
    _hero(d, title, subtitle, tips, battle)
    if battle:
        ink, accent, quiet, line = "#ffffff", "#ffc9d6", "#dee8ff", (227,236,255,113)
    else:
        ink, accent, quiet, line = "#ffffff", "#91fbe6", "#d4eeef", (225,254,255,113)
    x0, end = 1180, 2780
    d.text((x0, 117), "对战模式" if battle else "常用指令", fill=accent,
           font=font(44, "粗体"), anchor="lm")
    d.line((1398, 118, end-38, 118), line, 2)
    _spark(d, end-12, 118, 17, accent)
    for i, item in enumerate(summary.split("　")):
        name, _, action = item.partition(" ")
        x = x0+411*i
        _quick(d, x, 248, name, action, ink, accent, battle)
    for i, block in enumerate(sections):
        name, *rows = block.splitlines()
        x = x0 + (i % 2)*842
        y = 486 + 582*(i//2)
        width = 768
        number = f"{i+1:02d}"
        d.text((x, y), number, fill=accent, font=font(48, "粗体"), anchor="lm")
        d.line((x+86, y+24, x+105, y-24), fill=accent, width=3)
        face = font(59, "粗体")
        d.text((x+136, y), name, font=face, fill=ink, anchor="lm")
        d.line((x, y+66, x+width, y+66), line, 2)
        for j, row in enumerate(rows):
            _commands(d, x, y+141+82*j, width, row, ink, accent, quiet, name.startswith("网页"))
    d.line((x0, 1621, end, 1621), line, 2)
    if battle:
        _spark(d, x0+17, 1714, 17, accent)
        d.text((1245, 1714), footer, fill=quiet, font=fit_font(footer, 1528, 45), anchor="lm")
    else:
        for i, cell in enumerate(footer.split("　")):
            _commands(d, x0 + i*409, 1714, 375, cell, ink, accent, quiet, False)
    # A diffuse shadow follows the glyphs. Do not blanket the gaps between rows.
    halo = letters.getchannel("A").filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(11))
    page.paste("#01091e", (0, 0, W, H), halo.point(lambda x: int(x*.73)))
    page.paste(letters, (0, 0), letters)
    return page
