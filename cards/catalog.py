"""玩家可见的牌效及多连抽，单次请求在本地绘图。"""

import math
import re

from PIL import Image, ImageDraw, ImageOps

from .collection import normalize_code, series_codes
from .core import check
from .render import decode, fit_font, font, lines


def query(g, p, owned, cmd, arg):
    from .commands import reply
    from .modes import skill_blocks

    book = p["book"]
    visible = {
        code: g.cards[k]
        for k, code in book["codes"].items()
        if k in owned and k in g.cards
    }

    def row(code):
        a = visible[code]
        stats = [str(a["atk"]), str(a["hp"])] if a["type"] == "角色" else ["—", "—"]
        text = (
            "\n".join(rule for _, _, rules in skill_blocks(a, g.cfg) for rule in rules)
            or "无特殊效果"
        )
        return [code, a["name"], str(a["star"]), *stats, text]

    tables = []
    if cmd == "牌效一览":
        series = series_codes(g, book)
        check(not arg or arg.upper() in series, "未解锁或无此系列编号，请先查看卡牌包")
        for label, k in series.items():
            if arg and label != arg.upper():
                continue
            codes = [c for c, a in visible.items() if k in (a.get("series") or [""])]
            codes.sort(
                key=lambda c: (c.rstrip("0123456789"), int(re.search(r"\d+$", c)[0]))
            )
            if codes:
                tables.append(
                    (
                        label
                        + "   /   "
                        + g.cfg["series"].get(k, {}).get("name", "未分系列"),
                        [row(c) for c in codes],
                        "",
                    )
                )
        check(tables, "暂无可查看的持有卡牌")
    else:
        codes = list(
            dict.fromkeys(
                normalize_code(t.strip()) for t in re.split("[,，]", arg) if t.strip()
            )
        )
        missing = [c for c in codes if c not in visible]
        notice = "编号不存在或无查看权限  " + "、".join(missing) if missing else ""
        tables.append(
            (
                "多卡牌效",
                [row(c) for c in codes if c in visible],
                notice or ("请填写卡牌编号" if not codes else ""),
            )
        )
    return dict(reply(title="牌效一览"), tables=tables)


gold = "#f5d399"
cream = "#fff4dd"
aqua = "#70e0ce"
navy = "#0c1c2c"


