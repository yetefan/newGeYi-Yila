"""管理员平衡试验。每次从输入和行动重建，仅读写内存。"""
from .manual import Match, Side, Card, TYPES, require
from .manual_effects import number, ACTIONS, STATUS, UNIT_STATUSES

EXAMPLE = """卡名：捕猎之时
卡牌类型：事件
部署费用：2
技能描述：对指定敌方随从造成 2 点伤害。
技能效果：打出时｜随从伤害｜敌方随从｜选择=指定｜数值=2"""

SCENE = {
    "回合": 3, "行动方": 0,
    "双方": [
        {"后线": ["静谧之森", "鸽子信使"], "手牌": ["测试卡", "苦命鸳鸯"], "牌库": ["鸽子信使"],
         "费用": 3, "上限": 3},
        {"后线": ["那破旧的绞型架", {"卡": "附魔蚂蚁", "护盾": 1}], "手牌": ["告解钟声"],
         "牌库": ["附魔蚂蚁"], "费用": 0, "上限": 3, "已激活": [0]}
    ],
    "前线": [], "前线归属": 0,
}
BASIC = {
    "静谧之森": dict(type="场地"),
    "那破旧的绞型架": dict(type="场地"),
    "鸽子信使": dict(type="狙击", cost=2, atk=2, hp=3),
    "附魔蚂蚁": dict(type="常规", cost=1, atk=2, hp=2),
    "告解钟声": dict(type="反制", cost=1, skills=["行动前｜取消行动｜敌方行动｜响应=事件"]),
    "苦命鸳鸯": dict(type="反制", cost=1, text="取消敌方下一张反制。", skills=["行动前｜取消行动｜敌方行动｜响应=反制"]),
}


FIELD = """卡名：静谧之森
卡牌类型：场地
技能描述：相邻友军攻击 +1。主动使一名友军本回合额外攻击一次并获得 2 盾。累计造成 6 点伤害时恢复 3 点场地生命。
技能效果：任务完成｜治疗｜己方玩家｜数值=3｜任务=累计伤害｜阈值=6
技能效果：常驻｜持续光环｜己方随从｜位置=相邻｜数值=1
技能效果：主动｜额外攻击｜己方随从｜选择=指定｜数值=1｜持续=本回合｜费用=2｜每回合上限=1
技能效果：主动｜护盾｜己方随从｜共享目标=前项｜数值=2｜费用=2｜每回合上限=1"""

TACTICS = {
    "回合": 6, "行动方": 0, "前线": [],
    "双方": [
        {"后线": ["跳舞的「水」", {"卡": "测试卡", "生命": 24}, "鸽子信使"],
         "手牌": ["捕猎之时", "回血之喵", "教堂午茶时光"], "牌库": ["鸽子信使", "捕猎之时"],
         "费用": 6, "上限": 6},
        {"后线": ["附魔蚂蚁", "那破旧的绞型架", "圣光龙神"],
         "手牌": ["区", "附魔蚂蚁"], "牌库": ["教堂午茶时光", "附魔蚂蚁"],
         "费用": 0, "上限": 6},
    ],
    "额外卡": [
        """卡名：跳舞的「水」
卡牌类型：角色
基础单位类型：突击
部署费用：2
攻击力：3
生命值：4""",
        """卡名：圣光龙神
卡牌类型：角色
基础单位类型：远程
部署费用：5
攻击力：2
生命值：7""",
        """卡名：回血之喵
卡牌类型：角色
基础单位类型：常规
部署费用：1
攻击力：1
生命值：3
技能描述：登场时为己方场地施加 2 层再生。
技能效果：登场时｜施加状态｜己方玩家｜状态=再生｜数值=2""",
        """卡名：捕猎之时
卡牌类型：事件
部署费用：2
技能描述：对敌方随从造成其攻击力等量伤害，以实际伤害治疗己方场地。
技能效果：打出时｜随从伤害｜敌方随从｜选择=指定｜公式=目标攻击
技能效果：打出时｜治疗｜己方玩家｜依赖=实伤｜公式=前项伤害""",
        """卡名：教堂午茶时光
卡牌类型：事件
部署费用：1
技能描述：本回合一名友军攻击后仍可移动。
技能效果：打出时｜攻击后移动｜己方随从｜选择=指定｜持续=本回合""",
        """卡名：区
卡牌类型：反制
部署费用：1
技能描述：取消下一次敌方场地技能。
技能效果：行动前｜取消行动｜敌方行动｜响应=场地技能""",
    ],
}


