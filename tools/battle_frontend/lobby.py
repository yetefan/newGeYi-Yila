"""本机好友约战开发入口。默认新建临时试验服，仅全卡试战按白名单读取原卡与立绘。"""
from pathlib import Path
import sqlite3
import sys
import time
import tempfile
import webbrowser

from match import Table, HERE, ROOT, FILES, PAGE, BASE, effect_sample
from cards import core
from cards.manual_accounts import Accounts, private_command, digest
from cards.manual_rooms import Rooms
from cards.manual_history import History
from cards.manual import Illegal


def fixtures(root):
    if (root/"cards.db").exists():
        raise ValueError("试验数据必须使用全新目录")
    db = core.connect(root)
    decks = [effect_sample(home) for home in ("静谧之森", "那破旧的绞型架")]
    users = ["900001", "900002"]
    try:
        db.execute("begin immediate")
        definitions = {d["name"]:d for deck in decks for d in deck}
        ids = {name:f"fixture-{i}" for i,name in enumerate(definitions, 1)}
        for i, (name, d) in enumerate(definitions.items(), 1):
            # 星级仅供隔离构筑校验，与费用独立。
            a = dict(name=name, state="发布", series=["群友系列"], star=2,
                     manual=dict(approved=True, definition=d))
            db.execute("insert into cards values(?,?,?,?)", ("共享", ids[name], str(i), core.dump(a)))
        for u in users:
            player = dict(book=dict(codes={cid:str(i) for i,cid in enumerate(ids.values(), 1)}), decks=[])
            db.execute("insert into players values(?,?,?)", ("共享",u,core.dump(player)))
            for cid in ids.values():
                db.execute("insert into items values(?,?,?,?,?,?,?,0)", ("共享",core.uid(),cid,u,"","试验",""))
        db.commit()
    finally:
        db.close()
    accounts = Accounts(root)
    for u, deck in zip(users, decks):
        accounts.edit(("共享", u), "save", dict(name="群星初旅", ids=[ids[d["name"]] for d in deck]))
    return users


# 仅用于临时服体验，未指定正式美术和奖励表。
ITEMS = [
    dict(id="dusk", kind="desk", name="暮紫", free=True),
    dict(id="tide", kind="desk", name="碧潮"),
    dict(id="rose", kind="back", name="蔷薇", free=True),
    dict(id="jade", kind="back", name="青瓷"),
    dict(id="moon", kind="avatar", name="☾", free=True),
    dict(id="crown", kind="avatar", name="♕"),
    dict(id="dawn", kind="title", name="逐光者", hidden=True),
]
GOALS = [
    dict(id="first", name="初次相逢", caption="完成首场约战 · 青瓷卡背", metric="games", target=1, item="jade"),
    dict(id="again", name="再会星海", caption="累计完成 2 场 · 碧潮桌面", metric="games", target=2, item="tide"),
    dict(id="double", name="双星", caption="累计获胜 2 场 · 王冠头像", metric="wins", target=2, item="crown"),
    dict(id="win", name="第一束光", caption="赢得首胜 · 逐光者称号", metric="wins", target=1, item="dawn", hidden=True),
]


class Lobby(Table):
    def __init__(self, root, persistent=False, trial=None, *, bind="127.0.0.1", handler=None):
        self.trial = trial
        super().__init__(bind=bind, handler=handler)
        accounts = Accounts(root)
        self.hub = Rooms(accounts, history=History(accounts, items=ITEMS, achievements=GOALS))
        self.pages = {"/": (HERE/"lobby.html").read_bytes(),
                      BASE: PAGE.replace(b'<canvas>', b'<link rel="stylesheet" href="/style.css"><canvas>').replace(b'<script src="match.js">', b'<script src="/connection.js"></script><script src="match.js">')}
        if trial:
            self.pages["/"] = self.pages["/"].replace(b'<html lang="zh-CN">', b'<html lang="zh-CN" data-balance>')
        if persistent:
            self.pages["/"] = self.pages["/"].replace(b'<html lang="zh-CN">', b'<html lang="zh-CN" data-persistent>')
        for name in ("lobby.css", "connection.js", "lobby.js", "archive.js", "style.css"):
            FILES["/"+name] = HERE/name

    def service_actions(self):
        with self.lock:
            self.hub.tick()

    def profile_flags(self, who):
        return {}

    def request(self, token, device, body, client):
        with self.lock:
            try:
                if self.trial and body.get("op") in ("profile","check","save","import","create","join","rematch"):
                    who = self.hub.accounts.identify(token)
                    self.trial.refresh()
                result = self.hub.handle(token, device, body, client)
                if self.trial and body.get("op") == "profile":
                    result.update(self.profile_flags(who))
                return result
            except Illegal as exc:
                return dict(problem=str(exc))
            except (KeyError, ValueError, TypeError):
                return dict(problem="请求或卡牌定义无效")


def serve(root, users, persistent=False, trial=None):
    with Lobby(root, persistent, trial) as app:
        print("本机隔离试验 · 甲乙各自登录后，由一方创建房间，另一方输入房间号。")
        print("本机保存已结束的对局和试验账号。" if persistent else "关闭窗口后数据不保留。")
        if persistent:
            # 快速重开存档时遵守原有验证码冷却。
            with app.hub.accounts.db(auth=True) as db:
                limits = [db.execute("select until from limits where bucket=?",
                          ("issue:"+digest(repr(("共享", u))),)).fetchone() for u in users]
            wait = max((row[0] for row in limits if row), default=0)-time.time()
            if wait > 0:
                print(f"等待验证码冷却，约 {int(wait)+1} 秒。")
                time.sleep(min(wait+.05, 61))
        for u in users:
            code = private_command(root, u, "伊菈对战登录").splitlines()[-1]
            webbrowser.open_new_tab("http://"+app.host+"/#trial="+code)
        try:
            app.serve_forever(poll_interval=.2)
        except KeyboardInterrupt:
            pass


def saved_trial(scratch):
    root = scratch/"star-lobby-201"
    root.mkdir(exist_ok=True)
    if root.resolve().parent != scratch.resolve():
        raise ValueError("试验目录无效")
    guard = sqlite3.connect(root/"instance.db", timeout=0)
    try:
        try:
            guard.execute("begin exclusive")
        except sqlite3.OperationalError:
            raise RuntimeError("请先关闭另一个存档试验窗口") from None
        marker = root/"trial-201"
        if not (root/"cards.db").exists() and not marker.exists():
            users = fixtures(root)
            marker.write_text("trial-201", encoding="ascii")
        elif marker.is_file() and marker.read_text(encoding="ascii") == "trial-201" and (root/"cards.db").is_file():
            users = ["900001", "900002"]
        else:
            raise ValueError("试验档案标记不一致，已保留原文件并停止启动")
        serve(root, users, persistent=True)
    finally:
        guard.close()


if __name__ == "__main__":
    scratch = ROOT/"_tmp_tests"
    scratch.mkdir(exist_ok=True)
    if "--archive" in sys.argv:
        saved_trial(scratch)
    else:
        with tempfile.TemporaryDirectory(dir=scratch, prefix="card-lobby-") as directory:
            root = Path(directory)
            if "--balance" in sys.argv:
                from cards.manual_balance import workspace
                from balance_trial import prepare, Trial
                balance = workspace(ROOT)
                users,rev = prepare(root,balance)
                serve(root, users, trial=Trial(root,balance,rev))
            else:
                serve(root, fixtures(root))
