"""Version 3 snapshots. Legacy play phases and primitive operations live in battle.py."""

import math
from collections import Counter, defaultdict

from . import v2
from .core import Rule, check
from .links import Links


def live(x):
    return x is not None and x.get("alive", True) and x["hp"] > 0


def num(n):
    return math.floor(n + 0.5) if n >= 0 else math.ceil(n - 0.5)


def context(a, subject=None, info=None):
    return {
        "owner": a["side"],
        "subject": subject,
        "info": info or {},
        "results": [],
        "locked": None,
        "paid": 0,
    }


def result():
    return {
        "ok": False,
        "targets": [],
        "good": [],
        "bad": [],
        "values": Counter(),
        "attrs": {},
        "reason": "",
        "executed": False,
    }


class Modern(Links):
    modern = True

    def __init__(self, snap):
        super().__init__(snap)
        self.states = self.r["statuses"]
        self.generated = []
        self.restrictions = {}
        self.fields = []
        self.passives = set()
        self.transfers = []
        self.pending = []
        self.events = None
        self.tally = defaultdict(Counter)
        self.stats = Counter()
        self.counters = Counter()
        self.chances = {}
        self.stack = set()
        self.current = ""
        self.seq = 0
        self.records = []
        self.trail = []
        self.active_events = {
            e["when"]
            for deck in snap["decks"] + [list(self.r["tokens"].values())]
            for c in deck
            for e in c.get("effects", [])
        }
        self.status_hits = Counter()

    def step(self):
        self.steps += 1
        check(
            self.steps <= self.r["steps"], "结算超限 · " + " → ".join(self.trail[-6:])
        )

    def count(self, i, k, n=1, a=None):
        self.tally[i][k] += n
        if a is not None:
            self.tally[("来源", a.get("id"))][k] += n
            self.tally[("技能", a.get("id"), self.current)][k] += n

    def spawn(self, side, a):
        self.active_events.update(e["when"] for e in a.get("effects", []))
        self.passives.update(
            e["op"] for e in a.get("effects", []) if e["when"] == "常驻"
        )
        u = super().spawn(side, a)
        if "冻结攻变" in u["traits"]:
            u["until"] = max(1, self.round) + u["traits"]["冻结攻变"]["value"] - 1
            self.fields.append(u)
        u["born"] = max(1, self.round)
        return u

    def draw(self, i, n, e=None):
        start = len(self.hand[i])
        super().draw(i, n, e)
        if self.snap.get("version", 3) >= 4:
            self.log.append(
                str(i + 1)
                + (" 检索 " if e else " 普通抽牌 ")
                + str(len(self.hand[i]) - start)
                + " 张"
            )
        self.count(i, "抽牌", len(self.hand[i]) - start, getattr(self, "acting", None))

    def status(self, x, sid="", kind=""):
        return [
            s
            for s in x.get("states", [])
            if (not sid or s["id"] == sid) and (kind in ("", "全部", s["d"]["kind"]))
        ]

    def layers(self, x, sid="", kind=""):
        return sum(s["n"] for s in self.status(x, sid, kind))

    def blocked(self, a, event):
        if super().stat(a, "沉默"):
            return True
        return any(
            s["d"]["mods"].get("沉默")
            and (
                not s["d"]["block"]
                or event
                in [k.strip() for k in s["d"]["block"].replace("，", ",").split(",")]
            )
            for s in self.status(a)
        )

    def stat(self, x, key, consume=False):
        ms = self.mods(x, key)
        ss = [s for s in self.status(x) if s["d"]["mods"].get(key)]
        if key in ("免疫", "免疫消灭", "免疫伤害", "不屈") and (ms or ss):
            if consume:
                if ms:
                    ms[0]["uses"] -= 1
                else:
                    self.consume(x, ss[0])
            return 1
        n = sum(s["n"] * s["d"]["mods"][key] for s in ss)
        for m in ms:
            if consume:
                m["uses"] -= 1
            n += self.calc(*m["dynamic"], x) if "dynamic" in m else m["n"]
        if consume:
            for s in ss:
                self.consume(x, s)
        return n

    def protected(self, a, x):
        return a is not x and "外卡免疫" in x.get("traits", {})

    def passive(self, x, op):
        return op in x.get("traits", {}) and live(x) and not self.stat(x, "沉默")

    def sharing(self):
        return "共同分摊" in self.passives and any(
            self.passive(x, "共同分摊") for x in self.units()
        )

    def adjacent_bonus(self, x):
        line = [u for u in self.units() if live(u) and u["side"] == x["side"]]
        i = next((j for j, u in enumerate(line) if u is x), None)
        if i is None:
            return 0
        total = 0
        for j in (i - 1, i + 1):
            if not 0 <= j < len(line) or not self.passive(line[j], "相邻光环"):
                continue
            src = line[j]
            e = src["traits"]["相邻光环"]
            same = any(
                0 <= k < len(line) and line[k]["name"] == src["name"]
                for k in (j - 1, j + 1)
            )
            total += (
                e.get("v", {}).get("同名相邻改为", e["value"]) if same else e["value"]
            )
        return total

    def attack(self, x, baseline=False):
        from .battle import matches

        if x["id"] in self.stack or len(self.stack) > 8:
            return max(0, x["atk"])
        if self.stack:
            self.step()
        self.stack.add(x["id"])
        try:
            # Resolve a cycle between summing units against their non-summing values.
            if not baseline and self.passive(x, "汇总攻击"):
                return sum(
                    self.attack(u, self.passive(u, "汇总攻击"))
                    for u in self.units()
                    if u is not x and live(u)
                )
            if any(
                f["alive"] and f["until"] >= self.round and not self.protected(f, x)
                for f in self.fields
            ):
                return max(0, x["atk"] - x.get("permanent_delta", 0))
            n = x["atk"] + self.stat(x, "攻击变化")
            if "相邻光环" in self.passives and "外卡免疫" not in x.get("traits", {}):
                n += self.adjacent_bonus(x)
            for a in self.actors:
                if (
                    self.protected(a, x)
                    or not a.get("auras")
                    or not a["alive"]
                    or self.stat(a, "沉默")
                ):
                    continue
                for e in a["auras"]:
                    if (
                        e["end"] < self.round
                        or e["uses"] <= 0
                        or (e["target"] == "自身" and x is not a)
                        or (e["target"] == "其他己方随从" and x is a)
                    ):
                        continue
                    if (
                        x["side"] in self.sides(a, e)
                        and matches(x["card"], e)
                        and self.satisfies(x, e)
                    ):
                        n += (
                            self.calc(*e["dynamic"], x)
                            if "dynamic" in e
                            else e["value"]
                        )
            return max(0, num(n))
        finally:
            self.stack.remove(x["id"])

    def satisfies(self, x, e):
        v = e.get("v", {})
        return not v.get("目标状态") or self.layers(x, v["目标状态"]) >= v.get(
            "状态阈值", 1
        )

    def targets(self, a, e, subject):
        if not e.get("v", {}).get("目标状态"):
            return super().targets(a, e, subject)
        return [
            x
            for x in super().targets(a, dict(e, count=1000), subject)
            if self.satisfies(x, e)
        ][: e["count"] if e["order"] != "全部" else None]

    def props(self, x, sid="", kind=""):
        if not x:
            return {}
        return {
            "攻击": self.attack(x) if "card" in x else 0,
            "基础攻击": x.get("card", {}).get("atk", 0),
            "生命": max(0, x["hp"]),
            "最大生命": x["max"],
            "生命百分比": 100 * x["hp"] / max(1, x["max"]),
            "已损生命": x["max"] - max(0, x["hp"]),
            "护盾": self.stat(x, "护盾"),
            "层数": self.layers(x, sid, kind),
        }

    def previous(self, c, v):
        i = v.get("引用项", 0)
        return c["results"][i - 1] if len(c["results"]) >= max(1, i) else result()

    def value(self, k, a, e, c, x):
        from .battle import matches

        if k not in v2.VALUES:
            return float(k[:-1]) / 100 if k.endswith("%") else float(k)
        v = e.get("v", {})
        p = self.previous(c, v)
        i = a["side"]
        fixed = {
            "回合": self.round,
            "支付量": c["paid"],
            "待转移伤害": c["info"].get("incoming", 0),
            "事件数值": c["info"].get("n", 0),
            "本次层数": c.get("layers", 0),
            "前项人数": len(p["good"]),
            "前项成功": int(p["ok"]),
        }
        if k in fixed:
            return fixed[k]
        sid = v.get("计数状态", v.get("状态", ""))
        for name in v2.BASES:
            if k.startswith(name) and k[len(name) :] in v2.PROPS:
                props = (
                    p["attrs"]
                    if name == "前项目标"
                    else c.get("sac", {})
                    if name == "祭品"
                    else self.props(
                        {
                            "自身": a,
                            "目标": x,
                            "事件对象": c["subject"],
                            "己方玩家": self.players[i],
                            "敌方玩家": self.players[1 - i],
                        }[name],
                        sid,
                        v.get("类别"),
                    )
                )
                return props.get(k[len(name) :], 0)
        if k.startswith("前项"):
            return p["values"][k[2:]]
        if "累计" in k:
            side, key = k.split("累计")
            return sum(
                self.tally[j][key]
                for j in {
                    "己方": [i],
                    "敌方": [1 - i],
                    "双方": [0, 1],
                    "自身": [("来源", a["id"])],
                    "本技能": [("技能", a["id"], c.get("skill", ""))],
                }[side]
            )
        sides = {"己方": [i], "敌方": [1 - i], "双方": [0, 1]}[k[:2]]
        if k.endswith("剩余牌"):
            return sum(len(self.deck[j]) for j in sides)
        us = [
            u
            for u in self.units()
            if u["side"] in sides and (v.get("锁定数值") != "是" or live(u))
        ]
        if k.endswith("符合数"):
            return sum(matches(u["card"], e) and self.satisfies(u, e) for u in us)
        if k.endswith("状态数"):
            return sum(bool(self.layers(u, sid, v.get("类别"))) for u in us)
        if k.endswith("标签数"):
            return sum(
                v.get("计数标签", e.get("tag")) in u["card"].get("tags", []) for u in us
            )
        return len(us)

    def compute(self, parts, a, e, c, x):
        n = self.value(parts[0], a, e, c, x)
        for op, t in zip(parts[1::2], parts[2::2]):
            z = self.value(t, a, e, c, x)
            if op == "除":
                check(z != 0, "公式除数为零 · " + a["name"])
                n /= z
            elif op == "乘":
                n *= z
            elif op == "加":
                n += z
            elif op == "减":
                n -= z
            elif op == "取小":
                n = min(n, z)
            else:
                n = max(n, z)
            n = max(-(10**9), min(n, 10**9))
        return n

    def calc(self, a, e, c, x):
        v = e.get("v", {})
        if "_amount" in e:
            return e["_amount"]
        if "公式" not in v:
            return num(e["value"])
        n = self.compute(v2.formula(v["公式"]), a, e, c, x)
        return min(
            v.get("上限", 10000),
            max(
                v.get("下限", -10000),
                {"向下": math.floor, "向上": math.ceil}.get(v.get("取整"), num)(n),
            ),
        )

    def passing(self, a, e, c, x):
        s = e.get("v", {}).get("条件")
        return not s or any(
            all(
                bool(
                    v2.CMP[op](self.compute(l, a, e, c, x), self.compute(r, a, e, c, x))
                )
                != neg
                for neg, l, op, r in row
            )
            for row in v2.conditions(s)
        )

    def emit(self, event, subject=None, *, replay=False, **info):
        if event in ("回合开始", "回合结束"):
            self.wake(event)
            if event == "回合开始":
                self.phase(event)
        if event in v2.EVENTS and event not in self.active_events:
            return
        old = self.events
        self.events = (event, {}, info)
        try:
            super().emit(event, subject, replay=replay)
        finally:
            self.events = old

    def roll_chance(self, a, e, key, initial, params):
        if not v2.GROWTH.intersection(params):
            return self.rng.random() * 100 < initial
        cap = params.get("最大概率", 100)
        base = min(initial, cap)
        current = self.chances.get(key, base)
        success = self.rng.random() * 100 < current
        if success:
            reset = params.get("成功后重置", "是") == "是"
            following = base if reset else current
            label = "成功，重置" if reset else "成功，保留"
        else:
            following = min(cap, current + params.get("失败概率增量", 0))
            label = "失败"
        self.chances[key] = following
        name = e.get("skillName") or e["op"]
        scope = "技能共享" if key[0] == "组" else f"效果{key[-1] + 1}"
        self.log.append(
            f"{a['name']}#{a['id']} · {name} · {scope}判定{label} {current}% → {following}%"
        )
        return success

    def growing_check(self, a, e, j, c):
        # A deferred condition can become eligible after other jobs used the limit.
        v = e.get("v", {})
        key = (a["id"], j)
        if e["limit"] and a["uses"][j] >= e["limit"]:
            return None
        if v.get("每回合上限") and self.counters[key, self.round] >= v["每回合上限"]:
            return None
        shared, params, counter = c["growth"]
        if "passed" not in c:
            if shared.get("技能上限") and self.counters[counter] >= shared["技能上限"]:
                return None
            if (
                shared.get("技能回合上限")
                and self.counters[counter, self.round] >= shared["技能回合上限"]
            ):
                return None
            c["passed"] = "技能概率" not in shared or self.roll_chance(
                a, e, (*counter, e["when"]), shared["技能概率"], params
            )
            if c["passed"]:
                self.counters[counter] += 1
                self.counters[counter, self.round] += 1
        if not c["passed"]:
            return None
        local = {} if "技能概率" in v else v
        if (
            e["chance"] != 100 or v2.GROWTH.intersection(local)
        ) and not self.roll_chance(a, e, ("项", *key), e["chance"], local):
            return False
        a["uses"][j] += 1
        self.counters[key, self.round] += 1
        return True

    def capture(self, a, e, j, sub):
        event, groups, info = self.events
        v = e.get("v", {})
        if v.get("仅自身存活") == "是" and (
            not live(a) or (e["when"] == "友方死亡" and sub is a)
        ):
            return
        # groups belongs to one emit, shared across skills but never across plays.
        if event == "打出时" and v.get("数量关系"):
            left, right = v["左标签"], v["右标签"]
            pair = ("标签比较", left, right)
            if pair not in groups:
                counts = Counter(
                    tag
                    for unit in self.units()
                    if live(unit)
                    for tag in set(unit["card"].get("tags", []))
                )
                m, n = counts[left], counts[right]
                groups[pair] = (m, n, "大于" if m > n else "小于" if m < n else "等于")
            m, n, relation = groups[pair]
            if relation != v["数量关系"]:
                return
            if ("判定", pair) not in groups:
                groups["判定", pair] = True
                tags = self.r["tags"]
                self.log.extend(
                    [
                        f"「{a['name']}」发动！",
                        f"{tags[left]['name']}：{m}｜{tags[right]['name']}：{n}",
                        f"判定结果：{e.get('skillName') or relation}",
                    ]
                )
        if event in v2.EVENTS:
            side = v.get("事件方", "自身")
            if side == "自身" and sub is not a:
                return
            if (
                side in ("己方玩家", "敌方玩家")
                and sub is not self.players[a["side"] ^ (side == "敌方玩家")]
            ):
                return
            if side in ("己方", "敌方") and (sub["side"] == a["side"]) != (
                side == "己方"
            ):
                return
            if v.get("事件状态") and v["事件状态"] != info.get("sid"):
                return
            if v.get("事件技能") and v["事件技能"] != info.get("name"):
                return
        if (
            event == "攻击前"
            and a["card"]["type"] == "角色"
            and a["id"] not in getattr(self, "eligible", {a["id"]})
            and "代价" in v
        ):
            return
        if e["target"] == "触发随从" and (
            not sub or sub.get("card", {}).get("type") != "角色"
        ):
            return
        if event == "生命条件":
            t = v.get("生命对象", "己方玩家")
            if t == "自身":
                if sub is not a:
                    return
            elif t.endswith("玩家"):
                if sub is not self.players[a["side"] ^ (t == "敌方玩家")]:
                    return
            elif "card" not in sub or (
                t != "双方随从" and (sub["side"] == a["side"]) != (t == "己方随从")
            ):
                return
            if not v2.CMP[v.get("比较", "<=")](
                self.props(sub)[v.get("生命属性", "生命")],
                v.get("生命阈值", e.get("threshold", 10)),
            ):
                return
        key = (a["id"], j)
        self.counters[key] += 1
        if self.counters[key] % max(1, v.get("每隔事件", 1)):
            return
        if e["limit"] and a["uses"][j] >= e["limit"]:
            return
        if v.get("每回合上限") and self.counters[key, self.round] >= v["每回合上限"]:
            return
        skill = e.get("skillId") or str(j)
        group = (a["id"], skill)
        if group not in groups:
            shared = {}
            params = {}
            for k, f in enumerate(a["card"]["effects"]):
                if (f.get("skillId") or str(k)) == skill and f["when"] == e["when"]:
                    row = f.get("v", {})
                    shared.update(row)
                    if "技能概率" in row:
                        params = row
            counter = ("组", *group)
            ok = not (
                (
                    shared.get("技能上限")
                    and self.counters[counter] >= shared["技能上限"]
                )
                or (
                    shared.get("技能回合上限")
                    and self.counters[counter, self.round] >= shared["技能回合上限"]
                )
            )
            if ok and v2.GROWTH.intersection(shared):
                groups[group] = dict(
                    context(a, sub, info), skill=skill, growth=(shared, params, counter)
                )
            elif ok and "技能概率" in shared:
                ok = self.rng.random() * 100 < shared["技能概率"]
            if group not in groups:
                groups[group] = dict(context(a, sub, info), skill=skill) if ok else None
                if ok:
                    self.counters[counter] += 1
                    self.counters[counter, self.round] += 1
        c = groups[group]
        if not c:
            return
        deferred = False
        if "growth" in c:
            shared = c["growth"][0]
            deferred = any(k in shared for k in ("条件", "依赖", "代价"))
            passed = True if deferred else self.growing_check(a, e, j, c)
            if passed is None:
                return
            missed = not passed
        else:
            missed = self.rng.random() * 100 >= e["chance"]
            if not missed:
                a["uses"][j] += 1
                self.counters[key, self.round] += 1
        self.step()
        self.seq += 1
        job = dict(e, _ctx=c, _miss=missed, _idx=j)
        if deferred:
            job["_check_growth"] = True
        delay = v.get("延迟") or ("回合开始" if e["duration"] == "下一回合" else "")
        if not delay or missed:
            self.queue.append((a, job, sub))
            return
        wait = v.get("等待", 1)
        if delay.startswith("回合"):
            wait += self.round
            if wait <= self.round and (delay == "回合开始" or event == "回合结束"):
                wait = self.round + 1
        if v.get("锁定数值") == "是":
            target = a if e["target"] == "自身" else self.players[self.sides(a, e)[0]]
            job["_amount"] = self.calc(a, e, c, target)
        if v.get("锁定延迟") == "是":
            job["_fixed"] = self.targets(a, e, sub)
        self.pending.append([delay, wait, a, job, sub])

    def wake(self, event, x=None, sid=""):
        for row in list(self.pending):
            kind, wait, a, e, sub = row
            if kind != event:
                continue
            v = e.get("v", {})
            if kind.startswith("回合"):
                if wait > self.round:
                    continue
            else:
                if x is not a:
                    continue
                if kind == "状态到期" and sid != v.get("事件状态", v.get("状态")):
                    continue
                row[1] -= 1
                if row[1] > 0:
                    continue
            self.pending = [p for p in self.pending if p is not row]
            if v.get("来源死亡") == "取消" and not a["alive"]:
                continue
            if a["side"] != e["_ctx"]["owner"] and v.get("控制变化") == "取消":
                continue
            self.queue.append((a, e, sub))

    def end_turn(self):
        self.phase("回合结束")
        self.settle()
        if self.done:
            return
        for x in self.players + self.actors:
            for s in self.status(x):
                if s["end"] <= self.round:
                    self.remove(x, s, s["n"], "到期")
        self.settle()
        for field in self.fields:
            if field["alive"] and field["until"] <= self.round:
                field["alive"] = False
                self.log.append(field["name"] + " · 场地到期离场")

    def phase(self, when):
        for x in self.players + self.actors:
            if not live(x):
                continue
            self.tick(x, when)

    def deaths(self):
        old = self.units()
        super().deaths()
        for x in old:
            if not x["alive"]:
                x["died"] = self.round
                killer = x.get("killer")
                self.count(x["side"], "死亡", 1, killer)
                if killer and killer is not x:
                    self.emit("成功消灭", killer, victim=x)
        for x in self.players + self.actors:
            for s in self.status(x):
                if not x.get("alive", True) or (s["bound"] and not s["src"]["alive"]):
                    self.remove(x, s, s["n"], "消失")

    def select(self, a, e, sub, c, p):
        v = e.get("v", {})
        ref = v.get("共享目标")
        if not ref and "_fixed" not in e:
            return self.targets(a, e, sub)
        xs = {
            "前项": p["targets"],
            "锁定": c["locked"],
            "成功目标": p["good"],
            "失败目标": p["bad"],
            "攻击对象": [c["info"].get("target")],
            "攻击来源": [c["info"].get("attacker")],
        }.get(ref, e.get("_fixed")) or []
        xs = [
            x
            for x in xs
            if live(x) and ("card" not in x) == e["target"].endswith("玩家")
        ]
        if ref and v.get("失效") == "重选" and not xs:
            return self.targets(a, e, sub)
        if not xs:
            if v.get("失效") == "重选":
                return self.targets(a, e, sub)
            if v.get("失效") == "终止":
                c["stop"] = True
        return xs

    def pay(self, a, e, c):
        v = e["v"]
        plan = []
        part = v.get("支付失败") == "部分支付"
        keep = int(v.get("致死") != "是")
        sid = v.get("计数状态", v.get("状态", ""))
        for k, n in v2.costs(v["代价"]):
            x = self.players[a["side"]] if k.startswith("玩家") else a
            if not live(x):
                return False
            victims = []
            if k == "牺牲其他":
                victims = self.targets(
                    a,
                    {
                        "target": "其他己方随从",
                        "tag": v.get("祭品标签"),
                        "order": v.get("代价选择", "最早"),
                        "count": 300,
                    },
                    None,
                )
                victims = [t for t in victims if not self.protected(a, t)]
                cap = len(victims)
            elif k == "牺牲自身":
                cap = 1
                victims = [a]
            elif k in ("状态层数", "玩家状态"):
                cap = self.layers(x, sid)
            elif k.endswith("护盾"):
                cap = self.stat(x, "护盾")
            elif k == "攻击力":
                cap = self.attack(x)
            elif k == "生命上限":
                cap = x["max"] - keep
            else:
                cap = x["hp"] - keep
            if n == "全部" or part:
                n = cap if n == "全部" else min(cap, n)
            if n < 1 or cap < n:
                return False
            plan.append((k, x, n, victims[:n]))
        # Health is debited before capping current life to a reduced maximum.
        plan.sort(
            key=lambda t: 0 if t[0] in ("自身生命", "玩家生命") else 2 if t[3] else 1
        )
        if keep:
            maximum = a["max"]
            for key, x, n, _ in plan:
                if key == "生命上限":
                    maximum -= n
                if key == "状态层数":
                    maximum -= n * self.states[sid]["mods"].get("生命变化", 0)
            if maximum < 1:
                return False
        c["paid"] = sum(t[2] for t in plan)
        for k, x, n, victims in plan:
            self.log.append(f"{a['name']} 支付{k} {n}")
            if victims:
                for t in victims:
                    c["sac"] = self.props(t)
                    t["hp"] = 0
            elif k in ("状态层数", "玩家状态"):
                for s in self.status(x, sid):
                    n -= self.remove(x, s, n, "消耗")
                    if not n:
                        break
            elif k.endswith("护盾"):
                self.absorb(x, n, True)
            elif k == "攻击力":
                x["atk"] -= n
            elif k == "生命上限":
                x["max"] -= n
                x["hp"] = min(x["hp"], x["max"])
            else:
                x["hp"] -= n
                self.emit("随从失血" if "card" in x else "玩家失血", x, n=n)
        return True

    def resolve(self, a, e, subject):
        c = e.get("_ctx") or context(a, subject)
        if c.get("stop"):
            return
        side = a["side"]
        if e.get("v", {}).get("控制变化") == "原阵营":
            a["side"] = c["owner"]
        old = self.current
        self.current = c.get("skill", "")
        self.acting = a
        try:
            self.execute(a, e, subject, c)
        finally:
            if e.get("v", {}).get("控制变化") == "原阵营":
                a["side"] = side
            self.current = old
            self.acting = None

    def execute(self, a, e, sub, c):
        op = e["op"]
        v = e.get("v", {})
        p = self.previous(c, v)
        r = result()
        z = r["values"]
        self.trail.append(a["name"] + "·" + op)

        def finish(reason=""):
            if not r["executed"] and not r["bad"]:
                r["bad"] = r["targets"]
            r["reason"] = reason
            c["results"].append(r)
            self.records.append(
                {
                    "round": self.round,
                    "source": a["id"],
                    "skill": c.get("skill", ""),
                    "effect": op,
                    "ok": r["ok"],
                    "executed": r["executed"],
                    "reason": reason,
                    "values": dict(z),
                    "targets": [t.get("id", t["name"]) for t in r["targets"]],
                    "affected": [t.get("id", t["name"]) for t in r["good"]],
                    "attrs": r["attrs"],
                }
            )
            self.log.append(
                f"{a['name']} · {op} "
                + ("成功" if r["ok"] else "失败 " + reason)
                + (f" {z['数值']}" if z["数值"] else "")
            )
            if not r["ok"] and v.get("失败") == "终止":
                c["stop"] = True
            if r["ok"]:
                self.wake("效果成功", a)
                self.emit("效果成功", a, n=z["数值"], name=e.get("skillName"))
            self.wake("行动后", a)

        dep = v.get("依赖")
        if (
            "_idx" in e
            and "paidOK" not in c
            and any(
                f.get("v", {}).get("代价")
                and f.get("skillId") == e.get("skillId")
                and e.get("skillId")
                and f["when"] == e["when"]
                for f in a["card"].get("effects", [])[: e["_idx"]]
            )
        ):
            return
        if c.get("paidOK") is False and dep != "支付失败":
            return
        if dep and not {
            "成功": p["ok"],
            "失败": not p["ok"],
            "实伤": p["values"]["伤害"],
            "丢弃": p["values"]["丢弃"],
            "消灭": p["values"]["消灭"],
            "牺牲": p["values"]["牺牲"],
            "施加状态": p["values"]["层数"],
            "被反制": p["values"]["反制"],
            "被免疫": p["values"]["免疫"],
            "无目标": p["values"]["无目标"],
            "支付失败": c.get("paidOK") is False,
            "支付成功": c.get("paidOK"),
        }.get(dep):
            return
        if e.get("_miss"):
            if v.get("代价"):
                c["stop"] = True
            return finish("概率未通过")
        xs = self.select(a, e, sub, c, p)
        if c["locked"] is None:
            c["locked"] = xs
        r["targets"] = xs
        if xs:
            r["attrs"] = self.props(xs[0], v.get("计数状态", v.get("状态", "")))
        if v.get("条件"):
            filtered = [x for x in xs if self.passing(a, e, c, x)]
            r["bad"] = [x for x in xs if not any(t is x for t in filtered)]
            xs = filtered
            if not xs:
                if v.get("代价"):
                    c["stop"] = True
                return finish("条件不符")
        if e.get("_check_growth"):
            passed = self.growing_check(a, e, e["_idx"], c)
            if passed is None:
                return
            if not passed:
                if v.get("代价"):
                    c["stop"] = True
                return finish("概率未通过")
        if "代价" in v:
            c["paid"] = 0
            paid = self.pay(a, e, c)
            c["paidOK"] = paid
            self.emit(
                "支付成功" if paid else "支付失败",
                a,
                n=c["paid"],
                name=e.get("skillName"),
            )
            if not paid:
                mode = v.get("支付失败")
                if mode == "取消攻击":
                    a["cancel"] = self.round
                if mode != "失败分支":
                    c["stop"] = True
                return finish("支付失败")
            z["支付量"] = c["paid"]
            self.deaths()
            if min(u["hp"] for u in self.players) <= 0:
                return finish("支付致死")
            xs = [x for x in xs if live(x)]
        enemy = self.players[1 - a["side"]]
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
            z["反制"] = 1
            r["bad"] = xs
            self.emit("技能被反制", a, name=e.get("skillName"))
            return finish("被反制")
        self.hits[op] += 1
        if op == "复制牌效":
            if self.history[a["side"]]:
                self.queue.append((a, self.history[a["side"]], sub))
                r.update(ok=True, executed=True)
            return finish("无可复制效果" if not r["ok"] else "")
        self.history[a["side"]] = {k: y for k, y in e.items() if not k.startswith("_")}
        dur = e["duration"]
        span = e["span"]
        end = (
            max(1, self.round) + (span - 1 if dur == "指定回合数" else 0)
            if dur in ("本回合", "下一回合", "指定回合数")
            else self.r["rounds"]
        )
        if op in ("持续光环", "策略光环"):
            row = dict(
                e,
                end=end,
                uses=span if dur == "指定次数" else 10**9,
                value=self.calc(a, e, c, a),
            )
            if v.get("计算") == "持续":
                row["dynamic"] = (a, e, dict(c, results=list(c["results"])))
            a.setdefault("auras" if op == "持续光环" else "plans", []).append(row)
            r.update(ok=True, executed=True, good=xs)
            return finish()
        if not xs:
            z["无目标"] = 1
            return finish("没有目标")
        r["executed"] = True
        for x in xs:
            n = 0 if op == "伤害转移" else self.calc(a, e, c, x)
            good = self.one(a, e, sub, c, x, n, end, dur, span, z)
            r["good" if good else "bad"].append(x)
        r["ok"] = bool(r["good"])
        finish("" if r["ok"] else "被免疫" if z["免疫"] else "无实际变化")

    def one(self, a, e, sub, c, x, n, end, dur, span, z):
        op = e["op"]
        v = e.get("v", {})
        i = x["side"]
        self.step()

        def record(k, m):
            z[k] += m
            z["数值"] += m
            return bool(m)

        if self.protected(a, x):
            z["免疫"] += 1
            return False
        if op == "星级召唤":
            return self.summon_budget(a, e, i, n, z)
        if op == "空白出牌":
            if a["card"]["type"] != "角色" or len(self.actors) >= self.r["units"]:
                return False
            blank = dict(a["card"], effects=[])
            self.queue.appendleft(
                (
                    a,
                    dict(
                        op="生成出牌",
                        _card=blank,
                        _side=i,
                        _skill=e.get("skillName", ""),
                    ),
                    None,
                )
            )
            return record("生成", 1)
        if op in ("无法行动", "跳过回合"):
            key = (self.round + 1, i)
            if self.restrictions.get(key) != "跳过回合":
                self.restrictions[key] = op
            return record("赋予", 1)
        if op == "生成卡牌":
            return self.generate(a, e, x, n, z)
        if op == "伤害转移":
            return self.bind(a, e, c, x, end)
        if op in ("玩家伤害", "随从伤害", "百分比伤害"):
            dealt = self.hurt(
                a,
                x,
                n if op != "百分比伤害" else x["max"] * n / 100,
                z,
                skill=e.get("skillName", ""),
            )
            z["失血"] += dealt
            return record("伤害", dealt)
        if op == "治疗":
            return record("治疗", self.heal(a, x, n))
        if op == "丢弃":
            if not live(x) or x.get("card", {}).get("type") != "角色":
                return False
            # 先离场，死亡结算只扫描仍在场的随从。
            x.update(alive=False, discarded=self.round)
            self.log.append(f"{a['name']} 丢弃了 {x['name']}")
            return record("丢弃", 1)
        if op in ("消灭", "牺牲"):
            if op == "消灭" and (
                self.stat(x, "免疫消灭", True) or self.stat(x, "免疫", True)
            ):
                z["免疫"] += 1
                return False
            z["失血"] += x["hp"]
            x["hp"] = 0
            if op == "消灭":
                x["killer"] = a
            return record(op, 1)
        if op in ("驱散", "净化", *v2.OPS) and op not in (
            "强制攻击",
            "攻击策略",
            "状态免疫",
        ):
            return self.operate(a, e, c, x, n, z, end)
        if op == "强制攻击":
            if self.stat(x, "禁攻"):
                return False
            self.volley([x], dict(v, _skill=e.get("skillName", "")))
            return record("攻击", 1)
        if op in ("攻击策略", "状态免疫"):
            x["mods"].append(
                {
                    "key": op,
                    "n": 1,
                    "v": v,
                    "uses": span if dur == "指定次数" else 10**9,
                    "end": end,
                    "source": a if dur == "来源存活" else None,
                }
            )
            return record("赋予", 1)
        if op in ("召唤", "抽牌", "检索", "复活", "额外攻击", "回收"):
            if n <= 0:
                return False
            n = min(n, 50)
        before = (
            len(self.actors),
            len(self.hand[i]),
            len(self.deck[i]),
            len(x["mods"]),
            x["hp"],
            x["max"],
        )
        self.apply_one(a, e, sub, x, n, end, dur, span)
        actors, hand, deck, m, hp, mx = before
        if len(self.actors) > actors:
            self.count(self.actors[-1]["side"], "召唤", len(self.actors) - actors, a)
            return record("召唤", len(self.actors) - actors)
        if op in ("抽牌", "检索"):
            return record("抽牌", len(self.hand[i]) - hand)
        if op == "回收":
            return record("回收", len(self.deck[i]) - deck)
        if op in ("复活", "召唤"):
            return False
        if op == "生命变化":
            if hp > x["hp"]:
                z["失血"] += hp - max(0, x["hp"])
                self.emit("随从失血", x, n=hp - max(0, x["hp"]))
                self.emit("生命条件", x)
            return record("属性", x["max"] - mx)
        if op == "夺取随从":
            if i != x["side"]:
                self.emit("随从被夺取", x)
                return record("夺取", 1)
            return False
        if op in ("触发登场", "触发死亡"):
            return True
        if len(x["mods"]) == m:
            return False
        if v.get("计算") == "持续":
            x["mods"][-1]["dynamic"] = (a, e, dict(c, results=list(c["results"])))
        return record("护盾" if op == "护盾" else "属性", x["mods"][-1]["n"])

    def absorb(self, x, n, pay=False):
        for m in self.mods(x, "护盾"):
            t = min(n, m["n"])
            m["n"] -= t
            n -= t
            if t and not pay:
                m["uses"] -= 1
            if not n:
                break
        return n

    def heal(self, a, x, n):
        if self.protected(a, x):
            return 0
        if "card" not in x and n > 0 and self.sharing():
            half = num(n) // 2
            return self.heal_part(a, x, num(n) - half) + self.heal_part(
                a, self.players[1 - x["side"]], half
            )
        return self.heal_part(a, x, n)

    def heal_part(self, a, x, n):
        if n <= 0 or (x["hp"] <= 0 and self.sharing()) or self.stat(x, "禁疗", True):
            return 0
        old = x["hp"]
        super().heal(a, x, n)
        got = x["hp"] - old
        if got:
            self.count(a["side"], "治疗", got, a)
            self.emit("随从治疗" if "card" in x else "玩家治疗", x, n=got)
            self.log.append(f"{x['name']} 治疗 {got}")
        return got

    def damage(self, a, x, n, z=None, sid=""):
        if n <= 0 or x["hp"] <= 0:
            return 0
        if self.stat(x, "免疫伤害", True) or self.stat(x, "免疫", True):
            if z is not None:
                z["免疫"] += 1
            self.log.append(x["name"] + " 免疫伤害")
            return 0
        n = max(
            0,
            num(n)
            + self.stat(x, "易伤")
            - max(0, self.stat(x, "减伤", True) - self.stat(x, "破甲")),
        )
        remain = self.absorb(x, n)
        if z is not None:
            z["溢出"] = max(0, remain - x["hp"])
        if z is not None:
            z["消耗护盾"] += n - remain
        if n > remain:
            self.log.append(f"{x['name']} 护盾抵挡 {n - remain}")
        if remain >= x["hp"] and self.stat(x, "不屈", True):
            remain = x["hp"] - 1
        dealt = min(x["hp"], remain)
        if not dealt:
            return 0
        x["hp"] -= dealt
        if not x["hp"]:
            x["killer"] = a
        if "card" in a:
            a["damage"] += dealt
        self.players[a["side"]]["damage"] += dealt
        self.count(a["side"], "伤害", dealt, a)
        if sid:
            self.stats["状态伤害"] += dealt
        self.log.append(f"{a['name']} → {x['name']} 实伤 {dealt} 剩余 {x['hp']}")
        if "card" in x:
            self.emit("随从受伤", x, n=dealt, sid=sid, attacker=a)
        self.emit("随从失血" if "card" in x else "玩家失血", x, n=dealt, sid=sid)
        self.emit("生命条件", x)
        self.tick(x, "受伤后", a)
        return dealt

    def consume(self, x, s):
        if not any(t is s for t in x.get("states", [])):
            return
        if s["d"]["uses"]:
            s["left"] -= 1
            if s["left"] <= 0:
                self.remove(x, s, s["n"], "耗尽")
                return
        self.decay(x, s, "生效后")

    def decay(self, x, s, when):
        d = s["d"]
        if d["decay"] == when:
            n = math.ceil(s["n"] * d["loss"] / 100) if d["percent"] else d["loss"]
            if n:
                self.remove(x, s, n, "衰减")

    def tick(self, x, when, other=None):
        for s in self.status(x):
            if self.hook(x, s, when, other):
                self.consume(x, s)
            self.decay(x, s, when)

    def hook(self, x, s, when, other=None):
        fired = False
        for h in s["d"]["hooks"]:
            if h["when"] != when:
                continue
            self.step()
            to = h["to"]
            t = {
                "持有者": x,
                "施加者": s["src"],
                "事件来源": other,
                "己方玩家": self.players[x["side"]],
                "敌方玩家": self.players[1 - x["side"]],
            }[to]
            if t is None:
                continue
            fired = True
            self.queue.append(
                (s["src"], {"op": "状态触发", "_hook": (x, s, h, t, s["n"])}, x)
            )
        return fired

    def fire(self, job):
        x, s, h, t, layers = job
        if not live(t):
            return
        a = s["src"]
        if self.protected(a, t):
            return
        op = h["op"]
        n = h["n"] * layers
        self.trail.append(s["d"]["name"] + op)
        self.log.append(f"{x['name']} · {s['d']['name']} ×{layers} {op}")
        self.status_hits[s["d"]["name"]] += 1
        self.current = s["skill"]
        self.emit("状态触发", x, sid=s["id"], n=n)
        if op == "伤害":
            self.hurt(
                a,
                t,
                n,
                sid=s["id"],
                kind="反伤"
                if h["when"] == "受伤后" and h["to"] == "事件来源"
                else "状态",
                skill=s["d"]["name"],
            )
        elif op == "反击":
            if "card" in x:
                self.hurt(
                    x,
                    t,
                    self.attack(x) * n,
                    sid=s["id"],
                    kind="反击",
                    skill=s["d"]["name"],
                )
        elif op == "治疗":
            self.heal(a, t, n)
        elif op == "施加状态":
            self.give(a, t, h["state"], n)
        elif op == "消耗状态":
            for m in self.status(t, h["state"]):
                n -= self.remove(t, m, n, "消耗")
                if n <= 0:
                    break
        elif op == "攻击变化" and "card" in t:
            t["atk"] += n
            t["permanent_delta"] = t.get("permanent_delta", 0) + n
        elif op == "生命变化":
            t["max"] = max(0, t["max"] + n)
            t["hp"] = min(t["max"], t["hp"] + n)
        elif op == "护盾":
            self.shield(t, n)

    def shield(self, x, n):
        x["mods"].append(
            {
                "key": "护盾",
                "n": max(0, n),
                "uses": 10**9,
                "source": None,
                "end": self.r["rounds"],
            }
        )

    def resize(self, x, s, diff):
        inc = diff * s["d"]["mods"].get("生命变化", 0)
        if inc:
            x["max"] = max(0, x["max"] + inc)
            x["hp"] = min(x["max"], x["hp"] + max(0, inc))
        if diff:
            self.emit("层数变化", x, n=diff, sid=s["id"])

    def remove(self, x, s, n, why):
        if not any(t is s for t in x.get("states", [])):
            return 0
        n = min(n, s["n"])
        if n <= 0:
            return 0
        gone = n == s["n"]
        if gone:
            x["states"] = [t for t in x["states"] if t is not s]
            self.hook(x, s, "消失")
            if why == "到期":
                self.hook(x, s, "到期")
                self.emit("状态到期", x, n=n, sid=s["id"])
                self.wake("状态到期", x, s["id"])
            self.emit("失去状态", x, n=n, sid=s["id"])
        if why in ("净化", "驱散"):
            self.emit("状态" + why, x, n=n, sid=s["id"])
        s["n"] -= n
        self.resize(x, s, -n)
        self.log.append(f"{x['name']} {why} {s['d']['name']} −{n}")
        return n

    def give(self, a, x, sid, n, end=None, bound=False, z=None, transfer=False):
        if self.protected(a, x):
            return 0
        d = self.states[sid]
        if not d["enabled"] or d["scope"] not in (
            "通用",
            "玩家" if "card" not in x else "随从",
        ):
            return 0
        if d["immune"]:
            for m in self.mods(x, "状态免疫"):
                v = m["v"]
                if v.get("状态", sid) == sid and v.get("类别", "全部") in (
                    "全部",
                    d["kind"],
                ):
                    m["uses"] -= 1
                    if z is not None:
                        z["免疫"] += 1
                    return 0
            for q in self.status(x):
                protect = q["d"].get("protect")
                if q["d"]["mods"].get("庇护") and (
                    protect == sid if protect else d["kind"] == "负面"
                ):
                    self.consume(x, q)
                    if z is not None:
                        z["免疫"] += 1
                    return 0
        stack = d["stack"]
        prior = self.status(x, sid)
        s = prior[0] if prior and stack != "独立" else None
        if end is None:
            end = (
                max(1, self.round) + d["turns"] - 1 if d["turns"] else self.r["rounds"]
            )
        fresh = not s
        if fresh:
            check(len(x.setdefault("states", [])) < 128, "状态数量超限 " + x["name"])
            s = {
                "id": sid,
                "d": d,
                "n": 0,
                "end": end,
                "src": a,
                "bound": bound or d["bound"],
                "left": d["uses"],
                "skill": self.current,
                "side": a["side"],
            }
            x["states"].append(s)
        old = s["n"]
        oldend = s["end"]
        if transfer:
            n = min(n, d["cap"] - old)
        if n <= 0:
            if fresh:
                x["states"].pop()
            return 0
        if not fresh:
            if d["refresh"] == "刷新":
                s.update(
                    src=a, skill=self.current, side=a["side"], bound=bound or d["bound"]
                )
                s["end"] = end
                s["left"] = d["uses"]
            elif d["refresh"] == "延长":
                s["end"] += max(1, end - max(1, self.round) + 1)
        s["n"] = min(
            d["cap"],
            old + n
            if transfer or stack in ("增加", "独立")
            else max(old, n)
            if stack == "较高"
            else n,
        )
        diff = s["n"] - old
        self.resize(x, s, diff)
        if diff or s["end"] != oldend:
            self.log.append(f"{x['name']} 获得 {d['name']} ×{s['n']}")
            self.emit("获得状态", x, n=diff, sid=sid)
            fired = self.hook(x, s, "获得")
            if old < d["threshold"] <= s["n"]:
                fired = self.hook(x, s, "达标") or fired
            if fired:
                self.consume(x, s)
        if z is not None and not diff and oldend != s["end"]:
            z["刷新"] += 1
        return diff

    def operate(self, a, e, c, x, n, z, end):
        op = e["op"]
        v = e.get("v", {})
        sid = v.get("状态", "")
        kind = v.get("类别", "全部")
        if op == "净化":
            kind = "负面"
        rows = self.status(x, sid, kind)
        if op in ("状态计数", "状态检测"):
            z["数值"] += sum(s["n"] for s in rows)
            return bool(rows)
        if "公式" in v and n <= 0 and op != "状态引爆":
            return False
        if op in ("状态增加", "施加状态"):
            if op == "状态增加" and not rows:
                return False
            if not n and "公式" not in v:
                n = self.states[sid]["initial"]
            refresh_before = z["刷新"]
            diff = self.give(
                a,
                x,
                sid,
                n,
                None if e["duration"] in ("立即", "来源存活", "指定次数") else end,
                e["duration"] == "来源存活",
                z,
            )
            z["层数"] += max(0, diff)
            z["数值"] += diff
            return bool(diff or z["刷新"] > refresh_before)
        count = v.get("清除数量", 0) or 1000
        changed = 0
        if op in ("驱散", "净化") and not sid:
            for m in list(x["mods"]):
                negative = m["key"] in ("沉默", "禁攻") or m["n"] < 0
                if kind not in ("全部", "负面" if negative else "正面"):
                    continue
                if m["key"] == "生命变化":
                    x["max"] -= m["n"]
                    x["hp"] = min(x["max"], x["hp"])
                x["mods"].remove(m)
                changed += 1
                if changed >= count:
                    return True
            for key in ["auras", "plans"]:
                for m in list(x.get(key, [])):
                    if kind in ("全部", "负面" if m["value"] < 0 else "正面"):
                        x[key].remove(m)
                        changed += 1
                        if changed >= count:
                            return True
        for s in rows:
            if changed >= count:
                break
            d = s["d"]
            amount = min(s["n"], n) if n > 0 and op != "状态引爆" else s["n"]
            if op == "净化" and not d["clean"]:
                continue
            if op in ("驱散", "移除状态") and not d["dispel"]:
                continue
            if op in ("状态延长", "状态缩短", "状态刷新"):
                s["end"] = (
                    max(1, self.round) + (d["turns"] or self.r["rounds"]) - 1
                    if op == "状态刷新"
                    else s["end"] + (1 if op == "状态延长" else -1) * max(1, n)
                )
                if s["end"] < self.round:
                    self.remove(x, s, s["n"], "到期")
                changed += 1
                continue
            if op == "状态引爆":
                if not d["burst"]:
                    continue
                power = amount * n
                action = v.get("引爆效果", "伤害")
                if action == "伤害":
                    dealt = self.hurt(
                        a, x, power, z, s["id"], skill=e.get("skillName", "")
                    )
                    z["伤害"] += dealt
                    z["失血"] += dealt
                elif action == "治疗":
                    z["治疗"] += self.heal(a, x, power)
                elif action == "护盾":
                    self.shield(x, power)
                    z["护盾"] += power
                elif "card" in x:
                    x["atk"] += power
                    x["permanent_delta"] = x.get("permanent_delta", 0) + power
                    z["属性"] += power
            if op == "状态转换":
                amount = self.give(a, x, v["转为"], amount, z=z, transfer=True)
                if not amount:
                    continue
                z["层数"] += amount
            if op in ("状态转移", "状态夺取", "状态复制", "状态扩散"):
                copy = op in ("状态复制", "状态扩散")
                if not d["copy" if copy else "move"]:
                    continue
                to = v.get("去向", "敌方随从" if op == "状态扩散" else "自身")
                dest = (
                    c.get("locked")
                    if to == "锁定"
                    else self.previous(c, v)["targets"]
                    if to == "前项"
                    else self.targets(a, {"target": to, "order": "全部"}, None)
                )
                total = 0
                for t in dest or []:
                    if t is x or not live(t) or self.protected(a, t):
                        continue
                    got = self.give(
                        s["src"], t, s["id"], amount, s["end"], s["bound"], z, True
                    )
                    total += got
                    if got and op != "状态扩散":
                        break
                if not total:
                    continue
                z["层数"] += total
                if copy:
                    changed += 1
                    z["数值"] += total
                    continue
                amount = total
            taken = self.remove(x, s, amount, op)
            if taken:
                changed += 1
                z["消耗层数"] += taken
                z["数值"] += taken
        return bool(changed)

    def policy(self, u, override):
        from .battle import matches

        plans = []
        for a in self.actors:
            if (
                self.protected(a, u)
                or not a.get("plans")
                or not a["alive"]
                or self.stat(a, "沉默")
            ):
                continue
            for p in a["plans"]:
                if (
                    p["uses"] > 0
                    and p["end"] >= self.round
                    and u["side"] in self.sides(a, p)
                    and matches(u["card"], p)
                    and self.satisfies(u, p)
                    and (p["target"] != "自身" or u is a)
                    and (p["target"] != "其他己方随从" or u is not a)
                ):
                    plans.append((p["v"], p))
        for s in self.status(u):
            d = s["d"]
            if d["plan"] and (
                d["chance"] == 100 or self.rng.random() * 100 < d["chance"]
            ):
                plans.append((dict(d, 策略=d["plan"], 优先级=d["priority"]), s))
        plans.extend((m["v"], m) for m in self.mods(u, "攻击策略"))
        if override and override.get("策略"):
            return override
        if not plans:
            return {}
        _, (v, m) = max(
            enumerate(plans), key=lambda p: (p[1][0].get("优先级", 50), p[0])
        )
        if "d" in m:
            self.consume(u, m)
        else:
            m["uses"] -= 1
        return v

    def opponent(self, u, override=None):
        i = u["side"]
        p = self.players[1 - i]
        v = self.policy(u, override)
        plan = v.get("策略", "默认攻击")
        us = sorted(
            [x for x in self.units() if live(x) and not self.stat(x, "潜行")],
            key=lambda t: t["id"],
        )
        foes = [x for x in us if x["side"] != i]
        if plan == "停止攻击":
            return None
        if plan == "攻击己方玩家":
            return self.players[i]
        if plan in ("混乱", "随机友军"):
            choices = [
                x for x in us if x is not u and (plan == "混乱" or x["side"] == i)
            ]
            return self.rng.choice(
                choices + [self.players[i]]
                if plan == "随机友军"
                else choices + self.players
            )
        for key, priority in [("嘲讽", 90), ("守护", 75), ("标记", 40)]:
            if v.get("优先级", 50 if plan != "默认攻击" else 0) > priority:
                continue
            forced = [x for x in foes if self.stat(x, key)]
            if forced:
                return forced[0]
        if not foes and plan.startswith("指定") and v.get("回退") == "停止攻击":
            return None
        if plan == "直接攻击" or not foes:
            return p
        if plan == "随机敌方目标":
            return self.rng.choice(foes + [p])
        if plan == "随机随从":
            return self.rng.choice(foes)
        if plan == "最晚登场":
            return foes[-1]
        if plan.startswith(("攻击", "生命", "稀有度")):
            pool = [
                x
                for x in foes
                if not plan.startswith("稀有度") or x["card"].get("star")
            ]
            if pool:
                return (max if plan.endswith("最高") else min)(
                    pool,
                    key=lambda x: (
                        self.attack(x)
                        if plan.startswith("攻击")
                        else x["hp"]
                        if plan.startswith("生命")
                        else x["card"]["star"]
                    ),
                )
        if plan.startswith("指定"):
            for t in foes:
                if (
                    (plan == "指定状态" and self.layers(t, v["策略状态"]))
                    or (
                        plan == "指定标签"
                        and v["策略标签"] in t["card"].get("tags", [])
                    )
                    or (plan == "指定单位" and t["name"] == v["指定单位"])
                ):
                    return t
            if v.get("回退") == "直接攻击":
                return p
            if v.get("回退") == "停止攻击":
                return None
        return foes[0]

    def volley(self, us, override=None):
        locks = []
        batch = []
        for u in sorted(us, key=lambda a: a["id"]):
            if (self.round, u["side"]) in self.restrictions or u.get(
                "cancel"
            ) == self.round:
                continue
            if self.stat(u, "禁攻", True) or (
                override is None and u["id"] not in getattr(self, "eligible", {u["id"]})
            ):
                continue
            for _ in range(
                1
                if override is not None
                else 1 + max(0, min(50, self.stat(u, "额外攻击", True)))
            ):
                t = self.opponent(u, override)
                if not t:
                    continue
                self.step()
                self.emit("目标确定", u, target=t)
                locks.append((u, t, u["side"], t["side"]))
        # Reactions to target selection may invalidate an attack. Never recursively
        # run settle from a forced attack that is itself a queued skill.
        if override is None and self.queue:
            self.settle()
            if self.done:
                return
        for u, t, side, other in locks:
            if not live(u) or u["side"] != side or self.stat(u, "禁攻"):
                continue
            if not live(t) or t["side"] != other or self.stat(t, "潜行"):
                t = self.opponent(u, {"策略": "默认攻击"})
                if not t:
                    continue
            batch.append(
                (
                    u,
                    t,
                    self.attack(u),
                    self.stat(u, "生命窃取", True),
                    self.stat(u, "穿透"),
                )
            )
            self.stat(u, "攻击变化", True)
        drains = [0, 0]
        for u, t, n, drain, through in batch:
            self.log.append(f"{u['name']} 攻击 {t['name']} · {n}")
            self.stats["攻击总值"] += n
            self.stats["攻击次数"] += 1
            self.stats["打向随从"] += n * int("card" in t)
            before = t["hp"]
            z = Counter()
            receivers = []
            dealt = self.hurt(
                u,
                t,
                n,
                z,
                kind="普通攻击" if override is None else "强制攻击",
                receivers=receivers,
                skill=(override or {}).get("_skill", ""),
            )
            over = (z["溢出"] if before else n) if not t["hp"] else 0
            if over and through and "card" in t:
                dst = self.players[t["side"]]
                if any(
                    s["d"]["pierce"] == "下一随从"
                    for s in self.status(u)
                    if s["d"]["mods"].get("穿透")
                ):
                    dst = next(
                        (
                            x
                            for x in self.units()
                            if x["side"] == t["side"]
                            and live(x)
                            and not self.stat(x, "潜行")
                        ),
                        dst,
                    )
                dealt += self.hurt(u, dst, over, kind="穿透")
            else:
                self.stats["溢出"] += over
            self.emit("普攻命中", u, n=dealt, target=t)
            if not z["转移"] and not z["分摊"]:
                receivers = [(t, dealt)]
            for rx, amt in receivers:
                self.emit("受到攻击", rx, n=amt, attacker=u)
            if drain:
                drains[u["side"]] += dealt
            self.tick(u, "攻击后", t)
            for rx, _ in receivers:
                self.tick(rx, "受击后", u)
            self.wake("攻击后", u)
        for i, n in enumerate(drains):
            p = self.players[i]
            if n and live(p) and self.sharing():
                self.heal(dict(side=i, heal=0), p, n)
            elif n and live(p) and not self.stat(p, "禁疗"):
                gain = min(p["max"] - p["hp"], n)
                p["hp"] += gain
                p["heal"] += gain
                self.count(i, "治疗", gain)
                self.emit("玩家治疗", p, n=gain) if gain else None

    def strike(self):
        self.volley(self.units())
        for a in self.actors:
            for aura in a.get("auras", []):
                aura["uses"] -= 1
            for key in ("沉默", "生命变化"):
                self.stat(a, key, True)
        self.settle()

    def settle(self):
        self.chain.clear()
        self.deaths()
        while self.queue and min(x["hp"] for x in self.players) > 0:
            self.step()
            a, e, sub = self.queue.popleft()
            sig = (
                a["id"],
                e.get("_idx", e["op"]),
                sub and sub.get("id"),
                tuple(x["hp"] for x in self.players),
                len(self.actors),
                tuple(map(len, self.deck)),
            )
            self.chain[sig] += 1
            check(
                self.chain[sig] <= 128, "疑似循环牌效 · " + " → ".join(self.trail[-6:])
            )
            if "_card" in e:
                self.play_temp(a, e)
            elif "_hook" in e:
                self.fire(e["_hook"])
                self.current = ""
            else:
                self.resolve(a, e, sub)
            self.deaths()
        self.done = min(x["hp"] for x in self.players) <= 0

    def play(self):
        try:
            r = super().play()
        except Rule as err:
            err.trace = self.trail[-16:]
            raise
        finally:
            self.chances.clear()

        def details(x):
            return {
                "name": x["name"],
                "side": x["side"],
                "hp": max(0, x["hp"]),
                "maximum": x["max"],
                "shield": self.stat(x, "护盾"),
                "atk": self.attack(x) if "card" in x else 0,
                "states": [
                    s["d"]["kind"] + "·" + s["d"]["name"] + "×" + str(s["n"])
                    for s in self.status(x)
                ]
                + [
                    m["key"]
                    for m in x["mods"]
                    if any(t is m for t in self.mods(x, m["key"]))
                    and m["key"] != "护盾"
                ],
            }

        for row, x in zip(r["actors"], self.actors):
            if "discarded" in x:
                row["discarded"] = True
            row.update(
                details(x),
                turns=x.get("discarded", x.get("died", self.round)) - x["born"] + 1,
                unit=x["card"]["type"] == "角色",
            )
        r.update(
            players=list(map(details, self.players)),
            metrics=dict(self.stats),
            effects=self.records,
            statuses=dict(self.status_hits),
        )
        if self.snap.get("version", 3) >= 4:
            r.update(generated=self.generated, transfers=self.transfers)
        return r
