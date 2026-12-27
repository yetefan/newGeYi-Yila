import hashlib
import re
import tempfile
import zipfile
from functools import lru_cache

from .core import (
    Path,
    check,
    connect,
    datetime,
    defaults,
    dump,
    game,
    json,
    secrets,
    sqlite3,
    uid,
)


def art(g, key):
    if not key:
        return None
    row = g.one("select data from art where id=?", key)
    check(row, "原图缺失")
    return row[0]


def upload(g, data):
    from .render import decode

    decode(data)
    key = hashlib.sha256(data).hexdigest()
    g.q("insert or ignore into art values(?,?)", key, data)
    return key


def validate(g, a):
    from .render import face

    check(
        a["type"] in ["角色", "场地", "事件"]
        and 1 <= a["star"] <= 6
        and 0 < a.get("weight", 1) <= 10000
    )
    check(a["state"] in ["草稿", "发布", "停用", "归档", "回收站"])
    check(
        all(k in g.cfg["series"] for k in a["series"])
        and all(not k or k in g.cfg["pools"] for k in a["pools"])
        and (not a.get("dlc") or a["dlc"] in g.cfg["dlc"]),
        "系列、DLC 或池不存在",
    )
    if a["state"] != "发布":
        return
    from .battle import validate_card

    validate_card(a, g.cfg["battle"])
    for e in a.get("effects", []):
        for key in (e.get("series"), e.get("v", {}).get("来源系列")):
            check(not key or key in g.cfg["series"], "效果引用系列不存在")
    check(
        a["name"].strip()
        and a.get("art")
        and a.get("desc", "").strip()
        and a.get("ways"),
        "发布需要卡名、立绘、描述与获取方式",
    )
    check(
        not any(g.cfg["series"][k].get("friend") for k in a["series"])
        or a.get("consent"),
        "群友卡须确认本人同意",
    )
    check("发现" not in a["ways"] or a["words"], "启用发现须填写关键词")
    check("抽卡" not in a["ways"] or a["pools"], "请选择卡池")
    face(
        a,
        g.cfg,
        art(g, a["art"]),
        True,
        art(
            g,
            g.cfg["levels"][a["star"] - 1].get("template")
            or g.cfg["layout"].get("template"),
        ),
    )


def save(g, a):
    a = dict(a)
    old = g.cards.get(a.get("id"))
    if old:
        check(a.get("rev") == old["rev"], "版本已更新，请刷新")
        a.update(id=old["id"], num=old["num"], created=old["created"])
        if old.get("published"):
            check(a["state"] not in ["草稿", "回收站"], "曾发布的卡请停用或归档")
    else:
        check(not a.get("id"), "卡牌不存在")
        taken = {x["num"] for x in g.cards.values()}
        check(len(taken) < 900000, "公开编号已耗尽")
        start = secrets.randbelow(900000)
        num = next(
            str(100000 + (start + j) % 900000)
            for j in range(900000)
            if str(100000 + (start + j) % 900000) not in taken
        )
        a.update(id=uid(), num=num, created=g.ts)
    a.update(
        rev=(old or {}).get("rev", 0) + 1,
        updated=g.ts,
        published=bool((old or {}).get("published") or a["state"] == "发布"),
    )
    a["words"] = list(dict.fromkeys(w.strip() for w in a.get("words", []) if w.strip()))
    check(
        5 <= a.get("zoom", 100) <= 1000
        and all(0 <= a.get(k, 0) <= 100 for k in ("panX", "panY")),
        "缩放为 5–1000%，平移为 0–100%",
    )
    if a.get("art"):
        art(g, a["art"])
    validate(g, a)
    c = a["id"]
    g.q(
        "insert into cards values(?,?,?,?) on conflict(s,c) do update set body=excluded.body",
        g.s,
        c,
        a["num"],
        dump(a),
    )
    g.cards[c] = a
    g.refresh_index()
    g.log("管理员", "修订", card=a)
    return a


