"""独立房间、上线前 Web 边界及恢复。所有写入指向临时夹具。"""
import io
import json
import threading
from copy import deepcopy
from http.cookies import SimpleCookie
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from .test_manual_rooms import RoomCase, Illegal, ROOT
else:
    from test_manual_rooms import RoomCase, Illegal, ROOT
from cards.manual_durable import DurableRooms
from cards.manual_editions import encode, fingerprint
from cards.manual_history import History
from cards.manual_modes import spectate
from cards import manual_roster
from cards.manual_web import Site, origin_host, assets, COOKIE


class Modes(RoomCase):
    def create(self,seat=0,kind="friend",**kw):
        return self.call(seat,"create",deck=self.decks[seat],revision=1,kind=kind,**kw)

    def test_custom_approval_and_limits(self):
        for bad in (dict(health=100),dict(mana=13),dict(mana=-1),dict(timed=0),dict(unowned=True)):
            with self.assertRaises(Illegal):
                self.create(kind="custom",rules=bad)
        entry=self.create(kind="custom",rules=dict(health=66,mana=11,timed=False))
        code=entry["room"]
        with self.assertRaises(Illegal):
            self.call(1,"join",deck=self.decks[1],revision=1,code=code)
        rules=self.call(1,"inspect",code=code)["rules"]
        self.id=self.call(1,"join",deck=self.decks[1],revision=1,code=code,rules=rules)["matchId"]
        self.now+=61
        game=self.hub.rooms[code].game
        self.battle(1)
        self.assertEqual(game.sides[game.first].mana,11)
        self.assertEqual(game.sides[0].home.hp,66)
        for i in range(5):
            self.now+=70
            self.battle(0)
            self.battle(1)
        self.assertFalse(game.result)
        self.assertEqual(game.turn,1)
        self.battle(0,command=dict(op="resign",confirm=True,request="res",version=game.version))
        self.assertEqual(len(self.call(0,"history",scope="custom")["records"]),1)
        self.assertFalse(self.call(0,"history")["records"])
        self.assertFalse(self.call(0,"stats",scope="custom")["ranks"])

    def test_custom_draws_boundary(self):
        from cards.manual_accounts import validate
        cards={i:dict(name=str(i),star=4,series=["B"],type="常规",limit=0) for i in range(30)}
        cards[0].update(type="场地",series=["A"])
        ids=list(cards)
        opts=dict(budget=False,faction=False,limits=False)
        self.assertTrue(validate(ids,cards,cards)["errors"])
        self.assertFalse(validate(ids,cards,cards,opts)["errors"])
        self.assertTrue(validate(ids,cards,ids[:-1],opts)["errors"])
        self.assertTrue(validate(ids[:-1],cards,cards,opts)["errors"])
        self.assertTrue(validate([0,1,1,1,1]+ids[5:],cards,cards,opts)["errors"])
        cards[1]["token"]=True
        self.assertTrue(validate(ids,cards,cards,opts)["errors"])

    def test_private_counter_not_in_viewer(self):
        room=self.start()
        g=room.game
        for seat in (0,1):
            self.battle(seat,command=dict(op="mulligan",ids=[],version=0,request="start"))
        seat=g.active
        p=g.sides[seat]
        c=g.make(seat,dict(name="隐匿测试",type="反制",cost=1,skills=["行动前｜取消行动｜敌方行动｜响应=反制"]))
        p.hand.append(c)
        before=list(room.record.public)
        for op in ("arm","refund","arm"):
            result=self.battle(seat,command=dict(op=op,source=c.id,version=g.version+g.private[seat],
                               request=op+str(g.private[seat])))
            self.assertIsNone(result["error"])
        self.assertEqual(before,room.record.public)
        for i in range(3):
            self.battle(g.active,command=dict(op="end",version=g.version+g.private[g.active],request="end"+str(i)))
        frame=spectate(room,("共享","观众"),0,None)
        self.assertNotIn(c.id,str(frame))
        self.assertNotIn(c.name,str(frame))
        self.assertNotIn("armed",str(frame))
        self.assertEqual(frame["version"],before[-1][2])

    def test_ai_rejects_incompatible_pool(self):
        with self.assertRaisesRegex(Illegal, "高难人机"):
            self.create(kind="ai")
        self.assertFalse(self.hub.rooms)
        self.assertFalse(self.hub.by_user)

    def mock_roster(self):
        # 玩家继续用原夹具。另给五套人机专属测试牌，确保无需玩家持有。
        with self.accounts.db() as db:
            catalog = self.accounts.catalog(db, "共享")
        def card(name, kind, **stats):
            catalog[name] = dict(name=name, type=kind, star=2, series=["测试"],
                                 definition=dict(name=name, type=kind, **stats))
            return name
        allies = [card(f"随从{i}", "常规", atk=1, hp=2, cost=1) for i in range(8)]
        roster = [dict(id=i, name=f"人机{i}", ids=[card(f"基地{i}", "场地")] + (allies*4)[:29],
                       profile=dict(example=i)) for i in range(1, 6)]
        edition = SimpleNamespace(CHAMPIONS=roster, REVISION="test-v1", RULES=fingerprint(encode(catalog)))
        self.enterContext(patch.object(self.accounts, "catalog", side_effect=lambda *a: deepcopy(catalog)))
        self.enterContext(patch.object(manual_roster, "_edition", return_value=edition))
        return catalog, edition

    def test_ai_validates_whole_roster_before_draw(self):
        catalog, edition = self.mock_roster()
        with patch.object(manual_roster, "draw_champion") as draw:
            catalog["随从1"]["series"].append("群友系列")
            with self.assertRaisesRegex(Illegal, "卡池版本"):
                self.create(kind="ai")
            for series in ("群友系列", "圣夜颂歌"):
                catalog["随从1"]["series"][-1] = series
                edition.RULES = fingerprint(encode(catalog))
                with self.assertRaisesRegex(Illegal, "禁用卡"):
                    self.create(kind="ai")
            catalog["随从1"]["series"].pop()
            edition.RULES = fingerprint(encode(catalog))
            edition.CHAMPIONS[-1]["ids"].pop()
            with self.assertRaisesRegex(Illegal, "标准构筑"):
                self.create(kind="ai")
            draw.assert_not_called()

    def test_bot_independent_and_rematch(self):
        _, edition = self.mock_roster()
        draw = self.enterContext(patch.object(manual_roster, "draw_champion",
                                             side_effect=edition.CHAMPIONS[:2]))
        def command(game, seat, profile):
            self.assertEqual((seat, profile), (1, {"example": 1}))
            return dict(op="mulligan", ids=[]) if game.phase == "mulligan" else dict(op="end")
        self.enterContext(patch.dict("sys.modules", {"cards.manual_bot_view": SimpleNamespace(command=command)}))
        def reopen():
            return DurableRooms(self.accounts, History(self.accounts, "pvp"), lambda: self.now)
        self.hub = reopen()
        self.id=self.create(kind="ai")["matchId"]
        room = self.hub.by_user[self.users[0]]
        self.assertNotEqual(room.game.snapshot[0], room.game.snapshot[1])
        self.assertEqual(room.game.sides[1].home.name, "基地1")
        self.assertTrue(all("star" not in card for card in room.game.snapshot[1]))
        with patch.object(edition, "REVISION", "test-v2"):
            with self.assertRaisesRegex(Illegal, "不兼容"):
                reopen()
        self.hub = reopen()
        loaded = self.hub.by_user[self.users[0]]
        self.assertEqual((loaded.bot_id, loaded.bot_revision), (1, "test-v1"))
        self.assertEqual(loaded.game.snapshot, room.game.snapshot)
        self.assertEqual(draw.call_count, 1)
        self.battle(0,command=dict(op="mulligan",ids=[],version=0,request="start"))
        for n in range(15):
            self.now+=2
            s=self.battle(0)
            if s["phase"]=="play" and s["active"]==0:
                break
        self.assertEqual((s["phase"],s["active"]),("play",0))
        self.battle(0,command=dict(op="resign",confirm=True,version=s["version"],request="res"))
        self.assertEqual(len(self.call(0,"history",scope="ai")["records"]),1)
        self.assertFalse(self.call(0,"history")["records"])
        self.assertNotEqual(self.call(0,"rematch")["matchId"],self.id)
        self.assertEqual(draw.call_count, 2)
        self.assertEqual(loaded.game.sides[1].home.name, "基地2")
        self.assertEqual(loaded.bot_profile, {"example": 2})

    def test_queue_widen(self):
        with patch("cards.manual_rooms.strength",side_effect=[0,5]):
            a,b=(self.create(i,"queue") for i in (0,1))
        self.assertFalse(b["started"])
        self.now+=5
        r=self.call(1,"watch",room=b["room"])
        self.assertTrue(r["started"])
        self.assertEqual(r["matchId"],self.call(0,"watch",room=a["room"])["matchId"])
        self.assertEqual(len(self.hub.rooms),1)

    def test_public_only(self):
        room=self.start()
        outsider=("共享","third")
        with self.assertRaises(Illegal):
            spectate(room,self.users[0],0,None)
        for seat in (0,1):
            self.battle(seat,command=dict(op="mulligan",ids=[],version=0,request="start"))
        g=room.game
        hand=[c.id for p in g.sides for c in p.hand]
        for j in range(3):
            self.assertTrue(spectate(room,outsider,0,None)["waiting"])
            self.battle(g.active,command=dict(op="end",version=g.version,request=str(j)))
        frame=spectate(room,outsider,0,None)
        self.assertFalse(frame["options"])
        self.assertFalse(frame["hand"])
        self.assertEqual(frame["turn"],1)
        self.assertTrue(all(k not in str(frame) for k in hand))
        self.assertEqual(frame["mana"],frame["cap"])
        self.assertLess(frame["cursor"],len(g.events))

    def test_restart(self):
        def reopen():
            self.hub=DurableRooms(self.accounts,History(self.accounts,"pvp"),lambda:self.now)
        reopen()
        g=self.start().game
        for seat in (0,1):
            self.battle(seat,command=dict(op="mulligan",ids=[g.sides[seat].hand[0].id],version=0,request="start"))
        self.battle(g.active,command=dict(op="end",version=g.version,request="end"))
        before=self.battle(0)
        order=list(g.catalog)
        reopen()
        self.assertEqual(list(self.hub.by_user[self.users[0]].game.catalog),order)
        self.assertEqual(self.battle(0),before)
        self.now+=181
        reopen()
        self.assertTrue(self.battle(0)["result"])
        reopen()
        self.assertFalse(self.call(0,"profile")["room"])
        self.assertEqual(len(self.call(0,"history")["records"]),1)

    def test_idle_heartbeat_private_version(self):
        r=self.start()
        g=r.game
        for seat in (0,1):
            self.battle(seat,command=dict(op="mulligan",ids=[],version=0,request="start"))
        i=g.active
        c=g.make(i,dict(name="测试",type="反制",cost=1,skills=["行动前｜取消行动｜敌方行动｜响应=事件"]))
        g.sides[i].hand.append(c)
        args=dict(known=g.version,since=len(g.events))
        before=self.battle(1-i,**args)
        self.assertEqual(set(before),{"seconds","offline","unchanged"})
        self.battle(i,command=dict(op="arm",source=c.id,version=g.version,request="arm"))
        self.assertEqual(self.battle(1-i,**args),before)
        self.assertIn("hand",self.battle(i,**args))
        self.assertIn("hand",self.battle(1-i))
        self.battle(i,command=dict(op="end",version=g.version+g.private[i],request="end"))
        self.assertIn("events",self.battle(1-i,**args))

    def test_login_cookie_and_logout(self):
        app=Site.__new__(Site)
        app.host="test.invalid"
        app.origin="https://test.invalid"
        app.lock=threading.Lock()
        app.accounts=self.accounts
        app.hub=self.hub
        def post(body,cookie=""):
            raw=json.dumps(body).encode()
            env=dict(REMOTE_ADDR="127.0.0.1",HTTP_HOST=app.host,HTTP_X_BATTLE_HTTPS="1",
                     HTTP_X_BATTLE_CLIENT="127.0.0.1",REQUEST_METHOD="POST",PATH_INFO="/api",
                     HTTP_ORIGIN=app.origin,HTTP_COOKIE=cookie,HTTP_X_DEVICE="test-device",
                     CONTENT_LENGTH=str(len(raw)),CONTENT_TYPE="application/json")
            env["wsgi.input"]=io.BytesIO(raw)
            headers={}
            response=b"".join(app(env,lambda status,h:headers.update(h)))
            self.assertEqual(json.loads(response),{"ok":True})
            return SimpleCookie(headers["Set-Cookie"])[COOKIE]
        self.now+=60
        signed=post(dict(op="login",code=self.accounts.issue(self.users[0])))
        self.assertEqual(signed["max-age"],"31536000")
        self.assertTrue(signed["secure"] and signed["httponly"])
        self.assertEqual(signed["samesite"],"Lax")
        self.now+=31*86400
        cleared=post(dict(op="logout"),COOKIE+"="+signed.value)
        self.assertEqual(cleared["max-age"],"0")
        self.assertEqual(cleared.value,"")
        with self.assertRaises(Illegal):
            self.accounts.identify(signed.value)

    def test_host_gate(self):
        for url in ("http://example.test","https://name:secret@example.test","https://a/b","https://a?x","https://a#x"):
            with self.assertRaises(Illegal):
                origin_host(url)
        app=Site.__new__(Site)
        app.files=assets(ROOT/"previews"/"星空战场")
        app.host="test.invalid"
        app.origin="https://test.invalid"
        def status(**patch):
            env=dict(REMOTE_ADDR="127.0.0.1",HTTP_HOST=app.host,HTTP_X_BATTLE_HTTPS="1",
                     HTTP_X_BATTLE_CLIENT="127.0.0.1",REQUEST_METHOD="GET",PATH_INFO="/")
            env.update(patch)
            statuses=[]
            app(env,lambda status,h:statuses.append(status))
            return statuses[0].split()[0]
        self.assertEqual(status(),"200")
        self.assertEqual(status(HTTP_HOST="other.invalid"),"403")
        self.assertEqual(status(HTTP_X_BATTLE_HTTPS="0"),"403")
        self.assertEqual(status(PATH_INFO="/cards.db"),"404")
        self.assertEqual(status(PATH_INFO="/api",REQUEST_METHOD="POST",HTTP_ORIGIN="https://other.invalid"),"403")

