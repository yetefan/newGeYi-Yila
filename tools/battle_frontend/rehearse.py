"""只在新建临时库演练规则切换。原库只读，不读取真实玩家。"""
import json
from pathlib import Path
import tempfile

from lobby import ROOT
from balance_trial import SCRATCH, current, seed, switch, sync
from cards import core, admin
from cards.manual import Illegal, require
from cards.manual_accounts import Accounts, private_command
from cards.manual_balance import presets, workspace
from cards.manual_rooms import Rooms


def ledger(db):
    require(db.execute("pragma integrity_check").fetchone()[0]=="ok" and
            not db.execute("pragma foreign_key_check").fetchone(), "库完整性校验未通过")
    result = {k:list(map(tuple, db.execute("select * from "+k+" order by rowid")))
              for k in ("servers","cards","once","items","found")}
    result["players"] = {(s,u):{k:v for k,v in json.loads(body).items()
                                if k not in ("manualDecks","manualExtras")}
                         for s,u,body in db.execute("select s,u,body from players")}
    return result


def run(root, balance):
    require(root.resolve().is_relative_to(SCRATCH.resolve()) and not (root/"cards.db").exists(),
            "需要全新隔离目录")
    rev, rows = balance.snapshot()
    decks = list(presets(rows).items())
    require(decks, "未生成合法预设")
    users = ["900001","900002","900003"]
    db = core.connect(root)
    try:
        with db:
            db.execute("begin immediate")
            codes = seed(db,balance)
            for i,user in enumerate(users):
                ids = decks[i%len(decks)][1]
                inventory = list(dict.fromkeys(ids))
                if i==2:
                    inventory.pop()
                player = dict(book=dict(codes={k:codes[k] for k in inventory}),
                              known=inventory, decks=[dict(name="原有卡组",ids=inventory)])
                db.execute("insert into players values('共享',?,?)", (user,core.dump(player)))
                db.executemany("insert into items values('共享',?,?,?,'','演练','',0)",
                               [(core.uid(),k,user) for k in inventory])
            db.execute("insert into found values('共享',?,?,'','演练')", (decks[0][1][0],users[0]))
            before = ledger(db)
    finally:
        db.close()
    print(f"候选修订 {rev}，核对 {len(codes)} 张原卡、{len(decks)} 套预设。")
    backup = admin.backup(root)
    require(admin.restore(root,backup.name)["cards"]==len(codes), "备份预检失败")
    accounts = Accounts(root)
    with accounts.db(write=True) as db:
        version = sync(db,balance,rows,None)
        catalog = accounts.catalog(db,"共享")
        require(set(catalog)=={k for k,a in rows.items() if not a.get("disabled")}, "开放卡池不一致")
    print(f"规则启用，开放 {len(set(catalog)&set(codes))} 张，衍生牌不写入收藏。")
    hub = Rooms(accounts)
    keys = [accounts.login(private_command(root,u,"伊菈对战登录").splitlines()[-1],"演练") for u in users]

    def call(i,op,**kw):
        return hub.handle(keys[i],"rehearse-device-"+str(i),dict(op=op,**kw))

    selected = []
    for i,user in enumerate(users):
        name,ids = decks[i%len(decks)]
        saved = call(i,"save",ids=ids,name=name)
        require(bool(saved["errors"])==(i==2), "构筑校验异常")
        require(("草稿" if i==2 else "可用") in private_command(root,user,"伊菈对战卡组"), "私聊卡组状态错误")
        selected.append(dict(deck=saved["deck"],revision=1))
    try:
        call(2,"create",**selected[2])
    except Illegal as exc:
        require("未收藏" in str(exc), "非预期的缺卡提示")
    else:
        raise RuntimeError("缺卡玩家不应开房")
    room = call(0,"create",**selected[0])["room"]
    match = call(1,"join",code=room,**selected[1])["matchId"]
    with accounts.db(write=True) as db:
        switch(db,None,version)
        require(not accounts.catalog(db,"共享"), "旧规则未恢复")
    for seat in (0,1):
        res = call(seat,"battle",matchId=match,command=dict(op="mulligan",ids=[],version=0,request="start"))
        require(not res["error"], "回退后换牌失败")
    state = call(0,"battle",matchId=match)
    res = call(0,"battle",matchId=match,command=dict(op="resign",confirm=True,version=state["version"],request="finish"))
    require(not res["error"] and call(1,"replay",id=match)["frames"], "旧局回放验证失败")
    with accounts.db(write=True) as db:
        switch(db,version,None)
        require(accounts.catalog(db,"共享")==catalog and ledger(db)==before, "规则切换后旧数据发生变化")
    print("模拟私聊登录、缺卡拦截、双人开局、回退后继续对局、回放、重新启用均通过。")
    admin.restore(root,backup.name,True)
    with accounts.db() as db:
        require(current(db) is None and ledger(db)==before, "恢复后的原数据不一致")
        require(not any("manualDecks" in json.loads(p[0]) for p in db.execute("select body from players")),
                "备份未恢复至演练前")
    print("隔离备份恢复通过，原卡、编号、模拟玩家收藏、首获与旧卡组核对一致。")


if __name__=="__main__":
    balance = workspace(ROOT)
    with tempfile.TemporaryDirectory(dir=SCRATCH,prefix="rehearse-") as folder:
        run(Path(folder), balance)
    print("演练完成，临时数据已清理。正式库仅只读核对候选来源。")
