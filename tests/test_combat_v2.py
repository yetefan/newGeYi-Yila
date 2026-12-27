"""V2 acceptance tests on ephemeral battle snapshots."""

import json

import pytest

from newGeYi.cards import battle as b
from newGeYi.cards import v2
from newGeYi.cards.core import Rule


def card(name, atk=3, hp=8, es=(), star=1):
    return {
        "id": name,
        "name": name,
        "type": "角色",
        "atk": atk,
        "hp": hp,
        "effects": list(es),
        "star": star,
        "tags": [],
    }


def E(op, t="自身", n=0, w="登场时", d="立即", **v):
    return {
        "op": op,
        "when": w,
        "target": t,
        "value": n,
        "duration": d,
        "order": "全部",
        "count": 1,
        "span": 1,
        "chance": 100,
        "limit": 1,
        "skillId": "one",
        "v": v,
    }


def game():
    x = b.Battle(b.snapshot({}, b.rules(), [[], []], 2))
    x.round = 1
    return x


def setup():
    x = game()
    a = x.spawn(0, card("甲"))
    u = x.spawn(1, card("乙", 1, 5))
    v = x.spawn(1, card("丙", 7, 10, star=5))
    return x, a, u, v


def sid(x, name):
    return next(k for k, d in x.states.items() if d["name"] == name)


def add(x, a, t, name, n=1):
    return x.give(a, t, sid(x, name), n)


def run(es, atk=3, hp=8):
    x = game()
    for e in es:
        b.validate_card(card("甲", es=[e]), b.rules())
    a = x.spawn(0, card("甲", atk, hp, es))
    x.settle()
    return x, a


def test_sync_and_legacy():
    cards = {k: card(k, 30, 1) for k in "甲乙"}
    s = b.snapshot(cards, b.rules(), [["甲"], ["乙"]], 1)
    r = b.Battle(s).play()
    assert (
        r["rounds"] == 20
        and r["hp"] == [30, 30]
        and r["winner"] == -1
        and r["survivors"] == [0, 0]
    )
    s.update(version=2)
    assert b.Battle(s).play()["hp"] == [0, 0]
    x, a, u, v = setup()
    x.spawn(0, card("丁", 10))
    x.strike()
    assert not u["alive"] and not a["alive"] and v["hp"] == 10
    assert [p["hp"] for p in x.players] == [30, 30]
    x = game()
    a = x.spawn(0, card("甲"))
    x.strike()
    assert x.players[1]["hp"] == 27


@pytest.mark.parametrize(
    "plan,idx",
    [
        ("默认攻击", 0),
        ("最晚登场", 1),
        ("最早登场", 0),
        ("攻击最高", 1),
        ("攻击最低", 0),
        ("生命最高", 1),
        ("生命最低", 0),
        ("稀有度最高", 1),
        ("稀有度最低", 0),
        ("直接攻击", 2),
        ("指定单位", 1),
        ("指定状态", 1),
        ("指定标签", 1),
    ],
)
def test_policy(plan, idx):
    x, a, u, v = setup()
    v["card"]["tags"] = ["k"]
    add(x, a, v, "中毒")
    x.resolve(
        a,
        E("攻击策略", 策略=plan, 策略标签="k", 指定单位="丙", 策略状态=sid(x, "中毒")),
        a,
    )
    assert x.opponent(a) is [u, v, x.players[1]][idx]


def test_redirect():
    x, a, u, v = setup()
    x.resolve(a, E("攻击策略", 策略="指定单位", 指定单位="不存在"), a)
    assert x.opponent(a) is u
    add(x, a, v, "守护")
    assert x.opponent(a) is v
    add(x, a, u, "嘲讽")
    assert x.opponent(a) is u
    add(x, a, u, "潜行")
    assert x.opponent(a) is v
    x.resolve(a, E("攻击策略", 策略="直接攻击", 优先级=100), a)
    assert x.opponent(a) is x.players[1]
    x, a, u, v = setup()
    x.resolve(a, E("策略光环", "己方随从", 策略="生命最高"), a)
    assert x.opponent(a) is v
    x.resolve(a, E("强制攻击", 策略="直接攻击"), a)
    assert x.players[1]["hp"] == 27
    assert x.opponent(a, {"策略": "随机随从"}) in (u, v)