def read_card(text):
    data, lines = {}, []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, val = line.replace("：", ":", 1).partition(":")
        key, val = key.strip(), val.strip()
        require(sep and key, "请按 字段：值 填写")
        if not val:
            continue
        if key == "技能效果":
            lines.append(val)
        else:
            require(key not in data, "重复字段 "+key)
            data[key] = val
    kind = data.pop("卡牌类型", "")
    name = data.pop("卡名", "")
    require(name and kind in ("角色", "随从", "事件", "反制", "场地"), "请填写卡名和合法卡牌类型")
    card = dict(name=name, type=kind, text=data.pop("技能描述", ""), skills=lines)
    if "星级" in data:
        card["star"]=number(data.pop("星级"),1,6)
    if "战斗标签" in data:
        card["tags"] = [t.strip() for t in data.pop("战斗标签").replace("，", ",").split(",") if t.strip()]
    if kind != "场地":
        card["cost"] = number(data.pop("部署费用", ""), 0, 10000)
    if kind in ("角色", "随从"):
        card["type"] = data.pop("基础单位类型", "")
        require(card["type"] in TYPES, "请填写基础单位类型")
        front = data.pop("可部署前线", "否")
        require(front in ("是","否"), "可部署前线填是或否")
        if front == "是":
            card["front_deploy"] = True
        guard = data.pop("守护", "否")
        require(guard in ("是", "否"), "守护填是或否")
        card.update(guard=guard == "是", atk=number(data.pop("攻击力", ""), 0, 99),
                    hp=number(data.pop("生命值", ""), 1, 99))
    require(not data, "未知或不适用的字段 "+"、".join(data))
    Card("preview", 0, **card)
    return card


def bounded(n, lo, hi):
    require(type(n) is int and lo <= n <= hi, f"数值需在 {lo}～{hi} 之间")
    return n


def build(scene, text, seed, clock):
    require(not set(scene) - {"回合", "行动方", "双方", "前线", "前线归属", "额外卡"}, "局面包含未知字段")
    definitions = {k: dict(name=k, **v) for k, v in BASIC.items()}
    for extra in scene.get("额外卡", []):
        card = read_card(extra)
        require(card["name"] not in definitions and card["name"] != "测试卡", "额外卡重名")
        definitions[card["name"]] = card
    definitions["测试卡"] = read_card(text)
    g = Match.__new__(Match)
    g.setup(bounded(seed, 0, 2**53-1), clock, definitions)
    for d in definitions.values():
        g.make(0, d)
    g.phase, g.first = "play", 0
    g.active = bounded(scene["行动方"], 0, 1)
    g.turn = bounded(scene["回合"], 1, 1000000)

    def create(seat, item, on_board=False):
        attrs = dict(item) if isinstance(item, dict) else {"卡": item}
        name = attrs.pop("卡")
        require(name in definitions, "未定义的卡 "+name)
        c = g.make(seat, definitions[name])
        if on_board:
            require(c.type in (*TYPES, "场地"), "只有场地和随从能上场")
            g.serial += 1
            c.arrival = g.serial
            c.maximum = bounded(attrs.pop("生命上限", c.maximum), 1, 99)
            c.hp = bounded(attrs.pop("生命", min(c.hp, c.maximum)), 1, c.maximum)
            c.shield = bounded(attrs.pop("护盾", 0), 0, 10000)
            c.reduce = bounded(attrs.pop("减伤", 0), 0, 10000)
            states = attrs.pop("状态", {})
            require(isinstance(states, dict), "状态需要按名称与层数填写")
            for key, n in states.items():
                require(key in STATUS, "未知状态 "+key)
                require(c.type != "场地" or key not in UNIT_STATUSES, "该状态只适用随从 "+key)
                e = dict(op="施加状态", status=key, span=STATUS[key]["turns"])
                g.add_modifier(c, c, e, bounded(n, 1, 99))
            if c.type in TYPES:
                c.atk = bounded(attrs.pop("攻击", c.atk), 0, 99)
                c.used = attrs.pop("行动", "")
                require(c.used in ("", "移动", "攻击", "新登场"), "行动状态无效")
                c.attacks = bounded(attrs.pop("已攻击次数", int(c.used == "攻击")), 0, 51)
                c.moved = c.used == "移动"
                if c.used == "新登场":
                    c.fresh, c.used = True, ""
        else:
            require(c.type != "场地", "场地不能入手或进入牌库")
        require(not attrs, "未知单位状态 "+"、".join(attrs))
        return c

    require(len(scene["双方"]) == 2, "需要两方")
    for seat, data in enumerate(scene["双方"]):
        require(not set(data) - {"后线", "手牌", "牌库", "费用", "上限", "已激活"}, "席位包含未知字段")
        require(len(data["后线"]) <= 5 and len(data["手牌"]) <= 10 and len(data["牌库"]) <= 100, "区域超限")
        rear = [create(seat, v, True) for v in data["后线"]]
        homes = [c for c in rear if c.type == "场地"]
        require(len(homes) == 1, "后线必须有一个场地")
        p = Side([create(seat, v) for v in reversed(data["牌库"])], homes[0], rear,
                 hand=[create(seat, v) for v in data["手牌"]], ready=True,
                 mana=bounded(data["费用"], 0, 12), cap=bounded(data["上限"], 0, 12))
        for index in data.get("已激活", []):
            c = p.hand[bounded(index, 0, len(p.hand)-1)]
            require(c.type == "反制" and c.id not in p.armed, "预激活位置无效")
            p.armed[c.id] = c.cost
        g.sides.append(p)
    owner = bounded(scene.get("前线归属", 0), 0, 1)
    require(len(scene["前线"]) <= 5, "前线已满")
    g.front = [create(owner, v, True) for v in scene["前线"]]
    require(all(c.type in TYPES for c in g.front), "场地不能进入前线")
    g.refresh()
    return g


