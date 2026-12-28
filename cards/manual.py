"""手动对战基础规则。仅接收受信卡组快照，外部只通过 view / submit 访问。"""
from collections import Counter, deque
from .manual_effects import UNITS as TYPES, compile_effects
from .manual_resolution import Resolution
from .manual_math import Calculation
from copy import deepcopy
from dataclasses import asdict, dataclass, field
import random
import secrets
import time

VERSION = "manual-202-r3"
TURN_TIME = 60


class Illegal(ValueError):
    pass


def require(ok, message="操作无效"):
    if not ok:
        raise Illegal(message)


@dataclass(eq=False)
class Card:
    id: str
    owner: int
    name: str
    type: str
    cost: int | None = None
    atk: int | None = None
    hp: int = 30
    guard: bool = False
    fresh: bool = False
    used: str = ""
    maximum: int = field(init=False)

    text: str = ""
    skills: tuple = ()
    shield: int = 0
    reduce: int = 0
    immune: bool = False
    indestructible: bool = False
    silent: bool = False

    tags: tuple = ()
    bonuses: dict = field(default_factory=dict)
    statuses: dict = field(default_factory=dict)
    attacks: int = 0
    moved: bool = False
    skill: dict | None = field(init=False, default=None)
    quest: dict | None = field(init=False, default=None)
    casts: int = 0
    total_casts: int = 0
    front_deploy: bool = False
    star: int = 0
    strategy: str = ""

    def absorb(self, amount):
        if not amount or self.bonuses.get("免疫") or self.immune or self.bonuses.get("免疫伤害"):
            return 0
        for block in self.damage_blocks:
            if block.remaining:
                block.remaining -= 1
                self.bonuses["免疫伤害次数"] -= 1
                return 0
        amount = max(0, amount+self.bonuses.get("易伤", 0)-self.reduce-self.bonuses.get("减伤", 0))
        blocked = min(amount, self.shield)
        # 局面自带的护盾先于后来获得的各层。
        left = blocked-(self.shield-sum(m.value for m in self.layers))
        for m in self.layers:
            if left <= 0:
                break
            spent = min(m.value, left)
            m.value -= spent
            left -= spent
        self.shield -= blocked
        return amount-blocked

    def __post_init__(self):
        require(type(self.front_deploy) is bool and (not self.front_deploy or self.type in TYPES),"前线部署仅适用随从")
        self.arrival = self.applied = 0
        self.layers = []
        self.damage_blocks = []
        self.attacked_first = False
        self.fallen = self.spent = False
        self.effects = compile_effects(self.skills, self.type)
        if self.type in ("反制", "事件"):
            require(type(self.cost) is int and self.cost >= 0)
            self.hp = self.maximum = self.atk = None
            return
        if self.type == "场地":
            task = next((e for e in self.effects if e["when"] == "任务完成"), None)
            if task:
                self.quest = dict(metric=task["metric"], threshold=task["threshold"], progress=0, done=False)
            active = next((e for e in self.effects if e["when"] == "主动"), None)
            if active:
                self.skill = {k: active[k] for k in ("cost", "perTurn", "limit")}
            self.hp, self.maximum, self.atk, self.cost = 30, 99, None, None
        else:
            require(self.type in TYPES and type(self.cost) is int and self.cost >= 0)
            require(type(self.atk) is int and 0 <= self.atk <= 99)
            require(type(self.hp) is int and 1 <= self.hp <= 99)
            self.maximum = self.hp

    def resize(self, value):
        require(type(value) is int and value > 0, "生命上限无效")
        self.maximum = min(99, value)
        self.hp = min(self.hp, self.maximum)

    def heal(self, value):
        if self.hp > 0 and not self.bonuses.get("禁疗"):
            self.hp = min(self.maximum, self.hp + max(0, value))

    def boost(self, value):
        self.resize(self.maximum + value)
        self.hp = min(self.maximum, self.hp + max(0, value))


