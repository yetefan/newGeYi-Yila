import random
import re
from collections import Counter

from .collection import copies, describe, mark, normalize_code, pack
from .collection import resolve as lookup
from .core import Rule, balance, check, json
from .modes import COMMANDS, execute

ALIASES = {
    "牌效": "卡牌效果",
    "卡牌赠送": "赠送卡牌",
    "卡牌交换": "交换卡牌",
    "卡牌锁定": "锁定卡牌",
    "卡牌解锁": "解锁卡牌",
    "卡组添加": "加入卡组",
    "卡组删除": "移出卡组",
    "查看重复卡": "重复卡",
    "卡牌分解": "分解卡牌",
}
MENU = """伊菈卡牌社
群内直接发送指令，方括号内可省略
只发「抽卡」仅用临时次数

抽卡　十连抽　卡牌包　卡牌市场

抽卡与兑换
抽卡次数　抽卡统计
抽卡记录 [页]　抽卡结果 [页]
抽卡 3 池名　全部抽卡 确认
兑换码 代码　卡牌碎片
收藏成就　收藏排行榜

我的收藏
卡牌包 A / 001 / 全部 / 红化
重复卡 [页]　分解卡牌 001
卡牌原图 001　卡牌属性 001
牌效 001,002　牌效一览 [A]
卡牌锁定 001　卡牌解锁 001

赠送与交换
卡牌赠送 001 @群友
卡牌交换 001 @群友 033
确认赠送 申请号　拒绝赠送 申请号
确认交换 申请号　拒绝交换 申请号
· 请点选群友，由对方确认

许愿与市场
许愿 033　取消许愿 033
查询许愿 [@群友]
市场登记 001 换 033
市场撤销 001
· 没得到过的卡也能许愿或求购

展示卡牌 001　取消展示 001　卡牌隐私 开 / 关　卡牌包 @群友"""
RANKS = ["收藏榜", "珍藏榜", "探索榜", "寻秘榜", "图鉴榜", "仓库榜"]
CMDS = set(
    [
        "卡牌菜单",
        "卡牌原图",
        *ALIASES,
        "抽卡",
        "十连抽",
        "全部抽卡",
        "抽卡次数",
        "抽卡记录",
        "抽卡统计",
        "抽卡结果",
        "兑换码",
        "卡牌包",
        "重复卡",
        "卡牌碎片",
        "分解卡牌",
        "确认分解",
        "卡牌",
        "收藏成就",
        "收藏排行榜",
        "锁定卡牌",
        "解锁卡牌",
        "展示卡牌",
        "取消展示",
        "卡牌隐私",
        "赠送卡牌",
        "交换卡牌",
        "确认交换",
        "拒绝交换",
        "确认赠送",
        "拒绝赠送",
        "许愿",
        "取消许愿",
        "查询许愿",
        "市场登记",
        "市场撤销",
        "卡牌市场",
        "市场查询",
    ]
    + RANKS
)


def parse(raw):
    raw = re.sub(r"\[(?:OP|CQ):at,(?:id|qq)=(\d+)[^\]]*\]", r" @\1 ", raw)
    raw = re.sub(
        r"^\s*\[(?:OP|CQ):reply,[^\]]*\]\s*(?:@\d+\s*)?(?=(?:确认|拒绝)(?:赠送|交换)\s)",
        "", raw,
    )
    raw = re.sub(r"^\s*(?:@\d+\s*)?", "", raw)
    parts = raw.split()
    if len(parts) > 1 and parts[0] in {
        "十连抽",
        "卡牌菜单",
        "战斗菜单",
        "爬塔",
        "竞技场匹配",
        "抽卡次数",
        "卡组列表",
        "我的卡组",
    }:
        return []
    if (
        parts
        and parts[0] == "抽卡"
        and len(parts) > 1
        and (len(parts) > 3 or not re.fullmatch(r"[0-9]{1,5}", parts[1]))
    ):
        return []
    return parts if parts and parts[0] in CMDS | COMMANDS else []


def reply(text="", entries=(), title=""):
    return {"text": text, "entries": list(entries), "title": title}


