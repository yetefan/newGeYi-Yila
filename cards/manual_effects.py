"""手动试战用的 V2.1 组件子集。旧版自动策略、未适配的参数均显式拒绝。"""
import re
from . import manual_math, v2
from .battle import TARGETS, ORDERS

UNITS = ("常规", "突击", "远程", "狙击")
ACTIONS = {"skill": "场地技能", "play": "事件", "deploy": "部署", "move": "移动", "attack": "攻击", "counter": "反制"}
WINDOWS = ("行动前", "行动中", "行动后")
PLAYERS = {"场地反击", "生成卡牌", "检索", "玩家伤害", "抽牌", "临时费用", "费用上限", "场地转换", "强制弃牌", "复活", "回收", "召唤"}
UNITS_ONLY = {"随从伤害", "消灭", "放逐", "攻击变化", "生命变化", "夺取随从", "复制随从",
              "返回手牌", "沉默", "类型转换", "免疫消灭"}
COMMON = {"治疗", "护盾", "减伤", "免疫伤害", "生命上限变化", "百分比伤害"}
NO_VALUE = {"消灭", "放逐", "夺取随从", "复制随从", "返回手牌", "沉默", "类型转换",
            "免疫消灭", "免疫伤害", "场地转换", "取消行动"}
REF = {"场地转换": "目标卡名", "召唤": "衍生随从", "类型转换": "单位类型"}


FLAGS = {"移动后攻击", "攻击后移动", "禁攻", "免疫伤害", "免疫消灭", "登场行动"}
TIMED = FLAGS | {"场地反击", "攻击变化", "减伤", "额外攻击", "持续光环", "护盾"}
UNITS_ONLY |= {"移动后攻击", "攻击后移动", "禁攻", "登场行动", "持续光环", "额外攻击"}
COMMON |= {"施加状态", "移除状态", "净化"}
NO_VALUE |= FLAGS | {"移除状态", "净化"}
PASSIVES = {"共同分摊","外卡免疫","汇总攻击","冻结攻变"}
PLAYERS |= {"星级召唤","空白出牌","跳过回合","无法行动","伤害转移"}
UNITS_ONLY |= {"变形","丢弃","强制攻击","攻击策略"} | (PASSIVES-{"冻结攻变"})
COMMON |= {"免疫","驱散","状态免疫"}
FLAGS |= {"免疫","状态免疫","攻击策略","伤害转移"}
TIMED |= FLAGS
NO_VALUE |= FLAGS | {"空白出牌","跳过回合","无法行动","变形","丢弃","强制攻击","驱散","共同分摊","外卡免疫","汇总攻击"}
REF["变形"]="衍生随从"
UNIT_STATUSES = frozenset(("强壮", "虚弱", "狂暴", "冻结", "眩晕", "流血", "腐蚀"))
STATUS = {d["name"]: d for d in v2.presets().values() if d["name"] in {
    "中毒", "燃烧", "再生", "虚弱", "强壮", "重甲", "狂暴", "冻结", "眩晕", "禁疗", "易伤", "流血", "诅咒", "腐蚀"}}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def number(value, lo, hi):
    check(re.fullmatch(r"-?[0-9]{1,6}", value) and lo <= int(value) <= hi, f"需填写 {lo}～{hi} 的整数")
    return int(value)


