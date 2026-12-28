"""Fixed reading order. Visual hints are normalized to the actual (uncropped) image."""

from datetime import datetime
import math
from PIL import Image, ImageDraw, ImageOps
from ..presentation import theme as t
from ..presentation.menu_card import render_sections
from .ledger import BJ

W, H = 1440, 2048
INK = (35, 27, 36)
PAPER = (250, 247, 239)
RED = (139, 37, 51)
LAYOUTS = {"整页": 1, "双格": 2, "横排": 3, "重点": 3, "斜切": 2, "网格": 4, "错落": 5, "六格": 6}
KINDS = ("对白", "爆发", "内心", "旁白", "拟声", "低声")


def menu(path, left):
    return render_sections(
        path,
        "伊菈漫画社",
        [
            ("自由创作", "不写素材，故事由伊菈构思。", ["伊菈画漫画", "伊菈画漫画 一场太阳雨"]),
            ("从素材开始", "引用消息、图片或合并聊天记录。", ["伊菈画漫画 写实", "伊菈画漫画 脑洞 6页"]),
            ("故事接力", "引用原作或输入作品编号。", ["续作 001 雨后的清晨", "重制 001 改成喜剧"]),
            ("本群书架", "成功出刊后获得作品编号。", ["漫画社作品", "漫画社作品 001", "我的漫画"]),
            ("人物档案", "可附参考图，更新仅影响新作品。", ["我的漫画形象", "修改漫画形象 蓝短发、绿眼睛"]),
            ("创作进度", "队列里查任务号，开画前可取消。", ["漫画社队列", "取消漫画 T012", "漫画社额度"]),
        ],
        f"本期剩余 {left}    ·    北京时间 18:00 更新    ·    默认日常，可选写实、脑洞",
    )


def slots(name):
    rows = {
        "整页": [(1, [1])],
        "双格": [(1, [1]), (1, [1])],
        "斜切": [(1, [1]), (1, [1])],
        "横排": [(1, [1])] * 3,
        "重点": [(1.35, [1]), (0.85, [1, 1])],
        "错落": [(1, [1.22, 0.78]), (0.9, [1]), (1, [0.78, 1.22])],
        "网格": [(1, [1, 1])] * 2,
        "六格": [(1, [1, 1])] * 3,
    }[name]
    y = 72
    for weight, cols in rows:
        h = round((1868 - 22 * (len(rows) - 1)) * weight / sum(r[0] for r in rows))
        x = 60
        for frac in cols:
            w = round((1320 - 22 * (len(cols) - 1)) * frac / sum(cols))
            yield x, y, w, h
            x += w + 22
        y += h + 22


def fit(text, width, size, minimum=24, title=False):
    for n in range(size, minimum - 1, -1):
        f = t.title_font(n) if title else t.font(n)
        if f.getlength(text) <= width:
            return f
    raise ValueError("text overflow")


def lines(text, font, limit):
    out = []
    current = ""
    for c in text:
        if current and font.getlength(current + c) > limit:
            out.append(current)
            current = ""
        current += c
    return out + [current]


def intersects(a, b, margin=10):
    return not (a[2] + margin < b[0] or b[2] + margin < a[0] or a[3] + margin < b[1] or b[3] + margin < a[1])


def arrange(dialogue, w, h, review, offset, size):
    ox, oy = offset
    sw, sh = size
    occupied = [
        (ox + x * sw, oy + y * sh, ox + r * sw, oy + b * sh) for x, y, r, b in review.get("avoid", [])
    ]
    boxes = []
    for i, line in enumerate(dialogue):
        suggested = review.get("bubbles", [])
        spec = suggested[i] if i < len(suggested) else line
        px, py = spec.get("at", [0.22 if i % 2 == 0 else 0.78, 0.17])
        tx, ty = spec.get("to", [0.5, 0.5])
        goal = (ox + px * sw, oy + py * sh)
        points = [goal] + [(w * x / 10, h * y / 10) for y in range(1, 10) for x in range(1, 10)]
        points.sort(key=lambda pos: math.dist(pos, goal))
        placed = False
        for fs in range(44 if line["kind"] == "爆发" else 38, 27, -2):
            f = t.font(fs, line["kind"] in ("爆发", "拟声"))
            rows = lines(line["text"], f, min(w * 0.58, 500))
            bw = int(max(f.getlength(s) for s in rows)) + 72
            bh = len(rows) * (fs + 10) + 50
            if bw > w - 48 or bh > h - 48:
                continue
            for cx, cy in points:
                x = max(24, min(w - bw - 24, int(cx - bw / 2)))
                y = max(24, min(h - bh - 24, int(cy - bh / 2)))
                rect = (x, y, x + bw, y + bh)
                if boxes and (y + bh / 2 < boxes[-1][0][1] or (y < boxes[-1][0][3] and x < boxes[-1][0][0])):
                    continue
                if any(intersects(rect, b) for b in occupied):
                    continue
                occupied.append(rect)
                boxes.append((rect, line["kind"], rows, f, (ox + tx * sw, oy + ty * sh)))
                placed = True
                break
            if placed:
                break
        if not placed:
            raise ValueError("bubble collision")
    return boxes


