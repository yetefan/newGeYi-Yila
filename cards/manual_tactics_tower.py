"""学院与圣廷的换牌和行动修正。只使用本席可见状态。"""


def keep(v, p, c, cheap):
    n = c.name
    route = p["route"]
    if n in ("魔法学徒", "幻术师", "圣堂执事", "教众", "魔法剑士", "圣骑士"):
        return True
    if n == "奥术飞弹":
        return not any(x.name == n and x.i < c.i for x in v.hand)
    if n in ("冰霜法师", "咒术导师", "召唤师", "魔药师"):
        return cheap or route in ("lock", "sustain", "swarm")
    if n in ("元素风暴", "雷霆法师", "烈焰法师"):
        return cheap and route in ("purge", "siege", "volley") and not v.first
    if n == "反转仪式-倒悬烛火":
        return cheap and route in ("rush", "burn")
    if n.startswith("反转仪式") or n in ("教皇-歌伊", "圣廷大典", "湮灭术"):
        return False
    return None


def adjust(s, c, t, op):
    v, n, route = s.v, c.name, s.p["route"]
    if op == "attack":
        if t is None or s.lethal:
            return 0
        if n == "教皇-歌伊" and t.type != "场地" and any(x.name.startswith("反转仪式") for x in v.hand):
            return -9
        if n == "结界导师" and len(s.friends) >= 2:
            return 6
        if c.type in ("远程", "狙击"):
            if t.type == "场地":
                return 5 if s.target <= 12 or route in ("burn", "volley") and not s.urgent else 0
            if c.type == "狙击" and t.atk >= 3 and not t.immune:
                return 5 if s.target > 9 or s.urgent else 0
    if op == "move":
        if n in ("教皇-歌伊", "红圣女-歌伊", "学院院长", "魔药师") and s.free:
            return -7
        if n in ("契约魔兔", "苦修者", "教众", "见习修女") and s.free <= 1:
            return 6
    if op == "deploy":
        if n == "召唤师":
            return 5 if s.free >= 3 else (-6 if s.free == 1 else 0)
        if n in ("大魔导师", "符文学者"):
            return 2*sum(n == "符文学者" or "法师" in x.tags for x in s.friends)
        if n == "雷霆法师":
            return 5 if len(s.enemies) >= 2 else -2
        if n in ("魔法师", "学院院长", "红圣女-歌伊"):
            return 6 if not s.urgent else 1
        if n == "教皇-歌伊":
            return 7 if not s.urgent and any(x.name.startswith("反转仪式") for x in v.hand) else -2
        if n == "宗教审判官" and s.enemies:
            return 5
        if n in ("教众", "圣堂执事", "修女", "枢机主教", "星象导师"):
            return -6 if len(v.hand) >= 9 else 2
    if n in ("禁书塔", "奥术飞弹") and t:
        if t.immune:
            return -100
        if n == "禁书塔" and t.hp+t.shield <= 2 and t.resist == 0:
            return 4
        if n == "奥术飞弹" and t.hp+t.shield <= 2 and v.options.get(s.own.i, {}).get("skill") and s.own.name == "禁书塔":
            return -5
    if n in ("元素风暴", "魔药爆炸", "学院决斗场"):
        count = sum(x.hp+x.shield <= (1 if n == "学院决斗场" else 2) and not x.immune for x in s.enemies)
        return 6 if count >= 2 else (-5 if len(s.enemies) < 2 and not s.urgent else 0)
    if n == "反转仪式-终末钟鸣":
        victims = [x for x in s.enemies if not x.protected and not x.immune]
        if not victims:
            return -100
        if s.pope or s.urgent or sum(x.atk for x in victims) >= 7:
            return 8
        return -10 if len(victims) == 1 or any(x.name == "教皇-歌伊" for x in v.hand) else 0
    if n.startswith("反转仪式") and not s.lethal:
        if s.pope:
            return 4
        if s.life <= s.danger+4 and n != "反转仪式-亵渎圣典":
            return -10
    if n == "神圣仪式-天之爱怜" and t and t.name in ("教皇-歌伊", "红圣女-歌伊", "学院院长"):
        return 6
    if n in ("地下祭祀厅", "晨曦修道院", "圣廷大典"):
        if len(v.hand) >= 9 or n == "地下祭祀厅" and s.urgent:
            return -100
        return 4 if s.pope and n == "地下祭祀厅" else 0
    if n == "白金大教堂":
        return 6 if s.urgent or s.target <= 3 else -2
    return 0
