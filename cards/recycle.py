"""群内重复卡清点与分解。预览和确认均在当前服的 game 事务中执行。"""

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from .collection import normalize_code
from .core import check, uid

VALUES = (1, 2, 4, 8, 20, 50)
RATE = 10
HELP = (
    "分解卡牌 001（1 张）或 分解卡牌 001×2,002。批量用「分解卡牌 全部」，先预览再确认。"
)
PROTECTED = (
    "保留最后一张、纪念卡、首抽和首次发现。锁定、展示、挂牌及交易中的副本不分解。"
)


def inventory(g, u, items):
    busy = set(g.player(u)["show"])
    busy.update(r[0] for r in g.q("select i from market where s=? and u=?", g.s, u))
    for r in g.q(
        "select ia,ib from trades where s=? and status='等待' and expiry>? "
        "and (a=? or b=?)",
        g.s,
        g.ts,
        u,
        u,
    ):
        busy.update(r)
    held = Counter(x["c"] for x in items)
    available = defaultdict(list)
    for x in items:  # items 按入库逆序排列，优先保留最早的副本。
        c = x["c"]
        if (
            held[c] <= 1
            or x["locked"]
            or x["mark"]
            or x["i"] in busy
            or g.cards[c].get("commemorative")
        ):
            continue
        if len(available[c]) < held[c] - 1:
            available[c].append(x["i"])
    return held, available


def request_counts(args, codes, available):
    if args == ["全部"]:
        return {c: len(rows) for c, rows in available.items() if rows}
    text = " ".join(args)
    check(text and len(text) <= 1024, HELP)
    text = re.sub(r"^([0-9]+)\s+([1-9][0-9]*)$", r"\1×\2", text)
    by_code = {number: c for c, number in codes.items()}
    counts = Counter()
    for part in re.split("[,，]", text):
        match = re.fullmatch(r"([0-9]{1,9})(?:[×xX*]([1-9][0-9]{0,5}))?", part.strip())
        check(match, HELP)
        code = normalize_code(match[1])
        c = by_code.get(code)
        check(c, f"没有持有编号 {code} 的卡。请用「重复卡」查编号。")
        counts[c] += int(match[2] or 1)
        check(
            counts[c] <= len(available[c]),
            f"{code} 仅可分解 {len(available[c])} 张。" + PROTECTED,
        )
    return counts


def execute(g, u, cmd, args, items):
    p = g.player(u)
    shards = p.get("shards", 0)
    if cmd == "卡牌碎片":
        return (
            f"现有 {shards} 碎片，距下次兑换还差 {RATE - shards}。每 {RATE} 碎片自动换 1 次永久抽卡。\n"
            "每张所得　"
            + "　".join(f"{i}★ {v}" for i, v in enumerate(VALUES, 1))
            + "\n"
            + HELP
            + "\n"
            + PROTECTED
        )
    held, available = inventory(g, u, items)
    codes = p["book"]["codes"]

    def value(c):
        return VALUES[g.cards[c]["star"] - 1]

    if cmd == "重复卡":
        check(
            not args or len(args) == 1 and re.fullmatch("[1-9][0-9]{0,4}", args[0]),
            "用法：重复卡 [页码]",
        )
        page = int(args[0]) if args else 1
        rows = sorted((c for c in held if held[c] > 1), key=lambda c: int(codes[c]))
        size = g.cfg["page"]
        pages = max(1, (len(rows) + size - 1) // size)
        check(page <= pages, f"共 {pages} 页，请发送「重复卡 {pages}」查看末页。")
        gain = sum(value(c) * len(available[c]) for c in rows)
        count = sum(len(v) for v in available.values())
        lines = [
            f"重复卡 {len(rows)} 种 · 第 {page}/{pages} 页 · 余额 {shards} 碎片",
            f"全部可分解 {count} 张，得 {gain} 碎片，可换 {(gain + shards) // RATE} 抽。",
        ]
        for c in rows[(page - 1) * size : page * size]:
            n = len(available[c])
            lines.append(
                f"{codes[c]} {g.cards[c]['name']} ×{held[c]}　可分 {n} 张 · {value(c) * n} 碎片"
            )
        return "\n".join([*lines, HELP, PROTECTED])

    key = "recycle:" + u
    if cmd == "分解卡牌":
        counts = request_counts(args, codes, available)
        check(counts, "没有可分解的重复卡。" + PROTECTED)
        selected = {c: available[c][:n] for c, n in counts.items()}
        gain = sum(value(c) * n for c, n in counts.items())
        draws, rest = divmod(shards + gain, RATE)
        token = uid()[:8]
        expiry = (datetime.fromisoformat(g.ts) + timedelta(minutes=5)).isoformat()
        g.record(
            key,
            {
                "token": token,
                "expiry": expiry,
                "selected": selected,
                "shards": shards,
                "stars": {c: g.cards[c]["star"] for c in counts},
            },
        )
        if len(counts) <= 10:
            detail = "、".join(
                f"{codes[c]} {g.cards[c]['name']} ×{n}" for c, n in counts.items()
            )
        else:
            by_star = Counter()
            for c, n in counts.items():
                by_star[g.cards[c]["star"]] += n
            detail = f"{len(counts)} 种 · " + "、".join(
                f"{star}★ ×{by_star[star]}" for star in sorted(by_star, reverse=True)
            )
        return (
            f"分解预览 · 尚未扣卡\n{detail}\n共 {sum(counts.values())} 张，得 {gain} 碎片。"
            f"加上已有 {shards} 碎片，换 {draws} 次永久抽卡，余 {rest} 碎片。\n"
            f"不可撤销。5 分钟内发送「确认分解 {token}」，不确认就不扣卡。"
        )

    check(cmd == "确认分解", "请使用「分解卡牌」预览。")
    plan = g.seen(key)
    check(
        plan
        and len(args) == 1
        and args[0].lower() == plan["token"]
        and plan["expiry"] > g.ts,
        "确认码不符、已使用或已过期，请重新预览。",
    )
    selected = plan["selected"]
    check(
        shards == plan["shards"]
        and all(
            c in held
            and g.cards[c]["star"] == plan["stars"][c]
            and set(ids) <= set(available[c])
            for c, ids in selected.items()
        ),
        "库存、保护状态或收益已变动，未扣卡。请重新预览。",
    )
    gain = sum(value(c) * len(ids) for c, ids in selected.items())
    draws, rest = divmod(shards + gain, RATE)
    count = sum(map(len, selected.values()))
    removed = g.db.executemany(
        "delete from items where s=? and u=? and c=? and i=? and locked=0",
        ((g.s, u, c, i) for c, ids in selected.items() for i in ids),
    )
    check(removed.rowcount == count, "库存变动，未扣卡。请重新预览。")
    p["shards"] = rest
    if draws:
        g.credit(u, draws, "重复卡分解")
    g.log(
        u,
        "分解",
        items=selected,
        stars=plan["stars"],
        before=shards,
        gain=gain,
        draws=draws,
        after=rest,
    )
    g.q("delete from once where s=? and k=?", g.s, key)
    return (
        f"已分解 {count} 张，获得 {gain} 碎片，兑换 {draws} 次永久抽卡，余 {rest} 碎片。"
        f"\n永久抽卡还剩 {p['permanent']} 次。发送「抽卡 1」可使用。"
    )