def config(g, d, version):
    check(g.version == version, "配置已变更，请刷新")
    from .render import validate_design

    validate_design(d)
    levels = d["levels"]
    check(len({l["name"] for l in levels}) == 6, "稀有度名称不能重复")
    check(
        len(levels) == 6 and abs(sum(l["chance"] for l in levels) - 100) < 1e-7,
        "六级概率总和须为100%",
    )
    check(
        all(
            l["name"] and l["chance"] >= 0 and l["pity"] >= 0 and l["limit"] >= 0
            for l in levels
        )
        and min(d["weights"]) > 0,
        "请检查稀有度设置",
    )
    check(
        1 <= d["maximum"] <= 200
        and 1 <= d["page"] <= 12
        and 1 <= d["minutes"] <= 1440
        and -12 <= d["offset"] <= 14
        and 0 <= d["reset"] <= 23,
        "请检查抽卡上限、分页、时区与时限",
    )
    for k in ["regular", "leisure", "tiers", "weights", "stars", "types"]:
        check(
            len(d[k]) == len(defaults()[k]) and min(d[k]) >= 0, "请检查列表长度及数值"
        )
    for k in ["daily", "streak", "extra", "new", "cap"]:
        check(0 <= d[k] <= 10000)
    for k in ["series", "dlc", "pools", "holidays", "codes", "milestones"]:
        names = [v["name"].strip() for v in d[k].values()]
        check(all(names) and len(set(names)) == len(names), "名称为空或重复")
        for v in d[k].values():
            check(v.get("amount", 0) >= (-1 if k == "series" else 0))
            if v.get("card"):
                check(v["card"] in g.cards)
            if k == "codes":
                check(v["per"] > 0 and v["total"] >= 0)
                if "rewardCards" in v:
                    check(
                        not v.get("card")
                        and isinstance(v["rewardCards"], list)
                        and all(
                            isinstance(c, str) and c in g.cards
                            for c in v["rewardCards"]
                        ),
                        "兑换码奖励清单有误，请重新选择卡牌",
                    )
            if k == "holidays" and v["enabled"]:
                check(
                    re.fullmatch(r"(?:农|\d{4}-)?\d\d-\d\d|清明", v["when"])
                    and v["time"],
                    "节日日期格式错误",
                )
    l = d["layout"]
    check(
        480 <= l["width"] <= 1800
        and 680 <= l["height"] <= 2600
        and 12 <= l["bodySize"] <= 80
        and 16 <= l["titleSize"] <= 120
        and 2 <= d["sheet"]["columns"] <= 5
        and 18 <= d["sheet"]["size"] <= 44,
        "尺寸超出范围",
    )
    from .battle import legal, validate_card
    from .v2 import validate as validate_states

    validate_states(d["battle"])
    for state in d["battle"]["statuses"].values():
        k = state.get("redirect", {}).get("来源系列")
        check(not k or k in d["series"], "状态引用系列不存在")
    from .v2 import validate_effect

    for card in g.cards.values():
        for effect in card.get("effects", []):
            k = effect.get("v", {}).get("来源系列")
            check(not k or k in d["series"], "来源系列不存在")
            if effect.get("v") or effect.get("anyTags"):
                validate_effect(effect, d["battle"], card["type"])

    b = d["battle"]
    check(
        type(b["starEnabled"]) is bool
        and type(b["starLimit"]) is int
        and 1 <= b["starLimit"] <= 10000
        and 1 <= b["minimum"] <= b["maximum"] <= 60
        and 1 <= b["rounds"] <= 30
        and 1 <= b["hp"] <= 10000
        and 0 <= b["characters"] <= 100
        and 0 <= b["fields"] <= 1
        and 1 <= b["days"] <= 365
        and 1 <= b["decks"] <= 50
        and 1 <= b["steps"] <= 20000
        and 1 <= b["units"] <= 300,
        "对战参数越界",
    )
    check(
        len(b["power"]) == len(b["floors"]) + 1
        and b["floors"]
        and len(b["prizes"]) == len(b["tower"])
        and len(b["limits"]) + 1 == len(b["rewards"])
        and len(b["budget"]) == 6,
        "对战档位长度不匹配",
    )
    for a in b["tokens"].values():
        check(a["name"].strip(), "请填写衍生随从名")
        validate_card(a, b)
    for a in [*b["stages"].values(), *b["floorTeams"].values()]:
        if a["enabled"]:
            legal(g.cards, b, a["deck"], system=True)
            check(
                all(g.cards[c]["state"] == "发布" for c in a["deck"])
                and 0 < a["power"] <= 10000,
                "敌方卡必须已发布，倍率须有效",
            )
    check(
        all(
            isinstance(b[k], int) and b[k] >= 0
            for k in [
                "rounds",
                "opening",
                "draw",
                "minimum",
                "maximum",
                "qualify",
                "daily",
                "k",
                "towerSize",
                "steps",
                "units",
                "days",
                "decks",
                "range",
                "growth",
            ]
        )
        and b["minimum"] <= b["towerSize"] <= b["maximum"]
        and 0 <= b["reset"] <= 100,
        "请检查对战数量及比例",
    )
    check(
        all(
            isinstance(n, int) and n >= 0
            for key in ["power", "floors", "prizes", "tower", "limits", "rewards"]
            for n in b[key]
        )
        and b["floors"] == sorted(set(b["floors"])),
        "档位需递增且奖励不可为负",
    )
    for d1 in [*b["stages"].values(), *b["achievements"].values()]:
        check(d1.get("amount", 0) >= 0 and d1.get("repeat", 0) >= 0, "奖励不可为负")
    check(
        all(
            isinstance(d[k], int)
            for k in (
                "maximum",
                "minutes",
                "page",
                "daily",
                "streak",
                "extra",
                "new",
                "cap",
                "reset",
            )
        ),
        "次数请使用整数",
    )
    for d1 in d["holidays"].values():
        if d1.get("pool"):
            check(d1["pool"] in d["pools"], "节日卡池不存在")
    from PIL import ImageColor

    from .render import face

    for level in d["levels"]:
        if level.get("bg"):
            ImageColor.getrgb(level["bg"])
        ImageColor.getrgb(level["color"])
    for j, level in enumerate(d["levels"]):
        face(
            {"star": j + 1},
            d,
            template=art(g, level.get("template") or l.get("template")),
        )
    before = g.cfg
    g.cfg = d
    for a in g.cards.values():
        validate(g, a)
    g.q("update servers set config=?,version=version+1 where s=?", dump(d), g.s)
    g.log("管理员", "配置", before=before, after=d)


