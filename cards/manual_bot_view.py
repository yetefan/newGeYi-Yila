"""人机席位适配。所有引擎引用、实例编号和请求版本停在这里。"""
from .manual_bot import Piece, View, choose


def visible(game, seat):
    # snapshot_for(seat) 的只读子集，不构造历史卡面、计时及己方私有版本。
    # 本步临时编号只按手牌/可见行的位置排列。选择器永远拿不到实例 ID。
    p, foe = game.sides[seat], game.sides[1-seat]
    raw = p.hand + foe.rear + game.front + p.rear
    ids = {card.id:i for i,card in enumerate(raw)}
    slots = []
    for i,c in enumerate(raw):
        b = c.bonuses
        slots.append(Piece(i,c.name,c.owner==seat,c.type,c.cost or 0,c.atk or 0,c.hp or 0,
            c.shield,c.reduce+b.get('减伤',0),c.guard,c.fresh,c.attacks,tuple(c.tags),c.silent,
            bool(c.immune or b.get('免疫') or b.get('免疫伤害') or b.get('免疫伤害次数')),bool(b.get('禁攻')),
            b.get('易伤',0),bool(c.indestructible or b.get('免疫消灭')),c.maximum or 0,
            c.skill['cost'] if c.skill else 0,bool(b.get('登场行动'))))
    opts={}
    if game.phase=='play' and game.active==seat:
        for cid, actions in game.options().items():
            opts[ids[cid]]={k:tuple(ids[x] for x in v) if k in ('attack','targets') else v
                            for k,v in actions.items() if k!='refund'}
    h=len(p.hand)
    e=h+len(foe.rear)
    f=e+len(game.front)
    return View(game.phase,seat==game.first,game.turn,p.mana,len(p.deck),len(foe.deck),
                len(foe.hand),tuple(c.name for c in foe.discard),tuple(slots[:h]),tuple(slots[h:e]),
                tuple(slots[e:f]),tuple(slots[f:]),opts),tuple(c.id for c in raw)


def command(game, seat, profile):
    view, keys = visible(game,seat)
    action=choose(view,profile)
    for k in ('source','target'):
        if k in action:
            action[k]=keys[action[k]]
    if 'ids' in action:
        action['ids']=[keys[i] for i in action['ids']]
    return action
