"""V2 data contracts shared by the engine, plain text importer and editor."""

import operator
import re
from functools import lru_cache

from .core import check

OPS = [
    "生成卡牌",
    "伤害转移",
    "施加状态",
    "移除状态",
    "净化",
    "状态消耗",
    "状态增加",
    "状态引爆",
    "状态扩散",
    "状态转移",
    "状态复制",
    "状态夺取",
    "状态延长",
    "状态缩短",
    "状态刷新",
    "状态转换",
    "状态免疫",
    "状态检测",
    "状态计数",
    "攻击策略",
    "策略光环",
    "强制攻击",
]
EVENTS = [
    "转移成功",
    "生成成功",
    "随从受伤",
    "随从失血",
    "玩家失血",
    "随从治疗",
    "玩家治疗",
    "目标确定",
    "普攻命中",
    "受到攻击",
    "成功消灭",
    "支付成功",
    "支付失败",
    "获得状态",
    "失去状态",
    "层数变化",
    "状态触发",
    "状态到期",
    "状态净化",
    "状态驱散",
    "技能被反制",
    "随从被夺取",
    "效果成功",
]
PLANS = [
    "默认攻击",
    "直接攻击",
    "最早登场",
    "最晚登场",
    "攻击最高",
    "攻击最低",
    "生命最高",
    "生命最低",
    "稀有度最高",
    "稀有度最低",
    "随机随从",
    "随机敌方目标",
    "指定标签",
    "指定状态",
    "指定单位",
    "混乱",
    "攻击己方玩家",
    "随机友军",
    "停止攻击",
]
COSTS = [
    "自身生命",
    "玩家生命",
    "攻击力",
    "生命上限",
    "护盾",
    "玩家护盾",
    "牺牲自身",
    "牺牲其他",
    "状态层数",
    "玩家状态",
]
PROPS = [
    "攻击",
    "基础攻击",
    "生命",
    "最大生命",
    "生命百分比",
    "已损生命",
    "护盾",
    "层数",
]
STATS = ["死亡", "召唤", "抽牌", "伤害", "治疗"]
BASES = ["自身", "目标", "前项目标", "祭品", "己方玩家", "敌方玩家", "事件对象"]
VALUES = (
    [
        "回合",
        "事件数值",
        "支付量",
        "本次层数",
        "前项数值",
        "前项生成",
        "前项转移",
        "待转移伤害",
        "前项人数",
        "前项成功",
        "前项伤害",
        "前项失血",
        "前项治疗",
        "前项护盾",
        "前项消耗护盾",
        "前项属性",
        "前项抽牌",
        "前项召唤",
        "前项消灭",
        "前项丢弃",
        "前项牺牲",
        "前项层数",
        "前项消耗层数",
        "前项免疫",
        "前项反制",
        "前项无目标",
    ]
    + [a + b for a in BASES for b in PROPS]
    + [
        a + b
        for a in ["己方", "敌方", "双方"]
        for b in ["随从数", "符合数", "标签数", "状态数", "剩余牌"]
    ]
    + [
        a + "累计" + b
        for a in ["己方", "敌方", "双方", "自身", "本技能"]
        for b in STATS
    ]
)
CHOICES = {
    "依赖": "成功 失败 实伤 消灭 丢弃 牺牲 施加状态 被免疫 被反制 无目标 支付成功 支付失败",
    "共享目标": "前项 锁定 成功目标 失败目标 攻击对象 攻击来源",
    "失效": "跳过 重选 终止",
    "失败": "继续 终止",
    "支付失败": "终止 失败分支 部分支付 取消攻击",
    "致死": "是 否",
    "计算": "一次 持续",
    "取整": "四舍五入 向上 向下",
    "策略": " ".join(PLANS),
    "回退": "默认攻击 直接攻击 停止攻击",
    "类别": "正面 负面 中立 全部",
    "去向": "自身 己方玩家 敌方玩家 其他己方随从 己方随从 敌方随从 双方随从 锁定 前项",
    "引爆效果": "伤害 治疗 护盾 攻击变化",
    "延迟": "回合开始 回合结束 行动后 攻击后 状态到期 效果成功",
    "来源死亡": "继续 取消",
    "控制变化": "跟随 取消 原阵营",
    "锁定延迟": "是 否",
    "事件方": "自身 己方 敌方 双方 己方玩家 敌方玩家",
    "生命对象": "自身 己方随从 敌方随从 双方随从 己方玩家 敌方玩家",
    "生命属性": "生命 最大生命 生命百分比 已损生命",
    "比较": "<= >= < > == !=",
    "代价选择": "最早 最晚 攻击最高 攻击最低 生命最高 生命最低 随机",
}
FIELDS = {k: v.split() for k, v in CHOICES.items()}
FIELDS.update(
    {
        k: [0, n]
        for k, n in {
            "每回合上限": 1000,
            "技能概率": 100,
            "技能上限": 1000,
            "技能回合上限": 1000,
            "每隔事件": 1000,
            "等待": 1000,
            "优先级": 10000,
            "清除数量": 100,
            "数量阈值": 1000,
            "生命阈值": 10000,
            "状态阈值": 10000,
            "引用项": 64,
        }.items()
    }
)
FIELDS.update({k: [-10000, 10000] for k in ("上限", "下限")})
FIELDS.update(
    {
        k: "状态"
        for k in ["状态", "转为", "事件状态", "策略状态", "计数状态", "目标状态"]
    }
)
GROWTH = {"失败概率增量", "最大概率", "成功后重置"}
FIELDS.update(
    失败概率增量=[0, 100],
    最大概率=[0, 100],
    成功后重置=["是", "否"],
    仅自身存活=["是", "否"],
)
FIELDS.update(左标签="标签", 右标签="标签", 数量关系=["大于", "小于", "等于"])
FIELDS.update({k: "标签" for k in ["策略标签", "计数标签", "祭品标签"]})
FIELDS.update({k: "文本" for k in ["指定单位", "事件技能", "公式", "条件", "代价"]})
TRAITS = [
    "攻击变化",
    "生命变化",
    "减伤",
    "易伤",
    "破甲",
    "禁疗",
    "禁攻",
    "沉默",
    "额外攻击",
    "免疫伤害",
    "免疫消灭",
    "生命窃取",
    "潜行",
    "守护",
    "嘲讽",
    "标记",
    "庇护",
    "不屈",
    "穿透",
]
TIMES = [
    "获得",
    "回合开始",
    "回合结束",
    "攻击后",
    "受击后",
    "受伤后",
    "达标",
    "消失",
    "到期",
]
ACTIONS = [
    "伤害",
    "治疗",
    "护盾",
    "攻击变化",
    "生命变化",
    "反击",
    "施加状态",
    "消耗状态",
]