def test_payment():
    x, a = run(
        [
            E("护盾", n=3),
            E("免疫伤害"),
            E("随从伤害", n=3),
            E("攻击变化", n=2, 代价="自身生命:2+玩家生命:3"),
        ]
    )
    assert (a["hp"], x.players[0]["hp"], x.attack(a), x.stat(a, "护盾")) == (
        6,
        27,
        5,
        3,
    )
    x, a = run([E("攻击变化", n=9, 代价="自身生命:2+牺牲其他:1"), E("护盾", n=4)])
    assert (a["hp"], x.attack(a), x.stat(a, "护盾")) == (8, 3, 0)
    x, a = run(
        [
            E("攻击变化", n=9, 代价="自身生命:8", 支付失败="失败分支"),
            E("护盾", n=4, 依赖="支付失败"),
        ]
    )
    assert (a["hp"], x.attack(a), x.stat(a, "护盾")) == (8, 3, 4)
    x, a = run([E("玩家伤害", "敌方玩家", 2, 代价="自身生命:8", 致死="是")])
    assert not a["alive"] and x.players[1]["hp"] == 28
    x, a = run([E("攻击变化", 代价="自身生命:10", 支付失败="部分支付", 公式="支付量")])
    assert a["hp"] == 1 and x.attack(a) == 10
    x, a, _u, _v = setup()
    s = x.spawn(0, card("祭品", 5))
    x.resolve(a, E("护盾", 公式="祭品攻击", 代价="自身生命:1+牺牲其他:1"), a)
    assert not s["alive"] and x.stat(a, "护盾") == 5 and a["hp"] == 7
    x.resolve(a, E("玩家伤害", "敌方玩家", 1, 代价="护盾:5+攻击力:1+生命上限:2"), a)
    assert a["max"] == 6 and a["hp"] == 6 and x.attack(a) == 2 and not x.stat(a, "护盾")


def test_status_pay():
    x, a, _u, _v = setup()
    key = sid(x, "中毒")
    add(x, a, a, "中毒", 3)
    x.resolve(a, E("攻击变化", n=6, 代价="状态层数:4", 计数状态=key), a)
    assert x.layers(a) == 3 and x.attack(a) == 3
    x.resolve(a, E("攻击变化", 代价="状态层数:全部", 计数状态=key, 公式="支付量"), a)
    assert x.layers(a) == 0 and x.attack(a) == 6


def test_shared():
    x, a, u, v = setup()
    a["card"]["effects"] = [
        dict(E("随从伤害", "敌方随从", 2, 技能概率=100), order="随机"),
        E("施加状态", "敌方随从", 2, 状态=sid(x, "中毒"), 依赖="实伤", 共享目标="前项"),
        E("护盾", 公式="前项伤害", 引用项=1),
    ]
    x.emit("登场时", a)
    x.settle()
    assert x.stat(a, "护盾") == 2
    assert (u["hp"], x.layers(u), v["hp"], x.layers(v)) in [(3, 2, 10, 0), (5, 0, 8, 2)]
    x, a = run([E("随从伤害", n=2, 技能概率=0), E("攻击变化", n=2)])
    assert a["hp"] == 8 and x.attack(a) == 3
    x, a = run(
        [
            E("免疫伤害"),
            E("随从伤害", n=2),
            E("护盾", n=3, 依赖="被免疫"),
            dict(E("攻击变化", n=3, 依赖="成功"), skillId="two"),
        ]
    )
    assert x.stat(a, "护盾") == 3 and x.attack(a) == 3
    x, a = run(
        [
            dict(E("反制", "敌方玩家"), counter="随从伤害"),
            E("随从伤害", n=2),
            E("护盾", n=2, 依赖="被反制"),
        ]
    )
    assert x.stat(a, "护盾") == 2 and a["hp"] == 8
    x, a = run(
        [
            E("牺牲", "其他己方随从"),
            E("攻击变化", n=3, 依赖="牺牲"),
            E("护盾", n=1, 依赖="失败"),
        ]
    )
    assert x.stat(a, "护盾") == 1 and x.attack(a) == 3


def test_dynamic():
    x, a = run(
        [
            E("随从伤害", n=3),
            E("治疗", n=1),
            E("护盾", 公式="前项治疗乘2"),
            E("攻击变化", 公式="自身已损生命", 计算="持续"),
        ]
    )
    assert x.stat(a, "护盾") == 2 and x.attack(a) == 5
    x.heal(a, a, 2)
    assert x.attack(a) == 3
    x.resolve(
        a,
        E(
            "护盾",
            公式="自身攻击乘200%加己方随从数",
            条件="自身生命>=8且己方随从数==1或非回合==1",
        ),
        a,
    )
    assert x.stat(a, "护盾") == 9
    for bad in ["__import__('os')", "1+1", "1乘" * 20 + "2"]:
        with pytest.raises(Rule):
            v2.formula(bad)


