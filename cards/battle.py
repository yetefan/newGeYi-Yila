"""Seeded automatic deck combat. Only reads the supplied immutable snapshot."""

import math
import random
from collections import Counter, deque

from . import v2
from .combat import Modern
from .core import check

EFFECTS = [
    "玩家伤害",
    "随从伤害",
    "百分比伤害",
    "治疗",
    "护盾",
    "减伤",
    "消灭",
    "丢弃",
    "攻击变化",
    "生命变化",
    "抽牌",
    "检索",
    "召唤",
    "复制随从",
    "复活",
    "禁攻",
    "沉默",
    "免疫伤害",
    "免疫消灭",
    "夺取随从",
    "免疫",  # 旧卡同时阻挡两种效果
    "反制",
    "驱散",
    "变形",
    "牺牲",
    "回收",
    "复制牌效",
    "条件强化",
    "生命窃取",
    "额外攻击",
    "触发登场",
    "触发死亡",
    "持续光环",
]
TRIGGERS = [
    "战斗开始",
    "回合开始",
    "回合结束",
    "打出时",
    "打出卡牌时",
    "登场时",
    "死亡时",
    "友方登场",
    "每回合首次友方登场",
    "敌方登场",
    "每回合首次敌方登场",
    "友方死亡",
    "敌方死亡",
    "攻击前",
    "攻击后",
    "生命条件",
]
TARGETS = [
    "己方玩家",
    "敌方玩家",
    "双方玩家",
    "己方随从",
    "其他己方随从",
    "敌方随从",
    "双方随从",
    "自身",
    "触发随从",
]
ORDERS = [
    "全部",
    "随机",
    "攻击最高",
    "攻击最低",
    "生命最高",
    "生命最低",
    "稀有度最高",
    "稀有度最低",
    "最早",
    "最晚",
]
DURATIONS = ["立即", "本回合", "下一回合", "指定回合数", "整场", "来源存活", "指定次数"]


EFFECTS.extend(sorted(v2.PASSIVES))
EFFECTS.extend(["星级召唤", "空白出牌", "无法行动", "跳过回合"])
TRIGGERS.append("常驻")
EFFECTS.extend(v2.OPS)
TRIGGERS.extend(v2.EVENTS)


def rules():
    return {
        "hp": 30,
        "rounds": 20,
        "engineVersion": 4,
        "starEnabled": True,
        "starLimit": 48,
        "statuses": v2.presets(),
        "opening": 6,
        "draw": 3,
        "decks": 5,
        "minimum": 10,
        "maximum": 24,
        "characters": 50,
        "fields": 1,
        "budget": [5, 6, 7, 8, 9, 10],
        "steps": 2000,
        "units": 100,
        "tags": {},
        "tokens": {},
        "stages": {},
        "achievements": {},
        "floorTeams": {},
        "switches": dict.fromkeys(["对战", "切磋", "竞技场", "关卡", "无尽之塔"], True),
        "daily": 5,
        "elo": 1000,
        "k": 32,
        "days": 30,
        "qualify": 10,
        "reset": 50,
        "range": 0,
        "rewards": [3, 5, 8, 12, 16, 20, 30],
        "limits": [1000, 1200, 1400, 1600, 1800, 2000],
        "floors": [10, 25, 50, 75, 100, 156],
        "power": [50, 80, 100, 120, 150, 180, 250],
        "growth": 2,
        "tower": [5, 10, 20, 30, 50, 75, 100, 156],
        "prizes": [1, 3, 5, 5, 10, 10, 20, 30],
        "towerSize": 10,
    }


