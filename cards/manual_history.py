"""手动对战档案。房间只传可信开局信息，录像沿用战场的席位裁剪。"""
import json
import secrets
import sqlite3
import zlib

from .manual import VERSION, require
from .manual_accounts import digest

DEFAULTS = dict(desk="星空", back="星轨", avatar="✧", title="旅者")
MODES = {"trial": "隔离试验", "pvp": "正式对战", "ai": "人机", "custom": "自定义"}


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


class Recorder:
    """只保存可见版本变化。单席内相同的卡面状态只存一次。"""
    def __init__(self, game, version, seats):
        self.version = version
        self.seats = seats
        self.frames = [[], []]
        self.public = []
        self.cards = [{}, {}]
        styles = [s["style"] for s in seats]
        shared = secrets.choice(styles)["desk"]
        self.looks = [dict(desk=shared if s["random"] else s["desk"],
                           us={k:s[k] for k in ("avatar", "title")},
                           them={k:styles[1-i][k] for k in ("avatar", "title", "back")})
                      for i,s in enumerate(styles)]
        self.capture(game)
        game.observer = self.capture

    def capture(self, game):
        for i, frames in enumerate(self.frames):
            if frames and frames[-1]["version"] == game.version + game.private[i]:
                continue
            frame = game.snapshot_for(i, len(game.events), playback=True)
            for key in ("seconds", "events", "options"):
                del frame[key]
            pool = self.cards[i]
            for row in [frame["hand"], *frame["rows"], *frame["discard"]]:
                row[:] = [pool.setdefault(encode(card), len(pool)) for card in row]
            frames.append(frame)
            if i==0 and (not self.public or self.public[-1][2]!=game.version):
                self.public.append(((game.turn-1)*2+int(game.active!=game.first),len(frames)-1,game.version))

    def pack(self, i, game):
        data = dict(format=1, balance=self.version, look=self.looks[i], frames=self.frames[i],
                    cards=[json.loads(c) for c in self.cards[i]], events=game.events)
        return zlib.compress(encode(data).encode(), 3)

    def summary(self, i, game):
        s = self.seats[i]
        result = game.result
        played = {e["card"]["name"] for e in game.events
                  if e["card"]["owner"] == i and e["action"] in ("出牌", "反制")}
        return dict(outcome="平" if result["winner"] is None else "胜" if result["winner"] == i else "负",
                    reason=result["reason"], turns=game.turn, order="先手" if i == game.first else "后手",
                    deck=s["deck"], name=s["name"], field=s["field"], faction=s["faction"],
                    cards=sorted(set(s["cards"])), played=sorted(played))


def aggregate(rows, public=False):
    totals = dict(games=0, wins=0, draws=0, losses=0, streak=0, best=0)
    groups = {k:{} for k in ("阵营", "场地", "先后手")}
    if not public:
        groups.update(卡组={}, 卡牌={})
    for r in rows:
        won = int(r["outcome"] == "胜")
        totals["games"] += 1
        totals["wins"] += won
        totals["draws"] += int(r["outcome"] == "平")
        totals["losses"] += int(r["outcome"] == "负")
        totals["streak"] = totals["streak"]+1 if won else 0
        totals["best"] = max(totals["best"], totals["streak"])
        def count(group, key, label, played=0):
            row = groups[group].setdefault(key, dict(games=0, wins=0, played=0))
            row["label"] = label
            row["games"] += 1
            row["wins"] += won
            row["played"] += played
        for kind, key in (("阵营","faction"), ("场地","field"), ("先后手","order")):
            count(kind, r[key], r[key])
        if not public:
            count("卡组", r["deck"], r["name"])
            for name in r["cards"]:
                count("卡牌", name, name, int(name in r["played"]))
    if public:
        del totals["streak"], totals["best"]
    return dict(**totals, groups={k:list(g.values()) for k,g in groups.items()})


