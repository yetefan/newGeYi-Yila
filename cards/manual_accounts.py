"""玩家入口。仅针对已存在的卡牌分区和玩家，凭证与收藏分库存储。"""
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from .battle import playable
from .manual_editions import active_catalog
from .manual import require, Illegal, Card

COPIES = (4, 4, 3, 3, 2, 1)
SESSION_TTL_SECONDS = 365 * 86400
GROUP_LOGIN_TTL_SECONDS = 360


def group_login_enabled():
    return os.getenv("GEYI_GROUP_LOGIN") == "1"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def validate(ids, catalog, owned, rules=None):
    rules = rules or {}
    counts = Counter(ids)
    errors = []
    by_name = Counter(catalog[cid]["name"] for cid in ids if cid in catalog)
    fields = []
    stars = 0
    if len(ids) < 30:
        errors.append(f"已有 {len(ids)} 张，还需 {30-len(ids)} 张（含场地）")
    elif len(ids) > 40:
        errors.append(f"最多 40 张，请移除 {len(ids)-40} 张")
    for cid, n in counts.items():
        a = catalog.get(cid)
        if not a:
            errors.append("含未开放或已停用的卡")
            continue
        name, star = a["name"], a["star"]
        stars += star*n
        if cid not in owned:
            errors.append("未收藏 · "+name)
        if a["type"] == "场地":
            fields.extend([a]*n)
        if a.get("token"):
            errors.append("衍生卡不能加入 · "+name)
        limit = min(COPIES[star-1], a.get("limit", 4))
        if not rules.get("limits", True):
            limit = COPIES[star-1]
        if by_name[name] > limit:
            errors.append(name + (f" 已带 {by_name[name]} 张，最多 {limit} 张" if limit else " 已禁用，请移除"))
    if rules.get("budget",True) and stars > len(ids)*3:
        errors.append(f"星级超出预算 {stars-len(ids)*3} 点（{stars}/{len(ids)*3}），请换低星卡")
    main = 0
    if not fields:
        errors.append("缺少场地，请加入 1 张单系列场地")
    elif len(fields) > 1:
        errors.append(f"有 {len(fields)} 张场地，只能保留 1 张")
    elif len(fields[0]["series"]) != 1:
        errors.append(f"「{fields[0]['name']}」不能确定主阵营，请换单系列场地")
    else:
        faction = fields[0]["series"][0]
        main = sum(faction in catalog.get(cid, {}).get("series", []) for cid in ids)
        if rules.get("faction",True) and main < 15:
            errors.append(f"主阵营仅 {main} 张，还缺 {15-main} 张与场地同系列的卡")
    return dict(stars=stars, main=main, errors=list(dict.fromkeys(errors)))


def export_code(server, ids):
    payload = json.dumps([server, ids], ensure_ascii=False, separators=(",", ":")).encode()
    return "YL2."+base64.urlsafe_b64encode(payload).decode()


def import_code(server, value):
    try:
        require(isinstance(value, str) and value.startswith("YL2.") and len(value) <= 16000, "卡组代码无效")
        s, ids = json.loads(base64.b64decode(value[4:], altchars=b"-_", validate=True))
        require(s == server, "卡组来自其他分区，请使用当前分区的分享代码")
        require(isinstance(ids, list) and all(isinstance(x, str) and 0 < len(x) <= 128 for x in ids), "卡组代码格式有误")
        require(len(ids) <= 40, f"导入了 {len(ids)} 张，最多 40 张")
        return ids
    except Illegal:
        raise
    except (ValueError, TypeError, RecursionError):
        raise Illegal("卡组代码不完整，请重新复制整段分享代码") from None


