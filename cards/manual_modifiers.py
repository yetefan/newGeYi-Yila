"""战场修正独立保存，面板只显示重算后的当前属性。"""
from collections import Counter
from dataclasses import dataclass

from .manual_effects import STATUS, UNITS, FLAGS


@dataclass(eq=False)
class Modifier:
    source: object
    target: object
    effect: dict
    value: int
    owner: int
    remaining: int | None


class Modifiers:
    @staticmethod
    def passive(c, op):
        return not c.silent and any(e["when"]=="常驻" and e["op"]==op for e in c.effects)

    def sharing(self):
        return any(self.passive(c,"共同分摊") for c in self.board())

    def plan(self, c):
        return next((m.effect["plan"] for m in reversed(self.mods)
                     if m.target is c and m.effect["op"]=="攻击策略"),"")

    def add_modifier(self, source, target, effect, n):
        if effect["op"] in FLAGS:
            n = 1
        duration = effect.get("duration")
        remaining = 1 if duration == "本回合" else effect.get("span")
        if effect["op"] == "施加状态":
            name = effect["status"]
            if any(m.target is target and m.effect["op"]=="状态免疫" and
                   m.effect["category"] in ("全部",STATUS[name]["kind"]) for m in self.mods):
                return False
            old = next((m for m in self.mods if m.target is target and m.effect.get("status") == name), None)
            if old:
                self.mods.remove(old)
                n = (n or 1) + old.value
            n = min(STATUS[name]["cap"], n or 1)
        owner = target.owner if effect.get("status")=="眩晕" else source.owner
        m = Modifier(source, target, effect, n, owner, remaining)
        self.mods.append(m)
        if effect["op"] == "护盾":
            target.shield += n
            target.layers.append(m)
        return True

    def remove_modifiers(self, predicate):
        keep = []
        for m in self.mods:
            if not predicate(m):
                keep.append(m)
            elif m.effect["op"] == "护盾":
                m.target.shield -= m.value
                m.target.layers.remove(m)
        self.mods = keep

    def refresh(self):
        board = self.board()
        self.remove_modifiers(lambda m:
            (m.target is not None and m.target not in board)
            or (m.effect.get("duration")=="指定次数" and m.remaining == 0)
            or (m.effect.get("duration") == "来源存活" and
                (m.source not in board or m.source.silent))
            or (m.effect["op"] == "持续光环" and m.source.type in (*UNITS, "场地")
                and (m.source not in board or m.source.silent))
            or (m.effect["op"] == "护盾" and not m.value))
        totals = {c: Counter() for c in board}
        auras = [(m.source, m.effect, m.value) for m in self.mods if m.target is None]
        frozen=False
        stunned = {m.target for m in self.mods if m.effect.get("status")=="眩晕"}
        for c in board:
            c.statuses = {}
            c.damage_blocks = []
            if not c.silent and c not in stunned:
                for e in c.effects:
                    if e["when"]!="常驻":
                        continue
                    if e["op"]=="持续光环":
                        auras.append((c,e,e["value"]))
                    elif e["op"]=="冻结攻变":
                        frozen |= self.turn<=e["value"]
        for source, e, value in auras:
            if "pair" in e:
                row=self.front if source in self.front else self.sides[source.owner].rear
                if any(c is not source and c.name==source.name and abs(row.index(c)-row.index(source))==1 for c in row):
                    value=e["pair"]
            for c in self.targets(source, e):
                totals[c]["持续光环"] += value
        for m in self.mods:
            if m.target is None:
                continue
            ops = totals[m.target]
            if m.effect.get("duration")=="指定次数":
                m.target.damage_blocks.append(m)
                ops["免疫伤害次数"] += m.remaining
            elif m.effect["op"] == "施加状态":
                name = m.effect["status"]
                m.target.statuses[name] = m.value
                for op, value in STATUS[name]["mods"].items():
                    ops[op] += value*m.value
            else:
                ops[m.effect["op"]] += m.value
        for c, ops in totals.items():
            c.bonuses = dict(ops)
            c.strategy=self.plan(c) if ops["攻击策略"] else ""
            if c.type in UNITS:
                # 先扣除上一帧的实际增量，避免反复计算和上下限截断导致漂移。
                base = c.atk-c.applied
                if frozen and not self.passive(c,"外卡免疫"):
                    c.bonuses["冻结攻变"]=1
                    c.atk=base
                else:
                    c.atk=max(0,min(99,base+ops["攻击变化"]+ops["持续光环"]))
                c.applied = c.atk-base
        # 多名汇总者同时按未汇总攻击取值，防止反复刷新膨胀。
        total=sum(c.atk for c in board if c.type in UNITS)
        for c in board:
            if self.passive(c,"汇总攻击"):
                base=c.atk-c.applied
                c.atk=min(99,total-c.atk)
                c.applied=c.atk-base

    def tick_modifiers(self, seat, attacker=None):
        for m in list(self.mods):
            if self.result:
                return
            if m not in self.mods or (m.target is not None and m.target not in self.board()):
                continue
            if attacker is None:
                if m.owner != seat:
                    continue
                if m.remaining is not None and m.effect.get("duration")!="指定次数":
                    m.remaining -= 1
            elif m.target is not attacker:
                continue
            name = m.effect.get("status")
            if not name:
                continue
            definition = STATUS[name]
            for hook in definition["hooks"]:
                if hook["when"] != ("攻击后" if attacker else "回合结束") and not (
                        hook["when"] == "到期" and not attacker and m.remaining == 0):
                    continue
                op = "随从伤害" if hook["op"] == "伤害" else hook["op"]
                self.apply(m.source, dict(op=op, value=m.value*hook["n"]), [m.target])
                self.refresh()
                self.resolve()
            if definition["decay"] == "回合结束" and not attacker:
                m.value -= definition["loss"]
        self.remove_modifiers(lambda m: m.remaining == 0 or (m.effect.get("status") and m.value <= 0))
        self.refresh()

    def permissions(self, c):
        b = c.bonuses
        if c.statuses.get("眩晕") or c.fresh and not b.get("登场行动"):
            return False, False
        moved = c.moved or c.used == "移动"
        attacks = max(c.attacks, int(c.used == "攻击"))
        failed = c.used == "已行动"
        move = not moved and not failed and (not attacks or bool(b.get("攻击后移动")))
        follow = c.attacked_first or c.type == "突击" or b.get("移动后攻击")
        budget = int(not failed and (not moved or bool(follow))) + min(50, b.get("额外攻击", 0))
        return move, attacks < budget and not b.get("禁攻")

