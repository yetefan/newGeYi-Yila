"""候选编译与编辑回滚。只读随源码提供的文本，测试数据库均为临时库。"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"newGeYi"))
from cards.manual import Card, Match, Side
from cards.manual_balance import Balance, display
from cards.manual_sandbox import read_card
from cards import core, admin
from cards.manual_accounts import Accounts
sys.path.insert(0,str(ROOT/"previews"/"星空战场"))
from balance_trial import current, seed, switch, sync
from paired import private_address, PairedLobby


class Candidates(unittest.TestCase):
    def setUp(self):
        plan=ROOT/"previews"/"星空战场"/"平衡候选.json"
        self.plan=json.loads(plan.read_text(encoding="utf-8-sig"))
        self.cards={a["name"]:dict(a["definition"],name=a["name"]) for a in self.plan}

    def test_roundtrip(self):
        self.assertEqual(len(self.cards),len(self.plan))
        self.assertEqual(len({a["code"] for a in self.plan}),len(self.plan))
        for name,d in self.cards.items():
            with self.subTest(name=name):
                self.assertEqual(read_card(display(d)),d)

    def test_single_card(self):
        """每张牌经过真实行动入口，检查首个合法行动可结算。"""
        for name,d in self.cards.items():
            with self.subTest(name=name):
                now=0
                g=Match.__new__(Match)
                g.setup(1,lambda:now,self.cards)
                for token in ("给","契约魔兔","炼金魔像","奶龙·寄生","五条悟","两面宿傩"):
                    g.catalog[token]=dict(name=token,type="常规",cost=1,atk=1,hp=1)
                g.active=0
                g.turn=4
                g.phase="play"
                source=g.make(0,d)
                for i in [0,1]:
                    home=source if d["type"]=="场地" and i==0 else g.make(i,dict(name="试验场",type="场地"))
                    dummy=g.make(i,dict(name="木人",type="常规",atk=1,hp=3,cost=1))
                    pile=[g.make(i,dummy.base) for _ in range(6)]
                    g.sides.append(Side(pile,home,[home,dummy],mana=12,cap=12))
                if d["type"]!="场地":
                    g.sides[0].hand=[source]
                else:
                    g.enqueue([source],lambda c:("战斗开始", "己方回合开始"))
                    g.resolve()
                opts=g.options().get(source.id,{})
                op=next((k for k in ("arm","deploy","play","skill") if opts.get(k)),"end")
                if d["type"]!="场地":
                    self.assertNotEqual(op,"end")
                targets=opts.get("targets") or [None]
                g.submit(0,dict(op=op,source=source.id,target=targets[0],index=0,request="test",version=0))
                while g.phase in ("reveal","animation"):
                    now=g.wake
                    g.tick()
                self.assertFalse(any(e["action"] in ("公式无效","连锁中止") for e in g.events))

    def test_branches(self):
        for tags,hp,count,draw in [(["灾厄"],20,1,0),(["守望者"],40,2,0),([],30,1,3)]:
            now=0
            g=Match.__new__(Match)
            g.setup(1,lambda:now,{})
            g.active=0
            g.phase="play"
            card=g.make(0,self.cards["最初亦是最后"])
            for i in [0,1]:
                h=g.make(i,dict(name="试验场",type="场地"))
                unit=g.make(i,dict(name="木人",tags=tags,type="常规",cost=1,atk=1,hp=3))
                g.sides.append(Side([g.make(i,unit.base) for _ in range(4)],h,[h,unit],mana=8,cap=8))
            g.sides[0].hand.append(card)
            g.submit(0,dict(op="play",source=card.id,version=0,request="test"))
            g.tick(20)
            for p in g.sides:
                self.assertEqual((p.home.hp,len(p.rear),len(p.hand)),(hp,count,draw))

    def test_reject_incomplete_compare(self):
        with self.assertRaises(ValueError):
            Card("x",0,"错误",type="事件",cost=2,skills=["打出时｜抽牌｜己方玩家｜左标签=灾厄｜数值=1"])


class Review(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=ROOT/"_tmp_tests")
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        rows=[]
        with closing(core.connect(self.root)) as db:
            cfg=json.loads(db.execute("select config from servers where s='共享'").fetchone()[0])
            cfg["series"]["A"]=dict(name="A")
            db.execute("update servers set config=?",(json.dumps(cfg),))
            db.execute("insert into art values('sample',?)",(b"sample",))
            for n in ("1","2"):
                a=dict(name=n,series=["A"],state="发布",star=2,type="角色",effects=[],tags=[],art="sample",rev=1)
                db.execute("insert into cards values('共享',?,?,?)",(n,n,json.dumps(a)))
                rows.append(dict(name=n,code=n,num=n,rev=1,definition=dict(type="常规",cost=1,atk=1,hp=2,guard=False)))
            db.execute("insert into once values('共享','统一图鉴编号',?)",(json.dumps(dict(cards={"1":"1","2":"2"},series={})),))
        p=self.root/"plan.json"
        p.write_text(json.dumps(rows),encoding="utf-8")
        self.editor=Balance(self.root/"cards.db",p,self.root)
        self.opts=dict(ids=["1","2"],rev=0,base=self.editor.base,action="save")

    def test_batch_and_restore(self):
        original=(self.root/"cards.db").read_bytes()
        edit=dict(self.opts,patch=dict(type="突击",cost=2,guard=True,limit=1))
        rev=self.editor.request(edit)
        self.assertTrue(all(a["type"]=="突击" for a in self.editor.snapshot()[1].values()))
        with self.assertRaises(ValueError):
            self.editor.request(edit)
        self.editor.request(dict(self.opts,action="restore",rev=rev,version=0))
        self.assertEqual(self.editor.snapshot()[1],self.editor.rows)
        self.assertEqual((self.root/"cards.db").read_bytes(),original)

    def test_atomic_reject(self):
        for patch in (dict(cost=-1),dict(limit=3),dict(hp=0),dict(star=1)):
            with self.assertRaises(ValueError):
                self.editor.request(dict(self.opts,patch=patch))
        self.assertEqual(self.editor.snapshot()[0],0)

    def test_recovery_drill(self):
        file=admin.backup(self.root)
        with closing(sqlite3.connect(self.root/"cards.db")) as db,db:
            db.execute("update cards set body=json_set(body,'$.manual',json('{}'))")
        self.assertEqual(admin.restore(self.root,file.name,True)["cards"],2)
        with closing(sqlite3.connect(self.root/"cards.db")) as db:
            self.assertEqual(db.execute("pragma integrity_check").fetchone()[0],"ok")
            self.assertTrue(all("manual" not in json.loads(v) for v, in db.execute("select body from cards")))


    def trial(self):
        target = self.root/"trial"
        with closing(core.connect(target)) as db, db:
            db.execute("begin immediate")
            seed(db,self.editor)
            version = sync(db,self.editor,self.editor.rows,None)
        return Accounts(target), version

    def test_isolated_rules_switch(self):
        accounts, first = self.trial()
        self.editor.request(dict(self.opts,ids=["1"],patch={"disabled":True}))
        with accounts.db(write=True) as db:
            second = sync(db,self.editor,self.editor.snapshot()[1],first)
            self.assertNotEqual(first,second)
            self.assertEqual(list(accounts.catalog(db,"共享")),["2"])
            with self.assertRaises(ValueError):
                switch(db,None,first)
            with self.assertRaises(ValueError):
                switch(db,"missing",second)
            self.assertEqual(current(db),second)
            switch(db,first,second)
            self.assertEqual(len(accounts.catalog(db,"共享")),2)
            self.assertEqual(accounts.catalog(db,"其他"),{})
            self.assertEqual(sync(db,self.editor,self.editor.rows,first),first)
            self.assertEqual(db.execute("select count(*) from manual_editions").fetchone()[0],2)
            switch(db,None,first)
            self.assertEqual(accounts.catalog(db,"共享"),{})
            self.assertTrue(all("manual" not in json.loads(v) for v, in db.execute("select body from cards")))

    def test_rules_drift_and_damage(self):
        accounts, first = self.trial()
        for sql in ("update cards set body=json_set(body,'$.star',3)",
                    "update cards set body=json_set(body,'$.enabled',0)",
                    "delete from cards where c='1'",
                    "update once set body='{\"cards\":{}}'",
                    "update manual_editions set body='{}'"):
            with self.subTest(sql=sql), self.assertRaises(ValueError), accounts.db(write=True) as db:
                db.execute(sql)
                accounts.catalog(db,"共享")
        with accounts.db() as db:
            self.assertEqual(len(accounts.catalog(db,"共享")),2)
            self.assertEqual(current(db),first)

    def test_rules_refuse_source(self):
        with closing(sqlite3.connect(self.editor.source)) as db, db:
            db.execute("begin")
            with self.assertRaisesRegex(ValueError,"候选源库"):
                sync(db,self.editor,self.editor.rows,None)

    def test_address_scope(self):
        for addr in ("10.0.0.1","172.16.0.1","172.31.255.254","192.168.1.1"):
            self.assertTrue(private_address(addr))
        for addr in ("0.0.0.0","172.32.0.1","169.254.1.1","::","8.8.8.8"):
            with self.assertRaises(ValueError):
                PairedLobby(self.root,None,["a","b"],addr)