class Accounts:
    def __init__(self, root, clock=time.time):
        self.root = Path(root)
        self.clock = clock
        with self.db(auth=True, write=True) as db:
            db.execute("create table if not exists logins(hash text primary key, s text, u text, kind text, created real, expiry real)")
            db.execute("create table if not exists limits(bucket text primary key, until real, n integer)")
            if group_login_enabled():
                db.execute("""create table if not exists group_logins(
                    browser text primary key, challenge text unique, u text, expiry real, approved integer default 0)""")

    @contextmanager
    def db(self, auth=False, write=False):
        path = self.root / ("manual_sessions.db" if auth else "cards.db")
        mode = "rwc" if auth else "rw" if write else "ro"
        db = sqlite3.connect(path.resolve().as_uri()+"?mode="+mode, uri=True, timeout=4)
        try:
            db.execute("begin immediate" if write else "begin")
            yield db
            db.commit()
        finally:
            db.close()

    def player(self, db, who):
        row = db.execute("select p.body,s.config from players p join servers s on s.s=p.s where p.s=? and p.u=?", who).fetchone()
        require(row, "本分区没有可用卡牌账号")
        p, cfg = map(json.loads, row)
        require(not p.get("ban") and not p.get("freeze") and cfg.get("switches", {}).get("系统", True),
                "当前账号或分区不可用")
        return p

    def issue(self, who):
        with self.db() as db:
            self.player(db, who)
        now = self.clock()
        code = secrets.token_hex(8).upper()
        with self.db(auth=True, write=True) as db:
            db.execute("delete from logins where expiry<=?", (now,))
            row = db.execute("select until from limits where bucket=?", ("issue:"+digest(repr(who)),)).fetchone()
            require(not row or row[0] <= now, "请稍后再获取验证码")
            db.execute("insert or replace into limits values(?,?,1)", ("issue:"+digest(repr(who)), now+60))
            db.execute("delete from logins where s=? and u=? and kind='code'", who)
            db.execute("insert into logins values(?,?,?,?,?,?)", (digest(code), *who, "code", now, now+300))
        return code

    def login(self, code, client):
        now = self.clock()
        require(isinstance(code, str) and len(code) <= 64, "验证码无效")
        with self.db(auth=True, write=True) as db:
            db.execute("delete from limits where until<=?", (now,))
            key = "attempt:"+digest(client)
            db.execute("insert into limits values(?,?,1) on conflict(bucket) do update set n=n+1", (key, now+60))
            require(db.execute("select n from limits where bucket=?", (key,)).fetchone()[0] <= 12, "尝试过多，请稍后再试")
            h = digest(code.strip().upper())
            who = db.execute("select s,u from logins where hash=? and kind='code' and expiry>?", (h, now)).fetchone()
            if who:
                with self.db() as ledger:
                    self.player(ledger, who)
                db.execute("delete from logins where hash=?", (h,))
                return self._session(db, who, now)
        raise Illegal("验证码无效或已过期")

    def _session(self, db, who, now):
        token = secrets.token_urlsafe(32)
        db.execute("insert into logins values(?,?,?,?,?,?)", (digest(token), *who, "session", now, now+SESSION_TTL_SECONDS))
        return token

    def begin_group_login(self, user, client):
        require(group_login_enabled(), "群聊登录未开放")
        require(isinstance(user, str) and re.fullmatch(r"[1-9][0-9]{4,11}", user), "请填写自己的 QQ 号")
        browser = secrets.token_urlsafe(32)
        with self.db(auth=True, write=True) as db:
            now = self.clock()
            db.execute("delete from group_logins where expiry<=?", (now,))
            db.execute("delete from limits where until<=?", (now,))
            key = "group:"+digest(client)
            db.execute("insert into limits values(?,?,1) on conflict(bucket) do update set n=n+1", (key, now+60))
            require(db.execute("select n from limits where bucket=?", (key,)).fetchone()[0] <= 12, "请稍后再试")
            for _ in range(8):
                code = f"{secrets.randbelow(1000000):06d}"
                if db.execute("insert or ignore into group_logins(browser,challenge,u,expiry) values(?,?,?,?)",
                              (digest(browser), digest(code), user, now+GROUP_LOGIN_TTL_SECONDS)).rowcount:
                    return browser, code
            raise Illegal("请稍后再试")

    def confirm_group_login(self, group, sender, code):
        # 仅机器人接收的群消息可以确认。分区沿用 core.game 的默认共享规则。
        require(group_login_enabled(), "群聊登录未开放")
        with self.db(auth=True, write=True) as db:
            key = (digest(code), sender)
            if not db.execute("select 1 from group_logins where challenge=? and u=? and expiry>? and approved=0",
                              (*key, self.clock())).fetchone():
                return False
            with self.db() as ledger:
                row = ledger.execute("select s from groups where g=?", (group,)).fetchone()
                if row and row[0] != "共享":
                    return False
                self.player(ledger, ("共享", sender))
            return bool(db.execute("update group_logins set approved=1 where challenge=? and u=? and expiry>?",
                                   (*key, self.clock())).rowcount)

    def finish_group_login(self, browser, code):
        require(group_login_enabled(), "群聊登录未开放")
        require(browser and isinstance(code, str) and re.fullmatch(r"[0-9]{6}", code), "请重新生成登录指令")
        key = (digest(browser), digest(code))
        query = "select u,approved from group_logins where browser=? and challenge=? and expiry>?"
        # 等待期间只读。确认后在写事务中重新核对并一次性兑换。
        with self.db(auth=True) as db:
            row = db.execute(query, (*key, self.clock())).fetchone()
            require(row, "登录指令已失效，请重新生成")
            if not row[1]:
                return None
        with self.db(auth=True, write=True) as db:
            who = ("共享", row[0])
            with self.db() as ledger:
                self.player(ledger, who)
            now = self.clock()
            require(db.execute("delete from group_logins where browser=? and challenge=? and expiry>? and approved=1",
                               (*key, now)).rowcount, "登录指令已失效，请重新生成")
            return self._session(db, who, now)

    def identify(self, token):
        with self.db(auth=True) as db:
            who = db.execute("select s,u from logins where hash=? and kind='session' and expiry>?",
                             (digest(token), self.clock())).fetchone()
        require(who, "请重新登录")
        return who

    def logout(self, token):
        with self.db(auth=True, write=True) as db:
            db.execute("delete from logins where hash=? and kind='session'", (digest(token),))

    def catalog(self, db, server):
        current = active_catalog(db, server)
        if current is not None:
            return current
        out = {}
        for cid, body in db.execute("select c,body from cards where s=?", (server,)):
            a = json.loads(body)
            d = a.get("manual")
            if not playable(a) or not isinstance(d, dict) or d.get("approved") is not True:
                continue
            star = a.get("star")
            if type(star) is not int or not 1 <= star <= 6:
                continue
            try:
                definition = dict(d["definition"], name=a["name"])
                if type(d.get("limit", 4)) is not int or d.get("limit", 4) not in (0, 1, 2, 4):
                    continue
                Card("check", 0, **definition)
            except (TypeError, KeyError, ValueError):
                continue
            out[cid] = dict(name=a["name"], star=star, series=a["series"], type=definition["type"],
                            token=bool(d.get("token")), limit=d.get("limit", 4), definition=definition)
        return out

    def profile(self, db, who):
        player = self.player(db, who)
        owned = Counter(row[0] for row in db.execute("select c from items where s=? and u=?", who))
        codes = player.get("book", {}).get("codes", {})
        catalog = self.catalog(db, who[0])
        for cid, a in catalog.items():
            a.update(count=owned[cid], number=codes.get(cid, ""))
        decks = player.get("manualDecks", {})
        return dict(server=who[0], label="旅者 · "+who[1][-4:], cards=catalog,
                    decks={k:dict(d, **validate(d["ids"], catalog, owned), code=export_code(who[0], d["ids"]))
                           for k, d in decks.items()})

    def edit(self, who, op, data):
        with self.db(write=op == "save") as db:
            info = self.profile(db, who)
            if op == "profile":
                return info
            ids = import_code(who[0], data.get("code")) if op == "import" else data.get("ids")
            require(isinstance(ids, list), "缺少卡组列表，请刷新后重试")
            require(len(ids) <= 40, f"当前 {len(ids)} 张，卡组最多 40 张")
            unavailable = [str(i) for i,cid in enumerate(ids, 1)
                           if not isinstance(cid, str) or cid not in info["cards"]]
            require(not unavailable, "第 "+"、".join(unavailable)+" 张卡已停用或未开放，请移除后重试")
            rules = None
            if op == "check" and data.get("rules") is not None:
                # Only preview a room variant. Save and matchmaking still validate independently.
                from .manual_modes import custom
                rules = custom(data["rules"])
            result = validate(ids, info["cards"], {c for c,a in info["cards"].items() if a["count"]}, rules)
            if op in ("check", "import"):
                return dict(ids=ids, **result)
            require(op == "save", "未知操作")
            name = data.get("name")
            require(isinstance(name, str) and name.strip(), "请先填写卡组名称")
            require(len(name.strip()) <= 36 and name.isprintable(), "卡组名称最多 36 字，不能包含换行或控制字符")
            deck = data.get("deck")
            if deck:
                require(isinstance(deck, str) and deck in info["decks"], "卡组不存在")
                require(info["decks"][deck]["revision"] == data.get("revision"), "卡组已更新，请刷新")
            else:
                require(len(info["decks"]) < 30, "最多保存 30 套卡组")
                deck = secrets.token_hex(10)
            saved = dict(name=name.strip(), ids=ids, revision=info["decks"].get(deck, {}).get("revision", 0)+1)
            player = self.player(db, who)
            player.setdefault("manualDecks", {})[deck] = saved
            db.execute("update players set body=? where s=? and u=?", (json.dumps(player, ensure_ascii=False), *who))
            return dict(deck=deck, **result)

    def lock_deck(self, db, who, deck, revision, rules=None):
        info = self.profile(db, who)
        d = info["decks"].get(deck)
        require(d and d["revision"] == revision, "卡组已变更，请重选")
        if rules:
            d.update(validate(d["ids"], info["cards"], {k for k,a in info["cards"].items() if a["count"]}, rules))
        require(not d["errors"], "；".join(d["errors"]))
        return [info["cards"][cid]["definition"] for cid in d["ids"]]


def private_command(root, user, text):
    parts = text.strip().split()
    if not parts or parts[0] not in ("伊菈对战登录", "伊菈对战卡组"):
        return None
    if len(parts) > 2:
        return "请在指令后填写分区名，默认共享。"
    who = (parts[1] if len(parts) == 2 else "共享", str(user))
    accounts = Accounts(root)
    if parts[0] == "伊菈对战登录":
        return "星海对决登录码（5 分钟内有效，请勿转发）\n"+accounts.issue(who)
    info = accounts.edit(who, "profile", {})
    return "\n".join(f"{i}. {d['name']} · {len(d['ids'])} 张 · "+("草稿" if d["errors"] else "可用")
                     for i,d in enumerate(info["decks"].values(), 1)) or "尚未保存新版卡组。"

