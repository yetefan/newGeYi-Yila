"""只读导出作者制卡资料。不导出玩家、账号或服务配置，不提供导入或发布接口。"""
from pathlib import Path
from contextlib import closing
from collections import Counter
import csv
import json
import re
import sys
import io

from cards import battle, manual_effects as fx, manual_math
from cards.manual import VERSION, require
from cards.manual_balance import display, workspace
from cards.manual_accounts import COPIES
from cards.manual_editions import verify
from cards.manual_publish import compile_edition
from cards.manual_sandbox import read_card

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"卡牌验收"/"星海对决交付"


def clean(cell):
    s=str(cell)
    return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s


def sheet(items):
    output=io.StringIO(newline="")
    writer=csv.writer(output)
    for row in items:
        writer.writerow([clean(x) for x in row])
    return output.getvalue()


def pretty(data):
    return json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n"


def metadata(d):
    return {k:d[k] for k in ("name","kind","cap","turns","decay","loss","mods","hooks")}


def syntax():
    tables=[["效果","可用目标","数值","持续","专属参数或限制"]]
    groups=[(fx.PLAYERS,"玩家"),(fx.UNITS_ONLY,"随从"),({"冻结攻变"},"双方随从"),(fx.COMMON,"玩家或随从"),({"取消行动"},"敌方行动")]
    notes={"施加状态":"状态必填，缺省1层","移除状态":"状态必填","检索":"目标类型、目标标签、目标卡名",
           "生成卡牌":"生成方式、允许重复、目标类型、目标标签、目标卡名","夺取随从":"仅敌方随从",
           "持续光环":"不可指定选择或数量，常驻固定数值","取消行动":"只限反制的行动前、行动中",**fx.REF}
    notes.update(驱散="类别=正面/负面/全部",状态免疫="类别=负面/正面/全部",空白出牌="仅随从来源",
                 伤害转移="己方玩家，场上来源，来源标签、转移目标=敌方玩家",攻击策略="策略必填",
                 星级召唤="按总星级，允许重复=是",冻结攻变="仅场地常驻",强制攻击="仅事件，限尚未攻击的合法目标",
                 **{k:"仅随从常驻自身" for k in fx.PASSIVES-{"冻结攻变"}})
    for k in ("检索","生成卡牌"):
        notes[k]+="、目标星级、任一标签"
    for ops,scope in groups:
        for op in sorted(ops):
            target="敌方行动" if op=="取消行动" else "敌方随从" if scope=="随从" else "己方玩家"
            line=("行动前" if op=="取消行动" else "打出时")+"｜"+op+"｜"+target
            line+=dict(召唤="｜衍生随从=给",场地转换="｜目标卡名=静谧之森",类型转换="｜单位类型=突击",
                       施加状态="｜状态=中毒",移除状态="｜状态=中毒",取消行动="｜响应=事件").get(op,"")
            kind="反制" if op=="取消行动" else "事件"
            if op in fx.PASSIVES:
                kind="场地" if op=="冻结攻变" else "常规"
                target="双方随从" if op=="冻结攻变" else "自身"
                line="常驻｜"+op+"｜"+target
            if op in ("空白出牌","伤害转移"):
                kind="常规"
            line+=dict(攻击策略="｜策略=生命最高",变形="｜衍生随从=给",伤害转移="｜来源标签=反转仪式｜转移目标=敌方玩家").get(op,"")
            if op not in fx.NO_VALUE:
                line+="｜数值=1"
            e=fx.compile_effects([line],kind)[0]
            tables.append([op,target if op in fx.PASSIVES or op=="伤害转移" else scope,"不填" if "range" not in e else "～".join(map(str,e["range"])),
                           "可填" if "duration" in e else "不填",notes.get(op,"")])
    return sheet(tables)


