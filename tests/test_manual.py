"""独立测试。运行 python -B newGeYi/tests/test_manual.py，不导入机器人。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cards.manual import Card, Illegal, Match


def deck(size=30):
    return [dict(name="场地", type="场地")] + [
        dict(name="随从"+str(i), type="常规", atk=3, hp=4, cost=1)
        for i in range(size-1)
    ]


class Rules(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.g = Match([deck(), deck(40)], 31, lambda: self.now)
        self.a = self.g.first
        self.b = 1-self.a
        self.p = self.g.sides[self.a]
        self.q = self.g.sides[self.b]

    def submit(self, op, seat=None, **args):
        g = self.g
        g.submit(g.active if seat is None else seat,
                 dict(op=op, version=g.version, request=str(g.version), **args))

    def advance(self, t):
        self.now += t
        self.g.tick()

    def start(self):
        for i in (0, 1):
            self.submit("mulligan", i, ids=[])

    def test_opening(self):
        g = self.g
        self.assertEqual([len(p.hand)+len(p.deck) for p in g.sides], [29,39])
        self.assertEqual([len(self.p.hand),len(self.q.hand)], [4,5])
        removed = {c.id for c in self.p.hand}
        g.submit(self.a, dict(op="mulligan", ids=list(removed), request="a", version=0))
        self.assertFalse(removed.intersection(c.id for c in self.p.hand))
        self.assertTrue(removed.issubset(c.id for c in self.p.deck))
        g.submit(self.b,dict(op="mulligan", ids=[],request="b",version=0))
        self.assertEqual(len(self.p.hand),5)
        self.submit("end")
        self.assertEqual((len(self.q.hand),self.q.mana,self.p.mana),(6,1,0))

    def test_private(self):
        view = str(self.g.view(self.a))
        for c in self.p.deck+self.q.deck+self.q.hand:
            self.assertNotIn(c.id, view)
        self.assertNotIn("seed", view)
        self.assertNotIn("enemyMana", view)
        old = self.g.view(self.a)
        with self.assertRaises(Illegal):
            self.submit("mulligan",self.a,ids=[self.q.hand[0].id])
        self.assertEqual(old,self.g.view(self.a))

    def test_mulligan_timeout(self):
        ids = [c.id for c in self.p.hand]
        self.advance(60)
        self.assertEqual(ids,[c.id for c in self.p.hand[:4]])
        self.assertEqual(self.g.view(self.a)["seconds"],60)

    def test_timeout(self):
        self.start()
        self.advance(60*5)
        self.assertEqual(self.g.result["winner"],self.b)
        self.assertEqual((self.p.idle,self.q.idle),(3,2))

    def test_shared_round_number(self):
        self.start()
        for number in (1, 2, 3):
            for seat in (self.a, self.b):
                self.assertEqual(self.g.active, seat)
                for viewer in (self.a, self.b):
                    self.assertEqual(self.g.view(viewer)["turn"], number)
                player = self.g.sides[seat]
                self.assertEqual((player.turns, player.mana), (number, number))
                if seat == self.b and number == 2:
                    self.advance(60)
                else:
                    self.submit("end")
        self.assertEqual([e["turn"] for e in self.g.events], [1, 1, 2, 2, 3, 3])
        self.assertEqual(self.g.turn, 4)

    def test_manual_end(self):
        self.start()
        self.advance(240)
        self.submit("end")
        self.assertEqual(self.p.idle,0)
        self.assertIsNone(self.g.result)

    def test_mana(self):
        self.start()
        for i in range(1,11):
            self.assertEqual(self.p.cap,min(i,8))
            self.submit("end")
            self.submit("end")
        self.p.grow(10)
        self.p.grant(15)
        self.assertEqual((self.p.mana,self.p.cap),(12,12))
        self.submit("end")
        self.submit("end")
        self.assertEqual(self.p.mana,12)

    def test_draw(self):
        self.start()
        self.g.draw(self.a,8)
        self.assertEqual((len(self.p.hand),len(self.p.discard)),(10,3))
        self.p.deck.clear()
        self.g.draw(self.a,3)
        self.assertEqual((self.p.home.hp,self.p.fatigue,self.q.fatigue),(24,3,0))
        self.g.draw(self.a,10)
        self.assertEqual(self.g.result["winner"],self.b)

    def test_health(self):
        h = self.p.home
        self.assertEqual((h.hp,h.maximum),(30,99))
        h.heal(100)
        self.assertEqual(h.hp,99)
        h.resize(47)
        self.assertEqual(h.hp,47)
        h.resize(150)
        self.assertEqual(h.maximum,99)
        c = self.p.hand[0]
        c.boost(150)
        self.assertEqual((c.hp,c.maximum),(99,99))
        self.g.damage([(h,50),(self.q.home,30)])
        self.assertIsNone(self.g.result["winner"])

    def test_invalid_and_duplicate(self):
        self.start()
        g = self.g
        c = self.p.hand[0]
        before = g.view(self.a)
        for i in (-1,2,True,1.5):
            with self.assertRaises(Illegal):
                self.submit("deploy", source=c.id,index=i)
        with self.assertRaises(Illegal):
            self.submit("end",self.b)
        self.assertEqual(before,g.view(self.a))
        self.advance(15)
        req = dict(op="deploy",version=g.version,source=c.id,index=0,request="test")
        g.submit(self.a,req)
        g.submit(self.a,req)
        self.assertEqual((len(self.p.rear),self.p.mana),(1,0))
        self.assertEqual(g.view(self.b)["reveal"]["name"],c.name)
        self.advance(1.5)
        self.assertIs(self.p.rear[0],c)
        self.assertEqual(g.view(self.a)["seconds"],45)
        self.advance(1.8)
        self.assertAlmostEqual(g.view(self.a)["seconds"],44.9)
        self.assertNotIn(c.id,g.options())
        with self.assertRaises(Illegal):
            g.submit(self.a, dict(req, request="new"))
        self.advance(45)
        self.assertEqual(self.p.idle,0)
        self.submit("end")
        self.assertTrue(g.options()[c.id]["move"])

    def test_capacity(self):
        self.start()
        p = self.p
        p.rear.extend(p.hand[:4])
        del p.hand[:4]
        self.assertNotIn(p.hand[0].id,self.g.options())
        self.g.front.extend(p.deck[:5])
        self.assertFalse(self.g.options().get(p.rear[1].id,{}).get("move"))
        self.g.front.clear()
        self.g.front.append(self.q.hand[0])
        self.assertFalse(self.g.options()[p.rear[1].id]["move"])

    def test_zero_and_high(self):
        self.start()
        c,d=self.p.hand[:2]
        c.cost,d.cost=0,12
        self.assertNotIn(d.id,self.g.options())
        self.submit("deploy",source=c.id,index=1)
        self.assertEqual(self.p.mana,1)

    def test_move(self):
        self.start()
        for i in range(2):
            c=self.p.hand.pop()
            self.p.rear.append(c)
            if i:
                c.type="突击"
            self.submit("move",source=c.id,index=0)
            self.advance(1)
            self.assertIs(self.g.front[0],c)
            self.assertEqual(c.id in self.g.options(),bool(i))
        self.submit("attack",source=c.id,target=self.q.home.id)
        self.advance(2)
        c.type="常规"
        c.type="突击"
        self.assertNotIn(c.id,self.g.options())
        self.assertEqual((self.q.home.hp,c.hp),(27,4))

    def test_guard(self):
        self.start()
        g=self.g
        c=self.p.hand.pop()
        self.p.rear.append(c)
        left,right,other=self.q.hand[:3]
        left.guard=right.guard=True
        self.q.rear[:]=[other,left,self.q.home,right]
        self.assertEqual(g.options()[c.id]["attack"],[])
        c.type="远程"
        self.assertEqual(g.options()[c.id]["attack"],[left.id,right.id])
        g.damage([(left,9)])
        self.assertNotIn(self.q.home.id,g.options()[c.id]["attack"])
        self.assertIn(other.id,g.options()[c.id]["attack"])
        c.type="狙击"
        self.submit("attack",source=c.id,target=other.id)
        self.assertEqual((c.hp,other.hp),(4,1))

    def test_retaliation(self):
        self.start()
        c,t=self.p.hand.pop(),self.q.hand.pop()
        c.hp=t.hp=1
        self.p.rear.append(c)
        self.g.front.append(t)
        self.submit("attack",source=c.id,target=t.id)
        self.assertEqual(self.g.front,[])
        self.assertIn(c,self.p.discard)
        self.assertIn(t,self.q.discard)

    def test_turnover(self):
        self.start()
        c,t=self.p.hand.pop(),self.q.hand.pop()
        self.p.rear.append(c)
        self.g.front.append(t)
        before=self.g.view(self.a)
        for op, args in [("move",dict(index=1)),("attack",dict(target=self.q.home.id))]:
            with self.assertRaises(Illegal):
                self.submit(op,source=c.id,**args)
        self.assertEqual(self.g.view(self.a),before)
        self.g.damage([(t,10)])
        self.submit("move",source=c.id,index=0)
        self.assertEqual(self.g.front,[c])

    def test_stale_after_timeout(self):
        self.start()
        self.now=60
        with self.assertRaises(Illegal):
            self.submit("deploy",self.a,source=self.p.hand[0].id,index=0)
        self.assertEqual(self.g.active,self.b)
        self.assertEqual(len(self.p.hand),5)
        self.assertEqual(self.q.mana,1)

    def test_resign(self):
        with self.assertRaises(Illegal):
            self.submit("resign",self.b)
        self.submit("resign",self.b,confirm=True)
        self.assertEqual(self.g.result["winner"],self.a)

    def test_complete_match(self):
        self.start()
        g=self.g
        for _ in range(80):
            if g.result:
                break
            if g.phase!="play":
                self.advance(g.wake-self.now)
            elif g.active==self.b:
                self.submit("end")
            else:
                opts=g.options()
                if not opts:
                    self.submit("end")
                    continue
                source,choices=next(iter(opts.items()))
                if choices.get("deploy"):
                    self.submit("deploy",source=source,index=0)
                elif choices.get("move"):
                    self.submit("move",source=source,index=0)
                else:
                    self.submit("attack",source=source,target=self.q.home.id)
        self.assertEqual(g.result["winner"],self.a)
        self.assertEqual(self.q.home.hp,0)


if __name__ == "__main__":
    unittest.main()