def starter(cards, buckets, chosen):
    names = {cards[c]["name"] for c in chosen}
    remaining = 9 - len(chosen)
    kinds = Counter(cards[c]["type"] for c in chosen)
    available = {
        k: {cards[c]["name"] for b in buckets for c in b if cards[c]["type"] == k}
        - names
        for k in ("角色", "场地", "事件")
    }

    def ok(c):
        a = cards[c]
        name = a["name"]
        field = kinds["场地"] + int(a["type"] == "场地")
        if name in names or field > 1:
            return False
        need = 5 - kinds["角色"] - int(a["type"] == "角色")
        heroes = available["角色"] - {name}
        plain = heroes | (available["事件"] - {name})
        return (
            need <= min(remaining, len(heroes))
            and len(plain) + min(1 - field, len(available["场地"] - plain - {name}))
            >= remaining
        )

    result = [[c for c in b if ok(c)] for b in buckets]
    check(
        any(result),
        "新手池无法组成十张不同卡、至少五角色且最多一场地的卡组，未扣次数。",
    )
    return result


def validate_card(a, b):
    if a["type"] == "角色":
        check(
            isinstance(a.get("hp"), int) and isinstance(a.get("atk"), int),
            "随从属性请使用整数",
        )
        check(
            0 <= a.get("atk", -1) <= 999 and 1 <= a.get("hp", 0) <= 999,
            "请填写随从攻击和生命",
        )
    check(all(k in b["tags"] for k in a.get("tags", [])), "标签不存在")
    check(len(a.get("effects", [])) <= 64, "牌效过多")
    for e in a.get("effects", []):
        v2.validate_effect(e, b, a["type"])
        op = e["op"]
        target = e["target"]
        if e.get("presence"):
            check(e["presence"] in ("己方", "敌方", "双方"), "请选择检查哪一方的战场")
            check(
                isinstance(e.get("presenceName"), str) and e["presenceName"].strip(),
                "请填写判定条件中的随从名称",
            )
        check(
            op in EFFECTS
            and e["when"] in TRIGGERS
            and target in TARGETS
            and e["order"] in ORDERS
            and e["duration"] in DURATIONS,
            "未知牌效参数",
        )
        check(
            0 <= e["chance"] <= 100
            and 0 <= e["limit"] <= 1000
            and 1 <= e["count"] <= 100
            and abs(e["value"]) <= 10000
            and 1 <= e["span"] <= 1000,
            "数值超出安全范围",
        )
        check(
            all(isinstance(e[k], int) for k in ("span", "limit", "count")),
            "次数与目标数请填整数",
        )
        if op in ["召唤", "复活", "抽牌", "检索", "额外攻击", "回收"] and not e.get(
            "v", {}
        ).get("公式"):
            check(0 < e["value"] <= 50, "数量需在 1 至 50 之间")
        if op == "夺取随从":
            check(
                target == "敌方随从"
                or (target == "触发随从" and e["when"].endswith("敌方登场")),
                "只能夺取敌方随从",
            )
        if op == "免疫消灭":
            check(not target.endswith("玩家"), "免疫消灭仅适用于随从")
        if op == "持续光环":
            check(
                target in ["己方随从", "其他己方随从", "敌方随从", "双方随从", "自身"],
                "光环必须选择随从范围",
            )
        if e["when"] == "战斗开始":
            check(a["type"] == "场地", "开局仅场地生效，请使用登场或打出时")
        if op in ["召唤", "变形"]:
            check(e.get("token") in b["tokens"], "请选择衍生随从")
        check(
            0 <= e.get("star", 0) <= 6 and isinstance(e.get("star", 0), int),
            "请选择有效的筛选星级",
        )
        if e.get("triggerTag"):
            check(
                e["when"].endswith(("友方登场", "敌方登场"))
                and e["triggerTag"] in b["tags"],
                "请选择有效的登场随从标签",
            )
        if e.get("tag"):
            check(e["tag"] in b["tags"], "牌效使用了已移除标签")
        if op in ["玩家伤害", "反制", "抽牌", "检索", "复活", "召唤", "回收"]:
            check(target.endswith("玩家"), op + "须选择玩家")
        if op in [
            "随从伤害",
            "消灭",
            "丢弃",
            "攻击变化",
            "生命变化",
            "复制随从",
            "禁攻",
            "沉默",
            "变形",
            "牺牲",
            "条件强化",
            "生命窃取",
            "额外攻击",
            "触发登场",
            "触发死亡",
            "持续光环",
        ]:
            check(not target.endswith("玩家"), op + "须选择随从")
        if target == "自身" or e["when"] in ["登场时", "死亡时"]:
            check(a["type"] == "角色", "仅随从可引用自身、登场时或死亡时")
        if a["type"] == "场地":
            check(e["when"] != "打出时", "场地请使用战斗开始")
        if a["type"] != "角色" and e["when"] == "战斗开始":
            check(a["type"] == "场地", "魔法需打出后触发")


