"""战斗记录、个人统计与装扮。所有库都位于测试临时目录。"""
import json
import sqlite3
import unittest
from unittest.mock import patch

if __package__:
    from .test_manual_rooms import RoomCase, Illegal, Accounts, Rooms
else:
    from test_manual_rooms import RoomCase, Illegal, Accounts, Rooms
from lobby import ITEMS, GOALS, saved_trial
from cards.manual_history import History, ranking


class Archives(RoomCase):
    def setUp(self):
        super().setUp()
        self.hub.history = History(self.accounts, items=ITEMS, achievements=GOALS)

    def resign(self, i=0):
        self.battle(i, command=dict(op="resign", confirm=True, version=self.battle(i)["version"], request="resign"))

    def again(self):
        self.call(0, "rematch")
        self.id = self.call(1, "rematch")["matchId"]

    def test_styles_locked_at_start(self):
        self.assertNotIn("逐光者", str(self.call(0, "wardrobe")))
        with self.assertRaises(Illegal):
            self.call(0, "equip", kind="desk", value="碧潮")
        self.call(0, "equip", kind="desk", value="暮紫")
        self.call(0, "equip", kind="back", value="蔷薇")
        self.start()
        self.assertEqual(self.battle(1)["look"]["them"]["back"], "蔷薇")
        self.assertEqual(self.battle(1)["look"]["desk"], "星空")
        self.call(0, "equip", kind="desk", value="星空")
        self.assertEqual(self.battle(0)["look"]["desk"], "暮紫")
        self.resign()
        self.call(0,"equip",kind="desk",value="暮紫")
        for i in range(2):
            self.call(i, "equip",kind="random", value=True)
        self.again()
        self.assertEqual(self.battle(1)["look"]["desk"], self.battle(0)["look"]["desk"])

    def test_hidden_operations_never_change_opponent_tape(self):
        g = self.start().game
        i = g.first
        side = g.sides[i]
        # 把一张反制放在先手第一次抽牌的位置。
        if not any(c.type=="反制" for c in side.hand):
            c = next(c for c in side.deck if c.type=="反制")
            side.deck.remove(c)
            side.deck.append(c)
        for seat in (0,1):
            self.battle(seat,command=dict(op="mulligan",ids=[],version=0,request="start"))
        c = next(c for c in side.hand if c.type=="反制")
        for op in ("arm","refund"):
            state = self.battle(i,command=dict(op=op,source=c.id,version=self.battle(i)["version"],request=op))
            self.assertFalse(state["error"])
        self.resign()
        mine = self.call(i, "replay", id=self.id)
        foe = self.call(1-i, "replay", id=self.id, seat=i)
        self.assertEqual(len(mine["frames"])-len(foe["frames"]), 2)
        self.assertNotIn(c.id, str(foe))
        self.assertTrue(any(x.get("armed") for x in mine["cards"]))
        self.assertNotIn("seconds", str(foe["frames"]))
        self.assertEqual([x["version"] for x in foe["frames"]], list(range(len(foe["frames"]))))
        self.assertNotIn("卡牌", self.call(i,"stats")["public"]["groups"])
        self.assertNotIn("卡组", self.call(i,"stats")["public"]["groups"])

    def test_replay_access_and_reopen(self):
        self.start()
        self.resign()
        tape = self.call(0,"replay",id=self.id)
        self.hub = Rooms(Accounts(self.root,lambda:self.now),lambda:self.now)
        self.assertEqual(self.call(0,"replay",id=self.id),tape)
        with self.accounts.db(write=True) as db:
            db.execute("insert into players select s,'guest',body from players where u=?", (self.users[0][1],))
            db.execute("insert into servers select '其他',config,version from servers where s='共享'")
            db.execute("insert into players select '其他',u,body from players where s='共享'")
        for who in [("共享","guest"),("其他",self.users[0][1])]:
            with self.assertRaises(Illegal):
                self.hub.history.handle(who,"replay",dict(id=self.id,seat=0))
        with self.assertRaises(Illegal):
            self.call(0,"replay",id="unknown")

    def test_save_once_rematch_and_achievements(self):
        room = self.start()
        self.resign()
        self.hub.history.save(room)
        self.assertEqual(len(self.call(0,"history")["records"]),1)
        self.assertNotIn("逐光者",str(self.call(0,"wardrobe")))
        self.assertIn("逐光者",str(self.call(1,"wardrobe")))
        with self.assertRaises(Illegal):
            self.call(1,"equip",kind="desk",value="碧潮")
        self.again()
        self.resign()
        self.call(1,"equip",kind="desk",value="碧潮")
        self.assertEqual(self.call(1,"stats")["mine"]["best"],2)
        with self.accounts.db() as db:
            p = self.accounts.player(db,self.users[1])
            self.assertEqual(p["manualExtras"]["trial"]["owned"].count("dawn"),1)
            self.assertEqual(db.execute("select count(*) from events").fetchone()[0],0)

    def test_modes_no_official_rewards(self):
        for mode in ("ai","custom"):
            self.hub.history = History(self.accounts,mode,ITEMS,GOALS)
            self.start()
            self.resign()
            self.assertEqual(self.call(0,"stats")["mine"]["games"],1)
            self.assertEqual(self.call(1,"wardrobe")["goals"],[])
            self.call(0,"leave")
        self.hub.history = History(self.accounts,"pvp")
        self.assertEqual(self.call(1,"stats")["versions"],[])
        self.assertEqual(self.call(1,"history")["records"],[])

    def test_version_change_does_not_change_old_frames(self):
        self.start()
        self.resign()
        old_id = self.id
        old = self.call(0,"replay",id=old_id)
        with self.accounts.db(write=True) as db:
            cid,body = db.execute("select c,body from cards limit 1").fetchone()
            data = json.loads(body)
            data["manual"]["definition"]["text"] = "后续版本"
            db.execute("update cards set body=? where c=?",(json.dumps(data),cid))
        self.again()
        self.resign(1)
        self.assertEqual(self.call(0,"replay",id=old_id),old)
        self.assertEqual(len(self.call(0,"stats")["versions"]),2)
        self.assertEqual(self.call(0,"stats",balance=old["balance"])["mine"]["losses"],1)
        self.assertEqual(self.call(0,"stats")["mine"]["losses"],0)

    def test_disconnect_and_retry(self):
        room = self.start()
        self.now += 181
        with patch.object(self.hub.history,"save",side_effect=sqlite3.OperationalError()):
            self.hub.tick()
        with self.assertRaises(Illegal):
            self.call(0, "leave")
        self.now += 5
        self.hub.tick()
        tape = self.call(0,"replay",id=self.id)
        self.assertIn("断线", tape["frames"][-1]["result"]["reason"])
        self.assertEqual(tape["frames"][-1]["cursor"],len(tape["events"]))
        self.assertEqual(self.call(0,"stats")["mine"]["draws"],1)
        self.assertIsNotNone(room.finished_at)

    def test_leaderboard_threshold(self):
        sample = dict(order="后手",field="A",deck="1",name="1",faction="A",cards=[],outcome="胜")
        result = ranking({"a":[sample]*19,"b":[sample]*20},{"a":"甲","b":"乙"})
        self.assertEqual([r["label"] for r in result["rate"]],["乙"])
        self.assertEqual(result["best"][0]["best"],20)

    def test_shared_ledger_reward_is_once(self):
        # 仅在临时同构库验证正式路径，未配置任何线上奖励。
        with self.accounts.db(write=True) as db:
            for who in self.users:
                p = self.accounts.player(db,who)
                p.update(known={},book={"codes":{}},permanent=0,awards={},day="",active="",streak=0,series=[],wish=[])
                db.execute("update players set body=? where s=? and u=?", (json.dumps(p),*who))
            cfg = json.loads(db.execute("select config from servers where s='共享'").fetchone()[0])
            cfg["series"]["群友系列"] = {"name":"样例","friend":True}
            cfg["milestones"] = {}
            db.execute("update servers set config=? where s='共享'",(json.dumps(cfg),))
            for cid,body in db.execute("select c,body from cards").fetchall():
                db.execute("update cards set body=? where c=?", (json.dumps(dict(json.loads(body),type="角色",ways=["成就"])),cid))
        goal = dict(id="sample",name="测试",caption="测试",metric="wins",target=1,draws=2,card="fixture-1")
        self.hub.history = History(self.accounts,"pvp",achievements=[goal])
        room = self.start()
        self.resign()
        self.hub.history.save(room)
        self.again()
        self.resign()
        with self.accounts.db() as db:
            self.assertEqual(db.execute("select count(*) from items where source='成就'").fetchone()[0],1)
            self.assertEqual(self.accounts.player(db,self.users[1])["permanent"],2)
            self.assertEqual(self.accounts.player(db,self.users[0])["permanent"],0)

    def test_start_saved_lobby_twice(self):
        def boot():
            with patch("lobby.webbrowser.open_new_tab") as browser, patch("lobby.Lobby.serve_forever"), patch("builtins.print"):
                saved_trial(self.root)
                return [call.args[0].split("#trial=")[1] for call in browser.call_args_list]
        codes = boot()
        self.assertEqual(len(codes),2)
        root = self.root/"star-lobby-201"
        local = Accounts(root)
        key = local.login(codes[0],"test")
        hub = Rooms(local,history=History(local,items=ITEMS))
        hub.handle(key,"test-arch",dict(op="equip",kind="desk",value="暮紫"))
        # 仅在本次临时库模拟首次启动经过 61 秒，重新走真实校验路径。
        with local.db(auth=True,write=True) as db:
            db.execute("update limits set until=until-61")
        new_codes = boot()
        reopened = Accounts(root)
        new_key = reopened.login(new_codes[0],"test")
        new_hub = Rooms(reopened,history=History(reopened,items=ITEMS))
        self.assertEqual(new_hub.handle(new_key,"test-arch",dict(op="wardrobe"))["style"]["desk"],"暮紫")

    def test_persistent_scratch_guard(self):
        root = self.root/"star-lobby-201"
        root.mkdir()
        (root/"cards.db").write_bytes(b"not-a-trial")
        with self.assertRaises(ValueError):
            saved_trial(self.root)
        self.assertEqual((root/"cards.db").read_bytes(),b"not-a-trial")
