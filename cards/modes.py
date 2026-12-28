import random
import secrets
from datetime import datetime, timedelta

from .battle import Battle, budget_check, legal, number, playable, snapshot, stars
from .core import Rule, check, json, uid


def battle_menu():
    """群聊指令和星海对决网页入口分列，私聊入口与机器人实际开关一致。"""
    import os

    if os.getenv("GEYI_GROUP_LOGIN") == "1":
        from .manual_accounts import GROUP_LOGIN_TTL_SECONDS
        entry = f"在网页输入自己的 QQ 号，复制登录指令\n{GROUP_LOGIN_TTL_SECONDS // 60} 分钟内将指令发到本群"
    elif os.getenv("GEYI_MANUAL_LOGIN") == "1":
        entry = "私聊「伊菈对战登录」获取登录码\n私聊「伊菈对战卡组」查看网页卡组"
    else:
        entry = "群聊指令直接发在群里\n本服暂未开放网页对战的私聊登录"
    return f"""星海对决
{entry}

好友约战 创建房间　人机练习 开始练习　随机匹配 开始匹配　自定义房间 创建房间

网页组卡
新建 我的卡组 → 新建
选牌 在卡牌收藏中点选卡牌
保存 填写名称 → 保存卡组
分享 分享与导入 → 复制代码
导入 粘贴代码 → 导入为草稿

网页对战
开局 选好卡组 → 对战模式
邀请 创建房间 → 复制邀请链接
加入 填房间号 → 加入房间
观战 填房间号 → 延迟观战
回放 对战档案 → 战斗记录 → 回放

群聊组卡
我的卡组　卡组列表
创建卡组 名称　切换卡组 名称
卡组添加 001,002　卡组删除 002
替换卡牌 001 003
设置防守卡组 名称

群聊对战
挑战 @群友　竞技场匹配
接受挑战 申请号　拒绝挑战 申请号
关卡列表　挑战关卡 名称
爬塔　竞技排行　战斗统计
战斗记录　战斗详情 编号

网页与群聊各自保存卡组　·　抽卡与交易请在群里发「卡牌菜单」"""


COMMANDS = {
    "战斗菜单",
    "创建卡组",
    "切换卡组",
    "重命名卡组",
    "删除卡组",
    "卡组列表",
    "我的卡组",
    "设置防守卡组",
    "加入卡组",
    "复制卡组",
    "替换卡牌",
    "导入卡组",
    "移出卡组",
    "牌效一览",
    "卡牌属性",
    "卡牌效果",
    "挑战",
    "接受挑战",
    "拒绝挑战",
    "竞技场",
    "竞技场匹配",
    "竞技排行",
    "关卡列表",
    "挑战关卡",
    "无尽之塔",
    "爬塔",
    "对战成就",
    "战斗统计",
    "战斗记录",
    "战斗详情",
}


def stats(g, u):
    p = g.player(u)
    b = g.cfg["battle"]
    p.setdefault("decks", {})
    p.setdefault("current", "")
    p.setdefault("defense", "")
    return p.setdefault(
        "stats",
        {
            "elo": b["elo"],
            "games": 0,
            "day": "",
            "opponents": [],
            "floor": 1,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "history": [],
            "cleared": [],
        },
    )


def season(g):
    b = g.cfg["battle"]
    start = g.seen("season")
    if not start:
        g.record("season", g.day)
        return
    while (datetime.fromisoformat(g.day) - datetime.fromisoformat(start)).days >= b[
        "days"
    ]:
        for r in g.q("select u,body from players where s=?", g.s).fetchall():
            if "stats" not in g.people.get(r["u"], json.loads(r["body"])):
                continue
            u = r["u"]
            st = stats(g, u)
            if st["games"] >= b["qualify"] and not g.player(u)["ban"]:
                g.award(
                    u,
                    "赛季:" + start,
                    b["rewards"][sum(st["elo"] >= t for t in b["limits"])],
                    start + " 赛季",
                )
            st.update(
                elo=number(b["elo"] + (st["elo"] - b["elo"]) * b["reset"] / 100),
                games=0,
            )
        start = (
            (datetime.fromisoformat(start) + timedelta(days=b["days"]))
            .date()
            .isoformat()
        )
        g.record("season", start)


def deck(g, u, defense=False, arena=False):
    p = g.player(u)
    check(not p["ban"], "对战受限")
    chosen = p.get("decks", {}).get(p.get("defense" if defense else "current"), [])
    check(
        all(g.cards[c]["state"] == "发布" for c in chosen), "卡组含停用卡，请重新编辑"
    )
    legal(g.cards, g.cfg["battle"], chosen, {x["c"] for x in g.items(u)}, arena)
    return chosen


