"""199.2 隔离战场，不连接数据库。"""
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cards.manual import Illegal
from cards.manual_sandbox import build, FIELD, TACTICS, read_card, trial


class Tactics(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.g = build(TACTICS, FIELD, 100, lambda: self.now)
        self.p, self.q = self.g.sides
        self.rabbit, self.home, self.bird = self.p.rear
        self.ant, self.castle, self.dragon = self.q.rear

    def send(self, op, c=None, target=None, **kw):
        g = self.g
        v = g.view(g.active)["version"]
        cmd = dict(request=str(v), version=v, op=op, source=c.id if c else None,
                   target=target.id if target else None, **kw)
        g.submit(g.active, cmd)
        return cmd

    def drain(self):
        while self.g.phase in ("reveal", "animation"):
            self.now = self.g.wake
            self.g.tick()

    def act(self, *args, **kw):
        self.send(*args, **kw)
        self.drain()

    def cast(self, *lines, target=None):
        c = self.g.make(0, dict(name="测试", cost=0, type="事件", skills=["打出时｜"+x for x in lines]))
        self.p.hand.append(c)
        self.act("play", c, target)

    def test_field(self):
        before = self.g.view(0)
        with self.assertRaises(Illegal):
            self.send("skill", self.home, self.ant)
        self.assertEqual(self.g.view(0), before)
        req = self.send("skill", self.home, self.rabbit)
        self.g.submit(0, req)
        self.assertEqual((self.p.mana, self.home.casts, self.rabbit.shield), (4, 1, 0))
        self.assertEqual(self.g.view(1)["reveal"]["name"], self.home.name)
        self.drain()
        self.assertEqual((self.rabbit.shield, self.bird.shield), (2, 0))
        self.assertNotIn(self.home.id, self.g.options())
        self.act("move", self.rabbit, index=0)
        self.assertEqual(self.rabbit.atk, 3)
        for _ in range(2):
            self.act("attack", self.rabbit, self.castle)
        self.assertNotIn(self.rabbit.id, self.g.options())
        self.assertEqual((self.castle.hp, self.home.hp), (24, 27))
        self.assertTrue(self.home.quest["done"])
        self.act("end")
        self.assertFalse(self.rabbit.bonuses.get("额外攻击"))
        self.act("end")
        self.assertIn(self.home.id, self.g.options())
        self.act("attack", self.rabbit, self.castle)
        self.assertEqual(self.home.hp, 27)

    def test_counter_skill(self):
        self.q.armed[self.q.hand[0].id] = 1
        self.act("skill", self.home, self.rabbit)
        self.assertEqual((self.p.mana, self.home.casts, self.rabbit.shield), (4, 1, 0))
        self.assertIs(self.p.home, self.home)
        self.assertEqual([e["action"] for e in self.g.events], ["场地技能", "反制", "取消"])
        self.assertIn(self.home, self.p.rear)
        self.assertNotIn(self.home, self.p.discard)
        self.assertNotIn(self.home.id, self.g.options())

    def test_untargeted_limit(self):
        text = "卡名：试验\n卡牌类型：场地\n技能效果：主动｜治疗｜己方玩家｜数值=1｜费用=0｜每回合上限=2｜每场上限=2"
        self.g = build(TACTICS, text, 1, lambda: self.now)
        h = self.g.sides[0].home
        self.act("skill", h)
        self.act("skill", h)
        self.act("end")
        self.act("end")
        self.assertNotIn(h.id, self.g.options())
        self.assertEqual(h.hp, 26)

    def test_interleave_death(self):
        self.assertEqual(self.rabbit.atk, 4)
        self.act("deploy", self.p.hand[1], index=1)
        self.assertEqual(self.rabbit.atk, 3)
        cat = self.p.rear[1]
        self.assertEqual(cat.atk, 2)
        self.g.damage([(cat, 3)])
        self.assertEqual(self.rabbit.atk, 4)
        self.act("end")
        self.assertEqual(self.home.hp, 26)
        self.act("end")
        self.assertEqual(self.home.hp, 26)
        self.act("end")
        self.assertEqual(self.home.hp, 28)
        self.assertEqual(self.home.statuses, {})

    def test_attack_then_move(self):
        self.act("play", self.p.hand[2], self.bird)
        self.act("attack", self.bird, self.castle)
        self.assertTrue(self.g.options()[self.bird.id]["move"])
        self.act("move", self.bird, index=0)
        self.assertNotIn(self.bird.id, self.g.options())

    def test_stacking_and_conversion(self):
        self.cast("移动后攻击｜己方随从", "额外攻击｜己方随从｜数值=1", "额外攻击｜己方随从｜数值=1")
        self.act("move", self.rabbit, index=0)
        for _ in range(3):
            self.act("attack", self.rabbit, self.castle)
        self.assertNotIn(self.rabbit.id, self.g.options())
        self.cast("类型转换｜己方随从｜单位类型=常规", "类型转换｜己方随从｜单位类型=突击")
        self.assertNotIn(self.rabbit.id, self.g.options())

    def test_cancel_move(self):
        c = self.g.make(1, dict(name="拦截", type="反制", cost=0, skills=["行动中｜取消行动｜敌方行动｜响应=移动"]))
        self.q.hand.append(c)
        self.q.armed[c.id] = 0
        self.act("move", self.rabbit, index=0)
        self.assertNotIn(self.rabbit.id, self.g.options())
        self.assertFalse(self.rabbit.moved)
        self.assertIn(self.rabbit, self.p.rear)

    def test_deploy_limits(self):
        cat = self.p.hand[1]
        self.act("deploy", cat, index=0)
        self.cast("额外攻击｜己方随从｜数值=2", "类型转换｜己方随从｜单位类型=狙击")
        self.assertNotIn(cat.id, self.g.options())
        self.cast("登场行动｜己方随从")
        self.assertIn(cat.id, self.g.options())

    def test_auras(self):
        self.cast("持续光环｜己方随从｜战线=后线｜数值=100｜持续=本回合")
        self.g.refresh()
        self.g.refresh()
        self.assertEqual(self.bird.atk, 99)
        self.act("move", self.bird, index=0)
        self.assertEqual(self.bird.atk, 2)
        self.act("end")
        self.assertEqual(self.rabbit.atk, 4)

    def test_auras_empty_silence(self):
        self.cast("持续光环｜己方随从｜战线=前线｜数值=2")
        self.act("move", self.rabbit, index=0)
        self.assertEqual(self.rabbit.atk, 5)
        c = self.g.make(0, dict(name="光环", type="常规", cost=0, atk=1, hp=1,
                                skills=["登场时｜持续光环｜其他己方随从｜数值=1｜持续=来源存活"]))
        self.p.hand.append(c)
        self.act("deploy", c, index=0)
        self.assertEqual(self.rabbit.atk, 6)
        self.cast("沉默｜己方随从｜选择=指定", target=c)
        self.assertEqual(self.rabbit.atk, 5)

    def test_formula_overkill(self):
        self.ant.hp = 1
        self.act("play", self.p.hand[0], self.ant)
        self.assertEqual(self.home.hp, 25)
        self.assertEqual(self.g.tally[0, "累计伤害"], 1)

    def test_dependencies(self):
        self.ant.shield = 4
        self.cast("随从伤害｜敌方随从｜选择=指定｜数值=3", "治疗｜己方玩家｜依赖=实伤｜数值=3", target=self.ant)
        self.assertEqual(self.home.hp, 24)
        self.cast("治疗｜己方玩家｜条件=己方玩家生命<30且回合==6｜公式=己方玩家已损生命乘50%")
        self.assertEqual(self.home.hp, 62)  # 24 + round((99-24) × 50%)
        self.cast("玩家伤害｜敌方玩家｜概率=0｜数值=2", "治疗｜己方玩家｜依赖=失败｜数值=1")
        self.assertEqual((self.castle.hp, self.home.hp), (30, 63))

    def test_zero_formula(self):
        self.cast("治疗｜己方玩家｜公式=1除目标攻击")
        self.assertEqual(self.home.hp, 24)
        self.assertEqual(self.g.events[-1]["action"], "公式无效")
        self.assertEqual(self.g.phase, "play")

    def test_shields(self):
        self.cast("护盾｜己方玩家｜数值=2｜持续=本回合", "护盾｜己方玩家｜数值=4")
        self.assertEqual(self.home.absorb(1), 0)
        self.act("end")
        self.assertEqual(self.home.shield, 4)
        self.assertEqual(self.home.absorb(8), 4)

    def test_statuses(self):
        self.cast("施加状态｜己方随从｜状态=冻结", "施加状态｜己方随从｜状态=狂暴")
        self.assertFalse(self.g.options()[self.bird.id]["attack"])
        self.cast("净化｜己方随从")
        self.assertEqual(self.bird.statuses, {"狂暴": 1})
        self.assertTrue(self.g.options()[self.bird.id]["attack"])
        self.cast("移除状态｜己方随从｜状态=狂暴")
        self.assertFalse(self.bird.statuses)

    def test_owner_duration(self):
        self.cast("施加状态｜敌方玩家｜状态=中毒｜时长=2｜数值=2")
        self.act("end")
        self.assertEqual(self.castle.hp, 28)
        self.act("end")
        self.assertEqual(self.castle.hp, 28)
        self.act("end")
        self.assertEqual(self.castle.hp, 26)
        self.assertFalse(self.castle.statuses)

    def test_sandbox(self):
        scenario = deepcopy(TACTICS)
        scenario["双方"][0]["后线"][0] = {"卡":"跳舞的「水」","状态":{"强壮":2}}
        d = dict(scene=scenario, text=FIELD, seed=5, steps=[])
        a = trial(d)
        self.assertEqual(a["view"]["rows"][2][0]["atk"], 6)
        d["steps"] = [next(i for i, x in enumerate(a["options"]) if "场地技能" in x)]
        self.assertEqual(trial(d), trial(d))
        self.assertEqual(trial(d)["view"]["rows"][2][0]["shield"], 2)

    def test_sandbox_field_status_scope(self):
        scene = deepcopy(TACTICS)
        home = scene["双方"][0]["后线"][1]
        home["状态"] = {"冻结":1}
        with self.assertRaisesRegex(Illegal, "只适用随从"):
            build(scene, FIELD, 1, lambda: 0)
        home["状态"] = {"再生":1}
        self.assertEqual(build(scene, FIELD, 1, lambda: 0).sides[0].home.statuses, {"再生":1})

    def test_private_generation(self):
        self.cast("生成卡牌｜己方玩家｜生成方式=指定｜目标卡名=区｜数值=2｜允许重复=是")
        cards = self.p.hand[-2:]
        self.assertEqual([x.name for x in cards], ["区", "区"])
        self.assertNotEqual(cards[0].id, cards[1].id)
        for c in cards:
            self.assertNotIn(c.id, str(self.g.view(1)))
        self.cast("检索｜己方玩家｜目标类型=事件｜数值=1")
        self.assertEqual(self.p.hand[-1].name, "捕猎之时")
        self.assertEqual(self.p.deck[-1].name, "鸽子信使")

    def test_own_trigger(self):
        h = """卡名：试验
卡牌类型：场地
技能效果：己方回合结束｜治疗｜己方玩家｜数值=2｜每场上限=0"""
        self.g = build(TACTICS, h, 1, lambda: self.now)
        self.act("end")
        self.act("end")
        self.assertEqual(self.g.sides[0].home.hp, 26)
        self.act("end")
        self.assertEqual(self.g.sides[0].home.hp, 28)

    def test_move_after_attack_keeps_extra(self):
        self.cast("额外攻击｜己方随从｜数值=1", "攻击后移动｜己方随从")
        self.act("attack", self.bird, self.castle)
        self.act("move", self.bird, index=0)
        self.act("attack", self.bird, self.castle)
        self.assertNotIn(self.bird.id, self.g.options())

    def test_required_condition(self):
        c = self.g.make(0, dict(name="指定", type="事件", cost=2,
                            skills=["打出时｜随从伤害｜敌方随从｜选择=指定｜数值=2｜条件=目标生命>3"]))
        self.p.hand.append(c)
        self.assertEqual(self.g.options()[c.id]["targets"], [self.dragon.id])
        with self.assertRaises(Illegal):
            self.send("play", c, self.ant)
        self.assertEqual(self.p.mana, 6)
        self.assertIn(c, self.p.hand)

    def test_front_deploy(self):
        from cards.manual_balance import display
        from cards.manual_sandbox import choices
        data=read_card("卡名：试验\n卡牌类型：角色\n基础单位类型：常规\n可部署前线：是\n攻击力：2\n生命值：2\n部署费用：1")
        self.assertEqual(read_card(display(data)),data)
        c=self.g.make(0,data)
        self.p.hand.append(c)
        with self.assertRaises(Illegal):
            self.send("deploy",self.p.hand[1],front=True,index=0)
        self.assertEqual(self.p.mana,6)
        self.p.rear.extend(self.g.make(0,data) for _ in range(2))
        self.assertFalse(self.g.options()[c.id]["deploy"])
        self.assertTrue(any(x.get("front") and x["source"]==c.id for _,x in choices(self.g)))
        self.act("deploy",c,front=True,index=0)
        self.assertEqual(self.g.front,[c])
        self.assertNotIn(c.id,self.g.options())
        d=self.g.make(0,data)
        self.p.hand.append(d)
        self.act("deploy",d,front=True,index=0)
        self.assertEqual(self.g.front,[d,c])
        self.assertFalse(any(row["action"]=="移动" for row in self.g.events))

    def test_front_blocked(self):
        c=self.g.make(0,dict(name="试验",type="突击",cost=1,atk=2,hp=3,front_deploy=True))
        self.p.hand.append(c)
        for owner,n in ((1,1),(0,5)):
            self.g.front=[self.g.make(owner,c.base) for _ in range(n)]
            with self.assertRaises(Illegal):
                self.send("deploy",c,front=True,index=0)
            self.assertIn(c,self.p.hand)
            self.assertEqual(self.p.mana,6)

    def test_field_return_fire(self):
        self.cast("场地反击｜敌方玩家｜数值=2｜持续=本回合")
        self.act("attack",self.bird,self.castle)
        self.assertEqual(self.bird.hp,3)
        self.act("move",self.rabbit,index=0)
        self.act("attack",self.rabbit,self.castle)
        self.assertEqual(self.rabbit.hp,2)
        self.act("end")
        self.assertFalse(self.castle.bonuses.get("场地反击"))

    def test_silence_during_chain(self):
        self.rabbit.effects=[dict(when="回合结束",op="治疗",target="己方玩家",value=2)]
        self.g.enqueue([self.rabbit],lambda c:("回合结束",))
        self.rabbit.silent=True
        self.g.resolve()
        self.assertEqual(self.home.hp,24)

    def test_stale_id_after_intervening_action(self):
        previous=self.send("move",self.rabbit,index=0)
        self.drain()
        self.act("attack",self.rabbit,self.castle)
        with self.assertRaisesRegex(Illegal,"请求标识重复"):
            self.g.submit(0,dict(op="end",version=self.g.version,request=previous["request"]))

    def test_invalid_lines(self):
        for line in ["主动｜治疗｜己方玩家｜公式=目标生命除0", "主动｜治疗｜己方玩家｜公式=未知值",
                     "主动｜护盾｜己方玩家｜数值=1｜费用=13", "常驻｜持续光环｜己方随从｜选择=随机｜数值=1",
                     "主动｜持续光环｜敌方随从｜数值=2｜持续=指定回合数｜时长=0",
                     "主动｜治疗｜己方玩家｜数值=1｜依赖=实伤"]:
            with self.assertRaises(ValueError):
                read_card("卡名：测试\n卡牌类型：场地\n技能效果："+line)


if __name__ == "__main__":
    unittest.main()