def stars(cards, deck):
    return sum(cards.get(k, {}).get("star", 0) for k in deck)


def budget_check(cards, b, deck):
    if b.get("starEnabled", True):
        n = stars(cards, deck)
        cap = b.get("starLimit", 48)
        check(n <= cap, f"星级预算 {n}/{cap}，超出 {n - cap} 点，请移除或替换卡牌")


def legal(cards, b, deck, owner=None, arena=False, *, system=False):
    if not system:
        budget_check(cards, b, deck)
    check(len(deck) >= b["minimum"],
          f"卡组有 {len(deck)} 张，至少 {b['minimum']} 张，还差 {b['minimum']-len(deck)} 张")
    check(len(deck) <= b["maximum"],
          f"卡组有 {len(deck)} 张，最多 {b['maximum']} 张，请移除 {len(deck)-b['maximum']} 张")
    check(
        all(c in cards and (owner is None or c in owner) for c in deck), "缺少持有卡牌"
    )
    rows = [cards[c] for c in deck]
    duplicates = [name for name, n in Counter(a["name"] for a in rows).items() if n > 1]
    check(not duplicates, "群聊卡组不能携带同名卡，请移除重复的" + "、".join(duplicates))
    characters = sum(a["type"] == "角色" for a in rows)
    needed = math.ceil(b["characters"] * len(rows) / 100)
    check(
        characters * 100 >= b["characters"] * len(rows),
        f"角色占比不足，当前 {characters}/{len(rows)}，至少 {b['characters']}%，按当前张数还差 {needed-characters} 张角色",
    )
    fields = sum(a["type"] == "场地" for a in rows)
    check(fields <= b["fields"], f"场地数量超限，当前 {fields} 张，最多 {b['fields']} 张")
    check(not arena or not any(a.get("noArena") for a in rows), "含竞技禁用卡")
    for a in rows:
        if owner is not None:
            check(playable(a), "含未发布或禁止战斗的卡牌")
        validate_card(a, b)
    return True


def number(n):
    return math.floor(n + 0.5) if n >= 0 else math.ceil(n - 0.5)


def matches(a, e):
    return (
        all(
            not e.get(k) or e[k] == a.get(attr)
            for k, attr in [("type", "type"), ("name", "name"), ("star", "star")]
        )
        and (not e.get("tag") or e["tag"] in a.get("tags", []))
        and (not e.get("series") or e["series"] in a.get("series", []))
    )


def playable(a):
    return (
        a.get("state") == "发布"
        and a.get("enabled", True)
        and not any(
            a.get(k)
            for k in (
                "test",
                "testOnly",
                "disabled",
                "noBattle",
                "unpublished",
                "private",
            )
        )
        and a.get("public", True)
    )


def snapshot(cards, b, decks, seed, power=100, *, available=None):
    pool = []
    if any(
        e["op"] in ("生成卡牌", "星级召唤")
        for row in [[cards[k] for k in deck] for deck in decks] + [b["tokens"].values()]
        for a in row
        for e in a.get("effects", [])
    ):
        pool = [
            a
            for k, a in sorted(cards.items())
            if playable(a)
            and (available is None or k in available)
            and a["type"] in ("角色", "事件")
        ]
    from copy import deepcopy

    return deepcopy(
        {
            "version": 4,
            "pool": pool,
            "seed": seed,
            "rules": {
                k: b[k]
                for k in [
                    "hp",
                    "rounds",
                    "opening",
                    "draw",
                    "steps",
                    "units",
                    "tokens",
                    "statuses",
                    "tags",
                ]
            },
            "decks": [[cards[c] for c in deck] for deck in decks],
            "power": power,
        }
    )