def wanted_card(g, value, *, cancelling=None):
    """仅供许愿、求购匹配目标，不授予查卡或转出权限。"""
    codes = g.index["cards"]
    eligible = (cancelling if cancelling is not None else
                (c for c, a in g.cards.items() if a.get("state") == "发布"))
    candidates = [c for c in eligible if c in codes and c in g.cards]
    matches = [c for c in candidates if codes[c] == normalize_code(value)]
    if not matches:
        matches = [c for c in candidates if g.cards[c]["name"] == value]
    check(matches, "没有这条许愿" if cancelling is not None else "未找到已发布的卡，请填写统一编号或完整卡名")
    check(len(matches) == 1, "同名卡请用统一编号区分 " + "、".join(codes[c] for c in matches))
    return matches[0]


def results(g, u, entries, title="抽卡结果", page=None):
    selected = entries if page is None else entries[(page - 1) * 10 : page * 10]
    check(selected, "本页暂无记录")
    owned = {x["c"] for x in g.items(u)}
    selected = [e for e in selected if e["c"] in owned]
    check(selected, "本页没有仍持有的卡牌")
    texts = [balance(g.player(u))]
    if entries[0].get("protected"):
        texts.append("新手保护 · 十张不同卡")
    if len(entries) > 10 and page:
        texts.append(f"第 {page}/{(len(entries) + 9) // 10} 页")
    totals = Counter(x["c"] for x in entries)
    held = {x["i"] for x in g.items(u)}
    pics = []
    notes = []
    for e in selected:
        a = g.cards[e["c"]]
        label = " · ".join(
            filter(
                None,
                [
                    "NEW" if e["new"] else "重复",
                    mark(g, e) if e["i"] in held else "",
                    g.cfg["levels"][e["pity"] - 1]["name"] + "保底"
                    if e["pity"]
                    else "",
                    f"×{totals[e['c']]}" if totals[e["c"]] > 1 else "",
                ],
            )
        )
        pics.append((e["c"], label))
        line = a.get("line") or g.cfg["levels"][a["star"] - 1].get("line", "")
        if e["source"] == "发现" and e.get("first_discovery", e["first"]):
            line = a.get("discovery") or random.choice(
                g.cfg["lines"].splitlines() or [""]
            )
        notes.append(line)
    result = reply("\n".join(texts), pics, title)
    result.update(
        draw=selected,
        notes=notes,
        single=len(entries) == 1 or title == "首次发现",
        marks=[mark(g, e) if e["i"] in held else "" for e in selected],
    )
    return result


