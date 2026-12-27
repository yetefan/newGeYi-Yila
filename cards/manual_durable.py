"""单进程对局恢复。保存初始种子、卡池、已接受操作与席位租约，不反序列化 Python 对象。"""
import json
import time
import zlib

from .manual import Match, VERSION, require
from .manual_history import Recorder, encode
from .manual_rooms import Room, Rooms
from . import manual_roster


class DurableRooms(Rooms):
    def __init__(self,accounts,history,clock=time.time):
        super().__init__(accounts,clock,history)
        with accounts.db(auth=True,write=True) as db:
            db.execute("""create table if not exists running(
                id text primary key, snapshot blob, members text, commands text)""")
            pending = list(db.execute("select * from running"))
        for mid,raw,people,commands in pending:
            self.restore(mid,json.loads(zlib.decompress(raw)),json.loads(people),json.loads(commands))
        self.tick()

    def attach(self,r,commands):
        r.commands = commands
        r.flushed = (len(commands),self.clock())
        r.game.accepted = lambda t,i,c: commands.append([t,i,c])

    def restore(self,mid,data,members,commands):
        require(data["engine"]==VERSION and data["mode"]==self.history.mode,
                "存在其他引擎版本或模式的对局，请先用原服务完成对战")
        for m in members:
            m["who"] = tuple(m["who"])
            if m["key"]:
                m["key"] = tuple(m["key"])
        r=Room(data["code"],members,match_id=mid,kind=data["kind"],rules=data["rules"])
        if r.kind == "ai":
            bot = data.get("bot")
            require(isinstance(bot, dict) and sum(bool(m.get("bot")) for m in members) == 1,
                    "存在旧版人机对局，请先用原服务完成对战")
            r.bot_id, r.bot_revision, r.bot_rules = bot.get("id"), bot.get("revision"), bot.get("rules")
            r.bot_profile = manual_roster.restore(r.bot_id, r.bot_revision, r.bot_rules)
        now=data["start"]
        g=r.game=Match(data["decks"],data["seed"],lambda:now,data["catalog"],r.rules)
        r.record=Recorder(g,data["version"],data["seats"])
        r.record.looks=data["looks"]
        for now,seat,request in commands:
            g.submit(seat,request)
        g.clock=self.clock
        self.attach(r,commands)
        self.rooms[r.code]=r
        for m in members:
            if not m.get("bot"):
                self.by_user[m["who"]]=r

    def start(self,r):
        previous = vars(r).copy()
        try:
            super().start(r)
            g,rec = r.game,r.record
            data=dict(engine=VERSION,mode=self.history.mode,code=r.code,kind="random" if r.kind=="queue" else r.kind,
                      rules=r.rules,start=g.started,decks=g.snapshot,catalog=g.catalog,seed=g.seed,
                      version=rec.version,seats=rec.seats,looks=rec.looks)
            if r.kind == "ai":
                data["bot"] = dict(id=r.bot_id, revision=r.bot_revision, rules=r.bot_rules)
            with self.accounts.db(auth=True,write=True) as db:
                db.execute("insert into running values(?,?,?,?)",
                           (r.match_id,zlib.compress(json.dumps(data,ensure_ascii=False,separators=(",",":")).encode(),3),encode(r.members),"[]"))
            self.attach(r,[])
        except Exception:
            vars(r).update(previous)
            raise

    def flush(self):
        now=self.clock()
        dirty=[r for r in self.rooms.values() if r.game and r.flushed is not None and
               (r.finished_at is not None or len(r.commands)!=r.flushed[0] or now-r.flushed[1]>=3)]
        if not dirty:
            return
        with self.accounts.db(auth=True,write=True) as db:
            for r in dirty:
                if r.finished_at is not None:
                    db.execute("delete from running where id=?",(r.match_id,))
                else:
                    db.execute("update running set members=?, commands=? where id=?",
                               (encode(r.members),encode(r.commands),r.match_id))
        for r in dirty:
            r.flushed=None if r.finished_at is not None else (len(r.commands),now)

    def tick(self):
        super().tick()
        self.flush()

    def handle(self,*args,**kwargs):
        try:
            return super().handle(*args,**kwargs)
        finally:
            self.flush()