class Classic:
    modern = False

    def __init__(self, snap):
        self.snap = snap
        self.r = snap["rules"]
        self.rng = random.Random(snap["seed"])
        self.round = 0
        self.queue = deque()
        self.delay = []
        self.log = []
        self.chain = Counter()
        self.actors = []
        self.grave = [[], []]
        self.discard = [[], []]
        self.steps = 0
        self.history = [None, None]
        self.first = self.rng.randrange(2)
        self.done = False
        self.players = [
            {
                "side": i,
                "hp": self.r["hp"],
                "max": self.r["hp"],
                "mods": [],
                "damage": 0,
                "heal": 0,
                "name": "玩家" + str(i + 1),
            }
            for i in range(2)
        ]
        self.deck = [[], []]
        self.hand = [deque(), deque()]
        self.played = [[], []]
        self.hits = Counter()

    def step(self):
        self.steps += 1
        check(self.steps <= self.r["steps"], "结算超限，已中止")

    def spawn(self, side, a):
        self.step()
        check(len(self.actors) < self.r["units"], "场上来源数量超限")
        scale = self.snap["power"] / 100 if side else 1
        hp = max(1, number(a.get("hp", 1) * scale))
        unit = {
            "side": side,
            "card": a,
            "name": a["name"],
            "id": len(self.actors),
            "hp": hp,
            "max": hp,
            "atk": max(0, number(a.get("atk", 0) * scale)),
            "alive": True,
            "mods": [],
            "uses": Counter(),
            "damage": 0,
            "heal": 0,
        }
        if self.modern:
            unit["traits"] = {
                e["op"]: e for e in a.get("effects", []) if e["when"] == "常驻"
            }
        self.actors.append(unit)
        if a["type"] == "角色":
            self.emit("登场时", unit)
        return unit

    def units(self):
        return [x for x in self.actors if x["alive"] and x["card"]["type"] == "角色"]

    def mods(self, x, key):
        return [
            m
            for m in x["mods"]
            if m["key"] == key
            and m["end"] >= self.round
            and m["uses"] > 0
            and (m["source"] is None or m["source"]["alive"])
        ]

    def stat(self, x, key, consume=False):
        ms = self.mods(x, key)
        if consume:
            for m in ms:
                m["uses"] -= 1
        return sum(m["n"] for m in ms)

    def attack(self, x):
        aura = sum(
            e["value"]
            for a in self.actors
            if a["alive"] and not self.stat(a, "沉默")
            for e in a.get("auras", [])
            if e["end"] >= self.round
            and e["uses"] > 0
            and (e["target"] != "自身" or x is a)
            and (e["target"] != "其他己方随从" or x is not a)
            and x["side"] in self.sides(a, e)
            and matches(x["card"], e)
        )
        return max(0, number(x["atk"] + self.stat(x, "攻击变化") + aura))

    def emit(self, event, subject=None, *, replay=False):
        # Capture all eligible effects now, even when their source dies before resolution.
        for a in sorted(self.actors, key=lambda x: x["side"] != self.first):
            if self.modern and self.blocked(a, event):
                continue
            if (
                not a["alive"]
                and event != "死亡时"
                or (not self.modern and self.stat(a, "沉默"))
            ):
                continue
            if (
                event == "死亡时"
                and not a["alive"]
                and a is not subject
                and not a.get("dying")
            ):
                continue
            for j, e in enumerate(a["card"].get("effects", [])):
                when = e["when"]
                if event in ["死亡时", "登场时"]:
                    relative = (
                        "友方" if subject["side"] == a["side"] else "敌方"
                    ) + event[:-1]
                    if when.startswith("每回合首次"):
                        if replay or not self.round or when != "每回合首次" + relative:
                            continue
                    elif not (when == event and a is subject or when == relative):
                        continue
                    if e.get("triggerTag") and e["triggerTag"] not in subject[
                        "card"
                    ].get("tags", []):
                        continue
                    if when.startswith("每回合首次"):
                        # One opportunity per source and effect, even when several units spawn before resolution.
                        seen = a.setdefault("first_entry", {})
                        if seen.get(j) == self.round:
                            continue
                        seen[j] = self.round
                elif event == "打出时":
                    if not (
                        when == event
                        and a is subject
                        or when == "打出卡牌时"
                        and a["side"] == subject["side"]
                    ):
                        continue
                elif when != event:
                    continue
                if (
                    when == "生命条件"
                    and not self.modern
                    and (
                        subject is not self.players[a["side"]]
                        or subject["hp"] > e.get("threshold", 10)
                    )
                ):
                    continue
                if e.get("round") and e["round"] != self.round:
                    continue
                # Snapshot the condition at trigger time, before rolls and use limits.
                scope = e.get("presence")
                if scope and not any(
                    x["hp"] > 0
                    and x["name"] == e.get("presenceName", "").strip()
                    and (
                        scope == "双方"
                        or x["side"]
                        == (a["side"] if scope == "己方" else 1 - a["side"])
                    )
                    for x in self.units()
                ):
                    continue
                if self.modern:
                    self.capture(a, e, j, subject)
                    continue
                if e["limit"] and a["uses"][j] >= e["limit"]:
                    continue
                if self.rng.random() * 100 >= e["chance"]:
                    continue
                self.step()
                a["uses"][j] += 1
                if e["duration"] == "下一回合":
                    self.delay.append((self.round + 1, a, e, subject))
                else:
                    self.queue.append((a, e, subject))

    def expire(self, x, clear=False):
        for m in list(x["mods"]):
            if m["key"] == "生命变化" and (clear or m not in self.mods(x, "生命变化")):
                x["max"] = max(0, x["max"] - m["n"])
                x["hp"] = min(x["max"], x["hp"])
                x["mods"].remove(m)

    def deaths(self):
        for x in self.units():
            self.expire(x)
        dead = [a for a in self.units() if a["hp"] <= 0]
        for a in dead:
            a.update(alive=False, dying=True)
            self.grave[a["side"]].append(a["card"])
            self.log.append(a["name"] + " 阵亡")
        for a in dead:
            self.emit("死亡时", a)
        for a in dead:
            a["dying"] = False

    def sides(self, a, e):
        side = a["side"]
        t = e["target"]
        return (
            [0, 1]
            if t.startswith("双方")
            else [1 - side if t.startswith("敌方") else side]
        )

    def targets(self, a, e, subject):
        t = e["target"]
        sides = self.sides(a, e)
        if t.endswith("玩家"):
            return [self.players[i] for i in sides]
        if t == "自身":
            xs = [a]
        elif t == "触发随从":
            xs = [subject] if subject and "card" in subject else []
        else:
            xs = self.units()
        xs = [
            x
            for x in xs
            if x["alive"]
            and x["card"]["type"] == "角色"
            and (t in ["自身", "触发随从"] or x["side"] in sides)
            and (t != "其他己方随从" or x is not a)
            and matches(x["card"], e)
        ]
        order = e["order"]
        if order == "全部":
            return xs
        if order == "随机":
            self.rng.shuffle(xs)
        elif order in ("稀有度最高", "稀有度最低"):
            # Stable sort keeps spawn order for tied stars. Unranked tokens have no rarity.
            xs = [x for x in xs if x["card"].get("star")]
            xs.sort(key=lambda x: x["card"]["star"], reverse=order == "稀有度最高")
        else:
            xs.sort(
                key=lambda x: (
                    self.attack(x)
                    if order.startswith("攻击")
                    else x["hp"]
                    if order.startswith("生命")
                    else x["id"]
                ),
                reverse=order.endswith("最高") or order == "最晚",
            )
        return xs[: e["count"]]

    def heal(self, a, x, n):
        gain = max(0, min(x["max"] - x["hp"], number(n)))
        x["hp"] += gain
        a["heal"] += gain
        self.players[a["side"]]["heal"] += gain

    def hurt(self, a, x, n):
        if self.stat(x, "免疫伤害", True) or self.stat(x, "免疫", True):
            return 0
        n = max(0, number(n) - self.stat(x, "减伤", True))
        for m in self.mods(x, "护盾"):
            take = min(m["n"], n)
            n -= take
            m["n"] -= take
            if take:
                m["uses"] -= 1
            if not n:
                break
        dealt = min(max(0, x["hp"]), n)
        x["hp"] -= n
        a["damage"] += dealt
        self.players[a["side"]]["damage"] += dealt
        if "card" not in x and dealt:
            self.emit("生命条件", x)
        return dealt

    def draw(self, i, n, e=None):
        for _ in range(min(n, len(self.deck[i]))):
            idx = next(
                (j for j, c in enumerate(self.deck[i]) if e is None or matches(c, e)),
                None,
            )
            if idx is None:
                break
            self.hand[i].append(self.deck[i].pop(idx))

    def resolve(self, a, e, subject):
        op = e["op"]
        side = a["side"]
        enemy = self.players[1 - side]
        counter = next(
            (
                m
                for m in self.mods(enemy, "反制")
                if not m["filter"] or m["filter"] == op
            ),
            None,
        )
        if counter:
            counter["uses"] -= 1
            self.log.append("反制 " + op)
            return
        n = number(e["value"])
        span = e["span"]
        dur = e["duration"]
        end = (
            max(1, self.round)
            if dur in ("本回合", "下一回合")
            else max(1, self.round) + span - 1
            if dur == "指定回合数"
            else self.r["rounds"]
        )
        suffix = "" if op in ("免疫消灭", "免疫伤害", "夺取随从") else f" {n}"
        self.log.append(f"{side + 1} {a['name']} · {op}{suffix}")
        self.hits[op] += 1
        if op == "复制牌效":
            if self.history[side]:
                self.queue.append((a, self.history[side], subject))
            return
        self.history[side] = e
        if op == "持续光环":
            a.setdefault("auras", []).append(
                dict(e, end=end, uses=span if dur == "指定次数" else 10**9)
            )
            return
        for x in self.targets(a, e, subject):
            self.apply_one(a, e, subject, x, n, end, dur, span)

    def apply_one(self, a, e, subject, x, n, end, dur, span):
        op = e["op"]
        side = a["side"]
        self.step()
        i = x["side"]

        def add(key, value, x=x):
            x["mods"].append(
                {
                    "key": key,
                    "n": value,
                    "end": end,
                    "source": a if dur == "来源存活" else None,
                    "uses": span
                    if dur == "指定次数"
                    else 1
                    if key == "反制"
                    else 10**9,
                    "filter": e.get("counter", ""),
                }
            )

        if op in ["玩家伤害", "随从伤害", "百分比伤害"]:
            self.hurt(a, x, x["max"] * n / 100 if op == "百分比伤害" else n)
        elif op == "治疗":
            self.heal(a, x, n)
        elif op in ["消灭", "牺牲"]:
            if op == "牺牲" or not (
                self.stat(x, "免疫消灭", True) or self.stat(x, "免疫", True)
            ):
                x["hp"] = 0
        elif op == "生命变化":
            x["max"] = max(0, x["max"] + n)
            x["hp"] = min(x["max"], x["hp"] + n)
            if dur not in ("立即", "整场"):
                add("生命变化", n)
        elif op == "条件强化":
            if sum(
                y["side"] == side and matches(y["card"], e) for y in self.units()
            ) >= e.get("v", {}).get("数量阈值", e.get("threshold", 1)):
                add("攻击变化", n)
        elif op in ["抽牌", "检索"]:
            self.draw(i, n, e if op == "检索" else None)
        elif op == "召唤":
            for _ in range(min(n, 50)):
                if self.modern and len(self.actors) >= self.r["units"]:
                    self.log.append("召唤停止 · 场位不足")
                    break
                self.spawn(i, self.r["tokens"][e["token"]])
        elif op == "复制随从":
            self.spawn(side, x["card"])
        elif op == "复活" or op == "回收":
            piles = (
                [self.grave[i]] if op == "复活" else [self.discard[i], self.grave[i]]
            )
            for _ in range(min(n, 100)):
                pair = next(
                    (
                        (pile, j)
                        for pile in piles
                        for j in reversed(range(len(pile)))
                        if matches(pile[j], e)
                    ),
                    None,
                )
                if not pair:
                    break
                c = pair[0].pop(pair[1])
                if op == "复活":
                    self.spawn(i, c)
                else:
                    self.deck[i].append(c)
        elif op == "夺取随从":
            if i != side and x["card"]["type"] == "角色":
                x["side"] = side
                self.log.append(f"{x['name']} 转入第 {side + 1} 方")
        elif op == "变形":
            x["alive"] = False
            self.spawn(i, self.r["tokens"][e["token"]])
        elif op == "驱散":
            self.expire(x, True)
            x["mods"].clear()
            x["auras"] = []
        elif op == "触发登场":
            self.emit("登场时", x, replay=True)
        elif op == "触发死亡":
            self.emit("死亡时", x)
        elif op in [
            "禁攻",
            "沉默",
            "免疫伤害",
            "免疫消灭",
            "免疫",
            "反制",
            "生命窃取",
        ]:
            add(op, 1)
        else:
            add(op, n if op == "攻击变化" else max(n, 0))

    def settle(self):
        self.chain.clear()
        self.deaths()
        while self.queue and min(x["hp"] for x in self.players) > 0:
            self.step()
            a, e, subject = self.queue.popleft()
            signature = (
                a["id"],
                id(e),
                subject and subject.get("id"),
                tuple(x["hp"] for x in self.players),
                len(self.actors),
                tuple(map(len, self.deck)),
            )
            self.chain[signature] += 1
            check(self.chain[signature] <= 128, "疑似循环牌效，停止结算")
            self.resolve(a, e, subject)
            self.deaths()
        self.done = min(x["hp"] for x in self.players) <= 0

    def strike(self):
        attacks = []
        for a in self.units():
            if not self.stat(a, "禁攻", True):
                count = 1 + min(50, self.stat(a, "额外攻击", True))
                for _ in range(count):
                    attacks.append((a, self.attack(a)))
                    self.stat(a, "攻击变化", True)
        drains = [0, 0]
        for a, n in attacks:
            i = a["side"]
            self.step()
            dealt = self.hurt(a, self.players[1 - i], n)
            self.log.append(f"{i + 1} {a['name']} 攻击 {dealt}")
            if self.stat(a, "生命窃取", True):
                drains[i] += dealt
        for i, n in enumerate(drains):
            p = self.players[i]
            gain = min(p["max"] - p["hp"], n)
            p["hp"] += gain
            p["heal"] += gain
        for actor in self.actors:
            for aura in actor.get("auras", []):
                aura["uses"] -= 1
            for key in ["沉默", "生命变化"]:
                self.stat(actor, key, True)
        self.settle()

    def play(self):
        for side in [self.first, 1 - self.first]:
            for a in self.snap["decks"][side]:
                if a["type"] == "场地":
                    self.spawn(side, a)
                else:
                    self.deck[side].append(a)
            self.rng.shuffle(self.deck[side])
        self.emit("战斗开始")
        self.settle()
        for turn in range(1, self.r["rounds"] + 1):
            if self.done:
                break
            self.round = turn
            self.deaths()
            self.log.append(f"第 {turn} 回合 · {self.first + 1} 先出")
            for due, a, e, subject in self.delay:
                if due == turn:
                    self.queue.append((a, e, subject))
            self.emit("回合开始")
            self.settle()
            if self.done:
                break
            acting = []
            for i in (self.first, 1 - self.first):
                lock = self.restrictions.get((turn, i)) if self.modern else None
                if not lock:
                    acting.append(i)
                else:
                    self.log.append(f"第{turn}回合 · {i + 1}方{lock}")
            for i in (0, 1):
                if not self.modern or self.restrictions.get((turn, i)) != "跳过回合":
                    self.draw(i, self.r["opening"] if turn == 1 else self.r["draw"])
            while any(self.hand[i] for i in acting) and not self.done:
                for side in acting:
                    if self.done or not self.hand[side]:
                        continue
                    c = self.hand[side].popleft()
                    self.played[side].append(c["id"])
                    self.log.append(f"{side + 1} 打出 {c['name']}")
                    a = self.spawn(side, c)
                    self.emit("打出时", a)
                    if c["type"] == "事件":
                        self.discard[side].append(c)
                    self.settle()
            if self.done:
                break
            if self.modern:
                self.eligible = {
                    x["id"]
                    for x in self.units()
                    if x["side"] in acting and not self.stat(x, "禁攻")
                }
            self.emit("攻击前")
            self.settle()
            if self.done:
                break
            self.strike()
            if self.done:
                break
            self.emit("攻击后")
            self.settle()
            if self.done:
                break
            self.emit("回合结束")
            self.settle()
            if self.modern and not self.done:
                self.end_turn()
            self.first = 1 - self.first
        hp = [max(0, p["hp"]) for p in self.players]
        return {
            "winner": -1 if hp[0] == hp[1] else int(hp[1] > hp[0]),
            "hp": hp,
            "rounds": self.round,
            "played": self.played,
            "log": self.log,
            "hits": dict(self.hits),
            "damage": [p["damage"] for p in self.players],
            "heal": [p["heal"] for p in self.players],
            "survivors": [sum(x["side"] == i for x in self.units()) for i in (0, 1)],
            "actors": [
                dict(
                    {k: x[k] for k in ["name", "side", "damage", "heal", "alive"]},
                    card=x["card"]["id"],
                )
                for x in self.actors
            ],
        }


