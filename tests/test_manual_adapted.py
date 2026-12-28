"""旧卡语义回归，仅使用公开候选文本、虚构场上对象及固定种子。"""
from pathlib import Path
import sys
import json
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"newGeYi"))
from cards.manual import Match, Side
from cards.manual_sandbox import read_card
from cards.manual_balance import display


class Adapted(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows=json.loads((ROOT/"previews/星空战场/平衡候选.json").read_text("utf-8-sig"))
        cls.cards={int(a["code"]):dict(a["definition"],name=a["name"]) for a in rows}
        cls.token=dict(name="奶龙·寄生",type="常规",cost=1,atk=1,hp=3,
                       skills=["己方回合结束｜玩家伤害｜己方玩家｜数值=1｜每场上限=3"])

    def setUp(self):
        self.now=0
        g=self.g=Match.__new__(Match)
        self.unit=dict(name="靶",type="常规",cost=1,atk=3,hp=5)
        self.magic=dict(name="光",cost=0,type="事件",tags=["神圣仪式"],skills=["打出时｜抽牌｜己方玩家｜数值=1"])
        g.setup(3,lambda:self.now,{"奶龙·寄生":self.token,"靶":dict(self.unit,star=3),"光":dict(self.magic,star=5)})
        g.phase,g.turn,g.first,g.active="play",4,0,0
        for i in [0,1]:
            home=g.make(i,dict(name="场地",type="场地"))
            g.sides.append(Side([g.make(i,self.unit) for _ in range(10)],home,[home],mana=12,cap=12))
        self.p,self.q=g.sides

    def unit_at(self,i=0,**changes):
        c=self.g.make(i,dict(self.unit,**changes))
        self.g.sides[i].rear.append(c)
        self.g.enter(c)
        self.g.resolve()
        return c

    def cmd(self,op,**args):
        g=self.g
        v=g.version+g.private[g.active]
        g.submit(g.active,dict(request=str(v),op=op,version=v,**args))
        while g.phase in ("animation","reveal"):
            self.now=g.wake
            g.tick()

    def play(self,n,**changes):
        data=read_card(display(self.cards[n]))
        c=self.g.make(self.g.active,dict(data,**changes))
        p=self.g.sides[self.g.active]
        p.hand.append(c)
        p.mana=12
        self.cmd({"反制":"arm","事件":"play"}.get(c.type,"deploy"),source=c.id,index=len(p.rear))
        return c

    def test_shinjuku(self):
        from cards.manual_balance import SHINJUKU
        g=self.g
        for name,atk,hp in [("五条悟",6,12),("两面宿傩",8,10)]:
            g.catalog[name]=dict(name=name,atk=atk,hp=hp,type="常规",cost=1,**SHINJUKU[name])
        other=self.unit_at(atk=2,hp=15)
        self.play(225)
        a,b=self.p.rear[-1],self.q.rear[-1]
        self.assertEqual((a.name,b.name,other.atk),("五条悟","两面宿傩",2))
        g.tick_modifiers(0)
        self.assertEqual([a.absorb(4) for _ in range(4)],[0,0,0,4])
        g.damage([(a,4)])
        self.assertFalse(a.bonuses.get("免疫伤害次数"))
        g.enqueue([a],lambda c:("己方回合结束",))
        g.resolve()
        self.assertEqual(a.hp,11)
        g.enqueue([a],lambda c:("己方回合开始",))
        g.resolve()
        b.fresh=False
        g.tick_modifiers(0)
        self.assertEqual(g.permissions(b),(False,False))
        g.tick_modifiers(1)
        self.assertEqual(g.permissions(b),(True,True))
        for n in (1,2):
            g.enqueue([b],lambda c:("攻击后",))
            g.resolve()
            self.assertEqual(other.hp,15-3*n)
            self.assertEqual(a in self.p.discard,n==2)

    def test_removal_and_previous(self):
        a=self.unit_at(1,atk=7,hp=8)
        self.play(100)
        self.assertIn(a,self.q.discard)
        self.assertFalse(a.fallen)
        self.assertEqual((self.p.home.hp,self.q.home.hp),(26,23))
        self.unit_at(1)
        self.play(104)
        self.assertEqual((self.p.home.hp,self.q.home.hp),(21,19))
        self.p.home.hp=3
        self.unit_at(1)
        self.play(105)
        self.assertEqual((self.p.home.hp,len(self.q.rear)),(3,2))

    def test_emptying_and_difference(self):
        self.unit_at()
        c=self.play(99)
        self.unit_at()
        self.assertEqual((len(self.p.rear),c.atk),(2,8))
        self.q.home.hp=23
        self.g.enqueue([c],lambda _:("攻击前",))
        self.g.resolve()
        self.assertEqual(c.atk,15)

    def test_sharing(self):
        self.play(195)
        self.g.apply(self.p.home,dict(op="玩家伤害",value=5),[self.q.home])
        self.assertEqual((self.p.home.hp,self.q.home.hp),(28,27))
        self.g.apply(self.p.home,dict(op="治疗",value=3),[self.q.home])
        self.assertEqual((self.p.home.hp,self.q.home.hp),(29,29))
        self.p.home.hp=self.q.home.hp=1
        self.g.apply(self.p.home,dict(op="玩家伤害",value=2),[self.q.home])
        self.assertIsNone(self.g.result["winner"])

    def test_transform(self):
        c=self.unit_at(1)
        self.q.rear.remove(c)
        self.g.front=[c]
        c.attacks=1
        self.play(173)
        token=self.g.front[0]
        self.assertEqual((token.name,token.attacks,token.hp),("奶龙·寄生",1,3))
        self.assertFalse(self.q.discard)
        for _ in range(8):
            self.cmd("end")
        self.assertEqual(self.q.home.hp,27)

    def test_silence_purify(self):
        a=self.unit_at()
        self.play(30)
        self.g.apply(self.q.home,dict(op="消灭"),[a])
        self.assertEqual(a.hp,5)
        self.play(149)
        self.assertFalse(self.g.add_modifier(self.q.home,a,dict(op="施加状态",status="冻结"),1))
        self.unit_at(1)
        self.unit_at(1)
        self.play(78)
        self.assertTrue(all(c.silent for c in self.q.rear[1:]))
        self.g.add_modifier(self.q.home,self.q.home,dict(op="护盾"),6)
        self.play(54)
        self.assertEqual((self.q.home.shield,len(self.q.rear)),(0,2))
        self.play(178)
        self.assertEqual((len(self.q.rear),self.p.home.hp),(1,99))

    def test_transfer(self):
        self.play(61)
        self.assertEqual([x.name for x in self.p.hand],["光"])
        c=self.g.make(0,dict(self.magic,tags=["反转仪式"]))
        self.g.apply(c,dict(op="玩家伤害",value=5),[self.p.home])
        self.assertEqual((self.p.home.hp,self.q.home.hp),(30,25))

    def test_disorientation(self):
        c=self.unit_at(1,tags=["灾厄"])
        self.play(94)
        self.assertEqual(self.g.attack_targets(c),[self.q.home])
        self.play(127)
        self.cmd("end")
        self.assertEqual(self.g.options()[c.id]["attack"],[self.q.home.id])
        self.cmd("attack",source=c.id,target=self.q.home.id)
        self.assertEqual(self.q.home.hp,27)

    def test_lost_commander(self):
        a=self.unit_at()
        c=self.play(121)
        self.cmd("end")
        self.cmd("end")
        self.assertEqual(self.g.attack_targets(a),[self.p.home])
        self.cmd("attack",source=a.id,target=self.p.home.id)
        self.assertEqual(c.atk,c.base["atk"]+2)

    def test_blank(self):
        self.play(188)
        self.assertFalse(self.q.rear[1].skills)
        self.cmd("end")
        self.assertTrue(self.q.locked)
        self.assertNotIn(self.q.hand[0].id,self.g.options())
        self.assertFalse(self.g.options()[self.q.rear[1].id]["attack"])

    def test_skip(self):
        for _ in range(4):
            self.unit_at(1)
        self.play(191)
        self.assertEqual(len(self.q.rear),2)
        self.cmd("end")
        self.cmd("end")
        self.assertEqual((self.g.active,self.g.turn),(1,5))

    def test_both_skip(self):
        self.play(221)
        self.cmd("end")
        self.assertEqual((self.g.active,self.g.turn,self.p.home.hp,self.q.home.hp),(1,5,36,36))
        self.assertEqual([p.turns for p in self.g.sides],[0,1])

    def test_aura_and_total(self):
        a=self.play(194)
        b=self.play(194)
        self.assertEqual((a.atk,b.atk),(3,3))
        dragon=self.play(202)
        self.assertEqual(dragon.atk,6)
        self.assertNotIn(dragon,self.g.targets(a,dict(op="消灭",target="己方随从",lane="全部",order="全部")))
        dragon2=self.play(202)
        for _ in range(4):
            self.g.refresh()
        self.assertEqual((dragon.atk,dragon2.atk),(9,9))

    def test_forest(self):
        self.g.turn=1
        h=self.g.make(0,self.cards[208])
        self.p.home=self.p.rear[0]=h
        u=self.unit_at()
        self.g.add_modifier(h,u,dict(op="攻击变化"),5)
        self.g.refresh()
        self.assertEqual(u.atk,3)
        for _ in range(4):
            self.cmd("end")
        self.assertEqual((u.atk,h.hp),(8,30))

    def test_summon_budget(self):
        self.play(206)
        self.assertEqual(sum(c.star for c in self.p.rear),6)
        self.play(206)
        self.assertEqual(len(self.p.rear),5)
        self.play(206)
        self.assertEqual(len(self.p.rear),5)

    def test_miracle(self):
        self.p.home.hp=10
        self.unit_at(1)
        self.play(223)
        self.assertEqual((self.p.home.hp,len(self.p.rear),len(self.q.rear)),(99,5,1))
        self.assertEqual(len(self.p.hand),2)

    def test_christmas(self):
        for _ in range(3):
            self.unit_at(1)
        self.play(222)
        self.assertEqual((self.p.home.hp,len(self.p.hand),len(self.q.rear)),(40,2,2))
        self.assertTrue(all(c.star==5 for c in self.p.hand))

    def test_strategy_and_wait(self):
        enemy=self.unit_at(1,atk=6)
        a=self.play(169)
        self.play(170)
        b=self.play(171)
        self.assertEqual((a.atk,b.atk,enemy.atk),(6,6,3))
        self.cmd("end")
        self.cmd("end")
        self.assertEqual((a.atk,b.atk,enemy.atk),(5,5,4))
        self.cmd("end")
        self.cmd("end")
        self.assertEqual((a.atk,b.atk,enemy.atk),(4,4,5))

    def test_blitz(self):
        a=self.play(167,tags=["闪电战"])
        b=self.play(234,tags=["闪电战"])
        for c in [a,b]:
            self.assertEqual(self.g.options()[c.id]["attack"],[self.q.home.id])
        self.play(237)
        self.assertEqual(self.q.home.hp,17)

    def test_random_growth_and_priority(self):
        a=self.play(192)
        b=self.play(245)
        self.unit_at(1,hp=6)
        t=self.unit_at(1,hp=8,tags=["坦克"])
        self.assertEqual(self.g.attack_targets(b),[t])
        self.cmd("end")
        self.cmd("end")
        self.assertEqual((a.atk,t.hp),(2,4))
        self.assertEqual(self.g.plan(a),"随机随从")

    def test_counter(self):
        c=self.play(26)
        self.cmd("end")
        self.play(206)
        self.assertIn(c,self.p.discard)
        self.assertEqual(len(self.q.rear),1)