def command(g, u, parts):
    cmd, *args = parts
    cmd = ALIASES.get(cmd, cmd)
    if cmd in COMMANDS:
        return execute(g, u, [cmd, *args])
    cfg = g.cfg
    sw = g.sw
    p = g.player(u, use=True)
    cards = g.cards
    items = g.items(u)
    owned = Counter(x["c"] for x in items)
    if cmd in ("重复卡", "卡牌碎片", "分解卡牌", "确认分解"):
        from .recycle import execute as recycle
        return reply(recycle(g, u, cmd, args, items))

    def resolve(name):
        return lookup(g, u, name)

    def item(token, owner=u):
        rows = copies(g, owner, token)
        return rows[0]

    def history(kind):
        return [
            (r["ts"], json.loads(r["body"]))
            for r in g.q(
                "select ts,body from events where s=? and u=? and kind=? order by id desc",
                g.s,
                u,
                kind,
            )
        ]

    page = 1
    if cmd == "卡牌包" and args and re.fullmatch(r"第[0-9]{1,5}页", args[-1]):
        page = max(1, int(args.pop()[1:-1]))
    elif (cmd != "卡牌包" or len(args) > 1) and (
        cmd
        in RANKS
        + [
            "卡牌包",
            "收藏排行榜",
            "卡牌市场",
            "市场查询",
            "抽卡记录",
            "抽卡结果",
            "收藏成就",
            "查询许愿",
        ]
        and args
        and not (cmd == "卡牌包" and len(args) == 2 and args[0].startswith("@"))
        and args[-1].isdigit()
        and len(args[-1]) <= 5
    ):
        page = max(1, int(args.pop()))

    def chunk(rows):
        size = cfg["page"]
        return rows[(page - 1) * size : page * size]

    def listing(rows):
        return reply("\n".join(chunk(rows)) or "暂无记录")

    arg = " ".join(args)
    if cmd == "卡牌菜单":
        return reply(MENU, title="卡牌菜单")
    if cmd == "抽卡次数":
        note = ""
        if p["active"] != g.day and p["streak"] + 1 >= cfg["streak"] and cfg["extra"]:
            note = f"\n今天还没登记活跃。发一句普通群聊后，临时次数再加 {cfg['extra']}。"
        return reply(balance(p) + note)
    if cmd in ["抽卡", "十连抽", "全部抽卡"]:
        pool = ""
        n = None
        if cmd == "全部抽卡":
            n = p["temp"] + p["permanent"]
            if arg != "确认":
                return reply(
                    f"共 {n} 次，单次上限 {cfg['maximum']}。发送「全部抽卡 确认」使用全部余额。"
                )
        elif cmd == "十连抽":
            n = 10
        elif args:
            check(
                len(args) <= 2 and args[0].isdigit() and len(args[0]) < 6,
                "用法：抽卡 N [卡池名]",
            )
            n = int(args[0])
            if len(args) == 2:
                pool = next(
                    (k for k, d in cfg["pools"].items() if d["name"] == args[1]), None
                )
                check(pool, "卡池未开放")
        entries = g.draw(u, n, pool)
        g.record("last:" + u, entries)
        return results(g, u, entries)
    if cmd == "抽卡结果":
        return results(g, u, g.seen("last:" + u) or [], page=page)
    if cmd == "兑换码":
        text, entries = g.redeem(u, arg)
        return (
            results(g, u, entries, text)
            if entries
            else reply(text + " · " + balance(p))
        )
    if cmd == "抽卡记录":
        return listing(
            [
                ts.replace("T", " ")
                + " "
                + p["book"]["codes"].get(e["c"], "")
                + " "
                + cards[e["c"]]["name"]
                + " "
                + cfg["levels"][e["star"] - 1]["name"]
                + (" NEW" if e["new"] else " 重复")
                + (" 保底" if e["pity"] else "")
                for ts, e in history("抽卡")
            ]
        )
    if cmd == "抽卡统计":
        data = history("抽卡")
        normal = [x for _, x in data if not x["pity"] and not x.get("protected")]
        rows = [
            f"累计 {len(data)} 抽 · 保底 {sum(bool(e['pity']) for _, e in data)} · 普通样本 {len(normal)}"
        ]
        for j, l in enumerate(cfg["levels"]):
            count = sum(e["star"] == j + 1 for _, e in data)
            rows.append(
                f"{l['name']} {count} · {count / max(len(data), 1):.2%} · 普通 {sum(x['star'] == j + 1 for x in normal) / max(1, len(normal)):.2%}"
                + (f" 距保底 {max(1, l['pity'] - p['pity'][j])}" if l["pity"] else "")
            )
        return reply("\n".join(rows))
    if cmd == "卡牌原图":
        c = resolve(arg)
        check(cards[c].get("art"), "这张卡暂无原图")
        return dict(reply(), original=c)
    if cmd == "卡牌":
        c = resolve(arg)
        f = g.found[c]
        t, m, n = p["known"][c]
        return reply(
            f"首次 {t} · {m} · 持有 {owned[c]} / 历史 {n} · 首获 {f['u']}",
            [(c, "高清收藏")],
            "收藏卡面",
        )
    if cmd == "卡牌隐私":
        check(arg in ["开", "关"])
        p["private"] = arg == "开"
        return reply("隐私保护已" + arg)
    if cmd == "卡牌包":
        return pack(g, u, args, page)
    if cmd == "收藏成就":
        return listing(
            [
                ts[:10] + " " + name + f" · {n}抽"
                for key, (ts, name, n) in p["awards"].items()
                if name and key.startswith(("系列:", "收藏:"))
            ]
        )
    if cmd in RANKS + ["收藏排行榜"]:
        check(sw["排行榜"], "排行暂停")
        scores = []
        for r in g.q("select u,body from players where s=?", g.s):
            v = r["u"]
            q = json.loads(r["body"])
            if q.get("private") or q.get("ban"):
                continue
            inv = g.items(v)
            cs = {x["c"] for x in inv}
            fs = [f for f in g.found.values() if f["u"] == v]
            n = [
                len(cs),
                sum(cards[c]["star"] == 6 for c in cs),
                len(fs),
                sum(f["source"] == "发现" for f in fs),
                sum(k.startswith("系列:") for k in q.get("awards", {})),
                len(inv),
            ][RANKS.index(cmd) if cmd in RANKS else 0]
            if n:
                scores.append((-n, v, q.get("name") or v))
        return listing(
            [f"{i + 1}. {name}  {-n}" for i, (n, v, name) in enumerate(sorted(scores))]
        )
    if cmd in ["锁定卡牌", "解锁卡牌", "展示卡牌", "取消展示"]:
        changed = []
        for token in re.split(r"[,，]", arg):
            rows = copies(g, u, token.strip())
            if cmd in ("锁定卡牌", "解锁卡牌"):
                for x in rows:
                    g.q(
                        "update items set locked=? where s=? and i=?",
                        int(cmd == "锁定卡牌"),
                        g.s,
                        x["i"],
                    )
                    if cmd == "锁定卡牌":
                        g.q("delete from market where s=? and i=?", g.s, x["i"])
                    g.log(u, cmd, i=x["i"])
            else:
                if cmd == "展示卡牌":
                    check(len(p["show"]) < 3, "最多展示三张")
                    x = next((x for x in rows if x["i"] not in p["show"]), None)
                    check(x, "已经展示")
                    p["show"].append(x["i"])
                    rows = [x]
                else:
                    rows = [x for x in rows if x["i"] in p["show"]]
                    check(rows, "尚未展示")
                    for x in rows:
                        p["show"].remove(x["i"])
                for x in rows:
                    g.log(u, cmd, i=x["i"])
            changed.append(p["book"]["codes"][rows[0]["c"]] + f" ×{len(rows)}")
        return reply(cmd + "成功　" + "、".join(changed))
    if cmd in ("交换卡牌", "赠送卡牌"):
        swap = cmd == "交换卡牌"
        if len(args) == 4 and args[2] == "换":
            args.pop(2)
        check(
            len(args) == (3 if swap else 2),
            "请用 卡牌赠送 001 @群友 或 卡牌交换 001 @群友 033",
        )
        if args[0].startswith("@") or (
            args[0].isdigit()
            and len(args[0]) >= 5
            and not args[1].startswith("@")
            and len(args[1].split("/")[0]) < 5
        ):
            args[0], args[1] = args[1], args[0]
        v = args[1].lstrip("@")
        check(
            v.isdigit() and g.one("select 1 from players where s=? and u=?", g.s, v),
            "请选择其他已参与玩家",
        )
        left = item(args[0])
        right = None
        if swap:
            q = g.player(v)
            check(
                re.fullmatch(r"[0-9]+(?:/[^/]+)?", args[2]),
                "请使用统一卡牌编号",
            )
            offered = {
                r[0] for r in g.q("select i from market where s=? and u=?", g.s, v)
            }
            check((sw["公开主页"] and not q["private"]) or offered, "对方未公开收藏")
            if q["private"] or not sw["公开主页"]:
                try:
                    choices = [x for x in copies(g, v, args[2]) if x["i"] in offered]
                except Rule:
                    choices = []
            else:
                choices = copies(g, v, args[2])
            check(choices, "对方未公开收藏")
            right = choices[0]
        text = g.trade(u, v, left["i"], right["i"] if right else "")
        rows = [left] + ([right] if right else [])
        return dict(
            reply(text, [(x["c"], describe(g, x["u"], x)) for x in rows], cmd),
            owners=[x["u"] for x in rows],
            marks=[mark(g, x) for x in rows],
            public=True,
        )
    if cmd[:2] in ["确认", "拒绝"]:
        return reply(g.confirm(u, arg.lower(), cmd.startswith("确认"), cmd[2:]))
    if "许愿" in cmd:
        check(sw["许愿"], "许愿暂停")
        if cmd == "查询许愿":
            v = arg.lstrip("@") or u
            check(
                g.one("select 1 from players where s=? and u=?", g.s, v)
                and (v == u or sw["公开许愿"] and not g.player(v)["private"]),
                "暂无公开许愿",
            )
            return listing([g.index["cards"][c] + " " + cards[c]["name"]
                            for c in g.player(v)["wish"] if c in cards and c in g.index["cards"]])
        check(arg, f"请用 {cmd} 033 或 {cmd} 卡名")
        if cmd == "许愿":
            c = wanted_card(g, arg)
            check(c not in p["wish"], "已在许愿单中")
            p["wish"].append(c)
        else:
            c = wanted_card(g, arg, cancelling=p["wish"])
            p["wish"].remove(c)
        return reply(f"已{cmd}　{g.index['cards'][c]} {cards[c]['name']}")
    check(sw["市场"] and not p["freeze"], "市场暂停")
    if cmd == "市场登记":
        offer, sep, want = arg.partition(" 换 ")
        check(sep and offer and want, "请用 市场登记 001 换 033，也可以填写完整卡名")
        x = item(offer)
        check(not x["locked"], "请先解锁")
        target = wanted_card(g, want)
        g.q(
            "insert or replace into market values(?,?,?,?)",
            g.s,
            x["i"],
            u,
            target,
        )
        return reply("登记成功　" + describe(g, u, x) + " 换 " +
                     g.index["cards"][target] + " " + cards[target]["name"])
    if cmd == "市场撤销":
        removed = 0
        for x in copies(g, u, arg):
            removed += g.q("delete from market where s=? and i=? and u=?", g.s, x["i"], u).rowcount
        check(removed, "没有对应的挂单")
        return reply("已撤销")
    offers = chunk(
        [
            dict(r)
            for r in g.q(
                "select t.*,m.c as want from market m join items t using(s,i,u) where m.s=? and t.locked=0 order by m.rowid",
                g.s,
            )
        ]
    )
    return dict(
        reply(
            "第 " + str(page) + " 页" if offers else "暂无挂单",
            [
                (
                    x["c"],
                    x["u"]
                    + " · "
                    + describe(g, x["u"], x)
                    + " 换 "
                    + g.index["cards"][x["want"]] + " "
                    + cards[x["want"]]["name"],
                )
                for x in offers
            ],
            "卡牌市场",
        ),
        owners=[x["u"] for x in offers],
        marks=[mark(g, x) for x in offers],
        public=True,
    )


