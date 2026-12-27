"""Stable server-wide collection numbers. Ownership controls visibility."""

import json
import re
from collections import Counter

from .core import balance, check

NAMES = ("起点", "黑化", "白化", "黄化", "红化", "奇点")
COLORS = ("#849ab0", "#101117", "#eff3fa", "#ffcd38", "#c91d48", "#b3ebff")
LOOK = {
    "width": 1024,
    "height": 1536,
    "wideWidth": 1536,
    "wideHeight": 1024,
    "radius": 32,
    "edge": 7,
    "opacity": 228,
    "font": "微软雅黑",
    "titleSize": 58,
    "bodySize": 32,
    "iridescent": True,
    "screen": 2400,
    "badges": True,
    "compression": 3,
}


def upgrade(cfg):
    if "fullArt" not in cfg:
        cfg["fullArt"] = LOOK.copy()
        for d, n, c in zip(cfg["levels"], NAMES, COLORS):
            d.update(name=n, color=c)
    for k, v in LOOK.items():
        cfg["fullArt"].setdefault(k, v)
    return cfg


def letter(n):
    code = ""
    while n:
        n, i = divmod(n - 1, 26)
        code = chr(65 + i) + code
    return code


def normalize_code(value):
    return value.lstrip("0").zfill(3) if re.fullmatch("[0-9]+", value) else value


def catalog_index(db, server, cards, cfg):
    """每个服务器一份只追加的编号表。卡牌修订、转让和停用均保留原号。"""
    from .core import dump

    key = "统一图鉴编号"
    row = db.execute(
        "select body from once where s=? and k=?", (server, key)
    ).fetchone()
    index = json.loads(row[0]) if row else {"series": {}, "cards": {}}
    series = index["series"]
    codes = index["cards"]
    published = {
        c: a for c, a in cards.items() if a.get("published") or a.get("state") == "发布"
    }
    used = {k for a in published.values() for k in a["series"] or [""]}
    before = (len(series), len(codes))
    for k in [*cfg["series"], *sorted(used)]:
        if k in used and k not in series:
            series[k] = letter(len(series) + 1)
    order = {k: i for i, k in enumerate(series)}

    def sort_key(c):
        a = published[c]
        return (
            order[(a["series"] or [""])[0]],
            {"角色": 0, "场地": 1, "事件": 2}[a["type"]],
            -a["star"],
            a.get("created", ""),
            a["name"],
            c,
        )

    for c in sorted(published.keys() - codes.keys(), key=sort_key):
        codes[c] = str(len(codes) + 1).zfill(3)
    if before != (len(series), len(codes)):
        db.execute(
            "insert or replace into once values(?,?,?)", (server, key, dump(index))
        )
    return index


def reconcile(p, cards, index):
    known = p["known"]
    book = p.setdefault("book", {})
    book["codes"] = {c: index["cards"][c] for c in known if c in index["cards"]}
    visible = set(p.get("series", []))
    for c in known:
        if c in cards:
            visible.update(cards[c]["series"] or [""])
    book["series"] = [k for k in index["series"] if k in visible]
    book["last"] = {}
    return len(known) - len(book["codes"])


def series_codes(g, book):
    return {g.index["series"][k]: k for k in book["series"] if k in g.index["series"]}


def migrate(db):
    from .core import dump

    stats = Counter(changed=0, fallback=0, players=0, codes=0)
    for s, raw in db.execute("select s,config from servers").fetchall():
        cfg = json.loads(raw)
        if "fullArt" not in cfg:
            db.execute(
                "update servers set config=?,version=version+1 where s=?",
                (dump(upgrade(cfg)), s),
            )
        cards = {
            c: json.loads(body)
            for c, body in db.execute("select c,body from cards where s=?", (s,))
        }
        index = catalog_index(db, s, cards, cfg)
        for u, raw in db.execute(
            "select u,body from players where s=?", (s,)
        ).fetchall():
            p = json.loads(raw)
            stats["fallback"] += reconcile(p, cards, index)
            codes = p["book"]["codes"]
            check(
                len(set(codes.values())) == len(codes)
                and codes.keys() == p["known"].keys(),
                "统一编号校验失败",
            )
            stats["players"] += 1
            stats["codes"] += len(codes)
            if dump(p) != raw:
                db.execute(
                    "update players set body=? where s=? and u=?", (dump(p), s, u)
                )
                stats["changed"] += 1
    return dict(stats)


def resolve(g, u, name, history=False):
    p = g.player(u)
    ids = p["known"] if history else {x["c"] for x in g.items(u)}
    codes = p["book"]["codes"]
    if re.fullmatch("[0-9]+", name):
        hits = [c for c in ids if codes.get(c) == normalize_code(name)]
    else:
        hits = [c for c in ids if g.cards[c]["name"] == name]
    if not hits and re.fullmatch("[a-zA-Z]+[0-9]+", name):
        check(False, "已改用统一数字编号，请发送「卡牌包」查看新编号")
    check(hits, "暂无可查询的卡牌，请查看个人卡牌包")
    check(len(hits) == 1, "请使用统一编号区分 " + "、".join(codes[c] for c in hits))
    return hits[0]


def mark(g, x):
    return g.cfg.get(x["mark"], "") if x["mark"] else ""


def describe(g, owner, x):
    a = g.cards[x["c"]]
    return " ".join(
        filter(
            None,
            [
                g.player(owner)["book"]["codes"][x["c"]],
                a["name"],
                g.cfg["levels"][a["star"] - 1]["name"],
                "×1",
                mark(g, x),
            ],
        )
    )