def status(name, kind="负面", turns=2, mods=None, tick=None, **kw):
    d = {
        "name": name,
        "kind": kind,
        "enabled": True,
        "icon": "",
        "desc": name,
        "scope": "通用",
        "initial": 1,
        "cap": 99,
        "turns": turns,
        "stack": "增加",
        "refresh": "刷新",
        "decay": "无",
        "loss": 1,
        "percent": False,
        "bound": False,
        "dispel": True,
        "clean": True,
        "copy": True,
        "move": True,
        "burst": True,
        "immune": True,
        "mods": mods or {},
        "hooks": [],
        "plan": "",
        "priority": 60,
        "chance": 100,
        "uses": 0,
        "threshold": 1,
        "block": "",
        "protect": "",
        "pierce": "敌方玩家",
    }
    if tick:
        when, op, n, *to = tick
        d["hooks"].append(
            {"when": when, "op": op, "n": n, "to": to[0] if to else "持有者"}
        )
    return dict(d, **kw)


def presets():
    rows = [
        status("中毒", turns=3, tick=("回合结束", "伤害", 1)),
        status("燃烧", turns=3, tick=("回合结束", "伤害", 2), decay="回合结束"),
        status("流血", tick=("攻击后", "伤害", 1)),
        status("冻结", turns=1, mods={"禁攻": 1}),
        status("眩晕", turns=1, mods={"禁攻": 1, "沉默": 1}),
        status("虚弱", mods={"攻击变化": -1}),
        status("易伤", mods={"易伤": 1}),
        status("禁疗", mods={"禁疗": 1}),
        status("破甲", mods={"破甲": 1}),
        status("恐惧", plan="随机随从"),
        status("混乱", plan="混乱", chance=50),
        status("诅咒", tick=("到期", "伤害", 3)),
        status("石化", mods={"禁攻": 1, "沉默": 1, "减伤": 2}),
        status("标记", mods={"标记": 1}),
        status("沉默", mods={"沉默": 1}),
        status("腐蚀", tick=("回合结束", "攻击变化", -1)),
        status("再生", "正面", tick=("回合结束", "治疗", 1)),
        *[
            status(k, "正面", mods={v: 1})
            for k, v in zip(
                [
                    "强壮",
                    "坚韧",
                    "重甲",
                    "狂暴",
                    "吸血",
                    "潜行",
                    "守护",
                    "庇护",
                    "穿透",
                ],
                [
                    "攻击变化",
                    "生命变化",
                    "减伤",
                    "额外攻击",
                    "生命窃取",
                    "潜行",
                    "守护",
                    "庇护",
                    "穿透",
                ],
            )
        ],
        status("神盾", "正面", mods={"免疫伤害": 1}, decay="生效后"),
        status("不屈", "正面", mods={"不屈": 1}, decay="生效后"),
        status("反伤", "正面", tick=("受伤后", "伤害", 1, "事件来源")),
        status("反击", "正面", tick=("受击后", "反击", 1, "事件来源")),
        status("嘲讽", "中立", mods={"嘲讽": 1}),
    ]
    return {f"v2_{i:02d}": dict(d, id=f"v2_{i:02d}") for i, d in enumerate(rows, 1)}