def test_limits_delay():
    es = [dict(E("护盾", n=1, w="友方登场", 每回合上限=2), limit=0)]
    x, a = run(es)
    for i in range(4):
        x.spawn(0, card(str(i)))
    x.settle()
    assert x.stat(a, "护盾") == 2
    x.round = 2
    x.spawn(0, card("新"))
    x.settle()
    assert x.stat(a, "护盾") == 3
    a = card("A", es=[dict(E("禁攻", d="指定回合数", 延迟="回合开始", 等待=2), span=2)])
    r = b.Battle(b.snapshot({"A": a}, b.rules(), [["A"], []], 10)).play()
    assert r["rounds"] == 12


def test_immune():
    x, a, u, _v = setup()
    for _ in range(2):
        x.resolve(a, E("免疫伤害", d="指定次数"), a)
    assert [x.hurt(u, a, 1) for _ in range(3)] == [0, 0, 1]
    add(x, a, a, "神盾", 2)
    assert [x.hurt(u, a, 1) for _ in range(3)] == [0, 0, 1]


def test_states():
    x, a, u, v = setup()
    k = sid(x, "中毒")
    r = sid(x, "再生")
    x.states[k]["cap"] = 4
    add(x, a, u, "中毒", 3)
    add(x, a, u, "中毒", 3)
    assert x.layers(u) == 4

    def act(op, who="敌方随从", n=0, **v):
        x.resolve(a, dict(E(op, who, n, 状态=k, **v), order="最早"), a)

    act("状态扩散")
    assert x.layers(v) == 4
    act("状态复制")
    assert x.layers(a) == 4
    act("状态转换", "自身", 转为=r)
    assert x.layers(a, r) == 4 and x.layers(a, k) == 0
    act("状态转移", n=2)
    assert x.layers(a, k) == 2 and x.layers(u, k) == 2
    x.resolve(a, E("净化"), a)
    assert x.layers(a, k) == 0 and x.layers(a, r) == 4
    x.resolve(a, E("驱散", 类别="正面"), a)
    assert x.layers(a) == 0
    act("状态引爆", n=2)
    assert u["hp"] == 1 and x.layers(u) == 0
    act("状态免疫", "自身")
    assert add(x, a, a, "中毒") == 0
    act("状态夺取")
    assert x.layers(u) == 0
    x.resolve(a, E("驱散"), a)
    act("施加状态", n=1)
    act("状态增加", n=2)
    act("状态计数")
    assert x.records[-1]["values"]["数值"] == 3
    act("状态检测")
    assert x.records[-1]["ok"]
    act("状态消耗", n=1)
    assert x.layers(u) == 2
    act("状态延长", n=2)
    assert x.status(u)[0]["end"] == 5
    act("状态缩短", n=1)
    assert x.status(u)[0]["end"] == 4
    act("状态刷新")
    assert x.status(u)[0]["end"] == 3
    act("移除状态")
    assert not x.status(u)


def test_custom():
    x, a, _u, v = setup()
    x.states["custom"] = dict(
        v2.status("自定义", turns=2, tick=("回合结束", "伤害", 1), decay="回合结束"),
        id="custom",
    )
    x.give(a, v, "custom", 3)
    a["card"]["effects"] = [
        E("护盾", n=2, w="随从受伤", 事件方="敌方", 事件状态="custom")
    ]
    x.active_events.add("随从受伤")
    x.end_turn()
    assert v["hp"] == 7 and x.layers(v) == 2 and x.stat(a, "护盾") == 2
    x.round = 2
    x.end_turn()
    assert v["hp"] == 5 and x.layers(v) == 0


def test_replay():
    r = b.rules()
    v2.validate(r)
    for key in r["statuses"]:
        a = card("A", es=[E("施加状态", n=2, 状态=key)])
        s = b.snapshot({"A": a, "B": card("B")}, r, [["A"], ["B"]], 11)
        result = b.Battle(s).play()
        assert (
            json.loads(json.dumps(result)) == b.Battle(json.loads(json.dumps(s))).play()
        )


def test_status_phases():
    x, a, u, v = setup()
    add(x, a, u, "流血", 2)
    add(x, a, v, "冻结")
    a["atk"] = 0
    x.strike()
    assert u["hp"] == 3 and a["hp"] == 7
    x.end_turn()
    assert not x.stat(v, "禁攻")
    add(x, a, a, "易伤", 2)
    assert x.hurt(u, a, 1) == 3
    add(x, a, a, "禁疗")
    assert not x.heal(a, a, 2)
    add(x, a, a, "不屈")
    x.hurt(v, a, 20)
    assert a["hp"] == 1
    x.hurt(v, a, 2)
    x.settle()
    assert not a["alive"]


