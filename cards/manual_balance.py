"""手动战斗候选池。旧库只读，编辑历史仅写独立的候选库。"""
from collections import Counter
from copy import deepcopy
from contextlib import closing
import json
import random
import sqlite3

from .battle import playable
from .manual_editions import binding, legacy
from .manual import Card, Match, TYPES, require
from .manual_accounts import COPIES, digest, validate
from .manual_sandbox import choices, read_card


def display(d):
    lines = ["卡名："+d["name"], "卡牌类型："+("角色" if d["type"] in TYPES else d["type"])]
    if d["type"] != "场地":
        lines.append("部署费用："+str(d["cost"]))
    if d["type"] in TYPES:
        lines.extend(["基础单位类型："+d["type"], "攻击力："+str(d["atk"]), "生命值："+str(d["hp"]),
                      "守护："+("是" if d.get("guard") else "否")])
    if d.get("front_deploy"):
        lines.append("可部署前线：是")
    lines.append("技能描述："+d.get("text", ""))
    return "\n".join(lines+["技能效果："+v for v in d.get("skills", [])])


def pool(cards):
    return {v["name"]:dict(v["definition"],star=0 if v.get("token") else v["star"]) for v in cards.values() if not v.get("disabled")}


def check_cards(cards):
    definitions = pool(cards)
    game = Match.__new__(Match)
    game.setup(0,lambda:0,definitions)
    for d in definitions.values():
        try:
            card = game.make(0,d)
            for e in card.effects:
                if e["op"] in ("检索","生成卡牌") and "目标卡名" in e:
                    require(e["目标卡名"] in definitions, "引用的卡不在候选池")
        except ValueError as exc:
            raise ValueError(d["name"]+" · "+str(exc)) from exc


# 图鉴 225 沿用原库的两张衍生牌，立绘、身材与标签在编译时读取。
SHINJUKU = {
    "五条悟": dict(
        text="登场时免疫三次伤害。首次己方回合开始时，眩晕所有敌方随从一回合。己方回合结束时恢复自身3点生命。",
        skills=["登场时｜免疫伤害｜自身｜持续=指定次数｜时长=3",
                "己方回合开始｜施加状态｜敌方随从｜状态=眩晕｜每场上限=1",
                "己方回合结束｜治疗｜自身｜数值=3｜每场上限=0"]),
    "两面宿傩": dict(
        text="攻击后对全体敌方随从造成3点伤害。每两次攻击后丢弃攻击最高的敌方随从，每场限一次。己方回合结束时恢复自身3点生命。",
        skills=["攻击后｜随从伤害｜敌方随从｜数值=3｜每场上限=0",
                "攻击后｜丢弃｜敌方随从｜选择=攻击最高｜数量=1｜每隔事件=2｜每场上限=1",
                "己方回合结束｜治疗｜自身｜数值=3｜每场上限=0"]),
}