def parse(line, kind):
    parts = [x.strip() for x in re.split("[|｜]", line)]
    check(len(parts) >= 3, "请按 触发｜效果｜目标 填写")
    when, op, target = parts[:3]
    args = {}
    for pair in parts[3:]:
        key, _, value = pair.replace("＝", "=").partition("=")
        key, value = key.strip(), value.strip()
        check(key and value and key not in args, "参数为空或重复 " + key)
        args[key] = value
    allowed = {"玩家失血", "回合开始", "回合结束", "友方死亡", "敌方死亡", "友方登场", "敌方登场"}
    allowed.update(("己方回合开始", "己方回合结束", "敌方回合开始", "敌方回合结束"))
    if kind == "场地":
        allowed.update(("战斗开始", "主动", "任务完成"))
    elif kind == "事件":
        allowed = {"打出时"}
    elif kind == "反制":
        allowed = WINDOWS
    else:
        allowed.update(("死亡时", "打出时", "登场时", "移动后", "攻击前", "攻击后"))
    if kind in (*UNITS, "场地") and op == "持续光环":
        allowed.add("常驻")
    if op in PASSIVES:
        check(when=="常驻" and ((op=="冻结攻变" and kind=="场地" and target=="双方随从") or
              (op!="冻结攻变" and kind in UNITS and target=="自身")), "常驻目标或类型不符")
        allowed.add(when)
    check(when in allowed, "不支持该时机 " + when)
    effect = dict(when=when, op=op, target=target)
    if "代价" in args:
        pay=args.pop("代价").split(":")
        check(when not in (*WINDOWS,"常驻") and len(pay)==2 and pay[0]=="玩家生命","代价仅支持玩家生命:N")
        effect["pay"]=number(pay[1],1,98)
    if "等待" in args:
        check(when=="己方回合开始" and kind in UNITS,"等待仅限随从己方回合开始")
        effect["wait"]=number(args.pop("等待"),1,1000)
    if "每隔事件" in args:
        check(when=="攻击后" and kind in UNITS,"每隔事件仅限随从攻击后")
        effect["interval"]=number(args.pop("每隔事件"),1,1000)
    if "生命阈值" in args:
        check(when=="打出时","生命阈值仅用于打出时")
        effect["thresholdHP"]=number(args.pop("生命阈值"),1,99)
    if op=="强制攻击":
        check(kind=="事件","强制攻击仅适用于事件")
    if op=="空白出牌":
        check(kind in UNITS,"空白出牌需要随从来源")
    if op in ("状态免疫","驱散"):
        effect["category"]=args.pop("类别","负面" if op=="状态免疫" else "正面")
        check(effect["category"] in ("全部","正面","负面"),"未知类别")
    if op=="攻击策略":
        effect["plan"]=args.pop("策略","")
        check(effect["plan"] in ("攻击己方玩家","直接攻击","攻击最高","生命最高","随机随从"),"攻击策略无效")
    if op=="伤害转移":
        check(kind in (*UNITS,"场地") and target=="己方玩家" and args.pop("转移目标","")=="敌方玩家","仅支持己方场地转至敌方场地")
        effect["transferTag"]=args.pop("来源标签","")
        check(effect["transferTag"],"请填己方事件来源标签")
    if "同名相邻改为" in args:
        check(op=="持续光环" and args.get("位置")=="相邻" and kind in UNITS,"需要相邻光环")
        effect["pair"]=number(args.pop("同名相邻改为"),-99,99)
    if {"左标签","右标签","数量关系"} & args.keys():
        left, right, relation = (args.pop(k, "") for k in ("左标签","右标签","数量关系"))
        check(when == "打出时" and left and right and left != right and relation in ("大于","小于","等于"),
              "标签比较仅用于打出时，需两个不同标签和数量关系")
        effect["compare"] = (left, right, relation)
    if when == "任务完成":
        metric = args.pop("任务", "")
        check(metric in ("累计死亡", "累计治疗", "累计伤害", "累计召唤"), "任务需指定累计死亡、治疗、伤害或召唤")
        effect.update(metric=metric, threshold=number(args.pop("阈值", ""), 1, 10000))
    if when == "主动":
        effect["cost"] = number(args.pop("费用", "0"), 0, 12)
        effect["perTurn"] = number(args.pop("每回合上限", "1"), 1, 1000)
    if kind == "反制":
        action = args.pop("响应", "")
        check(action in ACTIONS.values(), "反制需指定响应行动")
        effect["action"] = action
    if op == "取消行动":
        check(when in WINDOWS[:2] and target == "敌方行动", "仅可在行动前或中取消敌方行动")
    else:
        check(op in PLAYERS | UNITS_ONLY | COMMON | PASSIVES, "未适配效果 " + op)
        player = target.endswith("玩家")
        if target=="触发随从":
            check(when in ("友方登场","敌方登场"),"触发随从限登场监听")
            if "触发标签" in args:
                effect["triggerTag"]=args.pop("触发标签")
        check(target in TARGETS, "目标无效 " + target)
        check(op in PASSIVES or op in COMMON or op in (PLAYERS if player else UNITS_ONLY), "目标类型不匹配")
        if target == "自身":
            check(kind in UNITS and when != "死亡时", "自身要求存活的来源随从")
        if op == "夺取随从":
            check(target == "敌方随从", "只能夺取敌方随从")
        if target.endswith("随从") and target!="触发随从" and op!="冻结攻变":
            if op == "持续光环":
                check("选择" not in args and "数量" not in args, "光环不能指定选择和数量")
            if "位置" in args:
                check(kind in UNITS + ("场地",) and args.pop("位置") == "相邻", "位置仅支持场上来源的相邻单位")
                effect["adjacent"] = True
            if "目标卡名" in args:
                effect["name"] = args.pop("目标卡名")
            if "目标标签" in args:
                effect["tag"] = args.pop("目标标签")
            order = args.pop("选择", "全部")
            check(order in [o for o in ORDERS if "稀有度" not in o] + ["指定"], "选择方式无效")
            if order == "指定":
                check(kind == "事件" or when == "主动", "指定仅用于事件和场地主动技能")
            elif order != "全部":
                effect["count"] = number(args.pop("数量", "1"), 1, 100)
            effect["order"] = order
            lane = args.pop("战线", "全部")
            check(lane in ("全部", "前线", "后线"), "战线无效")
            effect["lane"] = lane
    if op in ("生成卡牌", "检索"):
        if "目标星级" in args:
            effect["stars"]=number(args.pop("目标星级"),1,6)
        if "任一标签" in args:
            effect["anyTags"]=args.pop("任一标签").replace("，",",").split(",")
            check(all(effect["anyTags"]), "标签不得为空")
        for key in ("目标标签", "目标卡名", "目标类型"):
            if key in args:
                effect[key] = args.pop(key)
        check(effect.get("目标类型", "角色") in ("角色", "事件", "反制"), "未知目标类型")
        if op == "生成卡牌":
            mode = args.pop("生成方式", "随机")
            repeat = args.pop("允许重复", "否")
            check(mode in ("指定", "随机") and repeat in ("是", "否"), "请检查生成方式或允许重复")
            check(mode != "指定" or "目标卡名" in effect, "指定生成需填写目标卡名")
            effect["repeat"] = repeat == "是"
    if op=="星级召唤":
        check(args.pop("允许重复","是")=="是","星级召唤仅支持允许重复=是")
    if op in REF:
        ref = args.pop(REF[op], "")
        check(ref in UNITS if op == "类型转换" else bool(ref), "缺少或无效的" + REF[op])
        effect["ref"] = ref
    if op in ("施加状态", "移除状态"):
        status = args.pop("状态", "")
        check(status in STATUS, "尚未适配状态 " + status)
        if status in UNIT_STATUSES:
            check(not target.endswith("玩家"), "该状态只适用随从")
        effect["status"] = status
    if op in TIMED or op == "施加状态":
        default = "来源存活" if when == "常驻" else "指定回合数" if op == "施加状态" else "整场"
        duration = args.pop("持续", default)
        if duration in ("永久", "立即"):
            duration = "整场"
        check(duration in ("本回合", "指定回合数", "整场", "来源存活") or
              (duration=="指定次数" and op=="免疫伤害"), "持续方式未适配")
        check(duration != "来源存活" or kind in (*UNITS, "场地"), "来源存活需要场上来源")
        check(when != "常驻" or duration == "来源存活", "常驻光环只随来源存活")
        effect["duration"] = duration
        if duration in ("指定回合数","指定次数"):
            span = STATUS[effect["status"]]["turns"] if op == "施加状态" else 1
            effect["span"] = number(args.pop("时长", str(span)), 1, 1000)
    v = {}
    if "条件" in args:
        check(when not in (*WINDOWS, "常驻"), "此时机暂不支持条件")
        v["条件"] = args.pop("条件")
    if "公式" in args:
        check(op not in NO_VALUE and when != "常驻", "此效果不支持公式")
        v["公式"] = args.pop("公式")
        if "取整" in args:
            v["取整"] = args.pop("取整")
            check(v["取整"] in ("向上", "向下", "四舍五入"), "取整方式无效")
    if v:
        manual_math.validate(v)
        effect["v"] = v
    if op not in NO_VALUE:
        count = op in ("生成卡牌", "检索", "抽牌", "强制弃牌", "复活", "回收", "召唤", "额外攻击","星级召唤","冻结攻变")
        lo = -10000 if op in ("攻击变化", "生命变化", "生命上限变化", "持续光环") else int(count)
        effect["range"] = [lo, 24 if op=="星级召唤" else 50 if count else 99 if op=="场地反击" else 10000]
        if "公式" not in v or "数值" in args:
            effect["value"] = number(args.pop("数值", "1" if op == "施加状态" else ""), *effect["range"])
    if when == "任务完成":
        check("每场上限" not in args, "场地任务每场只完成一次")
    if when == "常驻":
        check(not args, "常驻不使用概率、限制次数或其他参数")
    if kind != "反制":
        effect["limit"] = number(args.pop("每场上限", "0" if when == "主动" else "1"), 0, 1000)
        if "概率" in args:
            effect["chance"] = number(re.sub(r"[%％]$", "", args.pop("概率")), 0, 100)
        if when != "主动" and "每回合上限" in args:
            effect["turnLimit"] = number(args.pop("每回合上限"), 0, 1000)
        if "依赖" in args:
            effect["dependency"] = args.pop("依赖")
            check(effect["dependency"] in ("成功", "失败", "实伤","丢弃"), "依赖未适配")
        if "共享目标" in args:
            check(args.pop("共享目标") == "前项" and effect.get("order") == "全部", "共享目标只支持随从组沿用前项")
            effect["share"] = True
    check(not args, "未适配或冲突的参数 " + "、".join(args))
    return effect