def choices(g):
    if g.result:
        return []
    p = g.sides[g.active]
    opts = g.options()
    actions = []
    for c in p.hand+p.rear+g.front:
        if c.id not in opts:
            continue
        where = "手牌" if c in p.hand else "后线" if c in p.rear else "前线"
        for op, value in opts[c.id].items():
            if op=="frontDeploy" and value:
                for j in range(len(g.front)+1):
                    actions.append((f"手牌 · {c.name} 部署至前线 → 第 {j+1} 位",dict(source=c.id,op="deploy",front=True,index=j)))
                continue
            if op == "targets" or not value:
                continue
            zone = p.hand if c in p.hand else p.rear if c in p.rear else g.front
            where += str(zone.index(c)+1) if sum(x.name == c.name for x in zone) > 1 else ""
            label = f"{where} · {c.name} " + {**ACTIONS, "arm": "激活", "refund": "撤销"}[op]
            command = dict(source=c.id, op=op)
            if op in ("deploy", "move"):
                for j in range(len(p.rear if op == "deploy" else g.front)+1):
                    actions.append((label+f" → 第 {j+1} 位", dict(command, index=j)))
            elif op == "attack" or opts[c.id].get("targets"):
                ids = opts[c.id].get("targets", value)
                for t in g.board():
                    if t.id in ids:
                        zone = g.front if t in g.front else g.sides[t.owner].rear
                        suffix = ""
                        if sum(x.name == t.name for x in g.board() if x.id in ids) > 1:
                            suffix = f"（席位{t.owner} {'前线' if zone is g.front else '后线'}{zone.index(t)+1}）"
                        actions.append((label+" → "+t.name+suffix, dict(command, target=t.id)))
            else:
                actions.append((label, command))
    return actions + [("结束回合", dict(op="end"))]


def trial(d):
    if "scene" not in d:
        return dict(text=EXAMPLE, scene=SCENE, names=list(BASIC),
                    tactics=dict(text=FIELD, scene=TACTICS))
    now = 0
    g = build(d["scene"], d["text"], d["seed"], lambda: now)
    require(len(d["steps"]) <= 60, "单次试验最多 60 步")
    for i, index in enumerate(d["steps"]):
        actions = choices(g)
        command = actions[bounded(index, 0, len(actions)-1)][1]
        g.submit(g.active, dict(command, version=g.view(g.active)["version"], request=str(i)))
        while g.phase in ("animation", "reveal"):
            now = g.wake
            g.tick()
    preview = g.make(0, g.catalog["测试卡"])
    return dict(view=g.view(g.active), options=[k for k, _ in choices(g)], parsed=preview.effects,
                name=preview.name, kind=preview.type)
