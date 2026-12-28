"""玩家入口与好友房。仅使用临时同构卡库和可控时钟。"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"previews"/"星空战场"))
from lobby import fixtures
from cards.manual_accounts import Accounts, validate, private_command, import_code, export_code
from cards.manual_rooms import Rooms
from cards.manual import Illegal


class Decks(unittest.TestCase):
    def setUp(self):
        self.catalog = {i:dict(name=str(i), type="常规" if i else "场地", series=["A" if i<15 else "B"],
                               star=3) for i in range(41)}

    def problems(self, ids):
        return validate(ids, self.catalog, set(self.catalog))["errors"]

    def test_sizes_budget(self):
        for size in (30,40):
            for star in (2,3,4):
                self.catalog[0]["star"] = star
                result = validate(list(range(size)), self.catalog, self.catalog)
                self.assertEqual(result["stars"], 3*size+star-3)
                self.assertEqual(bool(result["errors"]), star > 3)
        for size in (29,41):
            self.assertTrue(self.problems(list(range(size))))

    def test_main_and_fields(self):
        ids = list(range(30))
        self.assertTrue(self.problems(ids[1:]+[30]))
        self.assertTrue(self.problems(ids+[0]))
        ids[14] = 30
        self.assertTrue(self.problems(ids))
        ids[14] = 1
        self.assertFalse(self.problems(ids))
        self.assertTrue(validate(ids, self.catalog, set(ids)-{1})["errors"])

    def test_limits(self):
        for star,limit in enumerate((4,4,3,3,2,1),1):
            for i in self.catalog:
                self.catalog[i]["star"]=1
            self.catalog[1]["star"]=star
            for copies in (limit,limit+1):
                ids = [0]+[1]*copies+list(range(2,31-copies))
                self.assertEqual(bool(self.problems(ids)),copies>limit)
        for limit in (0,1,2):
            self.catalog[1].update(star=1,limit=limit)
            self.assertTrue(self.problems([0,1,1,1]+list(range(2,28))))
        self.catalog[1].update(token=True,limit=4)
        self.assertTrue(self.problems(list(range(30))))

    def test_code(self):
        code=export_code("X",["a"]*40)
        self.assertEqual(import_code("X",code),["a"]*40)
        for bad in (code,"YL2.!!!!","bad"):
            with self.assertRaises(Illegal):
                import_code("Y",bad)

    def test_explain_deck(self):
        issues = self.problems([1]*5)
        self.assertTrue(any("还需 25 张" in e for e in issues))
        self.assertTrue(any("已带 5 张" in e for e in issues))
        self.assertTrue(any("缺少场地" in e for e in issues))
        self.assertTrue(any("有 2 张场地" in e for e in self.problems([0,0])))
        self.catalog[0]["star"] = 6
        self.assertTrue(any("超出预算 3 点" in e for e in self.problems(list(range(30)))))
        with self.assertRaisesRegex(Illegal,"其他分区"):
            import_code("Y",export_code("X",["1"]))


class RoomCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT/"_tmp_tests")
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.users=[("共享",u) for u in fixtures(self.root)]
        self.now=100
        self.accounts=Accounts(self.root,lambda:self.now)
        self.hub=Rooms(self.accounts,lambda:self.now)
        self.codes=[self.accounts.issue(u) for u in self.users]
        self.keys=[self.accounts.login(c,"test") for c in self.codes]
        self.decks=[next(iter(self.call(i,"profile")["decks"])) for i in range(2)]

    def call(self,i,op,**params):
        return self.hub.handle(self.keys[i],"test-seat-"+str(i),dict(op=op,**params))

    def host(self):
        return self.call(0,"create",deck=self.decks[0],revision=1)["room"]

    def start(self):
        code=self.host()
        self.id=self.call(1,"join",deck=self.decks[1],revision=1,code=code)["matchId"]
        return self.hub.rooms[code]

    def battle(self,i,**kw):
        return self.call(i,"battle",matchId=self.id,**kw)


class Friends(RoomCase):
    def test_draft_reasons_and_preview(self):
        data = self.call(0,"profile")
        deck = data["decks"][self.decks[0]]
        with self.assertRaisesRegex(Illegal,"第 2 张"):
            self.call(0,"check",ids=[deck["ids"][0],"not-in-catalog"])
        with self.assertRaisesRegex(Illegal,"填写卡组名称"):
            self.call(0,"save",ids=[],name=" ")
        with self.assertRaisesRegex(Illegal,"最多 40 张"):
            self.call(0,"check",ids=deck["ids"]*2)
        with self.accounts.db(write=True) as db:
            import json
            c = deck["ids"][0]
            row = json.loads(db.execute("select body from cards where c=?",(c,)).fetchone()[0])
            row["manual"]["limit"] = 0
            db.execute("update cards set body=? where c=?",(json.dumps(row),c))
        relaxed = dict(limits=False)
        self.assertFalse(self.call(0,"check",ids=deck["ids"],rules=relaxed)["errors"])
        saved=self.call(0,"save",name="草稿",ids=deck["ids"],rules=relaxed)
        self.assertIn("已禁用",saved["errors"][0])
        with self.assertRaisesRegex(Illegal,"已禁用"):
            self.call(0,"create",deck=saved["deck"],revision=1)

    def test_six_star_visible_face_one_slot(self):
        game=self.start().game
        side=game.sides[0]
        card=next(c for c in side.deck if c.atk is not None)
        side.deck.remove(card)
        side.hand.insert(0,card)
        game.catalog[card.name]["star"]=6
        self.assertEqual(card.star,0)
        self.assertEqual(game.snapshot_for(0)["hand"][0]["star"],6)
        side.hand.remove(card)
        game.front.append(card)
        for seat in (0,1):
            front=game.snapshot_for(seat,playback=True)["rows"][1]
            self.assertEqual([(c["id"],c["star"]) for c in front],[(card.id,6)])
        self.assertEqual(card.star,0)

    def test_otp(self):
        with self.assertRaises(Illegal):
            self.accounts.login(self.codes[0],"test")
        with self.assertRaises(Illegal):
            self.accounts.issue(self.users[0])
        self.now+=60
        c=self.accounts.issue(self.users[0])
        self.now+=300
        with self.assertRaises(Illegal):
            self.accounts.login(c,"test")
        self.assertEqual(self.accounts.identify(self.keys[1]),self.users[1])
        self.call(1,"logout")
        with self.assertRaises(Illegal):
            self.call(1,"profile")

    def test_session_lifetime(self):
        start=self.now
        self.now=start+86400*30
        self.assertEqual(self.accounts.identify(self.keys[0]),self.users[0])
        self.now=start+86400*365-1
        reopened=Accounts(self.root,lambda:self.now)
        self.assertEqual(reopened.identify(self.keys[0]),self.users[0])
        self.now+=1
        with self.assertRaises(Illegal):
            self.call(0,"profile")

    def test_rate(self):
        for _ in range(12):
            with self.assertRaises(Illegal):
                self.accounts.login("error","other")
        with self.assertRaisesRegex(Illegal,"尝试过多"):
            self.accounts.login("error","other")

    def test_shared_decks(self):
        self.call(0,"save",name="自建",ids=[])
        self.assertIn("自建",private_command(self.root,self.users[0][1],"伊菈对战卡组"))
        self.assertNotIn("自建",private_command(self.root,self.users[1][1],"伊菈对战卡组"))
        for i in range(28):
            self.call(0,"save",name=str(i),ids=[])
        with self.assertRaises(Illegal):
            self.call(0,"save",name="越界",ids=[])
        with self.accounts.db() as db:
            self.assertEqual(self.accounts.player(db,self.users[0])["decks"],[])
            self.assertEqual(db.execute("select count(*) from events").fetchone()[0],0)

    def test_removed_after_host(self):
        code=self.host()
        with self.accounts.db(write=True) as db:
            db.execute("delete from items where u=?",(self.users[0][1],))
        with self.assertRaises(Illegal):
            self.call(1,"join",code=code,deck=self.decks[1],revision=1)
        self.assertEqual(len(self.hub.rooms[code].members),1)
        self.assertNotIn(self.users[1],self.hub.by_user)

    def test_partitions(self):
        code=self.host()
        with self.accounts.db(write=True) as db:
            db.execute("insert into servers select '其他',config,version from servers where s='共享'")
            db.execute("insert into players select '其他',u,body from players where s='共享'")
            db.execute("insert into cards select '其他',c,num,body from cards where s='共享'")
            db.execute("insert into items select '其他',i,c,u,ts,source,mark,locked from items where s='共享'")
        self.keys[1]=self.accounts.login(self.accounts.issue(("其他",self.users[1][1])),"test")
        with self.assertRaises(Illegal):
            self.call(1,"join",code=code,deck=self.decks[1],revision=1)

    def test_reconnect_and_lease(self):
        room=self.start()
        first=self.battle(0)
        self.now+=5
        with self.assertRaises(Illegal):
            self.hub.handle(self.keys[0],"other-tab",dict(op="resume"))
        self.now+=2
        self.hub.handle(self.keys[0],"other-tab",dict(op="resume"))
        with self.assertRaises(Illegal):
            self.battle(0)
        v=self.hub.handle(self.keys[0],"other-tab",dict(op="battle",matchId=self.id))
        self.assertEqual(first["hand"],v["hand"])
        self.assertEqual(v["seconds"],53)
        self.assertNotIn(room.game.sides[1].hand[0].id,str(v))

    def test_disconnect(self):
        room=self.start()
        self.now+=179
        self.assertEqual(self.battle(1)["phase"],"play")
        self.now+=1
        self.hub.tick()
        self.assertEqual(room.game.result,dict(winner=1,reason="断线超过 180 秒"))

    def test_timeout_first(self):
        room=self.start()
        for i in range(1,6):
            self.now+=60
            self.battle(0)
            self.battle(1)
        self.now+=179
        self.hub.tick()
        self.assertIn("无操作", room.game.result["reason"])

    def test_rematch(self):
        room=self.start()
        self.battle(0,command=dict(op="resign",confirm=True,request="test",version=0))
        self.call(0,"rematch")
        self.assertIsNotNone(room.game.result)
        new=self.call(1,"rematch")
        self.assertNotEqual(self.id,new["matchId"])
        with self.assertRaises(Illegal):
            self.battle(0)
        self.id=new["matchId"]
        self.assertEqual(self.battle(0)["phase"],"mulligan")

    def test_rematch_change_deck_and_revision(self):
        room=self.start()
        previous=room.game
        self.battle(0,command=dict(op="resign",confirm=True,request="test",version=0))
        ids=self.call(0,"profile")["decks"][self.decks[0]]["ids"]
        second=self.call(0,"save",ids=ids,name="新卡组")["deck"]
        self.call(0,"rematch",deck=second,revision=1,matchId=self.id)
        self.assertIs(room.game,previous)
        self.assertEqual(self.call(0,"profile")["roomDeck"],second)
        self.assertEqual(self.call(1,"profile")["roomDeck"],self.decks[1])
        self.assertFalse(self.call(0,"cancelRematch",matchId=self.id)["agreed"])
        self.call(0,"save",deck=second,revision=1,ids=ids[::-1],name="修改版")
        for bad in (dict(deck=second,revision=1),dict(deck="missing",revision=1),
                    dict(deck=second,revision=2,matchId="expired")):
            with self.assertRaises(Illegal):
                self.call(0,"rematch",**bad)
        self.assertFalse(room.rematch)
        self.call(1,"rematch")
        self.call(0,"rematch",deck=second,revision=2)
        self.assertEqual(room.members[0]["revision"],2)
        self.assertEqual(room.game.snapshot[0],previous.snapshot[0][::-1])


if __name__=="__main__":
    unittest.main()
