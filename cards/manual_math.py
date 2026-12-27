"""复用 V2 的表达式解析、计算、取整和比较，只提供手动战场能读取的数据。"""
from . import v2
from .combat import Modern
from .core import Rule

PROPS = ("攻击", "基础攻击", "生命", "最大生命", "生命百分比", "已损生命", "护盾")
SOURCES = ("自身", "目标", "己方玩家", "敌方玩家")
METRICS = ("随从数", "剩余牌", "累计死亡", "累计召唤", "累计抽牌", "累计治疗", "累计伤害")
SUPPORTED = ({"回合","前项丢弃","前项目标攻击", "前项伤害", "前项治疗", "前项成功", "前项人数", "前项护盾", "前项数值"}
             | {s+p for s in SOURCES for p in PROPS}
             | {s+p for s in ("己方", "敌方", "双方") for p in METRICS})


def validate(v):
    try:
        expressions = [v2.formula(v["公式"])] if "公式" in v else []
        if "条件" in v:
            for group in v2.conditions(v["条件"]):
                for _, left, _, right in group:
                    expressions.extend([left, right])
        for expr in expressions:
            for i, t in enumerate(expr[::2]):
                if t in v2.VALUES and t not in SUPPORTED:
                    raise ValueError("尚未适配公式来源 " + t)
                if i and expr[2*i-1] == "除" and t not in v2.VALUES and not float(t.rstrip("%")):
                    raise ValueError("公式不能除零")
    except Rule as exc:
        raise ValueError(str(exc)) from exc


class Calculation:
    compute = Modern.compute
    calc = Modern.calc
    passing = Modern.passing

    def __init__(self, game):
        self.game = game

    def value(self, token, a, effect, previous, target):
        if token not in v2.VALUES:
            return float(token[:-1])/100 if token.endswith("%") else float(token)
        g = self.game
        if token == "回合":
            return g.turn
        if token.startswith("前项"):
            return previous.get(token[2:], 0)
        owner = a["card"].owner
        for prefix, c in zip(SOURCES, (a["card"], target, g.sides[owner].home, g.sides[1-owner].home)):
            if token.startswith(prefix):
                hp, maximum = c.hp or 0, c.maximum or 0
                return {"攻击": c.atk or 0, "基础攻击": c.base.get("atk") or 0,
                        "生命": hp, "最大生命": maximum, "已损生命": maximum-hp,
                        "生命百分比": 100*hp/max(1, maximum), "护盾": c.shield}[token[len(prefix):]]
        seats = {"己方": [owner], "敌方": [1-owner], "双方": [0, 1]}[token[:2]]
        key = token[2:]
        if key == "随从数":
            return sum(c.owner in seats and c.type != "场地" for c in g.board())
        if key == "剩余牌":
            return sum(len(g.sides[i].deck) for i in seats)
        return sum(g.tally[i, key] for i in seats)