def test_delayed_expiry_cost():
    x, a, u, v = setup()
    u["atk"] = v["atk"] = 0
    k = sid(x, "流血")
    a["card"]["effects"] = [
        E("护盾", n=1, 延迟="状态到期", 事件状态=k),
        E("护盾", n=2, 延迟="攻击后", 等待=2),
    ]
    x.emit("登场时", a)
    x.settle()
    add(x, u, a, "流血")
    x.strike()
    x.end_turn()
    assert x.stat(a, "护盾") == 0
    x.round = 2
    x.strike()
    x.end_turn()
    assert x.stat(a, "护盾") == 3


def test_attribute_conditions_and_control():
    x, a = run(
        [
            E(
                "护盾",
                n=2,
                w="生命条件",
                生命对象="自身",
                生命属性="已损生命",
                比较=">=",
                生命阈值=2,
            ),
            E("随从伤害", n=2),
        ]
    )
    assert x.stat(a, "护盾") == 2
    x, a = run([E("护盾", n=4, 延迟="回合开始", 控制变化="取消")])
    a["side"] = 1
    x.round = 2
    x.emit("回合开始")
    x.settle()
    assert x.stat(a, "护盾") == 0


def test_pay_before_attack():
    x, a = run([E("攻击变化", n=2, w="攻击前", 代价="自身生命:10")])
    x.emit("攻击前")
    x.settle()
    x.strike()
    assert x.players[1]["hp"] == 27 and a["hp"] == 8
    x, a = run(
        [E("攻击变化", n=2, w="攻击前", 代价="自身生命:10", 支付失败="取消攻击")]
    )
    x.emit("攻击前")
    x.settle()
    x.strike()
    assert x.players[1]["hp"] == 30


def test_legacy_self_damage_and_shield():
    x, a = run(
        [
            E("护盾", n=3),
            E("随从伤害", n=2),
            E("攻击变化", n=3),
            E("随从伤害", n=1),
            E("护盾", n=4, 依赖="实伤"),
        ]
    )
    assert x.stat(a, "护盾") == 0 and x.attack(a) == 6 and a["hp"] == 8


def test_new_triggers():
    x, a = run(
        [
            E("攻击变化", n=2, w="支付成功"),
            E("护盾", n=2, 代价="自身生命:1"),
            E("攻击变化", n=3, w="随从受伤"),
        ]
    )
    assert x.attack(a) == 5
    x, a, u, v = setup()
    a["card"]["effects"] = [
        E(
            "施加状态",
            "敌方随从",
            1,
            w="普攻命中",
            共享目标="攻击对象",
            状态=sid(x, "中毒"),
        )
    ]
    x.active_events.add("普攻命中")
    x.strike()
    assert x.layers(u) == 1 and x.layers(v) == 0


def test_infinite_status_loop_protection():
    x, a, u, _v = setup()
    k = sid(x, "中毒")
    d = x.states[k]
    d.update(
        stack="独立",
        hooks=[{"when": "获得", "op": "施加状态", "to": "持有者", "state": k, "n": 1}],
    )
    x.r["steps"] = 25
    with pytest.raises(Rule, match="中毒"):
        x.give(a, u, k, 1)
        x.settle()


def test_targeting_reaction_timing():
    x, a, u, _v = setup()
    a["card"]["effects"] = [E("攻击变化", n=2, w="目标确定")]
    x.active_events.add("目标确定")
    x.strike()
    assert not u["alive"] and not a["alive"]


def test_attack_overlap_priority_and_pierce():
    x, a, u, v = setup()
    a["atk"] = 8
    add(x, a, a, "穿透")
    x.strike()
    assert not u["alive"] and x.players[1]["hp"] == 27 and v["hp"] == 10
    x, a, _u, v = setup()
    x.resolve(a, E("攻击策略", 策略="直接攻击", 优先级=100), a)
    x.resolve(a, E("攻击策略", 策略="生命最高", 优先级=50), a)
    assert x.opponent(a) is x.players[1]


def test_issue_payment_atomicity():
    for cost in ["自身生命:4+生命上限:5", "生命上限:5+自身生命:4"]:
        x, a = run([E("护盾", n=3, 代价=cost)])
        assert a["hp"] == 3 and x.stat(a, "护盾") == 3


def test_referenced_status():
    cfg = b.rules()
    k = next(iter(cfg["statuses"]))
    a = card("A", es=[E("施加状态", n=1, 状态=k)])
    cfg["statuses"][k]["name"] = "改名"
    b.validate_card(a, cfg)
    del cfg["statuses"][k]
    with pytest.raises(Rule):
        b.validate_card(a, cfg)