ROUTE = {
    "转移目标": [
        "己方玩家",
        "敌方玩家",
        "自身",
        "己方随从",
        "其他己方随从",
        "敌方随从",
        "双方随从",
    ],
    "承接选择": [
        "最早",
        "最晚",
        "随机",
        "攻击最高",
        "攻击最低",
        "生命最高",
        "生命最低",
        "稀有度最高",
        "稀有度最低",
    ],
    "承接卡名": "文本",
    "承接标签": "标签",
    "来源方": ["任意", "己方", "敌方", "自身"],
    "来源类型": ["角色", "事件", "场地"],
    "来源标签": "标签",
    "来源卡名": "文本",
    "来源技能": "文本",
    "来源系列": "系列",
    "来源状态": "状态",
    "伤害类型": [
        "任意",
        "普通攻击",
        "强制攻击",
        "技能",
        "状态",
        "反伤",
        "反击",
        "穿透",
        "普通自伤",
        "其他",
    ],
    "转移方式": ["全部", "固定", "百分比", "动态"],
    "转移回合上限": [0, 1000],
    "转移总上限": [0, 1000],
    "转移概率": [0, 100],
    "优先级": [0, 10000],
}
FIELDS.update(ROUTE, 生成方式=["随机", "指定"], 允许重复=["是", "否"])


def upgrade(b):
    if "statuses" not in b:
        b.update(statuses=presets(), rounds=20, engineVersion=3)
    b.setdefault("starEnabled", True)
    b.setdefault("starLimit", 48)
    b["engineVersion"] = max(b.get("engineVersion", 3), 4)
    return b


def schema():
    return {
        "fields": FIELDS,
        "route": list(ROUTE),
        "ops": OPS,
        "events": EVENTS,
        "plans": PLANS,
        "costs": COSTS,
        "values": VALUES,
        "traits": TRAITS,
        "times": TIMES,
        "actions": ACTIONS,
        "blank": status(""),
    }


CMP = {
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
    "==": operator.eq,
    "!=": operator.ne,
}


@lru_cache(maxsize=1024)
def formula(s):
    parts = re.split(r"\s*(加|减|乘|除|取小|取大)\s*", s.strip())
    check(len(parts) <= 31, "公式最多16项")
    for token in parts[::2]:
        check(
            token in VALUES or re.fullmatch(r"-?\d{1,5}(?:\.\d{1,4})?%?", token),
            "公式数值来源无效：" + token,
        )
    return parts


@lru_cache(maxsize=1024)
def conditions(s):
    groups = []
    for group in s.split("或"):
        row = []
        for part in group.split("且"):
            m = re.fullmatch(r"\s*(非)?(.+?)(<=|>=|==|!=|<|>)(.+)", part)
            check(m, "条件需要比较符，例如 自身生命<=3")
            neg, left, op, right = m.groups()
            row.append((bool(neg), formula(left), op, formula(right)))
        groups.append(row)
    check(sum(map(len, groups)) <= 12, "最多12项条件")
    return groups