def copies(g, u, token):
    name, _, kind = token.partition("/")
    c = resolve(g, u, name)
    allowed = {
        "普通": "",
        "首抽": "first",
        "首次抽取": "first",
        "首现": "first",
        "首次发现": "secret",
        "秘藏": "secret",
    }
    check(not kind or kind in allowed, "可用 001/普通、001/首抽、001/首次发现")
    rows = [
        x
        for x in g.items(u)
        if x["c"] == c and (not kind or x["mark"] == allowed[kind])
    ]
    check(rows, "没有这类收藏")
    return sorted(rows, key=lambda x: (bool(x["locked"]), bool(x["mark"])))


def pack(g, u, args, page):
    from .commands import reply

    v = args.pop(0)[1:] if args and args[0].startswith("@") else u
    check(g.one("select 1 from players where s=? and u=?", g.s, v), "暂无公开主页")
    p = g.player(v)
    own = u == v
    check(own or g.sw["公开主页"] and not p["private"] and not p["ban"], "暂无公开主页")
    inv = g.items(v)
    public = [x for x in inv if x["i"] in p["show"]]
    shown = inv if own else public
    counts = Counter(x["c"] for x in shown)
    book = p["book"]
    codes = book["codes"]
    series = series_codes(g, book)
    arg = " ".join(args)

    def members(k):
        return [
            c
            for c, a in g.cards.items()
            if k in (a["series"] or [""]) and (c in counts or (own and g.available(c)))
        ]

    def title(k):
        return g.cfg["series"].get(k, {}).get("name", "未分系列")

    def paginate(rows, size):
        pages = max(1, (len(rows) + size - 1) // size)
        check(page <= pages, f"共 {pages} 页，请检查页码")
        return rows[(page - 1) * size : page * size], pages

    if not arg:
        rows = [
            f"{p['name'] or v}   ·   {len(counts)} 种   /   {len(shown)} 张"
            if own
            else f"{p['name'] or v} 的公开展示"
        ]
        if own:
            found = [x for x in g.found.values() if x["u"] == u]
            rows += [
                balance(p),
                f"首获 {len(found)}　秘藏 {sum(x['source'] == '发现' for x in found)}　完成系列 {sum(k.startswith('系列:') for k in p['awards'])}",
            ]
        directory = []
        for code, k in series.items():
            cs = members(k)
            if cs:
                directory.append(
                    f"{code}   {title(k)}　{sum(c in counts for c in cs)}"
                    + (f" / {len(cs)}" if own else " 张展示")
                )
        visible, total = paginate(directory, 12)
        rows += ["我的系列" if own else "公开系列", *visible]
        if total > 1:
            rows.append(f"第 {page}/{total} 页　卡牌包 第{page % total + 1}页")
        rows.append(
            "卡牌包 A　查看系列　　卡牌包 001　查看单卡"
            if own
            else "仅展示对方主动公开的卡牌"
        )
        result = reply(
            "\n".join(rows),
            [(x["c"], codes[x["c"]] + "  " + g.cards[x["c"]]["name"]) for x in public],
            "卡牌包",
        )
        result["marks"] = [mark(g, x) for x in public]
    elif re.fullmatch("[a-zA-Z]+[0-9]+", arg):
        return reply("已改用统一数字编号，请发送「卡牌包」查看新编号")
    elif re.fullmatch("[0-9]+", arg):
        c = next((key for key in counts if codes.get(key) == normalize_code(arg)), None)
        check(c, "暂无可查询的卡牌")
        result = reply(
            "",
            [(c, codes[c] + "  " + g.cards[c]["name"])],
            "收藏卡面" if own else "公开展示",
        )
        result["marks"] = [
            next((mark(g, x) for x in shown if x["c"] == c and x["mark"]), "")
        ]
    else:
        levels = [d["name"] for d in g.cfg["levels"]]
        if arg in levels + ["全部", "重复"]:
            cs = [
                c
                for c, n in counts.items()
                if arg == "全部"
                or (arg == "重复" and n > 1)
                or arg == levels[g.cards[c]["star"] - 1]
            ]
            heading = arg
            cover = None
        else:
            code = arg.upper()
            if code not in series:
                code = next((k for k, key in series.items() if title(key) == arg), None)
            check(code in series, "暂无可查看的系列")
            key = series[code]
            cs = members(key)
            check(cs, "暂无可查看的系列")
            heading = code + "   " + title(key)
            cover = g.cfg["series"].get(key, {}).get("cover") if own else None
        order = {c: int(n) for c, n in g.index["cards"].items()}
        cs.sort(key=lambda c: (c not in counts, order.get(c, len(order))))
        selected, total = paginate(cs, min(18, g.cfg["page"]))
        entries = []
        for c in selected:
            if c not in counts:
                entries.append(("", "未知"))
                continue
            locked = sum(x["locked"] for x in shown if x["c"] == c)
            entries.append(
                (
                    c,
                    f"{codes[c]}   {g.cards[c]['name']}   ×{counts[c]}"
                    + (f"   锁定 {locked}" if own and locked else ""),
                )
            )
        result = reply(
            f"{heading}　·　已有 {sum(c in counts for c in cs)} 种　·　共 {len(cs)} 张　·　第 {page}/{total} 页",
            entries,
            "系列收藏册",
        )
        result["marks"] = [
            next((mark(g, x) for x in shown if x["c"] == c and x["mark"]), "")
            for c, _ in entries
        ]
        if cover:
            result["cover"] = cover
    result.update(owner=v, public=not own)
    return result