def tower(g, u, level):
    b = g.cfg["battle"]
    key = f"楼层:{u}:{level}"
    row = g.seen(key)
    if row:
        return row
    fixed = next(
        (x for x in b["floorTeams"].values() if x["level"] == level and x["enabled"]),
        None,
    )
    if fixed:
        row = [fixed["deck"], fixed["power"]]
    else:
        available = list(g.found)
        random.SystemRandom().shuffle(available)
        names = set()
        picked = []
        for t in ["角色", "其他"]:
            for c in available:
                a = g.cards[c]
                if (
                    not g.available(c)
                    or a["name"] in names
                    or (t == "角色" and a["type"] != "角色")
                    or len(picked) >= b["towerSize"]
                ):
                    continue
                if (
                    a["type"] == "场地"
                    and sum(g.cards[j]["type"] == "场地" for j in picked) >= b["fields"]
                ):
                    continue
                picked.append(c)
                names.add(a["name"])
                if len(picked) >= (
                    math_ceil(b["towerSize"] * b["characters"] / 100)
                    if t == "角色"
                    else b["towerSize"]
                ):
                    break
        legal(g.cards, b, picked, system=True)
        low = 1
        power = b["power"][-1] + max(0, level - b["floors"][-1]) * b["growth"]
        for j, high in enumerate(b["floors"]):
            if level <= high:
                power = b["power"][j] + (b["power"][j + 1] - b["power"][j]) * (
                    level - low
                ) / max(1, high - low)
                break
            low = high + 1
        row = [picked, number(power)]
    g.record(key, row)
    return row