def export():
    balance=workspace(ROOT)
    revision,rows=balance.snapshot()
    version,raw=compile_edition(balance,rows)
    with closing(balance.reader()) as db:
        db.execute("begin")
        verify(db,"共享",version,raw)
        cfg=json.loads(db.execute("select config from servers where s='共享'").fetchone()[0])
        b=cfg["battle"]
        old={k:json.loads(v) for k,v in db.execute("select c,body from cards where s='共享'")}
        require(old.keys()==balance.bindings.keys(),"当前原卡与候选不完全匹配，请复核新增或下架卡")
        index=json.loads(db.execute("select body from once where s='共享' and k='统一图鉴编号'").fetchone()[0])
        art={k:n for k,n in db.execute("select id,length(data) from art")}
    catalog=[]
    text=[]
    checklist=[["图鉴号","原卡号","卡名","星级","系列","战斗标签","状态","基础同名上限","附加上限","类型","费用","攻击","生命","守护","技能描述","技能效果","作者决定","修改备注"]]
    for k in sorted(old,key=lambda k:rows[k]["code"]):
        x,a=old[k],rows[k]
        d=a["definition"]
        card_text=display(d)
        require(read_card(card_text)=={name:v for name,v in d.items() if name!="tags"},"填卡往返不一致 "+a["name"])
        state="停用" if a["disabled"] else "禁带" if not a["limit"] else "候选"
        text.append(f'# 图鉴 {a["code"]} · {state} · {a["star"]} 星 · '+"/".join(a["series"])+"\n"+card_text)
        checklist.append([a["code"],a["num"],a["name"],a["star"],"/".join(a["series"]),"、".join(d["tags"]),
                         state,COPIES[a["star"]-1],a["limit"],d["type"],d.get("cost",""),d.get("atk",""),
                         d.get("hp",""),"是" if d.get("guard") else "否",d["text"],"\n".join(d["skills"]),"",""])
        catalog.append(dict(图鉴号=a["code"],卡ID=k,旧版原卡=x,原画字节=art[x["art"]],系列名称=a["series"],
                    卡池名称=[cfg["pools"].get(p,{}).get("name",p) for p in x["pools"]],
                    候选状态=state,附加上限=a["limit"],新版战斗定义=d,
                    解析结果=fx.compile_effects(d["skills"],d["type"])))
    tokens=[]
    for t in b["tokens"].values():
        key="token-"+t["name"]
        tokens.append(dict(原库=t,候选定义=rows.get(key,{}).get("definition"),候选立绘键=balance.images.get(rows.get(key,{}).get("name",t["name"]))))
    status=[["名称","类别","范围","默认时长","层数上限","修正值/层","触发/层","衰减"]]
    for name,d in fx.STATUS.items():
        status.append([name,d["kind"],"仅随从" if name in fx.UNIT_STATUSES else "随从或场地",
                       d["turns"],d["cap"],"、".join(k+str(v) for k,v in d["mods"].items()),
                       "、".join(x["when"]+x["op"]+str(x["n"]) for x in d["hooks"]),
                       d["decay"]+("减"+str(d["loss"]) if d["decay"]!="无" else "")])
    supported=fx.COMMON|fx.PLAYERS|fx.UNITS_ONLY|fx.PASSIVES|{"取消行动"}
    vocab=dict(新版改写={"反制":"反制卡＋行动前取消行动","相邻光环":"持续光环＋位置=相邻"},
               当前公式变量=sorted(manual_math.SUPPORTED),响应行动=list(fx.ACTIONS.values()),反制时机=fx.WINDOWS,
               当前目标=list(battle.TARGETS)+["敌方行动"],
               当前排序=[o for o in battle.ORDERS if "稀有度" not in o]+["指定"],
               新版效果=sorted(supported),旧引擎效果=battle.EFFECTS,旧版时机=battle.TRIGGERS,
               旧版目标=battle.TARGETS,旧版选择=battle.ORDERS,旧版持续=battle.DURATIONS,
               旧有但新版无同名效果=sorted(set(battle.EFFECTS)-supported),
               新版新增或改名=sorted(supported-set(battle.EFFECTS)))
    comparisons=[["图鉴号","卡名","旧类型","旧攻","旧血","旧时机与效果","需改写的旧效果名","新类型","新费","新攻","新血","新守护","可部署前线","新时机与效果","候选状态"]]
    def lines(effects):
        return "\n".join(e.get("when","")+"｜"+e.get("op","") for e in effects)
    for row in catalog:
        x,d=row["旧版原卡"],row["新版战斗定义"]
        missing=sorted({e["op"] for e in x.get("effects",[]) if e.get("op") and e["op"] not in supported})
        comparisons.append([row["图鉴号"],d["name"],x["type"],x.get("atk",""),x.get("hp",""),lines(x.get("effects",[])),
                            "、".join(missing),d["type"],d.get("cost",""),d.get("atk",""),d.get("hp",""),
                            "是" if d.get("guard") else "否","是" if d.get("front_deploy") else "否",lines(row["解析结果"]),row["候选状态"]])
    package={"08_逐卡战斗字段对照.csv":sheet(comparisons),"04_效果参数矩阵.csv":syntax(),"04_语法词表与新旧对照.json":pretty(vocab),
             "05_全卡完整数据_作者专用.json":pretty(dict(引擎=VERSION,候选修订=revision,版本摘要=version,
              卡牌=catalog,系列编号=index["series"],战斗标签=b["tags"],原版携带限制=b["limits"])),
             "05_全卡候选填卡.txt":"# 每次复制一张，平衡面板自动保留旧库标签。不要整文件导入。\n\n"+"\n\n".join(text)+"\n",
             "05_重制审核表.csv":sheet(checklist),
             "06_衍生与状态_作者专用.json":pretty(dict(衍生=tokens,旧状态=b["statuses"],新版状态={k:metadata(d) for k,d in fx.STATUS.items()})),
             "06_状态速查.csv":sheet(status)}
    for name,data in package.items():
        require(not re.search(r"(?i)(?:bearer\s+|uai_|sk-[A-Za-z0-9_-]{18}|://|[a-z]:\\\\|[\w.+-]+@[\w.-]+\.[a-z]+)",data),"导出含需人工核对的数据 "+name)
    OUT.mkdir(exist_ok=True,parents=True)
    for name,data in package.items():
        path=OUT/name
        # 另存作者批注，避免刷新候选时覆盖人工审核。
        if name=="05_重制审核表.csv" and path.exists() and path.read_bytes()!=data.encode("utf-8-sig"):
            path=OUT/("05_重制审核表_"+version[:12]+".csv")
            require(not path.exists() or path.read_bytes()==data.encode("utf-8-sig"),"同版本审核表有手工改动")
        path.write_bytes(data.encode("utf-8" if name.endswith(".json") else "utf-8-sig"))
    print(VERSION,revision,version,Counter(a["新版战斗定义"]["type"] for a in catalog),len(supported),len(tokens),len(status)-1)


if __name__=="__main__":
    export()