@lru_cache(maxsize=1024)
def costs(s):
    out = []
    for p in s.split("+"):
        k, _, n = p.strip().partition(":")
        check(
            k in COSTS
            and (n == "全部" or (n.isdigit() and len(n) <= 5 and int(n) > 0)),
            "代价请写 自身生命:1+牺牲其他:1",
        )
        check(k != "牺牲自身" or n == "1", "牺牲自身数量必须为1")
        check(k not in dict(out), "同种代价请合并")
        out.append((k, n if n == "全部" else int(n)))
    return out


def validate(b):
    names = set()
    for key, d in b["statuses"].items():
        name = d["name"].strip()
        check(
            name and name not in names and key == d["id"],
            "状态名称为空、重复或编号不符：" + name,
        )
        names.add(name)
        if d.get("redirect"):
            rv = d["redirect"]
            check(set(rv) <= set(ROUTE) | {"公式"}, "状态转移配置无效")
            validate_effect(
                {
                    "op": "伤害转移",
                    "target": "己方玩家",
                    "duration": "整场",
                    "value": d.get("redirectValue", 0),
                    "v": rv,
                },
                b,
                "角色",
            )
        for k, options in {
            "kind": "正面 负面 中立",
            "scope": "通用 随从 玩家",
            "stack": "增加 覆盖 较高 独立",
            "refresh": "刷新 延长 保持",
            "decay": "无 回合开始 回合结束 攻击后 受击后 生效后",
            "pierce": "敌方玩家 下一随从",
        }.items():
            check(d[k] in options.split(), name + " · " + k + " 配置无效")
        for k in [
            "initial",
            "cap",
            "turns",
            "loss",
            "chance",
            "priority",
            "uses",
            "threshold",
        ]:
            check(
                type(d[k]) is int and 0 <= d[k] <= 10000,
                name + " · " + k + " 需为0–10000整数",
            )
        check(
            1 <= d["initial"] <= d["cap"]
            and d["chance"] <= 100
            and (not d["plan"] or d["plan"] in PLANS),
            name + " · 检查初始层数、上限和策略概率",
        )
        for k, n in d["mods"].items():
            check(
                k in TRAITS and type(n) is int and abs(n) <= 10000,
                name + " · 状态属性无效 " + k,
            )
        check(len(d["hooks"]) <= 16, name + " · 最多16条状态效果")
        for h in d["hooks"]:
            check(
                h["when"] in TIMES
                and h["op"] in ACTIONS
                and type(h["n"]) is int
                and abs(h["n"]) <= 10000
                and h["to"] in ["持有者", "事件来源", "施加者", "己方玩家", "敌方玩家"],
                name + " · 状态触发配置错误",
            )
            if h["op"] in ("施加状态", "消耗状态"):
                check(h.get("state") in b["statuses"], name + " · 请选择联动状态")
        for k in ("protect", "策略状态"):
            if d.get(k):
                check(d[k] in b["statuses"], name + " · 引用状态不存在")
        if d.get("策略标签"):
            check(d["策略标签"] in b["tags"], name + " · 策略标签不存在")
        plancheck(d, d["plan"], name)


def plancheck(v, p, label):
    k = {"指定状态": "策略状态", "指定标签": "策略标签", "指定单位": "指定单位"}.get(p)
    if k:
        check(v.get(k), label + " · 请填写" + k)


PASSIVES = {"外卡免疫", "汇总攻击", "相邻光环", "共同分摊", "冻结攻变"}
FIELDS.update(同名相邻改为=[-100, 100], 锁定数值=["是", "否"])


