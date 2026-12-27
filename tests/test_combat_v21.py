import json
from copy import deepcopy

import pytest

from .test_combat_v2 import E, Rule, b, card, game, setup, sid, v2


def test_total():
    cards = {
        str(i): dict(card(str(i), star=n), state="发布", series=[str(i % 2)])
        for i, n in enumerate([6] * 7 + [1] * 6)
    }
    cards["10"]["type"] = "场地"
    cards["12"]["type"] = "事件"
    r = b.rules()
    team = list(cards)
    assert b.stars(cards, team) == 48 and b.legal(cards, r, team, set(cards))
    for k in range(1, 7):
        cards["10"]["star"] = k
        assert b.stars(cards, team) == 47 + k
    with pytest.raises(Rule, match="超出 5"):
        b.legal(cards, r, team, set(cards))
    assert b.legal(cards, r, team, system=True)
    r["starEnabled"] = False
    assert b.legal(cards, r, team, set(cards))
    r.update(starEnabled=True, starLimit=53)
    assert b.legal(cards, r, team, set(cards))


def make_gen(repeat="否"):
    e = dict(
        E("生成卡牌", "己方玩家", 公式="回合加1", 允许重复=repeat),
        type="事件",
        name="目标",
        star=5,
        tag="a",
        series="b",
    )
    m = dict(
        card(
            "主",
            es=[
                e,
                E("护盾", "己方玩家", 公式="前项生成", 依赖="成功"),
                E("护盾", "自身", 1, w="生成成功"),
            ],
        ),
        state="发布",
    )
    spell = dict(
        card("目标", star=5, es=[E("玩家伤害", "敌方玩家", 2, w="打出时")]),
        state="发布",
        type="事件",
        series=["b"],
        tags=["a"],
    )
    cards = {"主": m, "目标": spell}
    for i, kw in enumerate(
        [
            {"state": "草稿"},
            {"state": "停用"},
            {"test": True},
            {"public": False},
            {"noBattle": True},
            {"tags": []},
            {"star": 2},
            {"series": []},
            {"type": "角色"},
            {"name": "其他"},
        ]
    ):
        cards[str(i)] = dict(spell, id=str(i), **kw)
    r = b.rules()
    r["tags"]["a"] = {"name": "魔法"}
    r.update(rounds=1, opening=1, starLimit=1)
    b.validate_card(m, r)
    return cards, r


@pytest.mark.parametrize("repeat,count", [("是", 2), ("否", 1)])
def test_generation(repeat, count):
    cards, r = make_gen(repeat)
    snap = b.snapshot(cards, r, [["主", "目标"], []], 2)
    x = b.Battle(snap)
    x.round = 1
    x.deck[0].append(cards["目标"])
    original = deepcopy(cards)
    a = x.spawn(0, cards["主"])
    x.settle()
    assert x.played[0] == ["目标"] * count and len(x.deck[0]) == 1
    assert x.tally[0]["抽牌"] == 0 and x.players[1]["hp"] == 30 - 2 * count
    assert x.stat(x.players[0], "护盾") == count and x.stat(a, "护盾") == 1
    assert original == cards
    snap = b.snapshot(cards, r, [["主"], []], 2)
    res = b.Battle(snap).play()
    assert (
        res == b.Battle(json.loads(json.dumps(snap))).play()
        and len(res["generated"]) == count
    )
    snap = b.snapshot(cards, r, [["主"], []], 2, available={"主"})
    assert not b.Battle(snap).play()["effects"][0]["ok"]


def test_generated_loop():
    a = dict(card("循环", es=[E("生成卡牌", "己方玩家", 1)]), state="发布")
    with pytest.raises(Rule, match="超限"):
        b.Battle(b.snapshot({"x": a}, dict(b.rules(), units=10), [["x"], []], 2)).play()


def route(x, a, t="己方玩家", dst="敌方玩家", n=0, d="整场", **v):
    x.resolve(a, E("伤害转移", t, n, d=d, 转移目标=dst, **v), a)