def dispatch(g, u, parts, text="", name="", message=""):
    if not g.sw["系统"]:
        return reply("卡牌维护中") if parts else None
    k = "msg:" + u + ":" + message
    if message and g.seen(k):
        return None
    p = g.player(u, name=name, active=not parts)
    if p["ban"]:
        return reply("卡牌功能受限") if parts else None
    if parts:
        g.player(u, use=True)
        if p.get("pending"):
            g.retry(u)
        g.db.execute("savepoint cmd")
        from copy import deepcopy

        saved = deepcopy(g.people)
        discoveries = g.found.copy()
        try:
            result = command(g, u, parts)
        except Rule as exc:
            g.db.execute("rollback to cmd")
            g.people = saved
            g.found = discoveries
            if hasattr(exc, "diagnostic"):
                g.log(u, "战斗中止", reason=str(exc), **exc.diagnostic)
            result = reply(str(exc))
        g.db.execute("release cmd")
        if not result["title"] and parts[0] in (
            "收藏成就",
            "对战成就",
            "收藏排行榜",
            "战斗记录",
            "战斗详情",
            "战斗统计",
            "卡组列表",
            "竞技排行",
            "抽卡统计",
            "抽卡记录",
            "无尽之塔",
            "关卡列表",
            *RANKS,
        ):
            result["title"] = parts[0]
    else:
        found = g.discover(u, text)
        if not found:
            return None
        result = results(g, u, found, "首次发现" if any(e["first_discovery"] for e in found) else "获得卡牌")
    if message:
        g.record(k)
    return result