def validate_effect(e, b, kind):
    v = e.get("v", {})
    op = e["op"]
    check((op in PASSIVES) == (e["when"] == "常驻"), "常驻只能搭配常驻组件")
    if op in PASSIVES:
        field = op == "冻结攻变"
        check(
            kind == ("场地" if field else "角色")
            and e["target"] == ("双方随从" if field else "自身"),
            "冻结攻变选场地与双方随从，其他常驻选角色自身",
        )
        check(
            e["chance"] == 100
            and not e.get("round")
            and not e.get("presence")
            and e["duration"] == "立即"
            and not set(v) - {"同名相邻改为"},
            "常驻不设概率、条件、延迟或持续时间",
        )
    if op in ("冻结攻变", "星级召唤"):
        check(
            type(e["value"]) is int and 1 <= e["value"] <= 50,
            "回合数或星级预算须为1～50",
        )
    if op in ("空白出牌", "无法行动", "跳过回合", "星级召唤"):
        check(e["target"].endswith("玩家"), op + "请选择玩家")
    if op == "空白出牌":
        check(kind == "角色", "空白出牌仅用于角色")
    if "同名相邻改为" in v:
        check(op == "相邻光环", "同名相邻改为仅用于相邻光环")
    if v.get("锁定数值") == "是":
        check(
            v.get("公式")
            and (v.get("延迟") or e["duration"] == "下一回合")
            and v.get("计算") != "持续"
            and e["target"] in ("己方玩家", "敌方玩家", "自身"),
            "锁定数值需延迟公式，目标选自身或单方玩家，不能持续计算",
        )
    if {"左标签", "右标签", "数量关系"}.intersection(v):
        check(
            e["when"] == "打出时"
            and v.get("左标签")
            and v.get("右标签")
            and v["左标签"] != v["右标签"]
            and v.get("数量关系"),
            "标签比较仅用于打出时，请选择两个不同的标签和数量关系",
        )
    check(
        op == "生成卡牌"
        or (op == "星级召唤" and "生成方式" not in v)
        or not {"生成方式", "允许重复"}.intersection(v),
        "生成方式仅用于生成卡牌，允许重复也可用于星级召唤",
    )
    check(
        op == "伤害转移" or not (set(ROUTE) - {"优先级"}).intersection(v),
        "转移参数仅用于伤害转移",
    )
    if "anyTags" in e:
        tags = e["anyTags"]
        check(
            op == "生成卡牌"
            and isinstance(tags, list)
            and all(isinstance(k, str) and k in b["tags"] for k in tags),
            "任选标签仅用于生成卡牌，请检查标签",
        )
    if op == "生成卡牌":
        check(
            e["target"].endswith("玩家") and e.get("type", "") in ("", "角色", "事件"),
            "生成请选择玩家，场地仅开局激活",
        )
        check(
            v.get("公式") or type(e["value"]) is int and 1 <= e["value"] <= 50,
            "生成数量须为1～50",
        )
        check(
            v.get("生成方式") != "指定" or e.get("name", "").strip(),
            "指定生成请填目标卡名",
        )
        check(e["duration"] in ("立即", "下一回合"), "生成不支持持续")
    if op == "伤害转移":
        mode = v.get("转移方式", "全部")
        check(v.get("转移目标"), "请选择转移目标")
        check(v["转移目标"] != "自身" or kind == "角色", "仅角色可承接到自身")
        check(e["duration"] != "立即", "转移需要持续时间")
        check(e["duration"] != "来源存活" or kind == "角色", "来源存活仅限角色")
        check(
            v["转移目标"] not in ("己方玩家", "敌方玩家", "自身")
            or not any(k in v for k in ("承接选择", "承接标签", "承接卡名")),
            "承接筛选只能用于随从组",
        )
        check(bool(v.get("公式")) == (mode == "动态"), "动态转移与公式须一起设置")
        if mode in ("固定", "百分比"):
            check(
                type(e["value"]) is int
                and 1 <= e["value"] <= (100 if mode == "百分比" else 10000),
                "转移值无效",
            )
    for k, x in v.items():
        t = FIELDS.get(k)
        check(t, "未知高级参数 " + k)
        if t == "状态":
            check(x in b["statuses"], k + "引用状态不存在")
        elif t == "标签":
            check(x in b["tags"], k + "引用标签不存在")
        elif t in ("文本", "系列"):
            check(isinstance(x, str) and 0 < len(x) <= 400, k + " 应为1–400字")
        elif type(t[0]) is int:
            check(type(x) is int and t[0] <= x <= t[1], f"{k} 请填 {t[0]} 至 {t[1]}")
        else:
            check(x in t, k + " 选项无效")
    if "公式" in v:
        check(
            op
            in [
                "生成卡牌",
                "伤害转移",
                "随从伤害",
                "玩家伤害",
                "百分比伤害",
                "护盾",
                "攻击变化",
                "生命变化",
                "治疗",
                "减伤",
                "抽牌",
                "检索",
                "召唤",
                "复活",
                "回收",
                "条件强化",
                "额外攻击",
                "持续光环",
                "施加状态",
                "移除状态",
                "状态增加",
                "状态消耗",
                "状态引爆",
                "状态复制",
                "状态转移",
                "状态扩散",
                "状态转换",
                "状态夺取",
                "状态延长",
                "状态缩短",
            ],
            "该组件不接受数值公式",
        )
        formula(v["公式"])
    if "条件" in v:
        conditions(v["条件"])
    if "代价" in v:
        for k, n in costs(v["代价"]):
            if k in ["状态层数", "玩家状态"]:
                check(v.get("状态") or v.get("计数状态"), "状态代价需选择计数状态")
            if kind != "角色":
                check(
                    k in ["玩家生命", "玩家护盾", "玩家状态", "牺牲其他"],
                    "非角色不能支付随从自身属性",
                )
    check(v.get("下限", -10000) <= v.get("上限", 10000), "下限不能大于上限")
    if v.get("计算") == "持续":
        check(
            op in ("攻击变化", "持续光环", "减伤") and v.get("公式"),
            "持续计算需选择攻击变化、持续光环或减伤，并填写公式",
        )
    if op in ("施加状态", "状态增加", "状态转换", "状态延长", "状态缩短", "状态刷新"):
        check(v.get("状态"), op + " 请选择状态")
    if op == "状态转换":
        check(v.get("转为") and v["转为"] != v["状态"], "请选择不同的转换状态")
    if op == "强制攻击":
        plancheck(v, v.get("策略"), op)
    if op in ("策略光环", "攻击策略"):
        check(v.get("策略"), "请选择攻击策略")
        plancheck(v, v["策略"], op)
    if op in ("策略光环", "攻击策略", "强制攻击"):
        check(not e["target"].endswith("玩家"), op + " 须选择随从")
    if v.get("延迟") == "状态到期":
        check(v.get("事件状态") or v.get("状态"), "状态到期延迟需指定事件状态")
    if v.get("等待"):
        check(v.get("延迟"), "等待次数需选择延迟类型")
    if op == "策略光环":
        check(e["target"] != "触发随从", "策略光环请指定持续受影响的随从范围")
    if v.get("事件方"):
        check(e["when"] in EVENTS, "事件方仅适用于战斗事件")
    if v.get("共享目标") == "攻击对象":
        check(
            e["when"] in ("目标确定", "普攻命中"),
            "攻击对象只能在目标确定或普攻命中时使用",
        )
    if v.get("共享目标") == "攻击来源":
        check(
            e["when"] in ("随从受伤", "受到攻击"),
            "攻击来源只能在随从受伤或受到攻击时使用",
        )
    if v.get("策略"):
        check(
            op in ("攻击策略", "策略光环", "强制攻击"),
            "策略只用于攻击策略、策略光环和强制攻击",
        )
    if v.get("转为"):
        check(op == "状态转换", "转为只用于状态转换")
    if v.get("引爆效果"):
        check(op == "状态引爆", "引爆效果只用于状态引爆")
    if v.get("去向"):
        check(
            op in ("状态转移", "状态夺取", "状态复制", "状态扩散"),
            "当前状态操作不需要去向",
        )
    if op == "施加状态":
        check(e["duration"] != "指定次数", "施加状态的次数请在状态管理设置")
        scope = b["statuses"][v["状态"]]["scope"]
        check(
            scope == "通用" or (scope == "玩家") == e["target"].endswith("玩家"),
            "状态适用对象与目标不符",
        )


def describe(e, b):
    v = e.get("v", {})

    def show(k, x):
        if FIELDS.get(k) in ("状态", "标签"):
            return (
                b["statuses" if FIELDS[k] == "状态" else "tags"]
                .get(x, {})
                .get("name", "?")
            )
        return str(x)

    return " · ".join(k + " " + show(k, x) for k, x in v.items())
