"""手动战斗牌效，使用内存局面与可控时钟。"""
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cards.manual import Illegal
from cards.manual_sandbox import build, EXAMPLE, SCENE, trial, read_card


class Effects(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.g = build(SCENE, EXAMPLE, 1, lambda: self.now)
        self.p, self.q = self.g.sides
        self.spell, self.reverse = self.p.hand
        self.bell = self.q.hand[0]
        self.enemy = self.q.rear[1]

    def submit(self, op, c=None, **kwargs):
        g = self.g
        v = g.view(g.active)["version"]
        cmd = dict(request=str(v), version=v, op=op, source=c.id if c else None, **kwargs)
        g.submit(g.active, cmd)
        g.submit(g.active if op != "end" else 1-g.active, cmd)

    def advance(self, seconds):
        self.now += seconds
        self.g.tick()

    def cast(self, *effects):
        c = self.g.make(0, dict(name="样例", type="事件", cost=0, skills=["打出时｜"+e for e in effects]))
        self.p.hand.append(c)
        self.submit("play", c)
        while self.g.phase in ("reveal", "animation"):
            self.advance(self.g.wake-self.now)

    def test_privacy_refund(self):
        other = self.g.view(1)
        self.submit("arm", self.reverse)
        self.assertEqual(self.g.view(1), other)
        self.assertTrue(self.g.view(0)["hand"][1]["armed"])
        self.reverse.cost = 9
        self.submit("refund", self.reverse)
        self.assertEqual(self.p.mana, 3)
        self.assertEqual(self.g.view(1), other)
        with self.assertRaises(Illegal):
            self.submit("refund", self.reverse)
        self.reverse.cost = 1
        self.submit("arm", self.reverse)
        self.p.grant(11)
        self.submit("refund", self.reverse)
        self.assertEqual(self.p.mana, 12)

    def test_expire(self):
        self.reverse.cost = 0
        self.submit("arm", self.reverse)
        self.submit("end")
        self.assertFalse(self.q.armed)
        self.assertIn(self.bell, self.q.hand)
        self.assertIn(self.reverse.id, self.p.armed)
        with self.assertRaises(Illegal):
            self.submit("refund", self.reverse)
        self.submit("end")
        self.assertFalse(self.p.armed)
        self.assertEqual(self.p.mana, 4)

    def test_cancel(self):
        self.submit("play", self.spell, target=self.enemy.id)
        self.assertEqual(self.g.pending, self.spell)
        self.assertEqual(self.q.discard, [])
        self.advance(1.41)
        self.assertEqual(self.g.pending, self.bell)
        self.advance(1.41)
        self.assertEqual((self.p.mana, self.enemy.hp, self.enemy.shield), (1, 2, 1))
        self.assertEqual(self.q.discard, [self.bell])
        self.assertEqual(self.p.discard, [self.spell])

    def test_nested_resume(self):
        self.advance(12)
        self.submit("arm", self.reverse)
        self.submit("play", self.spell, target=self.enemy.id)
        self.advance(2.81)
        self.assertIs(self.g.pending, self.reverse)
        self.assertEqual(self.g.view(0)["seconds"], 48)
        self.assertEqual(self.enemy.shield, 1)
        self.advance(3)
        self.assertEqual((self.enemy.hp, self.enemy.shield), (1, 0))
        self.assertEqual(self.p.discard, [self.reverse, self.spell])
        self.assertAlmostEqual(self.g.view(0)["seconds"], 47.69)

    def test_recheck_order(self):
        extra = self.g.make(1, self.bell.base)
        self.q.hand.append(extra)
        self.submit("end")
        self.submit("arm", self.bell)
        self.submit("arm", extra)
        self.submit("refund", self.bell)
        self.submit("arm", self.bell)
        self.submit("end")
        self.submit("play", self.spell, target=self.enemy.id)
        self.advance(4)
        self.assertEqual(self.q.discard, [extra])
        self.assertIn(self.bell.id, self.q.armed)

    def test_cancel_attack(self):
        self.bell.effects[0].update(action="攻击", when="行动中")
        unit = self.p.rear[1]
        self.submit("attack", unit, target=self.enemy.id)
        self.advance(2)
        self.assertNotIn(unit.id, self.g.options())
        self.assertEqual(self.enemy.shield, 1)

    def test_after(self):
        self.bell.effects = [dict(when="行动后", action="事件", op="治疗", target="己方玩家", value=5)]
        self.submit("play", self.spell, target=self.enemy.id)
        self.advance(2.8)
        self.assertEqual((self.enemy.hp, self.q.home.hp), (1, 30))
        self.advance(1.4)
        self.assertEqual(self.q.home.hp, 35)

    def test_forced_discard(self):
        self.bell.effects[0]["action"] = "攻击"
        self.cast("强制弃牌｜敌方玩家｜数值=1")
        self.assertEqual(self.q.discard, [self.bell])
        self.assertFalse(self.q.armed)
        self.assertNotIn("armed", str(self.g.view(0)))

    def test_illegal(self):
        state = self.g.view(0)
        with self.assertRaises(Illegal):
            self.submit("play", self.spell, target=self.p.home.id)
        self.assertEqual(state, self.g.view(0))
        self.q.rear.remove(self.enemy)
        self.assertNotIn(self.spell.id, self.g.options())

    def test_fields(self):
        self.q.armed.clear()
        self.cast("治疗｜己方玩家｜数值=100", "生命上限变化｜己方玩家｜数值=-27", "场地转换｜己方玩家｜目标卡名=那破旧的绞型架")
        h = self.p.home
        self.assertEqual((h.name, h.hp, h.maximum), ("那破旧的绞型架", 72, 72))
        self.cast("生命上限变化｜己方玩家｜数值=-100")
        self.assertEqual((h.hp, h.maximum), (1, 1))
        self.cast("玩家伤害｜双方玩家｜数值=99")
        self.assertIsNone(self.g.result["winner"])

    def test_death_priority(self):
        self.q.armed.clear()
        for p in (self.p, self.q):
            p.rear[1].effects = [dict(when="死亡时", op="治疗", target="己方玩家", value=2)]
        self.cast("随从伤害｜双方随从｜数值=5")
        self.assertEqual([x["action"] for x in self.g.events][-4:], ["阵亡", "阵亡", "治疗", "治疗"])
        self.assertEqual([x["card"]["owner"] for x in self.g.events[-2:]], [0, 1])
        self.cast("复活｜双方玩家｜数值=1")
        self.assertEqual((len(self.q.rear), self.q.rear[1].shield, self.q.rear[1].hp), (2, 0, 2))
        self.cast("放逐｜双方随从")
        self.assertEqual(len(self.q.discard), 0)
        self.assertEqual(self.q.home.hp, 32)

    def test_field_before_death(self):
        self.enemy.effects = [dict(when="死亡时", op="治疗", target="己方玩家", value=3)]
        self.g.damage([(self.enemy, 5), (self.q.home, 30)])
        self.g.resolve()
        self.assertEqual(self.q.home.hp, 0)
        self.assertEqual(self.g.result["winner"], 0)

    def test_copy_control_return(self):
        self.q.armed.clear()
        self.enemy.atk = 90
        self.cast("复制随从｜敌方随从")
        self.assertEqual(self.p.rear[-1].atk, 2)
        self.cast("召唤｜己方玩家｜数值=5｜衍生随从=附魔蚂蚁", "夺取随从｜敌方随从")
        self.assertEqual(len(self.p.rear), 5)
        self.assertIn(self.enemy, self.q.rear)
        self.cast("返回手牌｜敌方随从")
        self.assertEqual(self.q.hand[-1].atk, 2)

    def test_turn_order(self):
        self.q.deck.clear()
        self.q.home.shield = 4
        self.q.home.immune = True
        self.q.home.effects = [dict(when="回合开始", op="治疗", target="己方玩家", value=3)]
        self.p.home.effects = [dict(when="回合结束", op="临时费用", target="己方玩家", value=3)]
        self.submit("end")
        self.assertEqual([e["action"] for e in self.g.events], ["临时费用", "结束回合", "疲劳", "治疗"])
        self.assertEqual((self.p.mana, self.q.home.hp, self.q.home.shield), (0, 32, 4))

    def test_second_check_after_reverse(self):
        second = self.g.make(1, self.bell.base)
        self.q.hand.append(second)
        self.q.armed[second.id] = 1
        self.submit("arm", self.reverse)
        self.submit("play", self.spell, target=self.enemy.id)
        self.advance(7)
        self.assertEqual(self.q.discard, [self.bell, second])
        self.assertEqual(self.enemy.shield, 1)
        self.assertEqual(self.p.mana, 0)
        self.assertEqual([e["action"] for e in self.g.events].count("取消"), 2)

    def test_random_replay(self):
        scene = deepcopy(SCENE)
        scene["双方"][1]["已激活"] = []
        scene["双方"][1]["后线"] += ["附魔蚂蚁", "鸽子信使"]
        d = dict(scene=scene, text=EXAMPLE.replace("指定", "随机"), seed=42, steps=[0])
        self.assertEqual(trial(d), trial(d))
        self.assertEqual(len([e for e in trial(d)["view"]["events"] if e["action"] == "伤害"]), 1)

    def test_recover(self):
        self.q.armed.clear()
        self.submit("play", self.spell, target=self.enemy.id)
        self.advance(3)
        self.cast("回收｜己方玩家｜数值=1")
        self.assertNotIn(self.spell, self.p.discard)
        self.assertEqual(self.p.deck[0].name, self.spell.name)

    def test_loop(self):
        self.q.armed.clear()
        self.g.catalog["循环"] = dict(type="常规", atk=1, hp=1, cost=1, name="循环",
            skills=["登场时｜消灭｜自身", "死亡时｜召唤｜己方玩家｜衍生随从=循环｜数值=1"])
        self.cast("召唤｜己方玩家｜衍生随从=循环｜数值=1")
        self.assertEqual(self.g.events[-1]["action"], "连锁中止")
        self.assertFalse(self.g.jobs)
        self.assertEqual(self.g.phase, "play")

    def test_order_and_limits(self):
        self.q.armed.clear()
        self.cast("召唤｜己方玩家｜衍生随从=附魔蚂蚁｜数值=1")
        self.p.rear.reverse()
        for u in self.p.rear + self.q.rear:
            u.effects = [dict(when="回合结束", op="治疗", target="己方玩家", value=1, limit=1)]
        self.submit("end")
        self.assertEqual([e["card"]["name"] for e in self.g.events if e["action"] == "治疗"],
                         ["静谧之森", "鸽子信使", "附魔蚂蚁", "那破旧的绞型架", "附魔蚂蚁"])
        self.assertEqual(self.g.phase, "animation")
        self.advance(self.g.wake-self.now)
        self.assertEqual(self.g.view(1)["seconds"], 60)
        self.submit("end")
        self.assertEqual(len([e for e in self.g.events if e["action"] == "治疗"]), 5)

    def test_sandbox(self):
        d = dict(scene=deepcopy(SCENE), text=EXAMPLE, seed=2, steps=[1, 0])
        self.assertEqual(trial(d), trial(d))
        self.assertEqual(trial(d)["view"]["rows"][0][1]["hp"], 1)
        for text in [EXAMPLE+"｜错误=5", EXAMPLE+"｜数值=2", EXAMPLE.replace("随从伤害", "玩家伤害"),
                     EXAMPLE.replace("指定", "未定义"), EXAMPLE+"\n攻击力：1"]:
            with self.assertRaises(ValueError):
                read_card(text)


if __name__ == "__main__":
    unittest.main()