@pytest.mark.parametrize(
    "v,n,m",
    [
        ({}, 0, 5),
        ({"转移方式": "固定"}, 2, 2),
        ({"转移方式": "百分比"}, 50, 3),
        ({"转移方式": "动态", "公式": "待转移伤害减1"}, 0, 4),
    ],
)
def test_real_damage(v, n, m):
    x, a, u, _ = setup()
    p, q = x.players
    route(x, a, n=n, **v)
    route(x, u)
    x.shield(q, 2)
    assert x.hurt(u, p, 5) == 3
    assert p["hp"] == 25 + m and q["hp"] == 32 - m and u["damage"] == 3
    assert len(x.transfers) == 1 and x.transfers[0]["actual"] == m - 2
    x.resolve(a, E("护盾", "自身", 2, 代价="玩家生命:3"), a)
    assert p["hp"] == 22 + m and len(x.transfers) == 1


def test_filter_and_expiry():
    x, a, u, _ = setup()
    u["card"].update(tags=["魔法"], series=["测试"])
    p, q = x.players
    route(
        x,
        a,
        d="来源存活",
        来源方="敌方",
        来源卡名="乙",
        来源类型="角色",
        来源技能="法术",
        来源标签="魔法",
        来源系列="测试",
        伤害类型="技能",
        转移回合上限=1,
    )
    x.hurt(u, p, 2, kind="普通攻击", skill="法术")
    x.hurt(u, p, 2)
    for _ in range(2):
        x.hurt(u, p, 2, skill="法术")
    assert (p["hp"], q["hp"]) == (24, 28)
    x.round += 1
    x.hurt(u, p, 2, skill="法术")
    a["hp"] = 0
    x.deaths()
    x.hurt(u, p, 2, skill="法术")
    assert (p["hp"], q["hp"]) == (22, 26)


def test_redirect_unit_immunity_and_priority():
    x, a, u, _ = setup()
    p, q = x.players
    route(x, a, dst="自身", d="指定次数")
    route(x, a, n=2, 转移方式="固定", 优先级=10)
    x.resolve(a, E("免疫伤害", d="指定次数"), a)
    x.hurt(u, p, 5)
    assert (
        [r["amount"] for r in x.transfers] == [2, 3]
        and q["hp"] == 28
        and a["hp"] == 8
        and p["hp"] == 30
    )
    x.hurt(u, p, 4)
    assert p["hp"] == 28
    route(x, a, "自身", "敌方随从", 承接卡名="乙")
    x.hurt(u, a, 5)
    x.deaths()
    assert not u["alive"] and a["hp"] == 8
    x.hurt(a, a, 1)
    assert a["hp"] == 7


def test_status_redirect():
    x, a, u, _ = setup()
    state = sid(x, "反伤")
    x.states[state].update(redirect={"转移目标": "敌方玩家"}, uses=1)
    v2.validate(x.r)
    p, q = x.players
    x.give(a, p, state, 1)
    x.resolve(u, E("减伤", "己方玩家", 1, d="整场"), u)
    x.hurt(u, p, 4)
    assert q["hp"] == 27 and p["hp"] == 30 and not x.status(p, state)
    x.hurt(u, p, 2)
    assert p["hp"] == 28


def test_volley():
    x = game()
    a = x.spawn(0, card("挡", atk=1, es=[E("护盾", "自身", 3, w="随从受伤")]))
    u = x.spawn(
        1, card("打", atk=4, es=[E("护盾", "自身", 1, w="玩家失血", 事件方="己方玩家")])
    )
    route(x, a, "自身", "敌方玩家", 伤害类型="普通攻击")
    x.strike()
    assert u["hp"] == 7 and a["hp"] == 8 and x.players[1]["hp"] == 26
    assert x.stat(a, "护盾") == 0 and x.stat(u, "护盾") == 1