@dataclass
class Side:
    deck: list
    home: Card
    rear: list
    hand: list = field(default_factory=list)
    discard: list = field(default_factory=list)
    mana: int = 0
    cap: int = 0
    turns: int = 0
    idle: int = 0
    fatigue: int = 0
    ready: bool = False
    acted: bool = False
    restriction: str = ""
    locked: bool = False
    armed: dict = field(default_factory=dict)

    def grow(self, points):
        self.cap = min(12, self.cap + max(0, points))

    def grant(self, points):
        self.mana = min(12, self.mana + max(0, points))


class Match(Resolution):
    def make(self, seat, definition):
        c = Card(f"{self.rng.getrandbits(96):024x}", seat, **definition)
        c.base = deepcopy(definition)
        for e in c.effects:
            if e["op"] in ("召唤", "变形", "场地转换"):
                kind = self.catalog.get(e["ref"], {}).get("type")
                require(kind in TYPES if e["op"] != "场地转换" else kind == "场地", "未找到合法衍生定义 "+e["ref"])
        return c

    def receive(self, seat, card):
        p = self.sides[seat]
        if len(p.hand) < 10:
            p.hand.append(card)
        else:
            p.discard.append(card)
            self.log("爆牌", card)

    def __init__(self, decks, seed=None, clock=time.monotonic, catalog=None, settings=None):
        require(len(decks) == 2)
        self.setup(seed, clock, catalog)
        if settings:
            self.timed = settings["timed"]
            self.initial = settings["mana"]
            self.health = settings["health"]
        self.snapshot = deepcopy(decks)
        for seat, definitions in enumerate(self.snapshot):
            require(30 <= len(definitions) <= 40, "需 30～40 张卡")
            cards = [self.make(seat, d) for d in definitions]
            fields = [c for c in cards if c.type == "场地"]
            require(len(fields) == 1, "必须有一张场地")
            cards.remove(fields[0])
            self.rng.shuffle(cards)
            fields[0].hp = self.health
            self.sides.append(Side(cards, fields[0], fields))
            self.draw(seat, 4 if seat == self.first else 5)

    def setup(self, seed, clock, catalog):
        self.timed, self.initial, self.health = True, 1, 30
        self.clock = clock
        self.catalog = deepcopy(catalog or {})
        self.completed = set()
        self.ages=Counter()
        self.serial = 0
        self.mods, self.tally, self.math = [], Counter(), Calculation(self)
        self.jobs, self.uses = deque(), Counter()
        self.private = [0, 0]
        self.observer = None
        self.accepted = None
        self.sequence = None
        self.seed = secrets.randbits(128) if seed is None else seed
        self.rng = random.Random(self.seed)
        self.first = self.active = self.rng.randrange(2)
        self.sides, self.front, self.events = [], [], []
        self.version = self.turn = 0
        self.phase, self.result = "mulligan", None
        self.pending = None
        self.wake = self.remaining = 0
        self.last = [None, None]
        self.submitted = [set(),set()]
        self.started = clock()
        self.deadline = self.started + TURN_TIME

    def log(self, action, card, target="", damage=0, back=0):
        self.events.append(dict(turn=self.turn, action=action, card=asdict(card),
                                target=target, damage=damage, back=back))

    def finish(self, winner, reason):
        self.result = dict(winner=winner, reason=reason)
        self.phase = "finished"
        self.pending = self.sequence = None
        self.remaining = 0

    def damage(self, hits):
        # 同批目标先全部扣血，随后统一移除，最后检查双方场地。
        losses=set()
        for card, value in hits:
            if card.type=="场地" and value>0:
                losses.add(card.owner)
            card.hp = max(0, card.hp - max(0, value))
        fallen = []
        for row in [self.front, *(p.rear for p in self.sides)]:
            for card in row[:]:
                if card.hp == 0 and card.type != "场地":
                    row.remove(card)
                    card.fallen = True
                    fallen.append(card)
                    self.tally[card.owner, "累计死亡"] += 1
                    self.sides[card.owner].discard.append(card)
                    self.log("阵亡", card)
        self.refresh()
        dead = [i for i, p in enumerate(self.sides) if not p.home.hp]
        if dead:
            self.finish(None if len(dead) == 2 else 1-dead[0], "场地生命耗尽")
        elif fallen:
            self.deaths(fallen)
        if losses and not self.result:
            self.enqueue(self.board(),lambda c: ("玩家失血",) if c.owner in losses else ())

    def draw(self, seat, count=1):
        p = self.sides[seat]
        for _ in range(count):
            if self.result:
                break
            if not p.deck:
                p.fatigue += 1
                self.log("疲劳", p.home, damage=p.fatigue)
                self.damage([(p.home, p.fatigue)])
            else:
                self.tally[seat, "累计抽牌"] += 1
                self.receive(seat, p.deck.pop())

    def mulligan(self, seat, ids):
        p = self.sides[seat]
        require(not p.ready and isinstance(ids, list) and all(type(k) is str for k in ids))
        indices = [i for i, c in enumerate(p.hand) if c.id in ids]
        require(len(indices) == len(ids), "换牌选择无效")
        removed = [p.hand[i] for i in indices]
        for i in indices:
            p.hand[i] = p.deck.pop()
        if removed:
            p.deck.extend(removed)
            self.rng.shuffle(p.deck)
        p.ready = True

    def start_turn(self, now, first_event=None):
        if first_event is None:
            first_event = len(self.events)
        p = self.sides[self.active]
        self.phase = "play"
        # 双方共用回合编号，仅在先手开始行动时推进。
        if self.active == self.first:
            self.turn += 1
        restriction,p.restriction=p.restriction,""
        p.locked=restriction=="无法行动"
        if restriction=="跳过回合":
            self.log("跳过行动回合",p.home)
            p.idle=0
            self.sides[1-self.active].armed.clear()
            self.active=1-self.active
            return self.start_turn(now,first_event)
        p.turns += 1
        p.acted = False
        for c in p.rear + self.front:
            if c.owner == self.active:
                c.used, c.fresh = "", False
                c.moved, c.attacks, c.casts = False, 0, 0
                c.attacked_first = False
        self.refresh()
        if p.turns == 1 and self.initial != 1:
            p.cap = self.initial
        elif p.cap < 8:
            p.grow(1)
        p.mana = p.cap
        if self.turn == 1 and self.active == self.first:
            self.enqueue(self.board(), lambda c: ("战斗开始",))
            self.resolve()
        self.draw(self.active)
        if not self.result:
            self.enqueue(self.board(), lambda c: ("回合开始", "己方回合开始" if c.owner == self.active else "敌方回合开始"))
            self.resolve()
        self.deadline = now + TURN_TIME
        # 延迟开放操作权。开始与结束时的必播效果不占用新行动方的时间。
        duration = self.effect_time(first_event)
        if duration and not self.result:
            self.remaining = TURN_TIME
            self.sequence = iter([(None, duration)])
            self.advance(now)

    def effect_time(self, first_event, included=0):
        actions = [e["action"] for e in self.events[first_event:]]
        count = sum(k in ("伤害", "治疗", "护盾") for k in actions)
        return min(6, max(0, count-included)*1.35) + int("阵亡" in actions)

    def end_turn(self, now, timeout=False):
        first_event = len(self.events)
        p = self.sides[self.active]
        self.enqueue(self.board(), lambda c: ("回合结束", "己方回合结束" if c.owner == self.active else "敌方回合结束"))
        self.resolve()
        if not self.result:
            self.tick_modifiers(self.active)
        if self.result:
            return
        p.mana = 0
        self.sides[1-self.active].armed.clear()
        p.idle = p.idle + 1 if timeout and not p.acted else 0
        self.log("超时" if timeout else "结束回合", p.home)
        if p.idle >= 3:
            self.finish(1-self.active, "连续三个己方回合无操作超时")
            return
        self.active = 1-self.active
        self.start_turn(now, first_event)

    def guarded(self, card):
        row = self.front if card in self.front else self.sides[card.owner].rear
        i = row.index(card)
        return not card.guard and any(c.guard and c.owner == card.owner
                                      for c in row[max(0, i-1):i+2])

    def attack_targets(self,c):
        strategy=self.plan(c)
        if strategy=="攻击己方玩家":
            return [self.sides[c.owner].home]
        foe=self.sides[1-c.owner]
        if strategy=="直接攻击":
            return [foe.home]
        targets=[t for t in self.front if t.owner!=c.owner]
        if c in self.front or c.type in ("远程","狙击"):
            targets.extend(foe.rear)
        targets=[t for t in targets if c.type=="狙击" or not self.guarded(t)]
        units=[t for t in targets if t.type!="场地"]
        if units and strategy=="随机随从":
            return units
        if units and strategy in ("生命最高","攻击最高"):
            key=lambda t:t.hp if strategy=="生命最高" else t.atk
            best=max(map(key,units))
            return [t for t in units if key(t)==best]
        return targets

    def strike(self,card,other):
        retaliation = other.atk if other.type!="场地" else min(99,other.bonuses.get("场地反击",0))
        back = 0 if card.type == "狙击" else card.absorb(retaliation or 0)
        hits=[(t,t.absorb(n)) for t,n in self.split_field(other,card.atk)]
        self.log("攻击",card,other.name,hits[0][1],back)
        self.events[-1]["targetId"]=other.id
        for t,hit in hits:
            if t is not other:
                self.log("伤害",card,t.name,hit)
                self.events[-1].update(targetId=t.id,actual=min(hit,t.hp))
            self.tally[card.owner,"累计伤害"]+=min(hit,t.hp)
        self.tally[other.owner,"累计伤害"]+=min(back,card.hp)
        self.damage(hits+[(card,back)])
        if card.hp and not self.result:
            self.enqueue([card],lambda c: ("攻击后",))

    def options(self):
        """客户端高亮与服务端提交共用同一组合法目标，不计算预期战损。"""
        p = self.sides[self.active]
        choices = {}
        h = p.home
        if (h.skill and h.skill["cost"] <= p.mana and h.casts < h.skill["perTurn"]
                and (not h.skill["limit"] or h.total_casts < h.skill["limit"]) and not h.silent):
            ids = self.manual_targets(h, "主动")
            if ids is None or ids:
                choices[h.id] = dict(skill=True, targets=ids or [])
        for c in p.hand:
            if p.locked:
                continue
            if c.id in p.armed:
                choices[c.id] = dict(refund=True)
            elif c.cost > p.mana:
                continue
            elif c.type == "反制":
                choices[c.id] = dict(arm=True)
            elif c.type == "事件":
                ids = self.manual_targets(c, "打出时")
                if ids is None or ids:
                    choices[c.id] = dict(play=True, targets=ids or [])
            else:
                front = c.front_deploy and len(self.front)<5 and (not self.front or self.front[0].owner==self.active)
                if len(p.rear)<5 or front:
                    choices[c.id] = dict(deploy=len(p.rear)<5)
                    if front:
                        choices[c.id]["frontDeploy"] = True
        for c in p.rear + self.front:
            if c.owner != self.active or c.type == "场地":
                continue
            may_move, may_attack = self.permissions(c)
            if not (may_move or may_attack):
                continue
            move = (may_move and c in p.rear and len(self.front) < 5
                    and (not self.front or self.front[0].owner == self.active))
            ids = [t.id for t in self.attack_targets(c)] if may_attack and not p.locked else []
            if move or ids:
                choices[c.id] = dict(move=move, attack=ids)
        return choices

    def advance(self, now):
        step = next(self.sequence, None)
        if self.result:
            return
        if step is None:
            self.sequence = self.pending = None
            self.phase = "play"
            self.deadline = now + self.remaining
        else:
            self.pending, duration = step
            self.phase = "reveal" if self.pending else "animation"
            self.wake = now + duration

    def tick(self, now=None):
        if now is None:
            now = self.clock()
        while not self.result:
            if self.phase in ("reveal", "animation"):
                if now < self.wake:
                    break
                self.advance(self.wake)
            elif (not self.timed and self.phase == "play") or now < self.deadline:
                break
            elif self.phase == "mulligan":
                for p in self.sides:
                    p.ready = True
                self.start_turn(self.deadline)
            else:
                self.end_turn(self.deadline, timeout=True)
            self.version += 1
            if self.observer:
                self.observer(self)

    def submit(self, seat, request):
        require(type(seat) is int and seat in (0, 1) and isinstance(request, dict))
        now = self.clock()
        self.tick(now)
        key = request.get("request")
        require(type(key) is str and 0 < len(key) <= 64)
        last = self.last[seat]
        if last and last["request"] == key:
            require(last == request, "请求标识重复")
            return
        require(key not in self.submitted[seat], "请求标识重复")
        require(not self.result, "本场已结束")
        version = request.get("version")
        op = request.get("op")
        # 双方可同时提交首轮选择，另一席确认不使自己的选择失效。
        require(type(version) is int and (version == self.version + self.private[seat] or
                (op == "mulligan" and self.phase == "mulligan" and version == 0)), "局面已更新")
        if op == "resign":
            require(request.get("confirm") is True, "请确认投降")
            self.finish(1-seat, "投降")
        elif self.phase == "mulligan":
            require(op == "mulligan", "请先换牌")
            self.mulligan(seat, request.get("ids"))
            if all(p.ready for p in self.sides):
                self.start_turn(now)
        else:
            require(self.phase == "play" and seat == self.active, "当前不能行动")
            if op == "end":
                self.end_turn(now)
            else:
                self.action(request, now)
        if op in ("arm", "refund"):
            self.private[seat] += 1
        else:
            self.version += 1
        self.submitted[seat].add(key)
        self.last[seat] = deepcopy(request)
        if self.accepted:
            self.accepted(now, seat, self.last[seat])
        if self.observer:
            self.observer(self)

    def action(self, request, now):
        p = self.sides[self.active]
        op, source = request.get("op"), request.get("source")
        require(type(source) is str and op in ("arm", "refund", "play", "deploy", "move", "attack", "skill"))
        option = self.options().get(source, {})
        front = request.get("front",False)
        require(type(front) is bool and (not front or op=="deploy"),"部署战线无效")
        require(option.get("frontDeploy" if front else op), "此行动不可用")
        card = next(c for c in p.hand+p.rear+self.front if c.id == source)
        index, target = request.get("index"), request.get("target")
        if op in ("deploy", "move"):
            row = p.rear if op == "deploy" and not front else self.front
            require(type(index) is int and 0 <= index <= len(row), "插入位置无效")
        elif op == "attack":
            require(target in option["attack"], "攻击目标无效")
        elif op in ("play", "skill"):
            require(target in option["targets"] if option["targets"] else target is None, "技能或事件目标无效")
        p.acted = True
        if op == "arm":
            p.mana -= card.cost
            p.armed[card.id] = card.cost
            return
        if op == "refund":
            p.grant(p.armed.pop(card.id))
            return
        self.remaining = max(0, self.deadline-now)
        self.sequence = self.perform(card, op, index, target, front)
        self.advance(now)

    def perform(self, card, op, index, target, front=False):
        p = self.sides[card.owner]
        if op in ("play", "deploy"):
            p.hand.remove(card)
            p.mana -= card.cost
            self.log("出牌", card)
            yield card, 1.4
        elif op == "skill":
            p.mana -= card.skill["cost"]
            card.casts += 1
            card.total_casts += 1
            self.log("场地技能", card)
            yield card, 1.4
        elif op == "attack":
            card.attacks += 1
            card.used = "攻击"
        else:
            card.used = "已行动"
        if (yield from self.intercept(card, op)):
            if op in ("play", "deploy"):
                p.discard.append(card)
            return
        if op in ("move", "attack") and (card.owner != self.active or card not in self.board()):
            return
        first_event = len(self.events)
        if op == "deploy":
            row = self.front if front else p.rear
            if len(row)>=5 or (front and row and row[0].owner!=card.owner):
                p.discard.append(card)
                return
            row.insert(index,card)
            self.log("部署", card)
            self.enter(card)
            self.resolve()
            self.enqueue([card], lambda c: ("打出时",))
            duration = 1.8
        elif op == "skill":
            if card is not p.home:
                return
            self.enqueue([card], lambda c: ("主动",), target)
            duration = 1.3
        elif op == "play":
            card.spent = True
            self.enqueue([card], lambda c: ("打出时",), target)
            self.resolve()
            p.discard.append(card)
            duration = 1.3
        elif op == "move":
            if (card not in p.rear or len(self.front) >= 5
                    or (self.front and self.front[0].owner != self.active)):
                return
            p.rear.remove(card)
            self.front.insert(index, card)
            card.attacked_first = card.attacks > 0
            card.moved = True
            card.used = "移动"
            self.refresh()
            self.log("移动", card, "共享前线")
            self.enqueue([card], lambda c: ("移动后",))
            duration = 1
        else:
            other = next((c for c in self.board() if c.id == target), None)
            if self.result or card not in self.board() or card.bonuses.get("禁攻"):
                return
            allowed=self.attack_targets(card)
            if other not in allowed:
                return
            if self.plan(card)=="随机随从":
                other=self.rng.choice(allowed)
            self.strike(card,other)
            duration = 2.2 if not card.hp or not other.hp else 1.1
        self.resolve()
        if op == "attack" and card in self.board() and not self.result:
            self.tick_modifiers(card.owner, card)
        if not self.result:
            extra = self.effect_time(first_event, int(op in ("play", "skill")))
            if op == "attack" and duration == 2.2:
                extra = max(0, extra-1)
            yield None, duration + extra
            yield from self.respond(card, op, "行动后")

    def view(self, seat, since=0):
        require(type(seat) is int and seat in (0, 1))
        self.tick()
        return self.snapshot_for(seat, since)

    def snapshot_for(self, seat, since=0, playback=False):
        p, foe = self.sides[seat], self.sides[1-seat]
        now = self.clock()
        pause = self.phase in ("reveal", "animation")
        def face(c):
            # 初始牌组的定义不含星级。只为可见牌面补齐展示信息，不改对局中的卡牌。
            data = asdict(c)
            if not c.star:
                data["star"] = self.catalog.get(c.name, {}).get("star", 0)
            return data
        def cards(row):
            return [face(c) for c in row]
        return dict(rules=VERSION, version=self.version+self.private[seat], phase=self.phase, seat=seat,
                    active=self.active, first=self.first, turn=self.turn, result=self.result,
                    locked=p.locked and self.active==seat, timed=self.timed, ready=p.ready, seconds=max(0, self.remaining if pause else self.deadline-now),
                    hand=[dict(face(c), armed=True) if c.id in p.armed else face(c) for c in p.hand], handCount=len(foe.hand), mana=p.mana, cap=p.cap,
                    enemyCap=foe.cap, counts=[len(p.deck), len(foe.deck)],
                    rows=[cards(foe.rear), cards(self.front), cards(p.rear)],
                    discard=[cards(foe.discard), cards(p.discard)],
                    reveal=asdict(self.pending) if self.pending else None,
                    options=self.options() if not playback and self.phase == "play" and seat == self.active else {},
                    events=deepcopy(self.events[since:]), cursor=len(self.events))