class Battle(Modern, Classic):
    def __new__(cls, snap):
        if snap.get("version", 2) < 3:
            return Classic(snap)
        return super().__new__(cls)


def simulate(cards, b, d, available=None):
    n = int(d["n"])
    seed = int(d["seed"])
    check(1 <= n <= 1000, "试验范围 1–1000 场")
    teams = [d["left"], d["right"]]
    for team in teams:
        check(1 <= len(team) <= 60, "请选择测试牌")
        for c in team:
            validate_card(cards[c], b)

    def run(pair):
        totals = Counter()
        hits = Counter()
        actors = {}
        statuses = Counter()
        last = None
        for i in range(n):
            result = Battle(
                snapshot(cards, b, pair, seed + i, available=available)
            ).play()
            last = result
            totals[["左胜", "右胜", "平局"][result["winner"]]] += 1
            totals["回合"] += result["rounds"]
            totals["达到上限"] += result["rounds"] == b["rounds"]
            totals["提前结束"] += result["rounds"] < b["rounds"]
            totals["左剩余生命"] += result["hp"][0]
            totals["右剩余生命"] += result["hp"][1]
            totals.update(result["metrics"])
            statuses.update(result["statuses"])
            for key, name in [
                ("damage", "伤害"),
                ("heal", "治疗"),
                ("survivors", "存活"),
            ]:
                for j in (0, 1):
                    totals["左右"[j] + name] += result[key][j]
            hits.update(result["hits"].keys())
            for x in result["actors"]:
                row = actors.setdefault("左右"[x["side"]] + x["name"], Counter())
                row["伤害"] += x["damage"]
                row["治疗"] += x["heal"]
                row["存活"] += x["alive"]
                row["在场回合"] += x["turns"]
        return {
            "场数": n,
            "起始种子": seed,
            "场均或比例": {k: round(v / n, 4) for k, v in totals.items()},
            "牌效触发场次占比": {k: round(v / n, 4) for k, v in hits.items()},
            "分卡场均": {
                k: {j: round(v / n, 4) for j, v in row.items()}
                for k, row in actors.items()
            },
            "最后一局": last["log"],
            "状态触发": dict(statuses),
            "溢出比例": round(totals["溢出"] / max(1, totals["攻击总值"]), 4),
        }

    out = {"原组": run(teams)}
    if d.get("replace") and d.get("with"):
        validate_card(cards[d["with"]], b)
        check(d["replace"] in teams[0], "左方没有原卡")
        out["对照"] = run(
            [[d["with"] if c == d["replace"] else c for c in teams[0]], teams[1]]
        )
    return out