@lru_cache(maxsize=400)
def calendar(day):
    dt = datetime.fromisoformat(day)
    year = dt.year
    starts = json.loads(Path(__file__).with_name("months.json").read_text("utf8"))
    result = {day, day[5:]}
    if 2001 <= year <= 2099:
        start = max(k for k in starts if k <= day)
        result.add(
            "农"
            + starts[start]
            + f"-{(dt - datetime.fromisoformat(start)).days + 1:02d}"
        )
        y = year % 100
        if day[5:] == f"04-{int(y * 0.2422 + 4.81) - y // 4:02d}":
            result.add("清明")
    return result


def holidays(g):
    if not g.sw["系统"] or not g.sw["节日"]:
        return
    day = g.ts[:10]
    for k, h in g.cfg["holidays"].items():
        if (
            not h["enabled"]
            or h["when"] not in calendar(day)
            or h["time"] > g.ts[11:16]
        ):
            continue
        key = "节日:" + k + ":" + day
        if g.seen(key):
            continue
        for r in g.q("select u from players where s=?", g.s).fetchall():
            p = g.player(r["u"])
            if not p["ban"] and p["joined"][:16] <= day + "T" + h["time"]:
                g.award(r["u"], key, h["amount"], h["name"])
        g.record(key)


def operate(g, d):
    u = d["user"]
    reason = d["reason"].strip()
    check(u.isdigit() and reason, "请提供玩家ID与原因")
    p = g.player(u)
    before = json.loads(dump(p))
    action = d["action"]
    if action == "调整抽数":
        g.credit(u, int(d["amount"]), reason)
    elif action == "重试待发奖励":
        g.retry(u)
    elif action == "发卡":
        check(
            d["card"] in g.cards and g.available(d["card"], "管理员"),
            "该卡未开放管理员发放",
        )
        g.receive(u, d["card"], "管理员")
    elif action == "撤回管理发卡":
        i = d["item"]
        x = next(
            (x for x in g.items(u) if x["i"] == i and x["source"] == "管理员"), None
        )
        check(x and not x["locked"], "仅可撤回本人未锁定的后台发卡")
        check(
            not g.one(
                "select 1 from trades where s=? and (ia=? or ib=?) and status in ('等待','完成')",
                g.s,
                i,
                i,
            ),
            "存在交易，请核查后处理",
        )
        g.q("delete from market where s=? and i=?", g.s, i)
        g.q("delete from items where s=? and i=?", g.s, i)
        if i in p["show"]:
            p["show"].remove(i)
        if not any(r["c"] == x["c"] for r in g.items(u)):
            for deck in p.get("decks", {}).values():
                if x["c"] in deck:
                    deck.remove(x["c"])
        g.log(u, "撤回", item=x, reason=reason)
    elif action == "修正保底":
        check(len(d["pity"]) == 6 and min(d["pity"]) >= 0)
        p["pity"] = d["pity"]
    elif action in ["封禁", "解封", "限制交易", "恢复交易"]:
        p["ban" if action in ["封禁", "解封"] else "freeze"] = action in [
            "封禁",
            "限制交易",
        ]
    else:
        check(False)
    g.log(
        "管理员", "操作", action=action, user=u, reason=reason, before=before, after=p
    )


