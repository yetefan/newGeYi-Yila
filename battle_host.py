"""战斗站点运维入口。默认只检查。发布、回退与启动分离。"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import threading

from cards import admin
from cards.manual import require, Illegal
from cards.manual_balance import Balance, presets
from cards.manual_editions import verify, fingerprint
from cards.manual_publish import compile_edition, current, ensure_schema, install, switch
from cards.manual_web import Site, assets, origin_host

ROOT=Path(__file__).resolve().parents[1]
WEB=ROOT/"previews"/"星空战场"


def inspect(root, scratch):
    frozen=Path(__file__).with_name("frozen-rules.json")
    if frozen.is_file():
        raw=frozen.read_text(encoding="utf-8")
        version=fingerprint(raw)
        revision="发布包"
    else:
        balance=Balance(root/"cards.db",WEB/"平衡候选.json",scratch)
        revision,rows=balance.snapshot()
        version,raw=compile_edition(balance,rows)
    with closing(sqlite3.connect((root/"cards.db").resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("begin")
        cards=verify(db,"共享",version,raw)
        for k,(_,code,_) in json.loads(raw)["bindings"].items():
            if k in cards:
                cards[k]["code"]=code
        require(all(db.execute("select 1 from art where id=?",(k,)).fetchone()
                    for k in set(json.loads(raw)["images"].values())), "缺少立绘")
        require(any(c["type"]=="场地" and c["limit"] for c in cards.values()),"没有可用场地")
        exists=db.execute("select 1 from sqlite_master where type='table' and name='manual_editions'").fetchone()
        active=current(db) if exists else None
        saved=list(db.execute("select version from manual_editions where s='共享'")) if exists else []
    print("当前版本",active or "off")
    for item in saved:
        if item!=active:
            print("可选历史版本",item)
    print("候选版本",version)
    print("修订",revision,"开放",sum(not c["token"] for c in cards.values()),"预设",len(presets(cards)),"网页资源",len(assets(WEB)))
    return version,raw


def change(root,previous,target,raw=None):
    path=(root/"cards.db").resolve(strict=True)
    require(previous!=target,"目标版本已生效")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("begin")
        exists=db.execute("select 1 from sqlite_master where type='table' and name='manual_editions'").fetchone()
        require((current(db) if exists else None)==previous,"当前版本不匹配")
        if target:
            if raw is None:
                require(exists,"没有历史版本")
                saved=db.execute("select body from manual_editions where s='共享' and version=?",(target,)).fetchone()
                require(saved,"不存在该历史版本")
                raw=saved[0]
            verify(db,"共享",target,raw)
    # 复用项目的一致性备份及恢复预检。事务内再次核对当前版本和原卡。
    file=admin.backup(root)
    admin.restore(root,file.name,False)
    print("已验证备份",file.name)
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw",uri=True,timeout=10)) as db,db:
        db.execute("begin immediate")
        ensure_schema(db)
        if target is None:
            switch(db,None,previous)
        else:
            install(db,target,raw,previous)
        require(current(db)==target,"切换校验失败")
    print("切换完成",target or "off")


def proxy(origin,port):
    origin_host(origin)
    return (origin+" {\n    encode gzip\n    reverse_proxy 127.0.0.1:"+str(port)+" {\n"
            "        header_up X-Battle-Client {remote_host}\n"
            "        header_up X-Battle-Https 1\n    }\n}")


def serve(root,origin,port,rewards):
    from waitress import serve as run
    origin_host(origin)
    items,goals=[],[]
    if rewards:
        cfg=json.loads(rewards.read_text(encoding="utf-8-sig"))
        items,goals=cfg["items"],cfg["achievements"]
        require(len({x["id"] for x in items})==len(items) and len({x["id"] for x in goals})==len(goals))
        for x in items:
            require(x["kind"] in ("desk","back","avatar","title") and x["name"])
        for g in goals:
            require(g["metric"] in ("wins","games") and type(g["target"]) is int and g["target"]>0
                    and g["name"] and g["caption"] and (not g.get("item") or g["item"] in {x["id"] for x in items})
                    and type(g.get("draws",0)) is int and g.get("draws",0)>=0,"奖励配置无效")
    with closing(sqlite3.connect(root/"manual_host.lock",timeout=0)) as lock:
        lock.execute("begin exclusive")
        site=Site(root,WEB,origin,items,goals)
        stop=threading.Event()
        ticker=threading.Thread(target=site.heartbeat,args=(stop,),daemon=True)
        ticker.start()
        try:
            run(site,host="127.0.0.1",port=port,threads=6,channel_timeout=30,
                max_request_body_size=20000,max_request_header_size=16384,expose_tracebacks=False)
        finally:
            stop.set()
            ticker.join()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("check","publish","rollback","proxy","serve"),nargs="?",default="check")
    parser.add_argument("--origin",default=os.getenv("GEYI_BATTLE_ORIGIN",""))
    parser.add_argument("--port",type=int,default=8796)
    parser.add_argument("--expected")
    parser.add_argument("--target")
    parser.add_argument("--rewards",type=Path)
    args=parser.parse_args()
    require(1024<=args.port<=65535,"无效端口")
    if args.action=="proxy":
        print(proxy(args.origin,args.port))
        return
    base=os.getenv("GEYI_DATA_DIR")
    require(args.action=="check" or (base and Path(base).is_absolute()),"需明确指定机器人数据根目录 GEYI_DATA_DIR")
    root=(Path(base) if base else ROOT/"OlivOS/plugin/data/newGeYi")/"cards"
    require((root/"cards.db").is_file(),"找不到现有卡库")
    if args.action=="serve":
        serve(root,args.origin,args.port,args.rewards)
        return
    raw=None
    if args.action in ("check","publish"):
        version,raw=inspect(root,ROOT/"_tmp_tests"/"balance-202")
        if args.action=="check":
            return
        require(args.target==version,"候选已变化，请复审")
    require(args.expected and args.target,"需提供完整当前版本和目标版本，未启用写 off")
    change(root,None if args.expected=="off" else args.expected,None if args.target=="off" else args.target,raw)


if __name__=="__main__":
    try:
        main()
    except (Illegal,sqlite3.Error,ValueError,OSError) as exc:
        raise SystemExit("操作中止 · "+str(exc))

