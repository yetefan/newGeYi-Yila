"""Card ledger. One BEGIN IMMEDIATE covers each request, including every transfer."""

import json
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path


def uid():
    return uuid.uuid4().hex


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Rule(ValueError):
    pass


def check(ok, message="操作无效，请检查参数"):
    if not ok:
        raise Rule(message)


def defaults():
    holidays = {}
    for name, when, n in zip(
        [
            "元旦",
            "春节",
            "元宵",
            "情人节",
            "清明",
            "劳动节",
            "端午",
            "七夕",
            "中秋",
            "国庆",
            "万圣节",
            "圣诞",
            "伊菈生日",
            "系统周年",
        ],
        [
            "01-01",
            "农01-01",
            "农01-15",
            "02-14",
            "清明",
            "05-01",
            "农05-05",
            "农07-07",
            "农08-15",
            "10-01",
            "10-31",
            "12-25",
            "-",
            "-",
        ],
        [5, 10, 3, 3, 3, 3, 3, 3, 5, 5, 3, 5, 15, 10],
    ):
        holidays[name] = {
            "name": name,
            "when": when if when != "-" else "",
            "amount": n,
            "time": "00:00",
            "enabled": when != "-",
        }
    from .battle import rules
    from .collection import upgrade

    return upgrade(
        {
            "battle": rules(),
            "levels": [
                {"name": f"{i + 1}星", "chance": p, "pity": t, "limit": l, "color": c}
                for i, (p, t, l, c) in enumerate(
                    zip(
                        [35, 30, 20, 10, 4, 1],
                        [0, 0, 0, 15, 56, 156],
                        [0, 0, 0, 5, 3, 1],
                        [
                            "#83969c",
                            "#51997d",
                            "#5285bc",
                            "#975cad",
                            "#d99142",
                            "#dc7083",
                        ],
                    )
                )
            ],
            "weights": [1, 2, 3],
            "daily": 1,
            "streak": 7,
            "extra": 1,
            "new": 10,
            "offset": 8,
            "reset": 0,
            "regular": [2, 1, 1, 1, 1],
            "leisure": [2, 2, 1, 1, 1],
            "cap": 4,
            "milestones": {
                str(k): {
                    "name": f"收藏 {k} 种",
                    "amount": v,
                    "enabled": True,
                    "count": k,
                }
                for k, v in zip(
                    [1, 5, 10, 25, 50, 75, 100, 150, 200, 300, 500, 750, 1000],
                    [0, 0, 1, 2, 3, 3, 5, 5, 5, 10, 10, 0, 20],
                )
            },
            "series": {},
            "dlc": {},
            "pools": {},
            "codes": {},
            "holidays": holidays,
            "tiers": [1, 3, 5, 8, 10, 15, 20],
            "switches": dict.fromkeys(
                [
                    "系统",
                    "抽卡",
                    "发现",
                    "交换",
                    "赠送",
                    "排行榜",
                    "节日",
                    "兑换",
                    "市场",
                    "许愿",
                    "日报",
                    "公开主页",
                    "公开许愿",
                    "接收计限",
                    "同星折算",
                    "临时优先",
                ],
                True,
            ),
            "minutes": 5,
            "page": 12,
            "maximum": 100,
            "first": "首现",
            "secret": "秘藏",
            "lines": "",
            "target": 156,
            "types": [120, 12, 24],
            "stars": [45, 39, 30, 21, 15, 6],
            "layout": {
                "bundled": True,
                "width": 800,
                "height": 1200,
                "x": 38,
                "y": 45,
                "w": 724,
                "h": 790,
                "titleY": 875,
                "infoY": 943,
                "descY": 1010,
                "titleSize": 46,
                "bodySize": 26,
                "bg": "#17141e",
                "ink": "#f7f1ee",
                "align": "左",
                "font": "微软雅黑",
                "border": 12,
            },
            "sheet": {
                "bundled": True,
                "bg": "#100e16",
                "ink": "#f7f1ee",
                "accent": "#e08395",
                "size": 30,
                "columns": 3,
            },
        }
    )


