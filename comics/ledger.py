"""Persistent ledger. Submission count is derived from the accepted rows, never decremented."""

from contextlib import contextmanager, closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import sqlite3
import time
from .drawing import DEFAULT

BJ = timezone(timedelta(hours=8))
ACTIVE = ("queued", "planning", "drawing", "paused")
PROMPTS = sorted(Path(__file__).with_name("prompts").glob("*.txt"))


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def cycle(ts=None):
    return (
        (datetime.fromtimestamp(time.time() if ts is None else ts, BJ) - timedelta(hours=18))
        .date()
        .isoformat()
    )


class Refused(ValueError):
    """Safe command feedback."""


class Ledger:
    def __init__(self, root):
        self.home = Path(root) / "comics"
        self.home.mkdir(parents=True, exist_ok=True)
        self.path = self.home / "studio.sqlite3"
        with self.tx() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS jobs(
              id INTEGER PRIMARY KEY AUTOINCREMENT,token TEXT UNIQUE,scope TEXT,user TEXT,author TEXT,
              period TEXT,created REAL,charged INTEGER,kind TEXT,day TEXT,parent INTEGER,
              mode TEXT,pages INTEGER,source TEXT,options TEXT,plan TEXT DEFAULT '{}',title TEXT DEFAULT '',
              status TEXT DEFAULT 'queued',priority INTEGER,started REAL,done INTEGER DEFAULT 0,total INTEGER DEFAULT 0,
              sent INTEGER DEFAULT 0,retries INTEGER DEFAULT 0,due REAL DEFAULT 0,error TEXT DEFAULT '',
              series INTEGER,episode INTEGER DEFAULT 1,redraw TEXT DEFAULT '',attempt INTEGER DEFAULT 0);
            CREATE INDEX IF NOT EXISTS quota ON jobs(user,period,charged);
            CREATE INDEX IF NOT EXISTS queue ON jobs(status,priority);
            CREATE TABLE IF NOT EXISTS frames(job INTEGER,pid TEXT,seed INTEGER,backend TEXT,checksum TEXT,
              elapsed REAL,review TEXT,version INTEGER,PRIMARY KEY(job,pid,version));
            CREATE TABLE IF NOT EXISTS profiles(user TEXT,version INTEGER,detail TEXT,ref TEXT,created REAL,
              PRIMARY KEY(user,version));
            CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT);
            CREATE TABLE IF NOT EXISTS costs(id INTEGER PRIMARY KEY,period TEXT,stamp REAL,code TEXT,cost TEXT);
            CREATE TABLE IF NOT EXISTS notices(period TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS receipts(scope TEXT,mid TEXT,job INTEGER,PRIMARY KEY(scope,mid));
            CREATE TABLE IF NOT EXISTS reactions(scope TEXT,mid TEXT,stamp REAL,PRIMARY KEY(scope,mid));
            CREATE TABLE IF NOT EXISTS faults(stamp REAL,job INTEGER,category TEXT);
            """)
            # executescript ends the previous transaction. Bootstrap historic numbers once.
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='issues'").fetchone():
                c.execute("CREATE TABLE issues(number INTEGER PRIMARY KEY, job INTEGER NOT NULL UNIQUE)")
                c.execute("""INSERT INTO issues(number,job) SELECT id,id FROM jobs
                             WHERE status='published' OR error='reprint' OR (status='deleted' AND sent>0)""")

    @contextmanager
    def tx(self):
        with closing(sqlite3.connect(self.path, timeout=12)) as c, c:
            c.row_factory = sqlite3.Row
            c.execute("BEGIN IMMEDIATE")
            yield c

    def rows(self, sql, *params):
        with closing(sqlite3.connect(self.path, timeout=12)) as c:
            c.row_factory = sqlite3.Row
            return [dict(r) for r in c.execute(sql, params)]

    def one(self, sql, *params):
        return next(iter(self.rows(sql, *params)), {})

    def set(self, **changes):
        with self.tx() as c:
            c.executemany(
                "INSERT OR REPLACE INTO settings VALUES(?,?)", [(k, dump(v)) for k, v in changes.items()]
            )

    def config(self):
        cfg = DEFAULT | {f"p{i}": p.read_text("utf-8-sig") for i, p in enumerate(PROMPTS)}
        return cfg | {x["k"]: json.loads(x["v"]) for x in self.rows("SELECT * FROM settings")}

    def folder(self, i):
        return self.home / "books" / str(int(i))

    def get(self, i):
        return self.one("SELECT * FROM jobs WHERE id=?", i)

    def published(self, number, scope):
        return self.one(
            """SELECT j.*, e.number FROM issues e JOIN jobs j ON j.id=e.job
               WHERE e.number=? AND j.scope=? AND j.status='published'""", number, scope
        )

    def publish(self, job):
        """Allocate once on confirmed delivery, in the same transaction as the status."""
        with self.tx() as c:
            row = c.execute("SELECT status,sent,pages FROM jobs WHERE id=?", (job,)).fetchone()
            if not row or row["sent"] != row["pages"] + 1 or row["status"] not in ("sending", "published"):
                raise Refused("尚未确认整本送达。")
            c.execute("INSERT OR IGNORE INTO issues(job) VALUES(?)", (job,))
            c.execute("UPDATE jobs SET status='published',error='' WHERE id=?", (job,))
            return c.execute("SELECT number FROM issues WHERE job=?", (job,)).fetchone()[0]

    @staticmethod
    def exhausted(c, job):
        # Older failed jobs only stored ValueError. Require evidence in the final review.
        if (job["status"] != "failed" or job["sent"] or job["charged"] or job["kind"] == "每日"
                or job["error"] not in ("ValueError", "ReviewExhausted")):
            return ""
        cfg = json.loads(job["options"])
        for row in c.execute("""SELECT f.* FROM frames f JOIN (
                SELECT pid, max(version) AS v, min(rowid) AS first_seen FROM frames
                WHERE job=? GROUP BY pid
            ) r ON r.pid=f.pid AND r.v=f.version WHERE f.job=? ORDER BY r.first_seen""",
            (job["id"], job["id"])):
            if not row["checksum"] or not row["review"]:
                return ""
            result = json.loads(row["review"])["result"]
            if result == "pass":
                continue
            pid = row["pid"]
            limit = cfg.get("rework", {}).get(pid, cfg["refine"])
            return pid if row["version"] >= limit and result in ("local", "redraw", "unclear") else ""
        return ""

    def retryable(self, job):
        with closing(sqlite3.connect(self.path, timeout=12)) as c:
            c.row_factory = sqlite3.Row
            row = c.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
            return self.exhausted(c, row) if row else ""

    def retry_panel(self, i, pid):
        """An administrator can grant exactly one new revision of a failed frame."""
        with self.tx() as c:
            j = c.execute("SELECT * FROM jobs WHERE id=?", (i,)).fetchone()
            if not pid or not j or self.exhausted(c, j) != pid or c.execute(
                "SELECT 1 FROM receipts WHERE job=? UNION SELECT 1 FROM issues WHERE job=?", (i, i)
            ).fetchone():
                raise Refused("仅可继续尚未投递且审稿未通过的任务。")
            cfg = json.loads(j["options"])
            revision = c.execute("SELECT max(version) FROM frames WHERE job=? AND pid=?", (i, pid)).fetchone()[0]
            cfg.setdefault("rework", {})[pid] = revision + 1
            c.execute(
                """UPDATE jobs SET status='queued',options=?,attempt=attempt+1,error='' WHERE id=?""",
                (dump(cfg), i),
            )

    def update(self, i, **fields):
        with self.tx() as c:
            c.execute(
                "UPDATE jobs SET " + ",".join(k + "=?" for k in fields) + " WHERE id=?", (*fields.values(), i)
            )

    def fault(self, i, category):
        with self.tx() as c:
            c.execute("INSERT INTO faults VALUES(?,?,?)", (time.time(), i, category))

    def remaining(self, user, ts=None):
        return max(
            0,
            5
            - self.one(
                "SELECT count(*) n FROM jobs WHERE user=? AND period=? AND charged=1", user, cycle(ts)
            )["n"],
        )

    def submit(
        self,
        token,
        scope,
        user,
        author,
        source,
        mode="日常",
        pages=0,
        kind="投稿",
        parent=0,
        day="",
        master=False,
        now=None,
        redraw="",
        prepared=False,
    ):
        now = time.time() if now is None else now
        period = cycle(now)
        cfg = self.config()
        daily = kind == "每日"
        with self.tx() as c:
            old = c.execute("SELECT id FROM jobs WHERE token=?", (token,)).fetchone()
            if old:
                return old[0], False
            ref = None
            if parent:
                ref = c.execute(
                    "SELECT * FROM jobs WHERE id=? AND scope=? AND status='published'", (parent, scope)
                ).fetchone()
                if not ref:
                    raise Refused("未找到本群已发布的原作。")
            charged = int(not (master or daily))
            if (
                charged
                and c.execute(
                    "SELECT count(*) FROM jobs WHERE user=? AND period=? AND charged=1", (user, period)
                ).fetchone()[0]
                >= 5
            ):
                raise Refused("本期 5 次投稿已用完，北京时间 18:00 更新。")
            episode = ref["episode"] + int(kind == "续作") if ref else 1
            i = c.execute(
                """INSERT INTO jobs(token,scope,user,author,period,created,charged,kind,day,parent,
              mode,pages,source,options,priority,episode,redraw,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    token,
                    scope,
                    user,
                    author,
                    period,
                    now,
                    charged,
                    kind,
                    day,
                    parent,
                    mode,
                    pages,
                    dump(source),
                    dump(cfg),
                    cfg["priority"] if daily else 0,
                    episode,
                    redraw,
                    "preparing" if prepared else "queued",
                ),
            ).lastrowid
            c.execute("UPDATE jobs SET series=? WHERE id=?", (ref["series"] if ref else i, i))
            return i, True

    def command(self, i, op, user=None, scope=None):
        with self.tx() as c:
            j = c.execute("SELECT * FROM jobs WHERE id=?", (i,)).fetchone()
            if not j or (scope and (scope != j["scope"] or user != j["user"])):
                raise Refused("未找到可操作的任务。")
            state = j["status"]
            if op == "cancel" and state in ACTIVE and j["started"] is None:
                c.execute("UPDATE jobs SET status='cancelled',charged=0 WHERE id=?", (i,))
            elif user is None and op == "top" and state in ACTIVE:
                c.execute("UPDATE jobs SET priority=100 WHERE id=?", (i,))
            elif user is None and op == "pause" and state in ACTIVE:
                c.execute("UPDATE jobs SET status='paused' WHERE id=?", (i,))
            elif user is None and op == "resume" and state == "paused":
                c.execute("UPDATE jobs SET status='queued' WHERE id=?", (i,))
            elif user is None and op == "resend" and state in ("published", "uncertain", "rejected"):
                c.execute(
                    """UPDATE jobs SET status='ready',sent=0,retries=0,due=0,
                           error=CASE WHEN status='published' THEN 'reprint' ELSE error END WHERE id=?""",
                    (i,),
                )
            elif (
                user is None
                and op == "delete"
                and state in ("published", "uncertain", "rejected", "failed", "cancelled")
            ):
                c.execute(
                    """UPDATE jobs SET status='deleted',title='',plan='{}',source='{}',options='{}',
                  author='' WHERE id=?""",
                    (i,),
                )
                c.execute("DELETE FROM frames WHERE job=?", (i,))
                c.execute("DELETE FROM receipts WHERE job=?", (i,))
            else:
                raise Refused("当前状态不允许此操作，已开始绘图的任务不能取消。")

    def profile(self, user, detail=None, ref="", auto=False):
        with self.tx() as c:
            old = c.execute(
                "SELECT * FROM profiles WHERE user=? ORDER BY version DESC LIMIT 1", (user,)
            ).fetchone()
            if detail is not None and not (auto and old):
                version = old["version"] + 1 if old else 1
                c.execute(
                    "INSERT INTO profiles VALUES(?,?,?,?,?)", (user, version, dump(detail), ref, time.time())
                )
                old = c.execute(
                    "SELECT * FROM profiles WHERE user=? AND version=?", (user, version)
                ).fetchone()
            return dict(old) | {"detail": json.loads(old["detail"])} if old else {}

    def begin_n(self, threshold, now=None):
        p = cycle(now)
        with self.tx() as c:
            ident = c.execute(
                "INSERT INTO costs(period,stamp,code) VALUES(?,?,'pending')",
                (p, time.time() if now is None else now),
            ).lastrowid
            count = c.execute("SELECT count(*) FROM costs WHERE period=?", (p,)).fetchone()[0]
            alert = count >= threshold and c.execute("INSERT OR IGNORE INTO notices VALUES(?)", (p,)).rowcount
            return ident, alert, count

    def end_n(self, ident, code, cost=None):
        with self.tx() as c:
            c.execute("UPDATE costs SET code=?,cost=? WHERE id=?", (code, cost, ident))

    def stats(self, now=None):
        return self.one(
            """SELECT count(*) calls,count(CASE WHEN code='ok' THEN 1 END) ok,
          count(CASE WHEN code='pending' THEN 1 END) pending, sum(cast(cost as REAL)) cost
          FROM costs WHERE period=?""",
            cycle(now),
        )