def table(title, rows, notice):
    w = 2600
    f = font(32)
    widths = [155, 465, 104, 104, 104, w - 1032]
    items = []
    for row in rows:
        cells = [lines(v, f, width - 32) for v, width in zip(row, widths)]
        items.append((cells, max(map(len, cells)) * 46 + 32))
    note = lines(notice, font(34), w - 132) if notice else []
    top = 246 + len(note) * 50
    height = sum(h for _, h in items)
    count = max(1, math.ceil(math.sqrt((height + top) / 2200)))
    groups = [[]]
    used = 0
    for cells, h in items:
        if used + h > height / count and groups[-1] and len(groups) < count:
            groups.append([])
            used = 0
        groups[-1].append((cells, h))
        used += h
    h = max(480, top + max(sum(y for _, y in col) for col in groups) + 42)
    W = max(w * count, int(h * 1.12))
    im = Image.new("RGB", (W, h), navy)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 9), fill=aqua)
    d.text((62, 38), "牌效一览", font=font(61, "中宋"), fill=cream, anchor="lt")
    d.text((365, 50), title, font=fit_font(title, w - 1100, 45), fill=gold, anchor="lt")
    d.text(
        (W - 70, 59),
        f"个人收藏   /   {len(rows):02d} 张",
        fill=aqua,
        font=font(35),
        anchor="rt",
    )
    for j, line in enumerate(note):
        d.text((65, 123 + 50 * j), line, font=font(34), fill=gold, anchor="lt")
    for col, group in enumerate(groups):
        start = col * w + (W - count * w) // 2 + 50
        y = top - 89
        d.rectangle((start, y, start + w - 100, top - 5), fill="#235462")
        x = start
        for word, width in zip(
            ["编号", "卡牌原名", "星级", "攻击", "血量", "战斗效果"], widths
        ):
            d.text(
                (x + 16, y + 41), word, font=font(32, "粗体"), fill=cream, anchor="lm"
            )
            x += width
        y = top
        for j, (cells, rh) in enumerate(group):
            d.rectangle(
                (start, y, start + w - 100, y + rh - 2),
                fill=("#142d40", "#19374c")[j % 2],
            )
            x = start
            for k, (parts, width) in enumerate(zip(cells, widths)):
                for t, line in enumerate(parts):
                    d.text(
                        (x + 16, y + rh // 2 + (t - (len(parts) - 1) / 2) * 46),
                        line,
                        font=f,
                        anchor="lm",
                        fill=[aqua, cream, gold, cream, cream, "#e4edf3"][k],
                    )
                x += width
            y += rh
    return im


def overview(cfg, res, entries):
    n = len(entries)
    cols = 5 if n == 10 else min(n, max(2, math.ceil(math.sqrt(n * 2.15))))
    cw = min(680, 4600 // cols, max(340, 2550 // cols))
    ch = int(cw * 1.12)
    W = cols * cw + 100
    note_font = font(max(16, int(cw * 0.058)))
    notes = [
        lines((s or "").strip(), note_font, cw - 58) if (s or "").strip() else []
        for s in res.get("notes", [""] * n)
    ]
    pitch = note_font.size + 9
    heights = [
        ch + max(map(len, notes[i : i + cols]), default=0) * pitch
        for i in range(0, n, cols)
    ]
    H = sum(heights) + 215
    W = max(W, H + 150, 1850)
    im = Image.new("RGB", (W, H), navy)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 9), fill=gold)
    d.text(
        (65, 78),
        f"兑换奖励   /   {n} 张"
        if res.get("draw") and res["draw"][0].get("source") == "兑换"
        else f"抽卡总览   /   {n} 张",
        font=font(58, "中宋"),
        anchor="lm",
        fill=cream,
    )
    info = res["text"].replace("\n", "    ·    ")
    if res.get("draw") and res["draw"][0].get("source") == "兑换":
        info = res["title"] + "    ·    " + info
    d.text((W - 65, 80), info, font=fit_font(info, W - 750, 34), fill=aqua, anchor="rm")
    for i, (a, data, label, code, badge) in enumerate(entries):
        x = (W - cols * cw) // 2 + i % cols * cw + 10
        y = 146 + sum(heights[: i // cols])
        w = cw - 20
        h = heights[i // cols] - 20
        star = a["star"]
        tone = ["#bdd7e5", "#b4a0da", "#ffffff", "#ffda78", "#ff8699", "#79f8eb"][
            star - 1
        ]
        d.rounded_rectangle(
            (x, y, x + w, y + h), radius=18, fill="#183348", outline=tone, width=3
        )
        d.text(
            (x + 20, y + cw * 0.065),
            "★" * star,
            font=font(int(cw * 0.062)),
            anchor="lm",
            fill=tone,
        )
        d.text(
            (x + w - 18, y + cw * 0.065),
            code,
            font=font(int(cw * 0.055), "粗体"),
            anchor="rm",
            fill=cream,
        )
        if data:
            art = ImageOps.fit(
                decode(data).convert("RGB"),
                (w - 10, int(cw * 0.65)),
                centering=(0.5, 0.32),
            )
            im.paste(art, (x + 5, y + int(cw * 0.13)))
        d.text(
            (x + 18, y + cw * 0.869),
            a["name"],
            font=fit_font(a["name"], w - 36, int(cw * 0.077), "粗体"),
            fill=cream,
            anchor="lm",
        )
        for j, line in enumerate(notes[i]):
            d.text(
                (x + 18, y + int(cw * 1.065) + pitch * j),
                line,
                font=note_font,
                fill="#e1eaf2",
                anchor="lt",
            )
        label = label.replace("NEW", "首次获得")
        d.text(
            (x + 18, y + cw * 0.994),
            label,
            font=fit_font(label, w - 36, int(cw * 0.056)),
            fill=aqua if res["draw"][i]["new"] else gold,
            anchor="lm",
        )
    return im
