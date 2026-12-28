"""Temporary databases and deliberately non-production fixtures only."""

import io
import random
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image

from newGeYi.cards import battle as b
from newGeYi.cards.admin import backup, config, holidays, restore, save, upload
from newGeYi.cards.commands import dispatch, parse
from newGeYi.cards.core import Rule, defaults, game
from newGeYi.cards.modes import season
from newGeYi.cards.panel import api


def card(i, t="角色", **kw):
    d = dict(
        id=str(i),
        name="测试" + str(i),
        type=t,
        star=i % 6 + 1,
        series=[],
        ways=["抽卡", "发现", "管理员", "活动"],
        words=["词" + str(i) + "!"],
        state="发布",
        pools=[""],
        desc="测试",
        effects=[],
    )
    if t == "角色":
        d.update(atk=1, hp=3)
    return dict(d, **kw)


def effect(op, **kw):
    return dict(
        dict(
            op=op,
            when="打出时",
            target="敌方玩家",
            order="全部",
            value=2,
            count=1,
            span=1,
            duration="立即",
            limit=1,
            chance=100,
        ),
        **kw,
    )


class Cards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def fill(self, g):
        buf = io.BytesIO()
        Image.new("RGB", (16, 20)).save(buf, "PNG")
        key = upload(g, buf.getvalue())
        rows = []
        for i in range(12):
            a = card(i, "角色" if i < 7 else "事件" if i < 10 else "场地", art=key)
            del a["id"]
            rows.append(save(g, a)["id"])
        return rows

    def test_empty(self):
        with game(self.root) as g:
            r = dispatch(g, "1", ["抽卡"])
            self.assertIn("未扣", r["text"])
            self.assertEqual(g.player("1")["permanent"], 10)
            self.assertEqual(g.player("1")["temp"], 1)
            config(g, g.cfg, 0)

    def test_starter(self):
        with game(self.root) as g:
            self.fill(g)
            for i in range(25):
                u = str(i)
                p = g.player(u, use=True)
                e = g.draw(u, 10, rng=random.Random(i))
                deck = [x["c"] for x in e]
                self.assertTrue(b.legal(g.cards, g.cfg["battle"], deck))
                self.assertTrue(p["starter"])
                self.assertEqual(len(g.items(u)), 10)
            p["temp"] = 1
            p["permanent"] = 99
            g.draw(u)
            self.assertEqual(p["permanent"], 99)
            for j, n in enumerate([15, 56, 156], 3):
                p["pity"][j] = n - 1
                e = g.draw(u, 1)[0]
                self.assertGreaterEqual(e["star"], j + 1)
                self.assertEqual(p["pity"][j], 0)

    def test_rank_and_streak(self):
        day = datetime(2027, 1, 1, 12)
        for i in range(7):
            with game(self.root, now=day + timedelta(days=i)) as g:
                p = g.player("1", active=True)
                g.rank(
                    "2026-12-31",
                    {
                        k: [{"sender_id": "1"}]
                        for k in ["pictures", "leisure", "messages"]
                    },
                )
                self.assertEqual(p["permanent"], 4)
                holidays(g)
                holidays(g)
        self.assertEqual(p["temp"], 2)
        with game(self.root, now=day + timedelta(days=8)) as g:
            self.assertEqual(g.player("1", active=True)["streak"], 1)

    def test_concurrency(self):
        with game(self.root) as g:
            self.fill(g)

        def claim(u):
            with game(self.root) as g:
                return g.discover(str(u), "前词0!后")

        with ThreadPoolExecutor(5) as pool:
            self.assertEqual(sum(map(len, pool.map(claim, range(10)))), 1)

    def test_social(self):
        with game(self.root) as g:
            ids = self.fill(g)
            a = g.player("1")
            g.player("2")
            x = g.receive("1", ids[0], "抽卡")
            a["decks"] = {"x": [ids[0]]}
            key = g.trade("1", "2", x["i"]).split("确认赠送 ")[1][:10]
            dispatch(g, "1", ["锁定卡牌", a["book"]["codes"][ids[0]]])
            with self.assertRaises(Rule):
                g.confirm("2", key, True, "赠送")
            dispatch(g, "1", ["解锁卡牌", a["book"]["codes"][ids[0]]])
            g.confirm("2", key, True, "赠送")
            self.assertFalse(a["decks"]["x"])
            self.assertEqual(g.items("2")[0]["mark"], "first")
            self.assertEqual(g.found[ids[0]]["u"], "1")
            self.assertFalse(g.discover("2", "词0!"))

    def test_backup(self):
        with game(self.root) as g:
            self.fill(g)
        path = backup(self.root)
        with game(self.root) as g:
            g.player("1")
        self.assertEqual(restore(self.root, path.name, True)["players"], 0)
        with game(self.root) as g:
            self.assertEqual(len(g.cards), 12)
        lab = api(self.root, dict(op="lab", test=True))
        self.assertEqual(
            len(api(self.root, dict(op="state", test=True, s=lab))["cards"]), 12
        )

    def test_modes(self):
        with game(self.root) as g:
            ids = self.fill(g)
            btl = g.cfg["battle"]
            btl["stages"]["x"] = dict(
                enabled=True, name="测试关", deck=ids[:10], amount=2, power=50
            )
            for u in ["1", "2"]:
                for c in ids[:10]:
                    g.receive(u, c, "管理员")
                for cmd in [
                    "创建卡组 A",
                    "卡组添加 "
                    + ",".join(g.player(u)["book"]["codes"][c] for c in ids[:10]),
                    "设置防守卡组 A",
                ]:
                    dispatch(g, u, parse(cmd))
            for cmd in ["竞技场匹配", "挑战关卡 测试关", "爬塔"]:
                res = dispatch(g, "1", parse(cmd), message=cmd)
                self.assertIn("战斗详情", res["text"])
                self.assertIsNone(dispatch(g, "1", parse(cmd), message=cmd))
                bid = res["text"].split("战斗详情 ")[1][:12]
                r = g.seen("战斗:" + bid)
                self.assertEqual(b.Battle(r["snapshot"]).play(), r["result"])
            self.assertIn("暂无匹配", dispatch(g, "1", ["竞技场匹配"])["text"])
            self.assertEqual(len(g.items("1")), 10)
            g.day = (
                (datetime.fromisoformat(g.day) + timedelta(days=30)).date().isoformat()
            )
            btl["qualify"] = 1
            season(g)
            season(g)
            self.assertEqual(g.player("1")["stats"]["games"], 0)