def snapshot(g):
    from .battle import playable

    issues = {}
    for u, raw in g.q("select u,body from players where s=?", g.s):
        teams = json.loads(raw).get("decks", {})
        if teams:
            owned = {x["c"] for x in g.items(u)}
            for name, team in teams.items():
                if any(
                    c not in owned or c not in g.cards or not playable(g.cards[c])
                    for c in team
                ):
                    issues.setdefault(u, {})[name] = "缺少持有或含不可用卡"
    return {
        "deckIssues": issues,
        "numbers": g.index["cards"],
        "cfg": g.cfg,
        "version": g.version,
        "cards": g.cards,
        "found": g.found,
        "now": g.ts,
        "servers": [r[0] for r in g.q("select s from servers")],
        "groups": {r[0]: r[1] for r in g.q("select * from groups")},
        "users": [
            dict(id=r["u"], **json.loads(r["body"]))
            for r in g.q("select * from players where s=?", g.s)
        ],
        "draws": g.one("select count(*) from events where s=? and kind='抽卡'", g.s)[0],
        "issued": {
            r[0]: r[1]
            for r in g.q("select c,count(*) from items where s=? group by c", g.s)
        },
        "ready": [c for c in g.cards if g.available(c)],
    }


def backup_identity(root):
    root = Path(root).resolve()
    lab = root.name == "lab"
    state = root.parent.parent if lab else root.parent
    path = state / "instance.json"
    key = json.loads(path.read_text("utf-8-sig"))["id"] if path.is_file() else "yila"
    return key + (":lab" if lab else ":cards")


def backup(root):
    folder = root / "backups"
    folder.mkdir(exist_ok=True, parents=True)
    dest = folder / (datetime.now().strftime("%Y%m%d-%H%M%S-") + uid()[:6] + ".zip")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        file = Path(tmp) / "cards.db"
        src = connect(root)
        target = sqlite3.connect(file)
        try:
            src.backup(target)
        finally:
            src.close()
            target.close()
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(file, "cards.db")
            z.writestr("instance", backup_identity(root))
            z.writestr("sha256", hashlib.sha256(file.read_bytes()).hexdigest())
    return dest


def restore(root, name, apply=False):
    check(re.fullmatch(r"[0-9a-f-]+\.zip", name))
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        with zipfile.ZipFile(root / "backups" / name) as z:
            identity = backup_identity(root)
            if "instance" in z.namelist():
                check(z.read("instance").decode() == identity, "备份不属于当前实例或环境")
            else:
                check(identity == "yila:cards", "无实例标识的旧备份仅支持原伊菈")
            data = z.read("cards.db")
            check(
                hashlib.sha256(data).hexdigest() == z.read("sha256").decode(),
                "备份校验失败",
            )
        path = Path(tmp) / "check.db"
        path.write_bytes(data)
        src = sqlite3.connect(path)
        try:
            check(
                src.execute("pragma user_version").fetchone()[0] == 1
                and src.execute("pragma integrity_check").fetchone()[0] == "ok"
                and not src.execute("pragma foreign_key_check").fetchone(),
                "数据库检查失败",
            )
            info = {
                k: src.execute("select count(*) from " + k).fetchone()[0]
                for k in ["servers", "cards", "players", "items", "events"]
            }
            if apply:
                backup(root)
                dest = connect(root)
                try:
                    src.backup(dest)
                finally:
                    dest.close()
                with game(root) as g:
                    g.log("管理员", "恢复", name=name)
            return info
        finally:
            src.close()