def math_ceil(x):
    return -int(-x // 1)


def achievements(g, u, result, side, mode, snap):
    st = stats(g, u)
    team = snap["decks"][side]
    other = snap["decks"][1 - side]

    def avg(deck):
        return sum(c["star"] for c in deck) / len(deck)

    conditions = {
        "首次胜利": True,
        "越星胜利": avg(team) < avg(other),
        "一星竞技": mode == "竞技场" and all(a["star"] == 1 for a in team),
        "无人阵亡": result["survivors"][side] > 0
        and all(
            x["alive"] or x.get("discarded")
            for x in result["actors"]
            if x["side"] == side
        ),
        "独存获胜": result["survivors"][side] == 1,
    }
    for k, d in g.cfg["battle"]["achievements"].items():
        if (
            d["enabled"]
            and (not d["amount"] or mode != "切磋")
            and (
                conditions.get(d["condition"])
                or d["condition"] == "塔层"
                and st["floor"] > d["level"]
            )
        ):
            g.award(u, "对战:" + k, d["amount"], d["name"])


def explain(e, cfg):
    """把一条实际牌效写成给玩家看的规则。"""
    from .v2 import GROWTH, describe

    b = cfg["battle"]
    v = dict(e.get("v", {}))
    op = e["op"]
    event = e["when"]
    t = e["target"]

    def name(group, key):
        return group.get(key, {}).get("name", "")

    def tag(key):
        return name(b["tags"], key)

    def quote(s):
        return f"「{s}」" if s else ""

    def count(n):
        return {1: "一", 2: "两", 3: "三"}.get(n, str(n))

    def amount(s):
        for before, after in [
            ("前项丢弃", "上一步丢弃的随从数量"),
            ("前项生成", "上一步生成的张数"),
            (
                "事件数值",
                {
                    "转移成功": "本次转移的伤害",
                    "生成成功": "本次生成的张数",
                    "玩家治疗": "实际治疗量",
                }.get(event, "本次事件的数值"),
            ),
            ("前项伤害", "上一步造成的伤害"),
            ("前项数值", "上一步的实际数值"),
            ("取小", "，最多"),
            ("取大", "，至少"),
            ("乘", " × "),
            ("加", " + "),
            ("减", " − "),
            ("除", " ÷ "),
            (">=", "至少"),
            ("<=", "不超过"),
            ("==", "等于"),
        ]:
            s = s.replace(before, after)
        return s

    turn = v.pop("每回合上限", 0)
    when = {
        "打出时": "打出时",
        "打出卡牌时": "每当己方打出一张牌时",
        "战斗开始": "战斗开始时",
        "回合开始": "每回合开始时",
        "回合结束": "每回合结束时",
        "友方死亡": "己方随从死亡时",
        "敌方死亡": "敌方随从死亡时",
        "死亡时": "自身死亡时",
        "攻击前": "攻击前",
        "攻击后": "攻击后",
        "转移成功": "成功转移伤害后",
        "生成成功": "成功生成卡牌后",
    }.get(event, event)
    if (
        event == "打出卡牌时"
        and turn == 1
        and not e.get("presence")
        and e["chance"] == 100
    ):
        when = "每回合己方首次出牌时"
        turn = 0
    if event.endswith(("友方登场", "敌方登场")):
        who = "己方" if event.endswith("友方登场") else "敌方"
        when = (
            (
                "每回合" + who + "首次有"
                if event.startswith("每回合首次")
                else who + "有"
            )
            + quote(tag(e.get("triggerTag")))
            + "随从登场时"
        )
    if event == "生命条件":
        when = (
            v.pop("生命对象", "己方玩家")
            + v.pop("生命属性", "生命")
            + v.pop("比较", "≤")
            + str(v.pop("生命阈值", e.get("threshold", 10)))
            + "时"
        )
    if event in (
        "玩家治疗",
        "玩家失血",
        "随从治疗",
        "随从失血",
        "随从受伤",
        "受到攻击",
        "普攻命中",
        "获得状态",
        "失去状态",
    ):
        side = v.pop("事件方", "自身")
        obj = (
            side
            if side.endswith("玩家") or side == "自身"
            else side + (event[:2] if event.startswith(("玩家", "随从")) else "")
        )
        when = obj + {
            "玩家治疗": "恢复生命后",
            "随从治疗": "恢复生命后",
            "玩家失血": "失去生命后",
            "随从失血": "失去生命后",
            "随从受伤": "受到伤害后",
        }.get(event, event + "时")
    if e.get("limit") == 1 and event in ("回合开始", "回合结束"):
        when = when.removeprefix("每")
    if e.get("limit") == 1 and event == "打出卡牌时" and not e.get("presence"):
        when = "己方出牌时"
    if e.get("round"):
        when = f"第{e['round']}回合" + (
            event[2:] + "时" if event in ("回合开始", "回合结束") else "，" + when
        )
    if v.get("数量关系"):
        when += (
            f"，若全场{quote(tag(v.pop('左标签')))}随从数量"
            f"{v.pop('数量关系')}{quote(tag(v.pop('右标签')))}随从数量"
        )
    if e.get("presence"):
        when += (
            "，若"
            + ("任意一方" if e["presence"] == "双方" else e["presence"])
            + "场上有"
            + quote(e["presenceName"].strip())
        )
    if v.get("事件技能"):
        when += "（仅限" + quote(v.pop("事件技能")) + "）"
    if v.get("依赖"):
        dep = v.pop("依赖")
        when += "，若" + {
            "成功": "上一步成功",
            "失败": "上一步失败",
            "实伤": "上一步造成了实际伤害",
            "消灭": "上一步消灭了随从",
            "丢弃": "上一步成功丢弃了随从",
            "无目标": "上一步没有目标",
        }.get(dep, dep)
    if v.get("条件"):
        when += "，若" + amount(v.pop("条件"))
    if v.pop("仅自身存活", "否") == "是":
        when = "自身存活期间，" + when
    if GROWTH.intersection(v):
        shared = "技能概率" in v
        cap = v.pop("最大概率", 100)
        base = min(v.pop("技能概率", e["chance"]), cap)
        step = v.pop("失败概率增量", 0)
        reset = v.pop("成功后重置", "是") == "是"
        scope = "同一时机整组共享" if shared else ""
        when += f"，{scope}初始触发概率{base}%"
        if step:
            when += f"（每次判定失败后增加{step}个百分点，最高{cap}%，"
            when += f"成功后重置为{base}%）" if reset else "成功后保留当前概率）"
        if shared and e["chance"] != 100:
            when += f"，通过后本项另有{e['chance']}%的概率"
    elif e["chance"] != 100:
        when += f"，有{e['chance']}%的概率"
    filters = "".join(
        [
            quote(name(cfg["series"], e.get("series"))),
            str(e["star"]) + "星" if e.get("star") else "",
            quote(tag(e.get("tag"))),
        ]
    )
    if e.get("anyTags"):
        filters += "带有" + "或".join(quote(tag(k)) for k in e["anyTags"]) + "标签的"
    card = filters + (e.get("type") or "") + "卡" + quote(e.get("name"))
    if card == "卡":
        card = "卡牌"
    if t.endswith("随从") and t != "触发随从":
        side = t[:-2]
        order = e["order"]
        rank = {
            "攻击最高": "攻击力最高",
            "攻击最低": "攻击力最低",
            "生命最高": "生命值最高",
            "生命最低": "生命值最低",
            "最早": "最早登场",
            "最晚": "最后登场",
        }.get(order, order)
        unit = filters + "随从" + quote(e.get("name"))
        if order == "全部" or op in ("持续光环", "策略光环"):
            target = ("其他所有己方" if side == "其他己方" else side + "所有") + unit
        elif order == "随机":
            target = "随机" + count(e["count"]) + "名" + side + unit
        else:
            target = side + rank + "的" + count(e["count"]) + "名" + unit
    else:
        target = "该随从" if t == "触发随从" else t
    raw = e["value"]
    formula = v.pop("公式", "")
    n = amount(formula) if formula else str(raw)
    token = quote(name(b["tokens"], e.get("token")))
    dur = e["duration"]
    duration = {
        "立即": "",
        "本回合": "本回合内",
        "下一回合": "下回合开始时",
        "整场": "本场战斗中",
        "来源存活": "自身存活期间",
        "指定回合数": f"持续{e['span']}回合",
        "指定次数": f"生效{e['span']}次",
    }[dur]
    tail = ""
    if event == "常驻":
        if op == "相邻光环":
            alt = v.get("同名相邻改为")
            return (
                f"自身存活期间，左右紧邻的己方随从攻击力{raw:+}"
                + (f"，自身紧邻同名随从时改为{alt:+}" if alt is not None else "")
                + "。"
            )
        return {
            "外卡免疫": "不受其他卡的牌效影响，仍承受普通攻击。",
            "汇总攻击": "自身攻击力始终等于全场其他存活随从攻击力之和。",
            "共同分摊": "自身存活期间，双方玩家平分伤害和治疗，余数归原目标。",
            "冻结攻变": f"前{raw}回合双方随从的攻击力增减无效，期满本场地离场。",
        }[op]
    if op == "星级召唤":
        action = f"为{target}随机召唤总计恰好{n}星的随从" + (
            "（可同名）" if v.pop("允许重复", "否") == "是" else "（不重复）"
        )
    elif op == "空白出牌":
        action = f"令{target}立即打出自身的无技能副本"
    elif op in ("无法行动", "跳过回合"):
        action = target + (
            "下回合照常抽牌，不能出牌和攻击"
            if op == "无法行动"
            else "下回合跳过常规抽牌、出牌和攻击"
        )
    elif op in ("玩家伤害", "随从伤害", "百分比伤害"):
        power = "相当于其最大生命值" + n + "%的" if op == "百分比伤害" else n + "点"
        action = f"对{target}造成{power}伤害"
    elif op in ("攻击变化", "生命变化", "持续光环", "条件强化"):
        attr = "生命值和生命上限" if op == "生命变化" else "攻击力"
        if op == "条件强化":
            when += f"，若己方至少有{v.pop('数量阈值', e.get('threshold', 1))}名{filters}随从"
        change = "降低" if raw < 0 and not formula else "提高"
        num = n if formula else str(abs(raw))
        if dur == "整场" and op != "持续光环":
            change = "永久" + change
            duration = ""
        action = f"使{target}的{attr}{change}{num}点"
        if op == "攻击变化" and formula == "前项丢弃":
            action = f"每丢弃一名随从，{target}的攻击力{change}1点"
        if op == "持续光环":
            action = f"{target}的攻击力{change}{num}点"
            if dur == "来源存活" and event == "登场时":
                when = "自身存活期间" if when == "登场时" else when + "，自身存活期间"
                duration = ""
            if dur == "整场":
                tail = "（包括之后登场的随从）"
    elif op == "治疗":
        action = f"为{target}恢复{n}点生命"
    elif op == "护盾":
        action = f"{target}获得{n}点护盾"
    elif op == "减伤":
        action = f"{target}每次受到的伤害减少{n}点"
    elif op == "抽牌":
        action = f"{target}抽{n}张牌"
    elif op == "检索":
        action = f"{target}从牌组中抽取{n}张{card}"
    elif op == "召唤":
        action = f"{target}召唤{n}个{token}"
    elif op == "反制":
        owner = {"己方玩家": "敌方", "敌方玩家": "己方", "双方玩家": "双方"}[t]
        times = e["span"] if dur == "指定次数" else 1
        action = (
            f"反制{owner}"
            + ("下一次" if times == 1 else f"接下来的{count(times)}次")
            + (quote(e.get("counter")) or "牌效")
        )
        if dur == "指定次数":
            duration = ""
    elif op in ("消灭", "丢弃", "沉默", "牺牲"):
        action = "随机" + op + target[2:] if target.startswith("随机") else op + target
    elif op == "夺取随从":
        action = f"将{target}转为己方随从"
    elif op in ("免疫", "免疫消灭", "免疫伤害", "禁攻", "生命窃取"):
        action = (
            target
            + {
                "免疫": "免疫伤害和直接消灭",
                "免疫消灭": "免疫直接消灭",
                "免疫伤害": "免疫伤害",
                "禁攻": "无法攻击",
                "生命窃取": "获得生命窃取",
            }[op]
        )
    elif op in ("净化", "驱散", "移除状态"):
        state = quote(name(b["statuses"], v.pop("状态", "")))
        kind = "负面" if op == "净化" else v.pop("类别", "全部")
        cap = v.pop("清除数量", 0)
        scope = (f"最多{cap}个" if cap else "所有") + (
            state or ("" if kind == "全部" else kind) + "状态"
        )
        action = f"移除{target}的{scope}"
    elif op == "施加状态":
        state = b["statuses"].get(v.pop("状态", ""), {})
        action = (
            target
            + "获得"
            + (n if raw or formula else str(state.get("initial", 1)))
            + "层"
            + quote(state.get("name"))
        )
        if dur == "立即":
            duration = (
                f"持续{state['turns']}回合" if state.get("turns") else "本场战斗中"
            )
    elif op == "生成卡牌":
        repeated = v.pop("允许重复", "否") == "是"
        random = "" if v.pop("生成方式", "随机") == "指定" else "随机"
        action = f"{target}从卡库{random}生成{n}张{card}并立即打出"
        if raw > 1 or formula:
            tail = "（可重复）" if repeated else "（不重复）"
    elif op == "伤害转移":
        dst = v.pop("转移目标", "敌方玩家")
        mode = v.pop("转移方式", "全部")
        qty = {
            "全部": "全部",
            "固定": "最多" + n + "点",
            "百分比": n + "%",
            "动态": n + "点",
        }[mode]
        source = "".join(
            v.pop(k, "") for k in ("来源方", "来源类型", "来源卡名", "来源技能")
        ).replace("任意", "")
        source += (
            quote(tag(v.pop("来源标签", "")))
            + quote(name(cfg["series"], v.pop("来源系列", "")))
            + quote(name(b["statuses"], v.pop("来源状态", "")))
        )
        kind = v.pop("伤害类型", "").replace("任意", "")
        action = (
            f"{target}受到"
            + (source + "造成的" if source else "")
            + kind
            + f"伤害时，将其中{qty}转移给{dst}"
        )
    else:
        action = {
            "复活": f"{target}复活{n}名{filters}随从" + quote(e.get("name")),
            "回收": f"{target}将{n}张{card}放回牌组",
            "变形": f"将{target}变为{token}",
            "复制随从": f"复制{target}",
            "复制牌效": "复制己方上一个牌效",
            "额外攻击": f"{target}额外攻击{n}次",
            "强制攻击": f"令{target}立即攻击",
            "触发登场": f"再次触发{target}的登场效果",
            "触发死亡": f"触发{target}的死亡效果",
        }.get(op, f"对{target}使用{op}" + (f"（{n}）" if formula or raw else ""))
    if op in ("禁攻", "沉默", "免疫", "免疫消灭", "免疫伤害") and dur == "立即":
        duration = "直到战斗结束"
    if duration:
        if op == "沉默" and duration in ("本场战斗中", "直到战斗结束"):
            action = "永久" + action
        elif dur in ("指定次数", "指定回合数") or duration.startswith("持续"):
            action += "，" + duration
        elif duration in ("本场战斗中", "直到战斗结束"):
            action += "，持续至战斗结束"
        elif duration == "本回合内":
            action += "，持续至本回合结束"
        elif duration == "自身存活期间":
            action += "，持续至自身离场"
        elif duration != when:
            action = duration + "，" + action
    if op in ("抽牌", "检索") and t == "己方玩家":
        action = action.removeprefix("己方玩家")
    if op == "治疗" and t == "己方玩家":
        action = action.replace("为己方玩家恢复", "己方玩家恢复")
    if v.get("代价"):
        cost = "、".join(
            q.split(":")[1] + "点" + q.split(":")[0]
            if ":" in q and q.split(":")[1].isdigit()
            else q
            for q in v.pop("代价").split("+")
        )
        action = "支付" + cost + "，" + action
    limits = []
    if turn:
        limits.append(f"每回合最多{turn}次")
    if e["limit"] and event not in ("打出时", "战斗开始", "登场时", "死亡时"):
        limits.append("每场限一次" if e["limit"] == 1 else f"每场最多{e['limit']}次")
    if v.pop("锁定数值", "否") == "是":
        limits.append("数值按触发时计算")
    if "延迟" in v:
        delay = v.pop("延迟")
        wait = v.pop("等待", 1)
        if delay in ("回合开始", "回合结束"):
            timing = (
                "本回合" if not wait else "下回合" if wait == 1 else f"{wait}回合后"
            ) + delay[2:]
        else:
            timing = f"第{wait}次{delay}"
        action = "在" + timing + "时，" + action
    extra = describe({"v": v}, b)
    if extra:
        limits.append(extra)
    return (
        when
        + "，"
        + action
        + tail
        + ("（" + "，".join(limits) + "）" if limits else "")
        + "。"
    )


def skill_blocks(card, cfg):
    blocks = []
    previous = None
    for e in card.get("effects", []):
        key = e.get("skillId")
        if not key or key != previous:
            blocks.append(
                (
                    (e.get("skillName") or "").strip() or f"技能 {len(blocks) + 1}",
                    (e.get("skillDesc") or "").strip(),
                    [],
                )
            )
        previous = key
        text = explain(e, cfg)
        rules = blocks[-1][2]
        prefix, _, action = text.partition("，")
        if (
            rules
            and rules[-1].startswith(prefix + "，")
            and prefix in ("打出时", "登场时", "死亡时")
            and "若" not in text + rules[-1]
            and "概率" not in text + rules[-1]
            and "支付" not in text + rules[-1]
            and "持续至" not in text + rules[-1]
        ):
            rules[-1] = rules[-1].removesuffix("。") + "，再" + action
        else:
            rules.append(text)
    return blocks


def skill_text(card, cfg):
    return "\n".join(
        s
        for name, desc, rules in skill_blocks(card, cfg)
        for s in [f"【{name}】", *rules, desc]
        if s
    )


def execute(g, u, parts):
    from .commands import reply

    b = g.cfg["battle"]
    sw = b["switches"]
    check(sw["对战"], "对战维护中")
    cmd, *args = parts
    if cmd == "战斗菜单":
        return reply(battle_menu(), title="战斗菜单")
    arg = " ".join(args)
    p = g.player(u)
    st = stats(g, u)
    teams = p["decks"]
    active = p["current"]
    my = teams.get(active, [])
    cards = g.cards
    owned = {x["c"] for x in g.items(u)}

    def resolve(name):
        from .collection import resolve as lookup

        return lookup(g, u, name)

    cap = b["starLimit"]
    enabled = b["starEnabled"]

    def usage(team):
        n = stars(cards, team)
        ratio = (
            sum(cards.get(c, {}).get("type") == "角色" for c in team)
            * 100
            / max(1, len(team))
        )
        base = f"卡组数量 {len(team)}/{b['maximum']} · 角色比例 {round(ratio, 1):g}%"
        if not enabled:
            return base + f" · 星级合计 {n}（不限）"
        note = (
            f"超出 {n - cap} 点"
            if n > cap
            else f"剩余 {cap - n} 点"
            + (" · 接近上限" if cap > n >= cap * 0.9 else " · 已满" if n == cap else "")
        )
        return base + f"\n星级预算 {n}/{cap} · " + note

    def status(team):
        try:
            check(all(cards[c]["state"] == "发布" for c in team), "卡组含停用卡")
            legal(cards, b, team, owned)
            return "可出战"
        except Rule as e:
            return str(e)

    def check_name(name, adding=True):
        check(name, "请输入卡组名称")
        check(len(name) <= 24, "卡组名称最多 24 字")
        check(name not in teams, f"已有同名卡组「{name}」，请换一个名称")
        check(not adding or len(teams) < b["decks"], f"卡组已满，最多保存 {b['decks']} 套")

    def deck_card(token):
        try:
            return resolve(token)
        except Rule as exc:
            raise Rule(f"「{token[:30]}」无法选用。{exc}") from None

    if cmd == "牌效一览" or (
        cmd == "卡牌效果"
        and ("," in arg or "，" in arg)
        and not any(cards[k]["name"] == arg for k in owned)
    ):
        from .catalog import query

        return query(g, p, owned, cmd, arg)
    if cmd in ("卡牌属性", "卡牌效果"):
        if not arg:
            return reply(
                "发送「卡牌效果 卡名」或「牌效 001」查看技能，多张可用「牌效 001,032」。"
            )
        c = resolve(arg)
        a = cards[c]
        pictures = [(c, a["name"])]
        linked = dict.fromkeys(
            e.get("token") for e in a.get("effects", []) if e["op"] in ("召唤", "变形")
        )
        for key in linked:
            if key in b["tokens"]:
                pictures.append(("token:" + key, "衍生 · " + b["tokens"][key]["name"]))
        return reply(
            (
                "攻击 " + str(a["atk"]) + " · 生命 " + str(a["hp"])
                if a["type"] == "角色"
                else a["type"]
            )
            + "\n"
            + (skill_text(a, g.cfg) or "这张卡暂无特殊效果"),
            pictures,
            "战斗信息",
        )
    if cmd == "创建卡组":
        check_name(arg)
        teams[arg] = []
        p["current"] = arg
        return reply("已创建并切换到 " + arg)
    if cmd == "卡组列表":
        return reply(
            "\n".join(
                f"{k} · {status(v)} · {usage(v)}"
                + (" · 防守" if k == p["defense"] else "")
                for k, v in teams.items()
            )
            or "请先创建卡组"
        )
    if cmd in ["删除卡组", "切换卡组", "设置防守卡组"]:
        arg = arg or active
        check(arg in teams, "卡组不存在")
        if cmd == "删除卡组":
            del teams[arg]
            if p["defense"] == arg:
                p["defense"] = ""
            if active == arg:
                p["current"] = next(iter(teams), "")
        elif cmd == "切换卡组":
            p["current"] = arg
        else:
            legal(cards, b, teams[arg], owned, True)
            p["defense"] = arg
        return reply("已更新卡组")
    if cmd in ("复制卡组", "导入卡组"):
        import re

        check(args, "请输入新名称")
        name = arg if cmd == "复制卡组" else args[0]
        check_name(name)
        proposed = (
            list(my)
            if cmd == "复制卡组"
            else [deck_card(t) for t in re.split(r"[,，\s]+", " ".join(args[1:])) if t]
        )
        legal(cards, b, proposed, owned)
        teams[name] = proposed
        p["current"] = name
        return reply("已创建并切换到 " + name + "\n" + usage(proposed))
    if cmd in ["重命名卡组", "加入卡组", "替换卡牌", "移出卡组", "我的卡组"]:
        check(active in teams, "请先创建卡组")
        if cmd == "重命名卡组":
            check_name(arg, adding=False)
            teams[arg] = teams.pop(active)
            p["current"] = arg
            if p["defense"] == active:
                p["defense"] = arg
            return reply("已改名")
        if cmd != "我的卡组":
            check(args, "请输入卡牌编号")
            import re

            original = my
            my = list(my)
            names = [t for t in re.split(r"[,，\s]+", arg) if t]
            check(names, "请填写卡牌编号")
            if cmd == "替换卡牌":
                check(len(names) == 2, "请输入旧编号和新编号")
                old = deck_card(names.pop(0))
                check(old in my, f"当前卡组没有「{cards[old]['name']}」，请核对旧编号")
                my.remove(old)
            for name in names:
                c = deck_card(name)
                label = f"「{cards[c]['name']}」"
                if cmd in ("加入卡组", "替换卡牌"):
                    check(playable(cards[c]), label+"未发布、已停用或禁止战斗")
                    check(len(my) < b["maximum"], f"无法添加{label}，卡组最多 {b['maximum']} 张")
                    check(not any(cards[x]["name"] == cards[c]["name"] for x in my),
                          f"{label}已在卡组中，群聊卡组同名只能带 1 张")
                    if cards[c]["type"] == "场地":
                        check(
                            sum(cards[x]["type"] == "场地" for x in my) < b["fields"],
                            f"无法添加{label}，场地最多 {b['fields']} 张，请先移除原场地",
                        )
                    my.append(c)
                else:
                    check(c in my, f"当前卡组没有{label}，无需移除")
                    my.remove(c)
            before, after = stars(cards, original), stars(cards, my)
            if enabled and after > cap and after >= before:
                if cmd == "加入卡组":
                    raise Rule(
                        f"已用 {before}/{cap} 点星级预算，本次添加需要 {after - before} 点，超出 {after - cap} 点"
                    )
                budget_check(cards, b, my)
            original[:] = my
        return reply(
            active + " · " + status(my) + "\n" + usage(my),
            [
                (c, p["book"]["codes"][c] + " " + cards[c]["name"])
                for c in my
                if c in owned
            ],
            title="我的卡组",
        )
    if cmd == "战斗统计":
        return reply(
            f"胜 {st['wins']} · 负 {st['losses']} · 平 {st['draws']} · 塔 {st['floor']} 层 · 竞技 {st['elo']} 分"
        )
    if cmd == "对战成就":
        titles = [v[1] for k, v in p["awards"].items() if k.startswith("对战:")]
        titles.extend(
            "未达成 · " + d["name"]
            for key, d in b["achievements"].items()
            if d["enabled"]
            and not d.get("hidden", True)
            and "对战:" + key not in p["awards"]
        )
        return reply("\n".join(titles) or "暂未达成")
    if cmd == "战斗记录":
        return reply("\n".join(st["history"][-10:][::-1]) or "暂无记录")
    if cmd == "战斗详情":
        check(args)
        row = g.seen("战斗:" + args[0])
        check(row and u in row["users"], "无可查看记录")
        j = (
            max(0, int(args[1]) - 1)
            if len(args) > 1 and args[1].isdigit() and len(args[1]) < 6
            else 0
        )
        lines = row["result"]["log"]
        if "场面" in args:
            lines = [
                (
                    "左右"[x["side"]]
                    + "方 "
                    + x["name"]
                    + f" · 攻{x['atk']} 生命{x['hp']}/{x['maximum']} 盾{x['shield']} "
                    + " ".join(x["states"])
                    + ("" if x["alive"] else " · 已离场")
                )
                for x in row["result"]["actors"]
                if x.get("unit")
            ]
            j = int(args[-1]) - 1 if args[-1].isdigit() and len(args[-1]) < 6 else 0
        check(j >= 0, "页码从1开始")
        return reply(
            f"第 {j + 1}/{max(1, (len(lines) + 15) // 16)} 页\n"
            + ("\n".join(lines[j * 16 : (j + 1) * 16]) or "无更多记录")
        )
    if cmd == "关卡列表":
        return reply(
            "\n".join(
                x["name"] + " · " + x.get("desc", "")
                for x in b["stages"].values()
                if g.live(x)
            )
            or "暂无关卡"
        )
    if cmd == "无尽之塔":
        return reply(f"当前第 {st['floor']} 层 · 发送「爬塔」挑战")
    if cmd in ["竞技场", "竞技场匹配", "竞技排行"]:
        check(sw["竞技场"], "竞技暂停")
        season(g)
        if st["day"] != g.day:
            st.update(day=g.day, opponents=[])
        if cmd == "竞技场":
            return reply(
                f"积分 {st['elo']} · 本赛季 {st['games']} 场 · 今日剩余 {max(0, b['daily'] - len(st['opponents']))} 次"
            )
        if cmd == "竞技排行":
            data = [
                (json.loads(r["body"]), r["u"])
                for r in g.q("select * from players where s=?", g.s)
            ]
            return reply(
                "\n".join(
                    f"{v} · {score}"
                    for score, v in sorted(
                        [
                            (q["stats"]["elo"], v)
                            for q, v in data
                            if q.get("stats")
                            and not q.get("private")
                            and not q.get("ban")
                        ],
                        reverse=True,
                    )[:12]
                )
                or "暂无排行"
            )
    if cmd in ["挑战", "接受挑战", "拒绝挑战"]:
        mode = "切磋"
        check(sw[mode], "切磋暂停")
        if cmd == "挑战":
            v = arg.lstrip("@")
            check(v.isdigit() and u != v, "请指定对手")
            deck(g, u)
            key = uid()[:10]
            g.record(
                "邀请:" + key,
                [
                    u,
                    v,
                    (
                        datetime.fromisoformat(g.ts)
                        + timedelta(minutes=g.cfg["minutes"])
                    ).isoformat(),
                ],
            )
            return reply(f"{v} 可发送 接受挑战 {key} 或 拒绝挑战 {key}")
        invite = g.seen("邀请:" + arg)
        check(invite and invite[1] == u and invite[2] > g.ts, "邀请不存在或已过期")
        g.record("邀请:" + arg, False)
        if cmd == "拒绝挑战":
            return reply("已拒绝挑战")
        v = invite[0]
        other = deck(g, v)
    elif cmd == "竞技场匹配":
        mode = "竞技场"
        check(len(st["opponents"]) < b["daily"], "今日次数用尽")
        options = []
        for r in g.q("select u,body from players where s=?", g.s):
            v = r["u"]
            if (
                v == u
                or v in st["opponents"]
                or not g.people.get(v, json.loads(r["body"])).get("defense")
            ):
                continue
            try:
                team = deck(g, v, True, True)
            except Rule:
                continue
            diff = abs(stats(g, v)["elo"] - st["elo"])
            if not b["range"] or diff <= b["range"]:
                options.append((diff, v, team))
        check(options, "暂无匹配，未扣次数")
        _, v, other = min(options)
    elif cmd == "挑战关卡":
        mode = "关卡"
        check(sw[mode], "关卡暂停")
        k, d = next(
            ((k, d) for k, d in b["stages"].items() if d["name"] == arg and g.live(d)),
            ("", None),
        )
        check(d, "关卡未开放")
        check(not d.get("requires") or d["requires"] in st["cleared"], "前置关卡未完成")
        v = ""
        other = d["deck"]
    else:
        mode = "无尽之塔"
        check(sw[mode], "塔暂停")
        v = ""
        other, power = tower(g, u, st["floor"])
    mine = deck(g, u, arena=mode == "竞技场")
    if not v:
        check(all(c in cards and g.available(c) for c in other), "敌方卡组暂不可用")
        legal(cards, b, other, system=True)
    snap = snapshot(
        cards,
        b,
        [mine, other],
        secrets.randbits(52),
        power if mode == "无尽之塔" else d["power"] if mode == "关卡" else 100,
        available={c for c in cards if g.available(c)},
    )
    try:
        result = Battle(snap).play()
    except Rule as exc:
        exc.diagnostic = {
            "snapshot": snap,
            "mode": mode,
            "trace": getattr(exc, "trace", []),
        }
        raise
    win = result["winner"]
    bid = uid()[:12]
    g.record(
        "战斗:" + bid,
        {"users": [u, v], "snapshot": snap, "result": result, "mode": mode},
    )
    if mode == "竞技场":
        defender = stats(g, v)
        st["opponents"].append(v)
        st["games"] += 1
        delta = number(
            b["k"]
            * (
                (0.5 if win == -1 else int(win == 0))
                - 1 / (1 + 10 ** max(-10, min(10, (defender["elo"] - st["elo"]) / 400)))
            )
        )
        st["elo"] += delta
        defender["elo"] -= delta
    if win == 0 and mode == "关卡":
        if k not in st["cleared"]:
            st["cleared"].append(k)
            g.award(u, "关卡:" + k, d["amount"], d["name"])
            if d.get("card"):
                check(g.available(d["card"], "活动"), "奖励配置不可用")
                g.receive(u, d["card"], "关卡")
        elif d.get("repeat"):
            g.credit(u, d["repeat"], "关卡重玩:" + k)
    if win == 0 and mode == "无尽之塔":
        level = st["floor"]
        st["floor"] += 1
        if level in b["tower"]:
            g.award(
                u,
                "塔:" + str(level),
                b["prizes"][b["tower"].index(level)],
                f"塔 {level} 层",
            )
    for i, x in enumerate([u, v]):
        if not x:
            continue
        q = stats(g, x)
        q["draws" if win < 0 else "wins" if win == i else "losses"] += 1
        q["history"].append(
            g.ts
            + " "
            + mode
            + " "
            + bid
            + " "
            + ("平" if win < 0 else "胜" if win == i else "负")
        )
        if win == i:
            achievements(g, x, result, i, mode, snap)
        g.log(x, "战斗", battle=bid, mode=mode, winner=win)
    text = f"{u} 对 {v or (arg if mode == '关卡' else mode)} · {result['rounds']} 回合 · 战斗详情 {bid}\n剩余生命 {result['hp']} · 伤害 {result['damage']} · 治疗 {result['heal']}"

    def summary(x):
        return (
            f"{x['name']} {x['atk']}攻 {x['hp']}/{x['maximum']}血 盾{x['shield']} "
            + " ".join(x["states"])
        )

    for j, player in enumerate(result["players"]):
        units = [
            x for x in result["actors"] if x["side"] == j and x["unit"] and x["alive"]
        ]
        text += (
            "\n"
            + "左右"[j]
            + f"方 {player['hp']}/{player['maximum']}血 盾{player['shield']} "
            + " ".join(player["states"])
            + f" · 存活 {len(units)} · "
            + " / ".join(summary(x) for x in units[:3])
        )
    text += "\n战斗详情 " + bid + " 场面  可查终局全部随从"
    best = max(result["actors"], key=lambda x: x["damage"] + x["heal"], default=None)
    if best:
        text += (
            f"\n最佳表现 {best['name']} · 伤害 {best['damage']} · 治疗 {best['heal']}"
        )
    seen = set(result["played"][1])
    pics = [
        (c, "敌 · " + cards[c]["name"])
        for c in other
        if c in seen or cards[c]["type"] == "场地"
    ]
    pics.extend(
        (c, "我 · " + cards[c]["name"])
        for c in mine
        if c in result["played"][0] or cards[c]["type"] == "场地"
    )
    for side, key in dict.fromkeys(
        (t["side"], t["card"]) for t in result.get("generated", [])
    ):
        pics.append((key, ("敌" if side else "我") + "方生成 · " + cards[key]["name"]))
    tokens = set()
    for actor in result["actors"]:
        key = actor["card"]
        if key in b["tokens"] and key not in tokens:
            pics.append(("token:" + key, "衍生 · " + actor["name"]))
            tokens.add(key)
    return reply(
        text,
        pics,
        mode + " · " + ("平局" if win < 0 else "左方胜" if win == 0 else "右方胜"),
    )