class Engine(unittest.TestCase):
    def run_game(self, left, right, **kwargs):
        cards = {x["id"]: x for x in left + right}
        snap = b.snapshot(
            cards,
            dict(b.rules(), **kwargs),
            [[a["id"] for a in team] for team in [left, right]],
            42,
        )
        return b.Battle(snap).play()

    def test_batch(self):
        r = self.run_game([card(0, atk=30)], [card(1, atk=30)])
        self.assertEqual((r["winner"], r["rounds"]), (-1, 20))

    def test_field_and_draw(self):
        r = self.run_game(
            [
                card(
                    100,
                    "场地",
                    effects=[
                        effect("抽牌", target="己方玩家", when="战斗开始", value=1)
                    ],
                )
            ]
            + [card(i, atk=0) for i in range(22)],
            [],
        )
        self.assertEqual(len(r["played"][0]), 22)
        self.assertEqual(r["rounds"], 20)

    def test_loop(self):
        with self.assertRaises(Rule):
            self.run_game(
                [
                    card(
                        0,
                        effects=[
                            effect("触发登场", target="自身", when="登场时", limit=0)
                        ],
                    )
                ],
                [],
                steps=30,
            )

    def test_components(self):
        for op in b.EFFECTS[:32]:
            with self.subTest(op=op):
                rules = b.rules()
                rules["tokens"]["t"] = card(99)
                snap = b.snapshot({}, rules, [[], []], 1)
                x = b.Battle(snap)
                src = x.spawn(0, card(0))
                target = x.spawn(1, card(1))
                x.deck[1] = [card(2), card(3)]
                x.grave[1] = [card(4)]
                e = effect(
                    op,
                    target="敌方玩家"
                    if op
                    in [
                        "玩家伤害",
                        "反制",
                        "抽牌",
                        "检索",
                        "复活",
                        "召唤",
                        "回收",
                        "百分比伤害",
                        "治疗",
                        "护盾",
                        "减伤",
                        "免疫",
                        "复制牌效",
                    ]
                    else "敌方随从",
                    token="t",
                    threshold=1,
                )
                if op == "条件强化":
                    e["target"] = "己方随从"
                if op == "治疗":
                    x.players[1]["hp"] = 20
                if op == "驱散":
                    x.resolve(src, effect("禁攻", target="敌方随从"), src)
                if op == "复制牌效":
                    x.history[0] = effect("玩家伤害")
                if op in ["触发死亡", "触发登场"]:
                    target["card"]["effects"] = [effect("玩家伤害", when=op[2:] + "时")]
                b.validate_card(card(0, effects=[e]), rules)
                x.resolve(src, e, src)
                x.settle()
                if op in ["召唤", "复制随从", "复活"]:
                    self.assertGreater(len(x.units()), 2)
                elif op == "丢弃":
                    self.assertFalse(target["alive"])
                    self.assertEqual(target["discarded"], x.round)
                    self.assertEqual(len(x.grave[1]), 1)
                elif op in ["消灭", "牺牲"]:
                    self.assertFalse(target["alive"])
                elif op in ["抽牌", "检索"]:
                    self.assertEqual(len(x.hand[1]), 2)
                elif op in ["玩家伤害", "百分比伤害", "复制牌效"]:
                    self.assertLess(x.players[1]["hp"], 30)
                elif op == "随从伤害":
                    self.assertEqual(target["hp"], 1)
                elif op == "回收":
                    self.assertEqual(len(x.deck[1]), 3)
                elif op == "治疗":
                    self.assertEqual(x.players[1]["hp"], 22)
                elif op == "生命变化":
                    self.assertEqual(target["hp"], 5)
                elif op == "夺取随从":
                    self.assertEqual(target["side"], 0)
                elif op == "变形":
                    self.assertEqual(x.units()[-1]["name"], "测试99")
                elif op in ["攻击变化", "持续光环"]:
                    self.assertEqual(x.attack(target), 3)
                elif op == "条件强化":
                    self.assertEqual(x.attack(src), 3)
                elif op == "驱散":
                    self.assertFalse(target["mods"])
                elif op.startswith("触发"):
                    self.assertLess(x.players[0]["hp"], 30)
                else:
                    self.assertTrue(
                        x.stat(
                            x.players[1] if e["target"] == "敌方玩家" else target, op
                        )
                    )