def ranking(players, aliases):
    out = []
    for u, records in players.items():
        stats = aggregate(records)
        out.append(dict(label=aliases[u], **{k:stats[k] for k in ("wins", "games", "best")}))
    return dict(wins=sorted(out,key=lambda a:-a["wins"])[:50],
                best=sorted(out,key=lambda a:-a["best"])[:50],
                rate=sorted((r for r in out if r["games"] >= 20),key=lambda a:-a["wins"]/a["games"])[:50])


class History:
    def __init__(self, accounts, mode="trial", items=(), achievements=()):
        require(mode in MODES)
        self.accounts, self.mode = accounts, mode
        self.items = items
        self.goals = achievements if mode in ("trial", "pvp") else ()
        self.namespace = "trial" if mode == "trial" else "live"

    def profile(self, player):
        return player.setdefault("manualExtras", {}).setdefault(self.namespace, {})

    def choices(self, profile):
        owned = profile.get("owned", [])
        items = [dict(kind=k, name=v, owned=True) for k,v in DEFAULTS.items()]
        for item in self.items:
            unlocked = item["id"] in owned or item.get("free", False)
            if unlocked or not item.get("hidden"):
                items.append(dict(kind=item["kind"], name=item["name"], owned=unlocked))
        return items

    def style(self, profile):
        result = dict(DEFAULTS, random=False)
        valid = self.choices(profile)
        for k,v in profile.get("style", {}).items():
            if k == "random" or dict(kind=k, name=v, owned=True) in valid:
                result[k] = v
        return result

    def begin(self, db, members, catalog, game):
        version = VERSION+" · "+digest(encode(catalog))[:12]
        seats = []
        for m in members:
            if m.get("bot"):
                seats.append(dict(style=dict(DEFAULTS,random=False,title="星海演练")))
                continue
            p = self.accounts.player(db, m["who"])
            deck = p["manualDecks"][m["deck"]]
            cards = [catalog[c] for c in deck["ids"]]
            home = next(c for c in cards if c["type"] == "场地")
            seats.append(dict(deck=m["deck"], name=deck["name"], field=home["name"],
                              faction=home["series"][0], cards=[c["name"] for c in cards],
                              style=self.style(self.profile(p))))
        return Recorder(game, version, seats)

    def progress(self, db, who, player, result):
        profile = self.profile(player)
        tally = profile.setdefault("tally", {})
        earned = profile.setdefault("earned", [])
        for key, n in (("games", 1), ("wins", int(result["outcome"] == "胜"))):
            tally[key] = tally.get(key, 0) + n
        for goal in self.goals:
            key = goal["id"]
            if key in earned or tally[goal["metric"]] < goal["target"]:
                continue
            earned.append(key)
            if goal.get("item"):
                owned = profile.setdefault("owned", [])
                if goal["item"] not in owned:
                    owned.append(goal["item"])
            if self.mode == "pvp" and (goal.get("draws") or goal.get("card")):
                # 与旧收藏共用同一事务和发奖去重键，试验配置不能触达此分支。
                from .core import Game
                db.row_factory = sqlite3.Row
                ledger = Game(db, who[0], None)
                ledger.people[who[1]] = player
                ledger.award(who[1], "手动对战:"+key, goal.get("draws", 0), goal["name"], goal.get("card"))

    def save(self, room):
        game, rec = room.game, room.record
        rec.capture(game)
        with self.accounts.db(write=True) as db:
            db.execute("""create table if not exists manual_records(
              s text, u text, mode text, match text, balance text, ended integer, alias text,
              summary text, replay blob, primary key(s,u,match))""")
            db.execute("create index if not exists manual_versions on manual_records(s,mode,balance)")
            for i, m in enumerate(room.members):
                if m.get("bot"):
                    continue
                who = m["who"]
                player = json.loads(db.execute("select body from players where s=? and u=?", who).fetchone()[0])
                profile = self.profile(player)
                alias = profile.setdefault("alias", "旅者 "+secrets.token_hex(4).upper())
                result = rec.summary(i, game)
                inserted = db.execute("insert into manual_records values(?,?,?,?,?,?,?,?,?) on conflict(s,u,match) do nothing",
                    (*who, self.mode, room.match_id, rec.version, int(self.accounts.clock()), alias,
                     encode(result), rec.pack(i, game))).rowcount
                if inserted:
                    if self.goals:
                        self.progress(db, who, player, result)
                    db.execute("update players set body=? where s=? and u=?", (json.dumps(player, ensure_ascii=False), *who))

    def handle(self, who, op, body):
        with self.accounts.db(write=op=="equip") as db:
            player = self.accounts.player(db, who)
            profile = self.profile(player)
            if op in ("wardrobe", "equip"):
                items = self.choices(profile)
                style = self.style(profile)
                if op == "equip":
                    kind = body.get("kind")
                    if kind == "random":
                        require(type(body.get("value")) is bool)
                        style[kind] = body["value"]
                    else:
                        require(isinstance(kind,str) and kind in DEFAULTS)
                        allowed = [x["name"] for x in items if x["kind"] == kind and x["owned"]]
                        value = secrets.choice(allowed) if body.get("shuffle") is True else body.get("value")
                        require(value in allowed, "尚未解锁")
                        style[kind] = value
                    profile["style"] = style
                    db.execute("update players set body=? where s=? and u=?", (json.dumps(player, ensure_ascii=False), *who))
                goals = []
                for goal in self.goals:
                    done = goal["id"] in profile.get("earned", [])
                    if done or not goal.get("hidden"):
                        goals.append(dict(name=goal["name"], caption=goal["caption"], done=done,
                                          now=profile.get("tally", {}).get(goal["metric"], 0), target=goal["target"]))
                return dict(style=style, items=items, goals=goals, mode=MODES[self.mode])
            exists = db.execute("select 1 from sqlite_master where type='table' and name='manual_records'").fetchone()
            if op == "replay":
                key = body.get("id")
                require(exists and isinstance(key, str), "录像不可用")
                row = db.execute("select replay from manual_records where s=? and u=? and mode=? and match=?",
                                 (*who,self.mode,key)).fetchone()
                require(row, "录像不可用")
                return json.loads(zlib.decompress(row[0]))
            if op == "history":
                page = body.get("page", 0)
                require(type(page) is int and 0 <= page < 1000000)
                records = []
                if exists:
                    for mid,v,t,raw in db.execute("""select match,balance,ended,summary from manual_records
                            where s=? and u=? and mode=? order by rowid desc limit 13 offset ?""", (*who,self.mode,page*12)):
                        r = json.loads(raw)
                        records.append(dict(id=mid,balance=v,ended=t, **{k:r[k] for k in
                                            ("name","outcome","reason","order","field","turns")}))
                return dict(records=records[:12], more=len(records)>12, mode=MODES[self.mode])
            require(op == "stats")
            versions = [r[0] for r in db.execute("""select balance from manual_records
                where s=? and mode=? group by balance order by max(rowid) desc""", (who[0],self.mode))] if exists else []
            if not versions:
                return dict(versions=[], mode=MODES[self.mode])
            version = body.get("balance", versions[0])
            require(version in versions, "版本不可用")
            players, aliases, rows = {}, {}, []
            for u,alias,raw in db.execute("""select u,alias,summary from manual_records
                     where s=? and mode=? and balance=? order by rowid""", (who[0],self.mode,version)):
                row = json.loads(raw)
                aliases[u] = alias
                rows.append(row)
                players.setdefault(u, []).append(row)
            return dict(versions=versions, balance=version, mode=MODES[self.mode], mine=aggregate(players.get(who[1], [])),
                        public=aggregate(rows, public=True), alias=aliases.get(who[1]),
                        ranks=ranking(players, aliases) if self.mode in ("trial","pvp") else {})

