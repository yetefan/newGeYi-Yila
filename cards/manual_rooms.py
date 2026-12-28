"""好友房与重连。调用者在同一把锁内推进时钟和处理请求。"""
from dataclasses import dataclass, field
import secrets
import sqlite3
import time

from .manual import Match, Illegal, require
from .manual_accounts import digest
from .manual_history import History, Recorder
from .manual_modes import custom, play_bot, spectate, strength
from . import manual_roster

GRACE = 180
LEASE = 6


@dataclass
class Room:
    code: str
    members: list
    game: Match | None = None
    match_id: str = ""
    record: Recorder | None = None
    finished_at: float | None = None
    retry_after: float = 0
    rematch: set = field(default_factory=set)
    kind: str = "friend"
    rules: dict | None = None
    queued: float = 0
    score: int = 0
    bot_at: float = 0
    bot_id: int | None = None
    bot_revision: str = ""
    bot_rules: str = ""
    bot_profile: dict | None = None

    @property
    def bot_seat(self):
        return next(i for i, member in enumerate(self.members) if member.get("bot"))


class Rooms:
    def __init__(self, accounts, clock=time.monotonic, history=None):
        self.history = history or History(accounts)
        self.accounts, self.clock = accounts, clock
        self.rooms, self.by_user = {}, {}
        self.archives = {m:History(accounts,m,items=self.history.items) for m in ("custom","ai")}

    def archive(self, room):
        return self.archives.get(room.kind, self.history)

    def try_pair(self, room, now):
        player = room.members[0]
        waiting = [r for r in self.rooms.values() if r is not room and r.kind=="queue" and
                   r.members[0]["who"][0]==player["who"][0] and now-r.members[0]["seen"]<LEASE
                   and abs(r.score-room.score)<=2+int((now-min(r.queued,room.queued))/5)*3]
        if not waiting:
            return room
        host = min(waiting,key=lambda r:(abs(r.score-room.score),r.queued))
        host.members.append(player)
        try:
            self.start(host)
        except Illegal:
            host.members.pop()
            self.close(host)
            self.close(room)
            raise
        except Exception:
            host.members.pop()
            raise
        self.rooms.pop(room.code)
        player["previous"] = room.code
        host.kind = "random"
        self.by_user[player["who"]] = host
        return host

    def close(self, room):
        for m in room.members:
            self.by_user.pop(m["who"], None)
        self.rooms.pop(room.code, None)

    def tick(self):
        now = self.clock()
        for room in list(self.rooms.values()):
            if room.kind=="ai":
                room.members[room.bot_seat]["seen"]=now
            cutoff = min(m["seen"] for m in room.members)+GRACE
            g = room.game
            if not g:
                if now >= cutoff:
                    self.close(room)
                continue
            if not g.result:
                # 先推进至最早断线期限，期间无操作超时、疲劳或战斗终局优先。
                g.tick(min(now, cutoff))
                if room.kind=="ai" and now<cutoff and not g.result:
                    play_bot(room,now)
                if not g.result and now >= cutoff:
                    lost = [i for i,m in enumerate(room.members) if m["seen"]+GRACE <= cutoff]
                    g.finish(None if len(lost) == 2 else 1-lost[0], "断线超过 180 秒")
                    g.version += 1
            if g.result:
                if room.finished_at is None:
                    if now < room.retry_after:
                        continue
                    try:
                        self.archive(room).save(room)
                    except sqlite3.Error:
                        # 原房间留存至写入成功，不能因一局落盘失败阻断其他房间。
                        room.retry_after = now + 5
                        continue
                    room.finished_at = now
                if now-room.finished_at >= GRACE:
                    self.close(room)

    def choose_bot(self, catalog):
        # 仅本机隔离体验的房间子类可替换抽签，客户端不传对手编号。
        return manual_roster.choose(catalog)

    def start(self, room):
        a,b = room.members
        require(a["who"][0] == b["who"][0] and a["who"] != b["who"], "房间不可加入")
        with self.accounts.db() as db:
            catalog = self.accounts.catalog(db, a["who"][0])
            if room.kind == "ai":
                bot_id, revision, rules_hash, profile, bot_deck = self.choose_bot(catalog)
            decks = []
            for m in room.members:
                if m.get("bot"):
                    decks.append(bot_deck)
                    continue
                try:
                    decks.append(self.accounts.lock_deck(db, m["who"], m["deck"], m["revision"], room.rules))
                except Illegal:
                    raise Illegal("有玩家的卡组已失效，请重新选择") from None
            pool = {entry["name"]:dict(entry["definition"],star=0 if entry.get("token") else entry["star"]) for entry in catalog.values()}
            game = Match(decks, clock=self.clock, catalog=pool, settings=room.rules)
            room.record = self.archive(room).begin(db, room.members, catalog, game)
            room.game = game
        if room.kind == "ai":
            room.bot_id, room.bot_revision = bot_id, revision
            room.bot_rules, room.bot_profile = rules_hash, profile
        room.bot_at = self.clock()+.5
        room.retry_after = 0
        room.match_id = secrets.token_hex(12)
        room.finished_at = None
        room.rematch.clear()

    def handle(self, token, device, body, client="local"):
        self.tick()
        op = body.get("op", "battle")
        require(isinstance(op, str), "请求无效")
        if op == "login":
            return dict(token=self.accounts.login(body.get("code"), client))
        who = self.accounts.identify(token)
        room = self.by_user.get(who)
        now = self.clock()
        key = (digest(token), device)
        require(isinstance(device, str) and 8 <= len(device) <= 80, "设备标识无效")
        if op == "logout":
            self.accounts.logout(token)
            if room:
                for m in room.members:
                    if m["key"] == key:
                        m["key"] = None
            return {}
        if op in ("wardrobe", "equip", "history", "replay", "stats"):
            scope = body.get("scope")
            history = self.archives.get(scope,self.history) if op in ("history","stats","replay") and isinstance(scope,str) else self.history
            return history.handle(who, op, body)
        if op in ("spectate","inspect"):
            target = self.rooms.get(str(body.get("code","")).strip().upper())
            with self.accounts.db() as db:
                self.accounts.player(db,who)
            if op=="spectate":
                return spectate(target,who,body.get("since",0),body.get("matchId"))
            require(target and not target.game and target.kind in ("friend","custom") and
                    target.members[0]["who"][0]==who[0],"房间不存在或已满")
            return dict(rules=target.rules)
        if op in ("profile", "check", "save", "import"):
            info = self.accounts.edit(who, op, body)
            if op == "profile":
                info["botCount"] = manual_roster.COUNT
                info["room"] = room.code if room else ""
                if room:
                    info["roomDeck"] = next(m["deck"] for m in room.members if m["who"] == who)
            return info
        if op in ("create", "join"):
            require("room" not in body, "无效房间参数")
            require(not room, "你已有房间，请先返回原房间")
            deck = body.get("deck")
            require(isinstance(deck, str), "请选择卡组")
            if op=="create":
                kind = body.get("kind","friend")
                require(kind in ("friend","custom","ai","queue"), "无效对战模式")
                rules = custom(body.get("rules")) if kind=="custom" else None
            else:
                code = str(body.get("code", "")).strip().upper()
                room = self.rooms.get(code)
                require(room and room.kind in ("friend","custom") and not room.game and
                        room.members[0]["who"][0]==who[0],"房间不存在或已满")
                rules = room.rules
                require(not rules or custom(body.get("rules"))==rules, "请确认房主规则")
            member = dict(who=who, deck=deck, revision=body.get("revision"), key=key, seen=now)
            with self.accounts.db() as db:
                self.accounts.lock_deck(db, who, deck, member["revision"], rules)
                if op=="create" and kind=="queue":
                    score = strength(db,who,self.history.mode)
            if op == "create":
                code = secrets.token_hex(5).upper()
                while code in self.rooms:
                    code = secrets.token_hex(5).upper()
                room = Room(code,[member],kind=kind,rules=rules,queued=now)
                if kind=="queue":
                    room.score = score
                if kind=="ai":
                    room.members.append(dict(who=(who[0],None),key=None,seen=now,bot=True))
                    self.start(room)
                self.rooms[code] = room
            else:
                room.members.append(member)
                try:
                    self.start(room)
                except Exception:
                    room.members.pop()
                    raise
            self.by_user[who] = room
        require(room and (body.get("room",room.code)==room.code or
                (op=="watch" and any(m["who"]==who and m.get("previous") and m["previous"]==body.get("room")
                                    for m in room.members))), "房间已关闭")
        require(op in ("create", "join", "resume", "watch", "rematch", "cancelRematch", "leave", "battle"), "未知操作")
        seat = next(i for i,m in enumerate(room.members) if m["who"] == who)
        member = room.members[seat]
        if member["key"] != key:
            require(member["key"] is None or now-member["seen"] >= LEASE, "另一设备正在操作，请关闭原页面并等待 6 秒")
            require(op == "resume", "请在大厅恢复席位")
            member["key"] = key
        member["seen"] = now
        if room.kind=="queue" and op in ("watch","create","resume"):
            room=self.try_pair(room,now)
            seat=room.members.index(member)
        if room.game and room.game.result and room.finished_at is None and op in ("leave", "rematch"):
            raise Illegal("战斗档案正在重试保存，请稍后再试")
        if op == "leave":
            require(not room.game or room.game.result, "对局中请先投降")
            self.close(room)
            return {}
        if op in ("rematch", "cancelRematch"):
            require(room.game and room.game.result, "对局尚未结束")
            require(body.get("matchId",room.match_id)==room.match_id, "对局已更新，请返回大厅")
        if op == "cancelRematch":
            room.rematch.discard(seat)
        if op == "rematch":
            deck = body.get("deck",member["deck"])
            revision = body.get("revision",member["revision"])
            require(isinstance(deck,str) and type(revision) is int, "请先保存卡组")
            with self.accounts.db() as db:
                self.accounts.lock_deck(db,who,deck,revision,room.rules)
            member.update(deck=deck,revision=revision)
            room.rematch.add(seat)
            if room.kind=="ai" or len(room.rematch) == 2:
                try:
                    self.start(room)
                except Exception:
                    room.rematch.clear()
                    raise
        if op != "battle":
            return dict(room=room.code, kind=room.kind, rules=room.rules, matchId=room.match_id, started=bool(room.game), finished=bool(room.game and room.game.result),
                        agreed=seat in room.rematch)
        g = room.game
        require(g, "等待好友加入")
        require(body.get("matchId") == room.match_id, "对局已更新，请返回大厅")
        since = body.get("since", 0)
        require(type(since) is int and 0 <= since <= len(g.events), "请刷新对局")
        if ("command" not in body and not g.result and type(body.get("known")) is int
                and body["known"]==g.version+g.private[seat] and since==len(g.events)):
            paused=g.phase in ("reveal","animation")
            return dict(unchanged=True,seconds=max(0,g.remaining if paused else g.deadline-now),
                        offline=now-room.members[1-seat]["seen"]>=LEASE)
        error = None
        if "command" in body:
            try:
                g.submit(seat, body["command"])
            except Illegal as exc:
                error = str(exc)
        state = g.view(seat, since)
        if g.result:
            self.tick()
        return dict(state, look=room.record.looks[seat], error=error,
                    offline=now-room.members[1-seat]["seen"] >= LEASE)