def bubble(d, rect, kind, rows, f, target):
    x, y, r, b = rect
    cx, cy = (x + r) / 2, (y + b) / 2
    bg = INK if kind == "内心" else (255, 255, 252)
    fg = (255, 255, 252) if kind == "内心" else INK
    if kind == "爆发":
        pts = []
        for i in range(40):
            angle = math.pi * i / 20
            u, v = math.cos(angle), math.sin(angle)
            scale = (1 if i % 2 else 0.85) / max(abs(u), abs(v))
            pts.append((cx + u * (r - x) * scale / 2, cy + v * (b - y) * scale / 2))
        d.polygon(pts, fill=bg, outline=RED, width=5)
    elif kind == "拟声":
        fg = RED
    else:
        d.rounded_rectangle(
            rect, 5 if kind == "旁白" else 36, fill=bg, outline=INK, width=2 if kind == "低声" else 4
        )
        if kind == "旁白":
            d.rectangle((x, y, x + 10, b), fill=RED)
        if kind in ("对白", "低声"):
            dx, dy = target[0] - cx, target[1] - cy
            if abs(dx) / (r - x) > abs(dy) / (b - y):
                xx = x + 6 if dx < 0 else r - 6
                tail = [
                    (xx, cy - 13),
                    (xx + math.copysign(21, dx), cy + max(-22, min(22, dy))),
                    (xx, cy + 13),
                ]
            else:
                yy = y + 5 if dy < 0 else b - 5
                tail = [
                    (cx - 13, yy),
                    (cx + max(-22, min(22, dx)), yy + math.copysign(22, dy)),
                    (cx + 13, yy),
                ]
            d.polygon(tail, fill=bg)
            d.line(tail, fill=INK, width=3)
    for k, row in enumerate(rows):
        d.text(
            (cx, cy + (k - (len(rows) - 1) * 0.5) * (f.size + 10)),
            row,
            font=f,
            anchor="mm",
            fill=fg,
            stroke_width=5 if kind == "拟声" else 0,
            stroke_fill="white",
        )


def panel(path, w, h, frame, review, slant=0):
    out = Image.new("RGB", (w, h), PAPER)
    inset = 60 if slant else 0
    with Image.open(path) as src:
        art = ImageOps.contain(src.convert("RGB"), (w, h - inset), Image.Resampling.LANCZOS)
        correction = review.get("color", [0, 0, 0])
        if any(correction):
            art = Image.merge(
                "RGB",
                tuple(
                    ch.point(lambda v: max(0, min(255, v + shift)))
                    for ch, shift in zip(art.split(), correction)
                ),
            )
    for margin in (0, 160, 280, 400):
        if h - inset - margin < 180:
            break
        im = ImageOps.contain(art, (w, h - inset - margin), Image.Resampling.LANCZOS)
        x, y = (w - im.width) // 2, (h - inset - margin - im.height) // 2 + margin
        try:
            boxes = arrange(frame["dialogue"], w, h - inset, review, (x, y), im.size)
            break
        except ValueError:
            continue
    else:
        raise ValueError("bubble collision")
    if h - inset - margin < 180:
        raise ValueError("bubble collision")
    shift = inset if slant < 0 else 0
    out.paste(im, (x, y + shift))
    layer = Image.new("RGBA", (w, h))
    for box in boxes:
        bubble(ImageDraw.Draw(layer), *box)
    out.paste(layer, (0, shift), layer)
    return out


def footer(img, j, label):
    d = ImageDraw.Draw(img)
    d.line((60, 1970, 1380, 1970), fill=INK, width=2)
    d.text((60, 2006), f"伊菈漫画社    /    第 {j['episode']:02d} 话", font=t.font(25), fill=RED, anchor="lm")
    d.text((1380, 2006), label, font=t.font(26), fill=INK, anchor="rm")


def render(folder, j, plan, images, reviews):
    folder.mkdir(exist_ok=True, parents=True)
    cover = Image.new("RGB", (W, H), PAPER)
    with Image.open(images["cover"]) as src:
        art = ImageOps.contain(src.convert("RGB"), (1320, 1550), Image.Resampling.LANCZOS)
    cover.paste(art, ((W - art.width) // 2, 345 + (1550 - art.height) // 2))
    d = ImageDraw.Draw(cover)
    d.line((60, 108, 1380, 108), fill=RED, width=4)
    d.text((60, 65), "伊菈漫画社     /     HOUSE WREN", font=t.font(32, True), fill=INK, anchor="lm")
    d.text(
        (1380, 65), f"{j['mode']}    ·    第 {j['episode']:02d} 话", font=t.font(30), fill=RED, anchor="rm"
    )
    title = plan["title"]
    d.text((720, 223), title, font=fit(title, 1310, 126, 40, True), fill=INK, anchor="mm")
    by = "伊菈漫画社 · 每日连载" if j["kind"] == "每日" else "投稿  /  " + j["author"]
    d.text((720, 1930), by, font=fit(by, 1310, 30, 18), anchor="mm", fill=INK)
    footer(cover, j, datetime.fromtimestamp(j["created"], BJ).strftime("%Y  .  %m  .  %d"))
    cover.save(folder / "000.png")
    for num, page in enumerate(plan["pages"], 1):
        sheet = Image.new("RGB", (W, H), PAPER)
        for k, ((x, y, w, h), frame) in enumerate(zip(slots(page["layout"]), page["panels"], strict=True)):
            pid = frame["id"]
            slant = (1 if k == 0 else -1) if page["layout"] == "斜切" else 0
            art = panel(images[pid], w, h, frame, reviews[pid], slant)
            shape = [
                (0, 60 if slant < 0 else 0),
                (w - 1, 0),
                (w - 1, h - 1 - (60 if slant > 0 else 0)),
                (0, h - 1),
            ]
            mask = Image.new("L", (w, h))
            ImageDraw.Draw(mask).polygon(shape, fill=255)
            ImageDraw.Draw(art).line(shape + [shape[0]], width=8, fill=INK)
            sheet.paste(art, (x, y), mask)
        footer(
            sheet,
            j,
            ("本话完    /    " if num == len(plan["pages"]) else "")
            + f"{num:02d}    /    {len(plan['pages']):02d}",
        )
        sheet.save(folder / f"{num:03d}.png")