SCHEMA = """
create table if not exists servers(s text primary key,config text,version integer);
create table if not exists groups(g text primary key,s text references servers);
create table if not exists art(id text primary key,data blob);
create table if not exists cards(s text references servers,c text,num text,body text,primary key(s,c),unique(s,num));
create table if not exists players(s text references servers,u text,body text,primary key(s,u));
create table if not exists items(s text,i text,c text,u text,ts text,source text,mark text,locked int default 0,primary key(s,i),foreign key(s,c) references cards,foreign key(s,u) references players);
create index if not exists owners on items(s,u,c);
create table if not exists found(s text,c text,u text,ts text,source text,primary key(s,c),foreign key(s,c) references cards);
create table if not exists events(id integer primary key,s text,u text,kind text,ts text,body text);
create index if not exists history on events(s,u,kind,id);
create table if not exists once(s text,k text,body text,primary key(s,k));
create table if not exists trades(s text,id text,a text,b text,ia text,ib text,expiry text,status text,primary key(s,id));
create table if not exists market(s text,i text,u text,c text,primary key(s,i));
pragma user_version=1;
"""


def connect(root):
    root = Path(root)
    root.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(root / "cards.db", timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("pragma foreign_keys=on")
    if not db.execute("pragma user_version").fetchone()[0]:
        db.executescript(SCHEMA)
    if not db.execute("select 1 from servers where s=?", ("共享",)).fetchone():
        db.execute(
            "insert or ignore into servers values(?,?,0)", ("共享", dump(defaults()))
        )
    return db


@contextmanager
def game(root, group="", server=None, now=None):
    db = connect(root)
    try:
        db.execute("begin immediate")
        row = db.execute("select s from groups where g=?", (group,)).fetchone()
        g = Game(db, server or (row[0] if row else "共享"), now)
        yield g
        for u, p in g.people.items():
            g.q("update players set body=? where s=? and u=?", dump(p), g.s, u)
        db.commit()
    finally:
        db.close()


class Game:
    def __init__(self, db, s, now):
        self.db = db
        self.s = s
        self.people = {}
        row = self.one("select * from servers where s=?", s)
        check(row, "服务器不存在")
        from .collection import upgrade

        self.cfg = upgrade(json.loads(row["config"]))
        if "battle" not in self.cfg:
            from .battle import rules

            self.cfg["battle"] = rules()
        from .v2 import upgrade as upgrade_battle

        upgrade_battle(self.cfg["battle"])
        self.version = row["version"]
        self.sw = self.cfg["switches"]
        dt = now or datetime.now(UTC).replace(tzinfo=None) + timedelta(
            hours=self.cfg["offset"]
        )
        self.ts = dt.isoformat(timespec="seconds")
        self.day = (dt - timedelta(hours=self.cfg["reset"])).date().isoformat()
        self.cards = {
            r["c"]: json.loads(r["body"])
            for r in self.q("select c,body from cards where s=?", s)
        }
        from .discovery import apply_words
        apply_words(self.cards)
        self.refresh_index()
        self.found = {
            r["c"]: dict(r) for r in self.q("select * from found where s=?", s)
        }

    def refresh_index(self):
        from .collection import catalog_index

        self.index = catalog_index(self.db, self.s, self.cards, self.cfg)

    def q(self, sql, *args):
        return self.db.execute(sql, args)

    def one(self, *args):
        return self.q(*args).fetchone()

    def log(self, u, kind, **data):
        self.q(
            "insert into events(s,u,kind,ts,body) values(?,?,?,?,?)",
            self.s,
            u,
            kind,
            self.ts,
            dump(data),
        )

    def seen(self, k):
        r = self.one("select body from once where s=? and k=?", self.s, k)
        return json.loads(r[0]) if r else None

    def record(self, k, data=True):
        self.q("insert or replace into once values(?,?,?)", self.s, k, dump(data))

    def player(self, u, use=False, active=False, name=""):
        if u not in self.people:
            row = self.one("select body from players where s=? and u=?", self.s, u)
            if not row:
                self.q("insert into players values(?,?,'{}')", self.s, u)
            self.people[u] = (
                json.loads(row[0])
                if row
                else {
                    "permanent": 0,
                    "pity": [0] * 6,
                    "known": {},
                    "series": [],
                    "awards": {},
                    "wish": [],
                    "show": [],
                    "streak": 0,
                    "active": "",
                    "day": "",
                    "private": False,
                    "ban": False,
                    "freeze": False,
                    "name": "",
                    "joined": self.ts,
                }
            )
        p = self.people[u]
        from .collection import reconcile

        if (
            not p.get("book")
            or len(p["known"]) != len(p["book"]["codes"])
            or any(
                p["book"]["codes"].get(c) != self.index["cards"].get(c)
                for c in p["known"]
            )
        ):
            reconcile(p, self.cards, self.index)
        if name:
            p["name"] = name
        if p["day"] != self.day:
            p.update(day=self.day, temp=self.cfg["daily"], limits=[0] * 6)
            if (
                p["active"]
                < (datetime.fromisoformat(self.day) - timedelta(days=1))
                .date()
                .isoformat()
            ):
                p["streak"] = 0
        if use:
            self.award(u, "新人", self.cfg["new"])
        if active and p["active"] != self.day:
            p.update(active=self.day, streak=p["streak"] + 1)
            if p["streak"] >= self.cfg["streak"]:
                p["temp"] += self.cfg["extra"]
        return p

    def credit(self, u, n, reason):
        p = self.player(u)
        before = p["permanent"]
        check(before + n >= 0, "余额不足")
        p["permanent"] += n
        self.log(u, "奖励", reason=reason, before=before, amount=n, after=before + n)

    def award(self, u, key, n, title="", reward_card=None):
        p = self.player(u)
        if key not in p["awards"]:
            p["awards"][key] = [self.ts, title, n]
            self.credit(u, n, title or key)
            if reward_card:
                method = "系列集齐" if key.startswith("系列:") else "成就"
                p.setdefault("pending", {})[key] = [reward_card, method]
                if not p.get("retrying"):
                    self.retry(u)

    def retry(self, u):
        p = self.player(u)
        p["retrying"] = True
        delivered = 0
        try:
            while p.get("pending"):
                row = next(
                    (
                        (key, c, m)
                        for key, (c, m) in p["pending"].items()
                        if c in self.cards and self.available(c, m)
                    ),
                    None,
                )
                if not row:
                    break
                key, c, method = row
                del p["pending"][key]
                self.receive(u, c, method)
                delivered += 1
                self.log(u, "补发", reason=key, card=c)
        finally:
            p.pop("retrying", None)
        return delivered

    def rank(self, day, boards):
        if not self.sw["系统"] or not self.sw["日报"]:
            return
        for metric in ("pictures", "characters", "messages", "leisure"):
            idx = int(metric == "leisure")
            for i, r in enumerate(boards.get(metric, [])[:5]):
                u = str(r["sender_id"])
                k = "日报:" + day + ":" + u
                if self.player(u)["ban"]:
                    continue
                scores = self.seen(k) or [0, 0, 0]
                scores[idx] = max(scores[idx], self.cfg[["regular", "leisure"][idx]][i])
                value = min(sum(scores[:2]), self.cfg["cap"])
                if value > scores[2]:
                    self.credit(u, value - scores[2], day + " 日报")
                    scores[2] = value
                self.record(k, scores)

    def live(self, d):
        return (
            d.get("enabled", True)
            and (not d.get("start") or d["start"] <= self.ts)
            and (not d.get("end") or d["end"] > self.ts)
        )

    def available(self, c, method=None):
        a = self.cards[c]
        if (
            a["state"] != "发布"
            or not self.live(a)
            or not self.live(self.cfg["dlc"].get(a.get("dlc"), {}))
        ):
            return False
        if method and method not in a["ways"]:
            return False
        return all(
            self.live(self.cfg["series"][k]) and self.cfg["series"][k].get(method, True)
            for k in a["series"]
        )

    def items(self, u):
        return [
            dict(r)
            for r in self.q(
                "select * from items where s=? and u=? order by rowid desc", self.s, u
            )
        ]

    def progress(self, u):
        p = self.player(u)
        owned = {
            r[0]
            for r in self.q("select distinct c from items where s=? and u=?", self.s, u)
        }
        for k in list(p["series"]):
            d = self.cfg["series"][k]
            need = {
                c
                for c, a in self.cards.items()
                if k in a["series"] and self.available(c)
            }
            if (
                need
                and need <= owned
                and not d.get("friend")
                and (d.get("reward", True) or d.get("honor", True))
            ):
                n = d.get("amount", -1)
                if n < 0:
                    n = self.cfg["tiers"][
                        sum(len(need) > m for m in [5, 10, 20, 30, 50, 100])
                    ]
                self.award(
                    u,
                    "系列:" + k,
                    n if d.get("reward", True) else 0,
                    d["name"] + " 集齐" if d.get("honor", True) else "",
                    d.get("card") if d.get("reward", True) else None,
                )
        count = sum(
            not self.cards[c]["series"]
            or any(
                self.cfg["series"][k].get("count", True)
                or self.cfg["series"][k].get("friend")
                for k in self.cards[c]["series"]
            )
            for c in p["known"]
        )
        for k, m in self.cfg["milestones"].items():
            if m["enabled"] and count >= m["count"]:
                self.award(
                    u,
                    "收藏:" + k,
                    m["amount"],
                    m["name"] + " " + m.get("desc", ""),
                    m.get("card"),
                )

    def receive(self, u, c, source, i=None, pity=0, protected=False, *, discovery_rng=None):
        a = self.cards[c]
        p = self.player(u)
        new = c not in p["known"]
        first = c not in self.found
        if first:
            self.q("insert into found values(?,?,?,?,?)", self.s, c, u, self.ts, source)
            self.found[c] = {"c": c, "u": u, "ts": self.ts, "source": source}
        if not i:
            i = uid()[:12]
            mark = (
                ("first" if source == "抽卡" else "secret" if source == "发现" else "")
                if first
                else ""
            )
            self.q(
                "insert into items values(?,?,?,?,?,?,?,0)",
                self.s,
                i,
                c,
                u,
                self.ts,
                source,
                mark,
            )
        else:
            mark = self.one("select mark from items where s=? and i=?", self.s, i)[0]
        p["known"].setdefault(c, [self.ts, source, 0])[2] += 1
        for k in a["series"]:
            if k not in p["series"]:
                p["series"].append(k)
        from .collection import reconcile

        if c not in self.index["cards"]:
            self.refresh_index()
        reconcile(p, self.cards, self.index)
        if c in p["wish"]:
            p["wish"].remove(c)
        entry = {
            "c": c,
            "i": i,
            "new": new,
            "first": first,
            "mark": mark,
            "pity": pity,
            "protected": protected,
            "star": a["star"],
            "source": source,
        }
        self.log(u, source, **entry)
        from .discovery import acquired
        acquired(self, u, c, source, discovery_rng or secrets.SystemRandom())
        self.progress(u)
        return entry

    def discover(self, u, text, rng=None):
        from .discovery import discover
        return discover(self, u, text, rng or secrets.SystemRandom())

    def notice(self, group):
        from .admin import calendar

        for c, a in self.cards.items():
            if not a.get("announce") or not self.available(c):
                continue
            k = "发布:" + group + ":" + c
            if not self.seen(k):
                self.record(k)
                return a["announce"]
        if self.sw["节日"]:
            for key, d in self.cfg["holidays"].items():
                if not (
                    d["enabled"]
                    and d.get("announce")
                    and d.get("line")
                    and d["when"] in calendar(self.ts[:10])
                    and self.ts[11:16] >= d["time"]
                ):
                    continue
                k = "祝词:" + group + ":" + key + ":" + self.ts[:10]
                if not self.seen(k):
                    self.record(k)
                    return d["line"]

    def pool(self, pool=""):
        d = self.cfg["pools"].get(pool, {})
        check(not pool or d and self.live(d) and not d.get("hidden"), "卡池未开放")
        if pool:
            from .admin import calendar

            special = [
                v for v in self.cfg["holidays"].values() if v.get("pool") == pool
            ]
            check(
                not special
                or self.sw["节日"]
                and any(
                    v["enabled"]
                    and v["when"] in calendar(self.ts[:10])
                    and self.ts[11:16] >= v["time"]
                    for v in special
                ),
                "卡池未开放",
            )
        buckets = [[] for _ in range(6)]
        for c, a in self.cards.items():
            if pool not in a["pools"] or not self.available(c, "抽卡"):
                continue
            if not pool and not self.cfg["dlc"].get(a.get("dlc"), {}).get(
                "regular", True
            ):
                continue
            buckets[a["star"] - 1].append(c)
        check(
            all(
                b or not (l["chance"] or l["pity"])
                for b, l in zip(buckets, self.cfg["levels"])
            ),
            "卡池尚未备齐，未扣次数。",
        )
        return buckets

    def draw(self, u, n=None, pool="", rng=None):
        check(self.sw["抽卡"], "抽卡暂停")
        p = self.player(u)
        levels = self.cfg["levels"]
        rng = rng or secrets.SystemRandom()
        buckets = self.pool(pool)
        temporary = n is None
        if temporary:
            n = p["temp"]
        check(
            0 < n <= self.cfg["maximum"] and n <= p["temp"] + p["permanent"],
            "次数不足或超过单次上限。" + balance(p),
        )
        owned = {r["c"] for r in self.items(u)}
        result = []
        protected = n == 10 and not p.get("starter")
        chosen = []
        for _ in range(n):
            floor = max(
                [
                    j + 1
                    for j, l in enumerate(levels)
                    if l["pity"] and p["pity"][j] + 1 >= l["pity"]
                ]
                or [0]
            )
            chances = [
                l["chance"] if j + 1 >= floor else 0 for j, l in enumerate(levels)
            ]
            available = buckets
            if protected:
                from .battle import starter

                available = starter(self.cards, buckets, chosen)
                chances = [v if available[j] else 0 for j, v in enumerate(chances)]
                if not any(chances):
                    chances = [
                        levels[j]["chance"] if b else 0 for j, b in enumerate(available)
                    ]
                    if not any(chances):
                        chances = [int(bool(b)) for b in available]
                    if floor:
                        self.log(u, "新手保护", deferred=floor)
                    floor = 0
            star = rng.choices(range(1, 7), chances)[0] if sum(chances) else floor
            options = available[star - 1]
            weights = [
                self.cards[c].get("weight", 1)
                * self.cfg["weights"][
                    0
                    if c in owned
                    else 2
                    if set(self.cards[c]["series"]).intersection(p["series"])
                    else 1
                ]
                for c in options
            ]
            c = rng.choices(options, weights)[0]
            p["pity"] = [0 if star > j else v + 1 for j, v in enumerate(p["pity"])]
            key = (
                "temp"
                if p["temp"]
                and (temporary or self.sw["临时优先"] or not p["permanent"])
                else "permanent"
            )
            p[key] -= 1
            chosen.append(c)
            result.append(self.receive(u, c, "抽卡", pity=floor, protected=protected))
            owned.add(c)
        if protected:
            p["starter"] = True
        return result

    def redeem(self, u, code):
        check(self.sw["兑换"], "兑换暂停")
        k, d = next(
            (
                (k, d)
                for k, d in self.cfg["codes"].items()
                if d["name"] == code and self.live(d)
            ),
            ("Type", None),
        )
        check(d, "兑换码无效或已过期")
        key = "兑换:" + k
        used = self.seen(key) or {}
        check(
            used.get(u, 0) < d["per"]
            and (u in used or not d["total"] or len(used) < d["total"]),
            "已达到兑换限制",
        )
        rewards = d.get("rewardCards", [d["card"]] if d.get("card") else [])
        check(
            all(c in self.cards and self.available(c, "活动") for c in set(rewards)),
            "奖励暂不可用，未扣兑换次数",
        )
        used[u] = used.get(u, 0) + 1
        self.record(key, used)
        out = [self.receive(u, c, "兑换") for c in rewards]
        self.credit(u, d["amount"], key)
        return d.get("line") or "兑换成功", out

    def trade(self, u, v, ia, ib=""):
        check(
            u != v
            and v.isdigit()
            and self.one("select 1 from players where s=? and u=?", self.s, v),
            "请选择其他已参与玩家",
        )
        key = uid()[:10]
        kind = "交换" if ib else "赠送"
        check(
            self.sw[kind]
            and not any(
                self.player(x)["freeze"] or self.player(x)["ban"] for x in (u, v)
            ),
            "交易暂停",
        )
        names = []
        for owner, i in [(u, ia), (v, ib)]:
            if not i:
                continue
            item = next(
                (r for r in self.items(owner) if r["i"] == i and not r["locked"]), None
            )
            check(item, "卡牌不可用或已锁定")
            from .collection import describe

            names.append(owner + " · " + describe(self, owner, item))
        expiry = (
            datetime.fromisoformat(self.ts) + timedelta(minutes=self.cfg["minutes"])
        ).isoformat()
        self.q(
            "insert into trades values(?,?,?,?,?,?,?,'等待')",
            self.s,
            key,
            u,
            v,
            ia,
            ib,
            expiry,
        )
        self.log(u, "申请", key=key, to=v, items=names)
        return (
            f"{u} → {v} · "
            + " 换 ".join(names)
            + f"\n接收方发送 确认{kind} {key} 或 拒绝{kind} {key}，{self.cfg['minutes']} 分钟内有效"
        )

    def confirm(self, u, key, ok, kind):
        r = self.one(
            "select * from trades where s=? and id=? and status='等待' and expiry>?",
            self.s,
            key,
            self.ts,
        )
        check(
            r and u in (r["a"], r["b"]) and bool(r["ib"]) == (kind == "交换"),
            "申请不存在或已过期",
        )
        if not ok:
            self.q("update trades set status='取消' where s=? and id=?", self.s, key)
            self.log(u, "取消", key=key)
            return "已取消"
        a, b = r["a"], r["b"]
        check(u == b and self.sw[kind], "等待接收方确认或功能暂停")
        moves = []
        for src, dst, i in [(a, b, r["ia"]), (b, a, r["ib"])]:
            p = self.player(src)
            check(not p["freeze"] and not p["ban"], "交易受限")
            if not i:
                continue
            item = next(
                (x for x in self.items(src) if x["i"] == i and not x["locked"]), None
            )
            check(item, "卡牌不可用或已锁定")
            moves.append((src, dst, i, item["c"]))
        for x in (a, b):
            for j, l in enumerate(self.cfg["levels"]):
                count = sum(
                    self.cards[c]["star"] == j + 1 and (src == x or self.sw["接收计限"])
                    for src, dst, i, c in moves
                )
                if self.sw["同星折算"]:
                    count = min(1, count)
                self.player(x)["limits"][j] += count
                check(
                    not l["limit"] or self.player(x)["limits"][j] <= l["limit"],
                    "今日限额不足",
                )
        for src, dst, i, c in moves:
            self.q("update items set u=? where s=? and i=?", dst, self.s, i)
            self.q("delete from market where s=? and i=?", self.s, i)
            self.q(
                "update trades set status='失效' where s=? and (ia=? or ib=?) and status='等待'",
                self.s,
                i,
                i,
            )
            if i in self.player(src)["show"]:
                self.player(src)["show"].remove(i)
            if not any(x["c"] == c for x in self.items(src)):
                for deck in self.player(src).get("decks", {}).values():
                    if c in deck:
                        deck.remove(c)
            self.log(src, "转出", i=i, to=dst, key=key, c=c)
        for src, dst, i, c in moves:
            self.receive(dst, c, kind, i)
        self.q("update trades set status='完成' where s=? and id=?", self.s, key)
        return kind + "完成"


def balance(p):
    return f"今日临时 {p['temp']} · 永久 {p['permanent']} · 连续活跃 {p['streak']} 天"
