"""第二届人机。按本方战术、支援体系和本席可见局面修正行动优先级。"""
from typing import NamedTuple

from . import manual_tactics_banner as banner, manual_tactics_night as night, manual_tactics_tower as tower
from .manual_bot import Piece, View, RANGED, CHARGE, BURN, SELF, REPEAT, hit

SCHOOLS = {1:tower, 2:banner, 3:tower, 4:night, 5:night, 6:banner}
ANSWERS = ('廷杖','异常诊疗','奥术飞弹','冰霜法师','魔药爆炸')
DEATH = ('禁区爆破手','炼金导师','街区守卫','羽林卫','苦修者','遗物回收者','临时征召兵','史官')
BUFFS = ('圣旨','军令','金銮殿','反转仪式-血色祭典','神圣仪式-黄金圣杯','接续攻势')
ENGINES = ('中型坦克连','御史大夫','学院院长','魔药师','亡灵法师','教皇-歌伊',
           '红圣女-歌伊','断后者','自行突击炮','圣殿骑士团长','航路引导员','协同作战官')


def opening(v, p):
    school = SCHOOLS[p['series']]
    cheap = any(c.cost<=2 and c.type not in ('事件','反制') for c in v.hand)
    held, swap = set(), []
    for c in v.hand:
        n = c.name
        choice = school.keep(v,p,c,cheap)
        if choice is None:
            unit = c.type not in ('事件','反制')
            choice = ((unit and c.cost<=2 and c.atk) or
                      (n in ANSWERS and (cheap or not v.first)) or
                      (cheap and c.cost==3 and (n in p['keep'] or n in CHARGE or c.type in RANGED)))
        if n in held or not choice:
            swap.append(c.i)
        else:
            held.add(n)
    return dict(op='mulligan',ids=swap)


class Tactics(NamedTuple):
    v: View
    p: dict
    own: Piece
    foe: Piece
    friends: list
    enemies: list
    ready: list
    face: list
    free: int
    life: int
    target: int
    danger: int
    urgent: bool
    lethal: bool
    pope: bool

    def protection(self, default):
        if self.life <= self.danger+4:
            return 10
        if self.life > self.danger+10 and any(c.name in ENGINES for c in self.v.rear):
            return 2.5
        return default

    def adjust(self,c,t,op):
        v, n = self.v, c.name
        wing, route = self.p['wing'], self.p['route']
        score = SCHOOLS[self.p['series']].adjust(self,c,t,op)
        if score <= -90:
            return score
        if op=='attack':
            if t==self.foe:
                if self.lethal:
                    return 35
                if self.target <= sum(x.atk for x in self.face)+3:
                    score += 12
                if wing in ('burn','rush','burst') and not self.urgent:
                    score += 3
                if any(x.name in BUFFS and v.options.get(x.i) for x in v.hand) and len(self.ready)>=2:
                    score -= 4
                return score
            if t.immune:
                return -100
            kills = hit(t,c.atk)>=t.hp
            loses = c.type!='狙击' and hit(c,t.atk)>=c.hp
            if kills and not loses:
                score += 4
            if kills and (t.name in ENGINES or t.type in RANGED) and not t.silent:
                score += 5
            if loses and n in DEATH and not c.silent and wing=='soul':
                score += 5
            if loses and not kills and n not in DEATH and not self.urgent:
                score -= 5
            if c in self.face and self.lethal:
                score -= 45
            if c.type=='狙击' and wing=='volley' and kills:
                score += 4
            return score
        if op=='move':
            if n=='废墟掠夺者' and len(self.friends)==1:
                return score+8
            if c.guard and len(self.v.rear)>1 and self.urgent:
                score -= 5
            if n in ENGINES and self.free and c.type!='突击':
                score -= 3
            if self.free<=1 and c.type=='常规' and not c.guard and (wing in ('swarm','soul') or route=='swarm'):
                score += 5
            return score

        if n.startswith('反转仪式') and self.pope:
            if SELF.get(n,0)+BURN.get(n,0)>=self.target:
                return 120
            score += 4
        if n=='白金大教堂' and self.target<=1:
            return 120
        if n in BURN and not self.lethal and self.target>10 and self.free and v.turn<=4:
            score -= 6
        if n=='血色补给':
            if v.left<=2 or len(v.hand)>=9 or self.life<=self.danger+3:
                return -100
            score += 4 if wing=='blood' or len(v.hand)<3 else -2
        if n in REPEAT and t:
            if t not in self.ready and not t.attacks:
                return -100
            score += 5 if wing=='burst' or t.atk>=4 else 0
        if n in BUFFS:
            if len(self.ready)>=2:
                score += 5 + 2*(wing in ('swarm','banner'))
            elif n in ('圣旨','神圣仪式-黄金圣杯') and len(self.friends)<2:
                score -= 8
        if n in ANSWERS and t and t in self.enemies:
            if not hit(t,2 if n=='异常诊疗' else 3):
                return -100
            score += 3 if t.type in RANGED or t.guard else 0
        if n=='战地大修' and wing=='armor':
            score += sum(min(3,x.maximum-x.hp) for x in self.friends if '装甲' in x.tags)
        if n=='神圣仪式-殉道之誓' and not self.free and not self.urgent:
            return -100
        if op=='arm' and not self.urgent and v.turn<4 and self.free:
            score -= 5
        if op=='deploy':
            if self.free==1 and n=='召唤师':
                score -= 5
            if c.type in RANGED and wing in ('siege','volley'):
                score += 2
            if wing=='bastion' and c.guard and self.life<=self.danger+5:
                score += 5
            if c.cost==1 and v.turn==1:
                score += 5
            if n in ('中型坦克连','皇太女','魔法师','圣殿骑士团长','御史大夫') and not self.urgent:
                score += 4
            if n in ('禁区爆破手','街区守卫','炼金导师') and wing=='soul':
                score += 2
            if n in ('传令官','遗物回收者','星象导师','魔法信使','户部尚书') and v.left<=2:
                score -= 15
            if self.free>=2 and n not in CHARGE and c.cost>=4 and not c.guard and self.urgent:
                score -= 3
        return score