class Mechanics(unittest.TestCase):
    def test_first_tagged_entry(self):
        r = b.rules()
        r["tags"] = {"c": {"name": "文官"}, "m": {"name": "武官"}}
        civil = effect(
            "攻击变化",
            when="每回合首次友方登场",
            triggerTag="c",
            limit=0,
            duration="整场",
            target="敌方随从",
            order="攻击最高",
            value=-2,
        )
        martial = dict(civil, triggerTag="m", target="触发随从", order="全部", value=2)
        source = card(1, effects=[civil, martial])
        b.validate_card(source, r)
        x = b.Battle(b.snapshot({}, r, [[], []], 1))
        x.round = 1
        src = x.spawn(0, source)
        low = x.spawn(1, card(2, tags=["c", "m"], atk=4))
        high = x.spawn(1, card(3, atk=5))
        x.spawn(0, card(4))
        x.spawn(0, card(5, tags=["c"]))
        x.spawn(0, card(6, tags=["c"]))
        first = x.spawn(0, card(7, tags=["m"]))
        second = x.spawn(0, card(8, tags=["m"]))
        x.settle()
        self.assertEqual(list(map(x.attack, [low, high, first, second])), [4, 3, 3, 1])
        x.round = 2
        x.emit("登场时", first, replay=True)
        both = x.spawn(0, card(9, tags=["c", "m"]))
        x.settle()
        src["hp"] = 0
        x.settle()
        self.assertEqual(
            list(map(x.attack, [low, high, first, second, both])), [2, 3, 3, 1, 3]
        )
        self.assertEqual(src["uses"], {0: 2, 1: 2})

    def test_rarity_order(self):
        r = b.rules()
        e = effect(
            "沉默", when="登场时", target="敌方随从", order="稀有度最高", count=1
        )
        src = card(1, effects=[e])
        b.validate_card(src, r)
        x = b.Battle(b.snapshot({}, r, [[], []], 2))
        token = card(2)
        del token["star"]
        x.spawn(1, token)
        ally = x.spawn(0, card(3, star=6))
        low = x.spawn(1, card(4, star=1, atk=20))
        high = x.spawn(1, card(5, star=5))
        tie = x.spawn(1, card(6, star=5))
        source = x.spawn(0, src)
        x.settle()
        self.assertEqual(
            [u["id"] for u in x.units() if x.stat(u, "沉默")], [high["id"]]
        )
        self.assertEqual(x.targets(source, dict(e, order="稀有度最低"), None), [low])
        self.assertEqual(x.targets(source, dict(e, count=2), None), [high, tie])
        high["alive"] = False
        self.assertEqual(x.targets(source, e, None), [tie])
        self.assertEqual(x.targets(ally, dict(e, star=6), None), [])

    def test_other_allies_tagged_aura(self):
        rules = b.rules()
        rules["tags"]["officer"] = {"name": "武官"}
        aura = effect(
            "持续光环",
            when="登场时",
            duration="来源存活",
            target="其他己方随从",
            tag="officer",
            value=2,
        )
        source = card(1, tags=["officer"], effects=[aura])
        b.validate_card(source, rules)
        x = b.Battle(b.snapshot({}, rules, [[], []], 1))
        early = x.spawn(0, card(2, tags=["officer"]))
        foe = x.spawn(1, card(3, tags=["officer"]))
        plain = x.spawn(0, card(4))
        general = x.spawn(0, source)
        x.settle()
        late = x.spawn(0, card(5, tags=["officer"], name=source["name"]))
        x.settle()
        self.assertEqual(
            [x.attack(u) for u in (early, foe, plain, general, late)], [3, 1, 1, 1, 3]
        )
        self.assertEqual(
            x.targets(general, dict(aura, op="攻击变化"), None), [early, late]
        )
        x.resolve(
            foe,
            effect("沉默", target="敌方随从", name=general["name"], duration="本回合"),
            None,
        )
        self.assertEqual(x.attack(early), 1)
        x.round = 2
        self.assertEqual(x.attack(early), 3)
        general["hp"] = 0
        x.settle()
        self.assertEqual([x.attack(early), x.attack(late)], [1, 1])

    def test_presence_trigger(self):
        r = b.rules()
        rule = effect(
            "消灭", target="双方随从", presence="己方", presenceName="帝王伊菈"
        )
        b.validate_card(card(1, effects=[rule]), r)
        with self.assertRaises(Rule):
            b.validate_card(card(1, effects=[dict(rule, presenceName=" ")]), r)
        x = b.Battle(b.snapshot({}, r, [[], []], 1))
        src = x.spawn(0, card(0, effects=[rule]))
        x.spawn(1, card(1, name="帝王伊菈"))
        x.spawn(0, card(2, "场地", name="帝王伊菈"))
        dead = x.spawn(0, card(3, name="帝王伊菈"))
        dead["hp"] = 0
        x.emit("打出时", src)
        x.settle()
        self.assertEqual(src["uses"][0], 0)
        self.assertEqual(len(x.units()), 2)
        x.spawn(0, card(4, name="帝王伊菈"))
        x.emit("打出时", src)
        x.settle()
        self.assertEqual(src["uses"][0], 1)
        self.assertEqual(x.units(), [])
        for scope in ("敌方", "双方"):
            x = b.Battle(b.snapshot({}, r, [[], []], 2))
            src = x.spawn(1, card(0, effects=[dict(rule, presence=scope)]))
            x.spawn(0, card(1, name="帝王伊菈"))
            x.emit("打出时", src)
            x.settle()
            self.assertFalse(x.units())

    def test_control_and_self(self):
        r = b.rules()
        x = b.Battle(b.snapshot({}, r, [[], []], 1))
        src = x.spawn(0, card(0))
        other = x.spawn(1, card(1, atk=2))
        victim = x.spawn(1, card(2, atk=4, hp=7))
        victim["hp"] = 5
        x.resolve(victim, effect("持续光环", target="自身"), victim)
        x.resolve(victim, effect("护盾", target="自身"), victim)
        self.assertEqual(x.attack(other), 2)
        x.resolve(src, effect("夺取随从", target="敌方随从", order="攻击最高"), src)
        self.assertEqual([u["side"] for u in x.units()], [0, 1, 0])
        self.assertEqual(
            (victim["hp"], x.stat(victim, "护盾"), x.attack(victim)), (5, 2, 6)
        )
        self.assertEqual(x.grave, [[], []])
        x.strike()
        self.assertEqual([p["hp"] for p in x.players], [30, 30])
        self.assertEqual((src["hp"], other["alive"]), (1, False))
        with self.assertRaises(Rule):
            b.validate_card(card(1, effects=[effect("夺取随从", target="自身")]), r)

    def test_immunities(self):
        for op, hp, alive in [
            ("免疫伤害", 3, False),
            ("免疫消灭", 1, True),
            ("免疫", 3, True),
        ]:
            x = b.Battle(b.snapshot({}, b.rules(), [[], []], 1))
            src = x.spawn(0, card(1))
            unit = x.spawn(1, card(2))
            x.resolve(unit, effect(op, target="自身", value=0), unit)
            x.resolve(src, effect("随从伤害", target="敌方随从"), src)
            self.assertEqual(unit["hp"], hp)
            x.resolve(src, effect("消灭", target="敌方随从"), src)
            x.settle()
            self.assertEqual(unit["alive"], alive)
            if alive:
                x.resolve(src, effect("牺牲", target="敌方随从"), src)
                x.settle()
                self.assertFalse(unit["alive"])

    def test_effect_alias(self):
        with tempfile.TemporaryDirectory() as tmp, game(Path(tmp)) as g:
            c = Cards().fill(g)[0]
            a = g.cards[c]
            a["effects"] = [
                effect("免疫消灭", target="自身", skillName="测试技能", value=0)
            ]
            g.receive("1", c, "管理员")
            answer = dispatch(g, "1", parse("卡牌效果 " + a["name"]))
            self.assertEqual(answer, dispatch(g, "1", parse("卡牌属性 " + g.index["cards"][c])))
            self.assertIn("测试技能", answer["text"])
            self.assertIn("免疫直接消灭", answer["text"])
            self.assertNotIn(
                "测试技能", dispatch(g, "2", parse("卡牌效果 " + a["name"]))["text"]
            )

    def test_batched_deaths_keep_queued_effects(self):
        r = b.rules()
        x = b.Battle(b.snapshot({}, r, [[], []], 9))
        death = effect("玩家伤害", when="死亡时", value=3)
        a = x.spawn(0, card(1, effects=[death]))
        x.spawn(1, card(2, effects=[death]))
        x.resolve(a, effect("消灭", target="双方随从"), a)
        x.settle()
        self.assertEqual([p["hp"] for p in x.players], [27, 27])
        self.assertEqual(x.units(), [])

    def test_aura_silence_counter_and_shields(self):
        x = b.Battle(b.snapshot({}, b.rules(), [[], []], 123))
        a = x.spawn(0, card(0))
        t = x.spawn(1, card(1))
        x.resolve(a, effect("持续光环", target="敌方随从"), a)
        self.assertEqual(x.attack(t), 3)
        x.resolve(t, effect("沉默", target="敌方随从"), t)
        self.assertEqual(x.attack(t), 1)
        x.resolve(t, effect("反制", target="己方玩家", counter="消灭"), t)
        x.resolve(a, effect("消灭", target="敌方随从"), a)
        x.settle()
        self.assertTrue(t["alive"])
        x.resolve(t, effect("护盾", target="己方玩家", value=3), t)
        x.resolve(a, effect("玩家伤害", value=5), a)
        self.assertEqual(x.players[1]["hp"], 28)
        x.resolve(t, effect("治疗", target="己方玩家", value=10), t)
        self.assertEqual(x.players[1]["hp"], 30)

    def test_automatic_order_delay_and_determinism(self):
        left = [card(i, atk=0) for i in range(10)]
        right = [card(i, atk=0) for i in range(20, 30)]
        left.append(
            card(
                90,
                "场地",
                effects=[effect("玩家伤害", when="战斗开始", duration="下一回合")],
            )
        )
        cards = {a["id"]: a for a in left + right}
        snap = b.snapshot(
            cards, b.rules(), [[a["id"] for a in team] for team in [left, right]], 3
        )
        r = b.Battle(snap).play()
        self.assertEqual(r, b.Battle(snap).play())
        self.assertEqual(r["hp"], [30, 28])
        self.assertEqual(r["winner"], 0)
        self.assertEqual(len(r["played"][0]), 10)
        first = [line.split(" · ")[1] for line in r["log"] if "先出" in line]
        self.assertEqual(first[::2], [first[0]] * 10)
        self.assertNotEqual(first[0], first[1])

    def test_pve_and_tags(self):
        r = b.rules()
        r["tags"]["a"] = {"name": "测试标签"}
        x = b.Battle(b.snapshot({}, r, [[], []], 21))
        a = x.spawn(0, card(1))
        x.deck[0] = [card(2), card(3, tags=["a"]), card(4, tags=["a"])]
        x.resolve(a, effect("检索", target="己方玩家", star=4, tag="a"), a)
        self.assertEqual([v["id"] for v in x.hand[0]], ["3"])
        self.assertEqual([v["id"] for v in x.deck[0]], ["2", "4"])

    def test_probability(self):
        cfg = defaults()
        rng = random.Random(938)
        sample = rng.choices(range(6), [v["chance"] for v in cfg["levels"]], k=100000)
        self.assertTrue(
            all(
                abs(sample.count(j) / 1000 - l["chance"]) < 0.6
                for j, l in enumerate(cfg["levels"])
            )
        )

    def test_group_router(self):
        from types import SimpleNamespace

        from newGeYi.cards.service import Cards as Service

        with tempfile.TemporaryDirectory() as tmp:
            sent = []
            runtime = SimpleNamespace(
                press=SimpleNamespace(
                    say=lambda msg, text: sent.append(text),
                    image=lambda msg, path, **kwargs: sent.append(path.read_bytes()[:4]),
                )
            )
            service = Service(runtime, Path(tmp))
            m = SimpleNamespace(
                sender_id="1",
                sender_name="隔离",
                message_id="id",
                raw_text="卡牌菜单",
                is_group=True,
                sender_is_bot=False,
                session=SimpleNamespace(target_id="22"),
            )
            self.assertTrue(service.route(m))
            self.assertEqual(sent, [b"\x89PNG"])
            service.route(m)
            self.assertEqual(len(sent), 1)
            m.raw_text = "战斗菜单"
            m.message_id = "id2"
            service.route(m)
            self.assertEqual(len(sent), 2)
            m.raw_text = "伊菈抽卡"
            self.assertFalse(service.route(m))
            with game(service.root) as g:
                Cards().fill(g)
            m.raw_text = "[OP:reply,id=21]词0!"
            service.route(m, True)
            with game(service.root) as g:
                self.assertFalse(g.found)
            m.raw_text = "前词0!后"
            m.message_id = "id3"
            service.route(m, True)
            with game(service.root) as g:
                self.assertEqual(len(g.items("1")), 1)
            m.raw_text = "伊菈十连抽"
            m.message_id = "id4"
            service.route(m)
            self.assertEqual(sent[-1], b"\x89PNG")

    def test_isolation_and_series(self):
        with tempfile.TemporaryDirectory() as tmp:
            with game(tmp) as g:
                ids = Cards().fill(g)
                g.cfg["series"]["s"] = dict(name="仅测试", enabled=True, amount=3)
                a = g.cards[ids[0]]
                a["series"] = ["s"]
                save(g, a)
                config(g, g.cfg, 0)
                self.assertIn("暂无", dispatch(g, "1", ["卡牌包", "仅测试"])["text"])
                g.receive("1", ids[0], "管理员")
                g.receive("1", ids[0], "管理员")
                self.assertEqual(g.player("1")["permanent"], 13)
                self.assertIn("1 张", dispatch(g, "1", ["卡牌包", "仅测试"])["text"])
                g.q(
                    "insert into servers values(?,?,0)",
                    "独立",
                    __import__("json").dumps(defaults()),
                )
            with game(tmp, server="独立") as g:
                self.assertFalse(g.cards)
                self.assertFalse(g.found)

    def test_starter_impossible_no_loss(self):
        with tempfile.TemporaryDirectory() as tmp, game(tmp) as g:
            ids = Cards().fill(g)
            for c in ids[6:]:
                g.cards[c]["state"] = "草稿"
            dispatch(g, "1", ["十连抽"])
            p = g.player("1")
            self.assertEqual((p["temp"], p["permanent"], p["pity"]), (1, 10, [0] * 6))
            self.assertFalse(g.items("1"))
            self.assertFalse(p.get("starter"))

    def test_simulation(self):
        cards = {str(i): card(i) for i in range(20)}
        result = b.simulate(
            cards,
            b.rules(),
            dict(n=1000, seed=10, left=list(cards)[:10], right=list(cards)[10:]),
        )
        self.assertEqual(result["原组"]["场数"], 1000)
