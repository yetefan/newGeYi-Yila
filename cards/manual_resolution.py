"""手动对战结算。公开亮牌由生成器挂起，计时和推进仅由 Match 控制。"""
from .manual_effects import ACTIONS, UNITS, STATUS, TIMED
from .manual_modifiers import Modifiers
from .core import Rule


class Resolution(Modifiers):
    def board(self):
        return self.sides[0].rear + self.front + self.sides[1].rear

    def ordered(self, sources):
        return sorted(sources, key=lambda c: (c.owner != self.active, c.arrival))

    def targets(self, card, effect, selected=None, preview=False):
        target = effect["target"]
        if target == "自身":
            return [card] if card in self.board() else []
        if target=="触发随从":
            return [c for c in self.board() if c.id==selected and c.type in UNITS
                    and (not effect.get("triggerTag") or effect["triggerTag"] in c.tags)
                    and (c is card or not self.passive(c,"外卡免疫"))]
        seats = [card.owner, 1-card.owner]
        if "双方" not in target:
            seats = [seats[int("敌方" in target)]]
        if target.endswith("玩家"):
            return [self.sides[i].home for i in seats]
        units = [c for c in self.board() if c.owner in seats and c.type in UNITS
                 and (c is card or not self.passive(c,"外卡免疫"))
                 and not (target.startswith("其他") and c is card)]
        if effect.get("adjacent"):
            row = self.front if card in self.front else self.sides[card.owner].rear
            units = [c for c in units if card in row and c in row and abs(row.index(card)-row.index(c)) == 1]
        if effect.get("name"):
            units = [c for c in units if c.name == effect["name"]]
        if effect.get("tag"):
            units = [c for c in units if effect["tag"] in c.tags]
        lane = effect["lane"]
        if lane != "全部":
            units = [c for c in units if (c in self.front) == (lane == "前线")]
        if effect["op"]=="强制攻击":
            units=[t for t in units if not t.attacks and not t.bonuses.get("禁攻") and self.attack_targets(t)]
        order = effect["order"]
        if preview or order == "全部":
            return units
        if order == "指定":
            return [c for c in units if c.id == selected]
        units.sort(key=lambda c: c.arrival)
        if order == "随机":
            self.rng.shuffle(units)
        elif order == "最晚":
            units.reverse()
        elif order != "最早":
            units.sort(key=lambda c: c.hp if order.startswith("生命") else c.atk,
                       reverse=order.endswith("最高"))
        return units[:effect["count"]]

    def manual_targets(self, source, when):
        # 仅用提交前已知的条件筛选。依赖前项结果时仍在真实结算时检查。
        lines = [e for e in source.effects if e["when"] == when]
        pick = next((e for e in lines if e.get("order") == "指定"), None)
        if not pick:
            return None
        candidates = self.targets(source, pick, preview=True)
        if pick is not lines[0] or not pick.get("v", {}).get("条件"):
            return [t.id for t in candidates]
        actor = {"name": source.name, "card": source}
        ids = []
        for t in candidates:
            try:
                if self.math.passing(actor, pick, {}, t):
                    ids.append(t.id)
            except Rule:
                continue
        return ids

    def enqueue(self, sources, timing, selected=None):
        for c in self.ordered(sources):
            groups = {}
            triggers = timing(c)
            for i, e in enumerate(c.effects):
                if e["when"] in triggers and not c.silent and not c.bonuses.get("沉默"):
                    # 同一次打出按入队时的在场随从比较，前项清场不能切到另一分支。
                    if self.sides[c.owner].home.hp>e.get("thresholdHP",99):
                        continue
                    if "wait" in e:
                        self.ages[c.id,i]+=1
                        if self.ages[c.id,i]!=e["wait"]:
                            continue
                    if "interval" in e:
                        self.ages[c.id,i]+=1
                        if self.ages[c.id,i]%e["interval"]:
                            continue
                    if "compare" in e:
                        left, right, relation = e["compare"]
                        diff = sum((left in u.tags) - (right in u.tags)
                                   for u in self.board() if u.type in UNITS and u.hp > 0)
                        if relation != ("大于" if diff > 0 else "小于" if diff < 0 else "等于"):
                            continue
                    self.jobs.append((c, i, e, selected, groups.setdefault(e["when"], {})))

    def enter(self, card):
        self.serial += 1
        card.arrival = self.serial
        card.fresh = True
        self.refresh()
        self.enqueue(self.board(), lambda c: (
            "登场时" if c is card else "", "友方登场" if c.owner == card.owner else "敌方登场"),card.id)

    def deaths(self, dead):
        for c in self.ordered(self.board() + dead):
            groups = {}
            for i, e in enumerate(c.effects):
                if c.silent or c.bonuses.get("沉默"):
                    continue
                for d in self.ordered(dead):
                    if e["when"] in ("死亡时" if c is d else "",
                                      "友方死亡" if c.owner == d.owner else "敌方死亡"):
                        self.jobs.append((c, i, e, None, groups.setdefault((d, e["when"]), {})))

    def check_tasks(self):
        for seat in (self.active, 1-self.active):
            home = self.sides[seat].home
            task = home.quest
            if not task or task["done"] or home.silent:
                continue
            key = (seat, home.name, task["metric"], task["threshold"])
            task["progress"] = min(task["threshold"], self.tally[seat, task["metric"]])
            if task["progress"] == task["threshold"]:
                task["done"] = True
                if key not in self.completed:
                    self.completed.add(key)
                    self.log("任务完成", home, task["metric"])
                    self.enqueue([home], lambda c: ("任务完成",))

    def resolve(self):
        # 每次出队都按当前战场重选合法对象。死亡和新登场产生的任务排至队尾。
        for _ in range(512):
            if self.result:
                return
            self.check_tasks()
            if not self.jobs:
                return
            c, i, e, selected, context = self.jobs.popleft()
            if c.silent:
                continue
            if (c not in self.board() and c.type not in ("事件", "反制")
                    and e["when"] not in ("死亡时", "友方死亡", "敌方死亡")):
                continue
            key = (c.id, i)
            previous = context.copy()
            context.clear()
            if e["when"] != "主动" and e.get("limit") and self.uses[key] >= e["limit"]:
                continue
            if e.get("turnLimit") and self.uses[key, self.turn] >= e["turnLimit"]:
                continue
            dependency = e.get("dependency")
            if dependency=="丢弃" and not previous.get("丢弃"):
                continue
            if dependency == "实伤" and not previous.get("伤害"):
                continue
            if dependency in ("成功", "失败") and bool(previous.get("成功")) != (dependency == "成功"):
                continue
            if e.get("chance", 100) < 100 and self.rng.randrange(100) >= e["chance"]:
                continue
            targets = self.targets(c, e, selected)
            if e.get("share"):
                targets = [t for t in targets if t in previous.get("targets", [])]
            actor = {"name": c.name, "card": c}
            try:
                if e["op"] == "持续光环":
                    if self.math.passing(actor, e, previous, c):
                        n = self.math.calc(actor, e, previous, c)
                        self.add_modifier(c, None, e, n)
                        self.uses[key] += 1
                        if e.get("turnLimit"):
                            self.uses[key, self.turn] += 1
                        self.refresh()
                        self.log("持续光环", c, e["target"])
                        context.update(成功=1, 数值=n)
                    continue
                targets = [t for t in targets if self.math.passing(actor, e, previous, t)]
                if not targets:
                    continue
                values = {}
                if "公式" in e.get("v", {}):
                    lo, hi = e["range"]
                    for t in targets:
                        values[t] = max(lo, min(hi, self.math.calc(actor, e, previous, t)))
            except Rule:
                self.log("公式无效", c)
                continue
            if "pay" in e:
                home=self.sides[c.owner].home
                if home.hp<=e["pay"]:
                    self.log("代价不足",c)
                    continue
                self.log("支付生命",c,home.name,e["pay"])
                self.damage([(home,e["pay"])])
            first_attack=targets[0].atk or 0
            self.uses[key] += 1
            if e.get("turnLimit"):
                self.uses[key, self.turn] += 1
            pos = len(self.events)
            self.apply(c, e, targets, values)
            self.refresh()
            rows = self.events[pos:]
            loss = sum(row.get("actual", 0) for row in rows if row["action"] == "伤害")
            gain = sum(row.get("amount") or 0 for row in rows)
            ok = bool(rows)
            if e["op"] == "消灭":
                ok = any(row["action"] == "消灭" for row in rows)
            elif e["op"] in ("随从伤害", "玩家伤害", "百分比伤害"):
                ok = bool(loss)
            elif e["op"] in ("治疗", "护盾"):
                ok = bool(gain)
            context.update(目标攻击=first_attack,丢弃=sum(r["action"]=="丢弃" for r in rows),
                           targets=targets, 人数=len(targets), 成功=int(ok), 伤害=loss,
                           治疗=gain if e["op"] == "治疗" else 0, 护盾=gain if e["op"] == "护盾" else 0,
                           数值=values.get(targets[0], e.get("value", 0)))
        if self.jobs and not self.result:
            self.jobs.clear()
            self.log("连锁中止", self.sides[self.active].home)

    def remove_unit(self, c):
        row = self.front if c in self.front else self.sides[c.owner].rear
        row.remove(c)

    def spawn(self, seat, definition, source):
        p = self.sides[seat]
        if len(p.rear) >= 5:
            return
        c = self.make(seat, definition)
        p.rear.append(c)
        self.enter(c)
        self.tally[seat, "累计召唤"] += 1
        self.log("召唤", source, c.name)
        self.events[-1]["targetId"] = c.id

    def acquire(self, seat, e, n):
        def match(d):
            kind = "角色" if d["type"] in UNITS else d["type"]
            return (("stars" not in e or self.catalog.get(d["name"],{}).get("star")==e["stars"])
                      and ("anyTags" not in e or set(e["anyTags"]).intersection(d.get("tags",())))
                      and kind != "场地" and kind == e.get("目标类型", kind)
                    and d["name"] == e.get("目标卡名", d["name"])
                    and ("目标标签" not in e or e["目标标签"] in d.get("tags", ())))

        p = self.sides[seat]
        if e["op"] == "检索":
            cards = [c for c in reversed(p.deck) if match(c.base)][:n]
            for card in cards:
                p.deck.remove(card)
                self.tally[seat, "累计抽牌"] += 1
                self.receive(seat, card)
            return len(cards)
        pool = list({d["name"]: d for d in self.catalog.values() if match(d)}.values())
        if not pool:
            return 0
        picks = self.rng.choices(pool, k=n) if e["repeat"] else self.rng.sample(pool, min(n, len(pool)))
        for definition in picks:
            self.receive(seat, self.make(seat, definition))
        return len(picks)

    def split_field(self, target, n):
        if target.type=="场地" and self.sharing() and n>1:
            return [(target,n-n//2),(self.sides[1-target.owner].home,n//2)]
        return [(target,n)]

    def star_summon(self,source,seat,budget):
        slots=5-len(self.sides[seat].rear)
        pool={}
        for d in self.catalog.values():
            if d["type"] in UNITS and d.get("star"):
                pool.setdefault(d["star"],[]).append(d)
        # 只从余位仍可补齐星数的分支中抽取。
        possible=[{0}]
        for _ in range(slots):
            possible.append({0}|{s+k for s in possible[-1] for k in pool})
        if budget not in possible[slots]:
            return
        while budget:
            slots-=1
            k=self.rng.choice(sorted(k for k in pool if budget-k in possible[slots]))
            self.spawn(seat,self.rng.choice(pool[k]),source)
            budget-=k

    def apply(self, source, effect, targets, values=None):
        values = values or {}
        op, default, ref = effect["op"], effect.get("value", 0), effect.get("ref")
        if op in ("随从伤害", "玩家伤害", "百分比伤害", "消灭"):
            hits = []
            parts=[]
            for t in targets:
                n = values.get(t, default)
                if (t.type=="场地" and source.type=="事件" and t.owner==source.owner and
                        any(m.target is t and m.effect.get("transferTag") in source.tags
                            for m in self.mods if "transferTag" in m.effect)):
                    t=self.sides[1-t.owner].home
                    self.log("伤害转移",source,t.name)
                value = (t.maximum*n+50)//100 if op == "百分比伤害" else n
                parts.extend(self.split_field(t,value))
            remaining={}
            for t,value in parts:
                loss = (0 if t.indestructible or t.bonuses.get("免疫") or t.bonuses.get("免疫消灭") else t.hp) if op == "消灭" else t.absorb(value)
                self.log(("消灭" if loss else "免疫消灭") if op == "消灭" else "伤害",
                         source, t.name, 0 if op == "消灭" else loss)
                self.events[-1]["targetId"] = t.id
                actual = min(remaining.get(t,t.hp),loss)
                remaining[t]=remaining.get(t,t.hp)-actual
                self.events[-1]["actual"] = actual
                if op != "消灭":
                    self.tally[source.owner, "累计伤害"] += actual
                hits.append((t, loss))
            self.damage(hits)
            return
        for t in targets:
            if self.result:
                return
            p = self.sides[t.owner]
            n = values.get(t, default)
            value = None
            if op == "治疗":
                for recipient,amount in self.split_field(t,n):
                    old=recipient.hp
                    recipient.heal(amount)
                    value=recipient.hp-old
                    self.tally[source.owner,"累计治疗"]+=value
                    self.log("治疗",source,recipient.name)
                    self.events[-1].update(targetId=recipient.id,amount=value)
                continue
            elif op in TIMED or op == "施加状态":
                if not self.add_modifier(source, t, effect, n):
                    continue
                if op == "护盾":
                    value = n
            elif op=="驱散":
                def purge(m):
                    if m.target is not t and not (m.source is t and m.effect["op"]=="持续光环"):
                        return False
                    name=m.effect.get("status")
                    negative=(STATUS[name]["kind"]=="负面" if name else m.value<0 or
                              m.effect["op"]=="禁攻" or m.effect.get("plan")=="攻击己方玩家")
                    return effect["category"] in ("全部","负面" if negative else "正面")
                if not any(map(purge,self.mods)):
                    continue
                self.remove_modifiers(purge)
            elif op in ("移除状态", "净化"):
                def matches(m):
                    name = m.effect.get("status")
                    return m.target is t and name and (
                        STATUS[name]["kind"] == "负面" if op == "净化" else name == effect["status"])
                if not any(matches(m) for m in self.mods):
                    continue
                self.remove_modifiers(matches)
            elif op == "生命变化" and n > 0:
                t.boost(n)
            elif op in ("生命变化", "生命上限变化"):
                t.resize(max(1, t.maximum+n))
            elif op == "类型转换":
                t.type = ref
            elif op == "场地转换":
                new = self.make(t.owner, self.catalog[ref])
                new.hp, new.maximum = t.hp, t.maximum
                p.rear[p.rear.index(t)] = p.home = new
                t = new
            elif op == "临时费用":
                p.grant(n)
            elif op == "费用上限":
                p.grow(n)
            elif op in ("生成卡牌", "检索"):
                value = self.acquire(t.owner, effect, n)
                if not value:
                    continue
            elif op == "抽牌":
                self.draw(t.owner, n)
            elif op == "强制弃牌":
                if not p.hand:
                    continue
                for _ in range(min(n, len(p.hand))):
                    item = self.rng.choice(p.hand)
                    p.hand.remove(item)
                    p.armed.pop(item.id, None)
                    p.discard.append(item)
                    self.log("弃牌", item)
            elif op == "沉默":
                self.remove_modifiers(lambda m: m.target is t or
                                      (m.source is t and m.effect["op"] == "持续光环"))
                t.applied = 0
                t.shield = t.reduce = 0
                t.immune = t.indestructible = t.guard = False
                t.silent = True
                t.atk = t.base["atk"]
                t.resize(t.base["hp"])
            elif op=="变形":
                row=self.front if t in self.front else p.rear
                new=self.make(t.owner,self.catalog[ref])
                new.fresh,new.used,new.attacks,new.moved=t.fresh,t.used,t.attacks,t.moved
                new.attacked_first,new.arrival=t.attacked_first,t.arrival
                row[row.index(t)]=new
                t=new
            elif op=="星级召唤":
                self.star_summon(source,t.owner,n)
                continue
            elif op=="空白出牌":
                if len(p.rear)>=5:
                    continue
                self.spawn(t.owner,dict(source.base,skills=[],text="",guard=False,front_deploy=False),source)
                continue
            elif op in ("无法行动","跳过回合"):
                if p.restriction!="跳过回合":
                    p.restriction=op
            elif op=="强制攻击":
                if t not in self.board() or t.bonuses.get("禁攻") or t.attacks or self.sides[t.owner].locked:
                    continue
                options=self.attack_targets(t)
                if options:
                    self.strike(t,self.rng.choice(options))
                continue
            elif op=="丢弃":
                self.remove_unit(t)
                p.discard.append(t)
            elif op == "放逐":
                self.remove_unit(t)
            elif op == "返回手牌":
                self.remove_unit(t)
                self.receive(t.owner, self.make(t.owner, t.base))
            elif op == "夺取随从":
                dest = self.sides[source.owner].rear
                if len(dest) >= 5:
                    continue
                self.remove_unit(t)
                t.owner = source.owner
                dest.append(t)
            elif op == "复制随从":
                self.spawn(source.owner, t.base, source)
                continue
            elif op == "召唤":
                for _ in range(n):
                    self.spawn(t.owner, self.catalog[ref], source)
                continue
            elif op in ("复活", "回收"):
                fallen = [c for c in reversed(p.discard) if c.fallen]
                if op == "回收":
                    fallen = [c for c in p.discard if c.spent] + fallen
                if not fallen:
                    continue
                for old in fallen[:n]:
                    if op == "复活" and len(p.rear) >= 5:
                        break
                    p.discard.remove(old)
                    if op == "复活":
                        self.spawn(t.owner, old.base, source)
                    else:
                        p.deck.insert(0, self.make(t.owner, old.base))
                        self.log("回收", source, old.name)
                continue
            else:
                raise ValueError(op)
            self.log(effect.get("status", op) if op == "施加状态" else op, source, t.name)
            self.events[-1].update(targetId=t.id, amount=value)

    def respond(self, source, op, window):
        """逐张重检。先移出待触发列表，再允许另一方响应，递归深度受两方手牌总数限制。"""
        actor = source.owner
        side = self.sides[1-actor]
        while not self.result:
            if op in ("attack", "move", "skill") and window != "行动后":
                if source.owner != actor or source not in self.board():
                    return True
            candidate = None
            for cid in side.armed:
                c = next(c for c in side.hand if c.id == cid)
                e = c.effects[0]
                if (e["when"] == window and e["action"] == ACTIONS[op]
                        and any(x["op"] == "取消行动" or self.targets(c, x, preview=True) for x in c.effects)):
                    candidate = c
                    break
            if not candidate:
                return False
            c = candidate
            del side.armed[c.id]
            side.hand.remove(c)
            self.log("反制", c, source.name)
            yield c, 1.4
            if self.result:
                return True
            cancelled = yield from self.intercept(c, "counter")
            side.discard.append(c)
            if cancelled:
                continue
            stop = False
            context = {}
            for i, e in enumerate(c.effects):
                if e["op"] == "取消行动":
                    stop = True
                    self.log("取消", c, source.name)
                else:
                    self.jobs.append((c, i, e, None, context))
                    self.resolve()
                if self.result:
                    return True
            yield from self.respond(c, "counter", "行动后")
            if stop:
                return True
        return True

    def intercept(self, source, op):
        if (yield from self.respond(source, op, "行动前")):
            return True
        if op == "attack":
            self.enqueue([source], lambda c: ("攻击前",))
            self.resolve()
            if self.result or source.owner != self.active or source not in self.board():
                return True
        return (yield from self.respond(source, op, "行动中"))