def compile_effects(lines, kind):
    effects = []
    for i, line in enumerate(lines, 1):
        try:
            effects.append(parse(line, kind))
        except ValueError as exc:
            raise ValueError(f"技能效果第 {i} 行 · {exc}") from exc
    check(effects or kind not in ("事件", "反制"), "缺少技能效果")
    if kind == "反制":
        check(len({(e["when"], e["action"]) for e in effects}) == 1, "同张反制需使用同一响应条件")
        check(sum(e["op"] == "取消行动" for e in effects) <= 1, "不能重复取消")
    tasks = {(e["metric"], e["threshold"]) for e in effects if e["when"] == "任务完成"}
    check(len(tasks) <= 1, "同一场地的任务和阈值需一致")
    active = [e for e in effects if e["when"] == "主动"]
    check(len({(e["cost"], e["perTurn"], e["limit"]) for e in active}) <= 1, "同一主动技能费用与次数需一致")
    picks = {(e["target"], e["lane"], e.get("adjacent"), e.get("name"), e.get("tag"))
             for e in effects if e.get("order") == "指定"}
    check(len(picks) <= 1, "同一次出牌或施放的指定目标范围必须一致")
    for i, e in enumerate(effects):
        if e.get("dependency") or e.get("share"):
            check(any(x["when"] == e["when"] for x in effects[:i]), "缺少同一时机的前项")
    return effects