class Balance:
    def __init__(self, source, candidate, scratch):
        self.source = source.resolve(strict=True)
        self.path = scratch/"balance-202.sqlite"
        scratch.mkdir(parents=True,exist_ok=True)
        raw = candidate.read_text(encoding="utf-8-sig")
        plan = {v["num"]:v for v in json.loads(raw)}
        self.rows, self.images = {}, {}
        self.legacy, self.bindings = {}, {}
        with closing(self.reader()) as db:
            db.execute("begin")
            cfg = json.loads(db.execute("select config from servers where s='共享'").fetchone()[0])
            tags = cfg["battle"]["tags"]
            index = json.loads(db.execute("select body from once where s='共享' and k='统一图鉴编号'").fetchone()[0])
            codes = index["cards"]
            self.series_codes = index.get("series", {})
            for cid,num,body in db.execute("select c,num,body from cards where s='共享'"):
                if num not in plan:
                    continue
                a = json.loads(body)
                item = plan.pop(num)
                require(a["rev"] == item["rev"] and a["name"] == item["name"] and codes.get(cid)==item["code"]
                        and playable(a), "旧卡版本变化，请复审 "+num)
                self.legacy[cid] = legacy(a)
                self.bindings[cid] = binding(num, codes[cid], a)
                names = [cfg["series"][s]["name"] for s in a["series"]]
                d = dict(item["definition"],name=a["name"],tags=[tags[t]["name"] for t in a["tags"]])
                self.rows[cid] = dict(name=a["name"], code=item["code"], num=num, series=names, star=a["star"],
                    old=dict(kind=a["type"], atk=a.get("atk"), hp=a.get("hp"), effects=a["effects"]),
                    definition=d, disabled=bool(a.get("noArena")), limit=4, type=d["type"])
                self.images[a["name"]] = a["art"]
            require(not plan, "候选来源已变化，请复审 "+", ".join(plan)[:100])
            for t in cfg["battle"]["tokens"].values():
                name = t["name"]
                if name=="奶龙":
                    # 同名收藏随从有独立成长技能，变形专用衍生只寄生三次。
                    key="奶龙·寄生"
                    d=dict(name=key,type="常规",cost=1,atk=t["atk"],hp=t["hp"],
                           tags=[tags[tag]["name"] for tag in t["tags"]],
                           skills=["己方回合结束｜玩家伤害｜己方玩家｜数值=1｜每场上限=3"],
                           text="己方回合结束时，对己方场地造成1点伤害，最多3次。")
                    self.rows["token-"+name]=dict(name=key,series=[],star=1,token=True,limit=0,type="常规",definition=d)
                    self.images[key]=t["art"]
                    continue
                if name not in ("给","契约魔兔","炼金魔像") and name not in SHINJUKU:
                    continue
                d = dict(name=name, type="常规", cost=1, atk=t["atk"], hp=t["hp"])
                if name in SHINJUKU:
                    d.update(deepcopy(SHINJUKU[name]),tags=[tags[tag]["name"] for tag in t["tags"]])
                self.rows["token-"+name] = dict(name=name,series=[],star=1,token=True,limit=0,type="常规",definition=d)
                self.images[name] = t.get("art", self.images.get("给来"))
            require(all(db.execute("select 1 from art where id=?",(k,)).fetchone() for k in set(self.images.values())),
                    "候选卡缺少原画")
        require(len(self.rows)==len(self.images),"同名卡需要单独审核")
        self.base = digest(raw+json.dumps(sorted(self.rows)))
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""create table if not exists revisions(
                id integer primary key, base text, changes text, stamp text default (datetime('now','localtime')))""")
        check_cards(self.rows)

    def reader(self):
        return sqlite3.connect(self.source.as_uri()+"?mode=ro",uri=True)

    def load(self, db, until=None):
        data = deepcopy(self.rows)
        revision = 0
        for seq,changes in db.execute("select id,changes from revisions where base=? order by id",(self.base,)):
            if until is not None and seq>until:
                break
            for key, patch in json.loads(changes).items():
                data[key].update(patch)
            revision = seq
        require(until is None or revision==until, "历史版本不存在")
        return revision, data

    def snapshot(self):
        with closing(sqlite3.connect(self.path)) as db:
            return self.load(db)

    def request(self, req):
        action=req.get("action","list")
        with closing(sqlite3.connect(self.path)) as db, db:
            if action in ("save","restore"):
                db.execute("begin immediate")
            rev,rows = self.load(db)
            if action=="list":
                versions = list(db.execute("select id,stamp from revisions where base=? order by id desc",(self.base,)))
                cards = {k:dict(a,text=display(a["definition"])) for k,a in rows.items() if not a.get("token")}
                return dict(rev=rev,cards=cards,versions=versions,base=self.base)
            require(rev==req.get("rev") and self.base==req.get("base"),"候选版本已变更，请刷新")
            if action=="simulate":
                return simulate(rows,req["left"],req["right"],req["games"],req["seed"])
            if action=="restore":
                require(type(req.get("version")) is int,"请选择历史版本")
                _,old=self.load(db,req["version"])
                ids=[k for k in rows if rows[k]!=old[k]]
                rows=old
            else:
                require(action in ("check","save"))
                ids=req["ids"]
                require(isinstance(ids,list) and ids and len(ids)==len(set(ids)) and
                        all(k in rows and not rows[k].get("token") for k in ids),"请选择候选卡")
                patch=req.get("patch",{})
                require(set(patch)<=set(("cost","atk","hp","type","disabled","limit","guard")),"不支持的字段")
                for k in ids:
                    a=rows[k]
                    if "text" in req:
                        require(len(ids)==1 and len(req["text"])<=16000,"填卡编辑仅限一张")
                        d=read_card(req["text"])
                        require(d["name"]==a["name"] and "tags" not in d and "star" not in d,"保留原名和战斗标签")
                        d["tags"]=a["definition"]["tags"]
                        a["definition"]=d
                    d=a["definition"]
                    for key,v in patch.items():
                        if key=="disabled":
                            require(type(v) is bool)
                            a[key]=v
                        elif key=="limit":
                            require(type(v) is int and v in (0,1,2,4))
                            a[key]=v
                        else:
                            require(key in d, a["name"]+" 不适用 "+key)
                            if key=="type":
                                require(d["type"] in TYPES and v in TYPES,"批量类型只适用于随从")
                            elif key=="guard":
                                require(type(v) is bool)
                            else:
                                require(type(v) is int and int(key=="hp")<=v<=(10000 if key=="cost" else 99),"数值超出范围")
                            d[key]=v
                    require((d["type"]=="场地")== (a["old"]["kind"]=="场地"),"不能变更场地身份")
                    require(not any(c in d.get("text","") for c in "<>"),"描述中请勿使用尖括号")
                    a["type"]=d["type"]
                    Card("preview",0,**d)
            check_cards(rows)
            if action=="check":
                return [dict(name=rows[k]["name"],text=display(rows[k]["definition"]),
                             parsed=Card("preview",0,**rows[k]["definition"]).effects) for k in ids]
            require(ids,"没有变化")
            changes={k:{field:rows[k][field] for field in ("definition","limit","disabled","type")} for k in ids}
            return db.execute("insert into revisions(base,changes) values(?,?)",
                              (self.base,json.dumps(changes,ensure_ascii=False))).lastrowid


def presets(rows):
    """以主阵营优先，按费用曲线填充真实星级与携带上限，无法完成时跳过。"""
    legal = {k:a for k,a in rows.items() if not a.get("disabled") and not a.get("token") and a["limit"]}
    homes = sorted((k for k,a in legal.items() if a["type"]=="场地"),key=lambda k:(legal[k]["star"],k))
    decks = {}
    for h in homes:
        faction = legal[h]["series"][0]
        if faction in decks:
            continue
        ids=[h]
        count=Counter()
        budget=90-legal[h]["star"]
        for pos,cost in enumerate([1,2,2,3,3,4,5,6,1,2,3,4,5,2,3,1,2,3,4,5,2,3,4,6,1,2,3,4,7]):
            unit=pos%3!=2
            def score(k):
                a=legal[k]
                return (faction not in a["series"],(a["type"] in TYPES)!=unit,
                        abs(a["definition"]["cost"]-cost)+count[k],a["code"])
            options=[k for k,a in legal.items() if a["type"]!="场地" and
                     count[k]<min(COPIES[a["star"]-1],a["limit"]) and a["star"]<=budget-2*(28-pos)]
            if not options:
                break
            pick=min(options,key=score)
            ids.append(pick)
            budget-=legal[pick]["star"]
            count[pick]+=1
        if not validate(ids,legal,legal)["errors"]:
            decks[faction]=ids
    return decks


def simulate(rows,left,right,games,seed):
    require(type(games) is int and 1<=games<=1000 and type(seed) is int and 0<=seed<=2**53-1,"场次 1～1000，种子为非负整数")
    decks=presets(rows)
    require(left in decks and right in decks,"该系列当前无法生成合法预设")
    decklist=[[rows[k]["definition"] for k in decks[f]] for f in (left,right)]
    wins=[0,0]
    turns=first=aborted=0
    played=Counter()
    for i in range(games):
        now=0
        rng=random.Random(seed+i)
        g=Match(decklist,seed=seed+i,clock=lambda:now,catalog=pool(rows))
        for seat in (0,1):
            g.submit(seat,dict(op="mulligan",ids=[],version=0,request="start"))
        for step in range(600):
            while g.phase in ("animation","reveal"):
                now=g.wake
                g.tick()
            if g.result:
                break
            opts=[x for _,x in choices(g) if x["op"] not in ("refund","end")]
            command=rng.choice(opts) if opts else dict(op="end")
            seat=g.active
            g.submit(seat,dict(command,version=g.version+g.private[seat],request=str(step)))
        if not g.result:
            aborted+=1
            continue
        turns+=g.turn
        winner=g.result["winner"]
        if winner is not None:
            wins[winner]+=1
            first+=int(winner==g.first)
        played.update(e["card"]["name"] for e in g.events if e["action"] in ("出牌","反制"))
    return dict(场次=games,左胜=wins[0],右胜=wins[1],先手胜=first,平局=games-aborted-sum(wins),
                未结束=aborted,平均回合=round(turns/max(1,games-aborted),1),出牌次数=played)


def workspace(root):
    import os
    from pathlib import Path
    base=Path(os.environ.get("GEYI_DATA_DIR") or root/"OlivOS/plugin/data/newGeYi")
    return Balance(base/"cards/cards.db",root/"previews/星空战场/平衡候选.json",root/"_tmp_tests"/"balance-202")

