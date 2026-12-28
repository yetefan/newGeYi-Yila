"""高难人机共用决策。纯值输入，不接收牌库、房间、引擎对象、回调或随机源。"""
from typing import NamedTuple


class Piece(NamedTuple):
    i:int
    name:str
    mine:bool
    type:str
    cost:int
    atk:int
    hp:int
    shield:int
    resist:int
    guard:bool
    fresh:bool
    attacks:int
    tags:tuple
    silent:bool
    immune:bool
    frozen:bool
    weak:int
    protected:bool
    maximum:int
    skill:int
    haste:bool


class View(NamedTuple):
    phase:str
    first:bool
    turn:int
    mana:int
    left:int
    other_left:int
    other_hand:int
    shown:tuple
    hand:tuple
    enemy:tuple
    front:tuple
    rear:tuple
    options:dict


RANGED=('狙击','远程')
CHARGE=('摩托化步兵','轻型坦克排','突击工兵','轻型装甲侦察车','坦克集群指挥官')
BURN={'神圣仪式-净罪圣火':3,'神圣仪式-慈悲圣言':2,'反转仪式-倒悬烛火':2}
REPEAT=('绝境突围','过载指令','绝境反攻')
BOOST={'军令':1,'圣旨':1,'金銮殿':1,'接续攻势':1,'反转仪式-血色祭典':2,
       '神圣仪式-黄金圣杯':1,'黎明的誓约':1,'雷霆突袭':2}
SELF={'反转仪式-倒悬烛火':1,'反转仪式-血色祭典':3,'血色补给':3,'过载指令':2,
      '反转仪式-逆位圣泉':2,'反转仪式-荆棘圣冠':2,'反转仪式-亵渎圣典':2,
      '反转仪式-终末钟鸣':5,'失落医师':1,'绝望传播者':1,'地下祭祀厅':1}
LIFE={'世界归零':5,'终末执行者':4,'毁灭宣告':3}
ENGINE=('摩托化步兵','帝国装甲工厂','协同作战官','红圣女-歌伊','教皇-歌伊','中型坦克连',
        '元首·盛世幻梦','圣殿骑士团长','学院院长','魔药师','弹药补给车','御史大夫','装甲作战参谋')


def hit(c, atk):
    return 0 if c.immune else max(0,atk+c.weak-c.resist-c.shield)


def worth(c):
    return (c.atk*1.35+min(c.hp+c.shield,7)*.55+1.6*c.guard+
            (2.1 if c.type in RANGED else 0)+2.5*(not c.silent and c.name in ENGINE))


def place(row, card, protect):
    # 只比较合法插槽。兼顾守护覆盖、光环和已有邻接被打断的代价。
    best=(-10000,0)
    for j in range(len(row)+1):
        after=row[:j]+(card,)+row[j:]
        val=0
        for a,b in zip(after,after[1:]):
            if a.guard != b.guard:
                target=b if a.guard else a
                val+=protect if target.type=='场地' else 1+target.atk*.4+(target.type in RANGED)
            if a.name=='机械化前线' and '闪电战' in b.tags or b.name=='机械化前线' and '闪电战' in a.tags:
                val+=5
            if a.name=='航路引导员' and '守望者' in b.tags or b.name=='航路引导员' and '守望者' in a.tags:
                val+=3
        if val>best[0]:
            best=(val,j)
    return best[1]


def mulligan(v,p):
    cheap=any(c.cost<=2 and c.type not in ('反制','事件') for c in v.hand)
    found=set()
    swap=[]
    for c in v.hand:
        key=c.name in p['keep']
        unit=c.type not in ('事件','反制')
        ok=(c.name in CHARGE[:2] or
            (c.cost<=2 and unit and c.atk>0) or
            (key and c.cost<=3+(cheap and not v.first)) or
            (cheap and unit and c.cost==3 and (c.type in RANGED or c.name in CHARGE or c.guard)) or
            (not v.first and c.name in ('异常诊疗','廷杖','奥术飞弹','灾厄投放') and cheap))
        if not ok or (c.name in found and c.name not in CHARGE[:2]):
            swap.append(c.i)
        found.add(c.name)
    return dict(op='mulligan',ids=swap)


def choose(v,p):
    # 只有第二届含路线字段，首届及旧预设沿用原先的换牌、出价和站位。
    expanded=p.get('route')
    if expanded:
        from .manual_tactics import Tactics, opening
        if v.phase=='mulligan':
            return opening(v,p)
    if v.phase=='mulligan':
        return mulligan(v,p)
    options=v.options
    own=next(c for c in v.rear if c.type=='场地')
    foe=next(c for c in v.enemy if c.type=='场地')
    friends=[c for c in v.rear+v.front if c.mine and c.type!='场地']
    enemies=[c for c in v.enemy+v.front if not c.mine and c.type!='场地']
    by={c.i:c for c in v.hand+v.enemy+v.front+v.rear}
    bad=p['banned']
    def can(c):
        return c.name not in bad and not c.frozen and (not c.fresh or c.haste)
    ready=[c for c in friends if can(c) and options.get(c.i,{}).get('attack')]
    face=[c for c in ready if foe.i in options[c.i]['attack']]
    life=own.hp+own.shield
    target=foe.hp+foe.shield
    danger=sum(c.atk for c in enemies if not c.frozen and (c in v.front or c.type in RANGED or c.type=='突击'))
    danger+=min(6,v.other_hand*2)
    urgent=life<=danger
    press,trade,shield,draw,combo,hold=p['weights']
    protect=7 if urgent else shield
    damage=sum(hit(foe,c.atk) for c in face)
    # 按费用背包预估本回合已知直伤，不使用未知牌或假设随机目标。
    dp=[0]*(v.mana+1)
    finisher={}
    for c in v.hand:
        if c.i not in options or c.name in bad:
            continue
        n=c.name
        burn=BURN.get(n,0)
        if n=='灾厄逆流':
            burn=max(1,min(5,(32-own.hp)//4))
        if n=='轻型坦克排' and options[c.i].get('deploy'):
            burn=4
        if n=='世界归零' and own.hp>5:
            burn=2*(len(friends)+len(enemies))
        if burn and life>SELF.get(n,0) and options[c.i]:
            finisher[c.i]=burn
            for m in range(v.mana,c.cost-1,-1):
                dp[m]=max(dp[m],dp[m-c.cost]+burn)
    lethal=damage+dp[-1]>=target
    race=press+(2.6 if lethal else 1 if target<=damage+6 else 0)
    if urgent and not lethal:
        race*=.52
    used=any(c.attacks for c in friends)
    high=max((c.atk for c in enemies),default=0)
    healthiest=max(enemies,key=lambda c:c.hp,default=None)
    nfoes=len(enemies)
    hand=len(v.hand)
    free=5-len(v.rear)
    armor=[c for c in friends if '装甲' in c.tags]
    flash=[c for c in friends if '闪电战' in c.tags and not c.attacks]
    mobile=any(c.name=='摩托化步兵' and not c.silent for c in friends)
    pope=any(c.name=='教皇-歌伊' and not c.silent for c in friends)
    cover=any(c.guard and abs(v.rear.index(c)-v.rear.index(own))==1 for c in v.rear)
    # 费用曲线，避免剩下一点无法利用的费用而放弃可组合的两张牌。
    spend=[c for c in v.hand if options.get(c.i) and c.name not in bad]
    if expanded:
        tactics=Tactics(v,p,own,foe,friends,enemies,ready,face,free,life,target,danger,urgent,lethal,pope)
        protect=tactics.protection(protect)
    best=0
    answer=dict(op='end')
    def offer(s,op,c,t=None,row=None,front=False):
        nonlocal best,answer
        if expanded:
            s+=tactics.adjust(c,t,op)
        if s<=best:
            return
        best=s
        answer=dict(op=op,source=c.i)
        if t is not None:
            answer['target']=t.i
        if row is not None:
            answer['index']=place(row,c,protect)
        if front:
            answer['front']=True

    for c in friends:
        acts=options.get(c.i)
        if not acts or c.name in bad:
            continue
        for i in acts.get('attack',()):
            t=by[i]
            if t.mine:
                continue
            dealt=hit(t,c.atk)
            if t==foe:
                if dealt>=t.hp:
                    return dict(op='attack',source=c.i,target=i)
                # 先让低价值攻击检查可能的反制，再提交主攻。
                val=(25 if lethal else 3.5)+race*c.atk
                if len(face)>1 and v.other_hand and v.turn>=3 and not used:
                    val+=max(0,6-c.atk)*1.3
                offer(val,'attack',c,t)
                continue
            back=0 if c.type=='狙击' else hit(c,t.atk)
            dead=back>=c.hp
            kills=dealt>=t.hp
            val=(min(t.hp,dealt)*1.3+min(c.atk,t.shield)*.6+
                (worth(t)*.95+2 if kills else .4)*trade-
                (worth(c)*.72 if dead else back*.75))
            if t.guard or t in v.front:
                val+=2+2*kills
            if urgent:
                val+=t.atk*(2.5 if kills else .5)
            if dead and c.name in ('临时征召兵','羽林卫','遗物回收者','禁区爆破手','炼金导师','史官'):
                val+=3.8
            if c.name=='魔法剑士':
                val+=3
            if t.immune and not t.shield:
                val=-2
            offer(val,'attack',c,t)
        if acts.get('move'):
            val=3+c.atk+int(free==0)*5
            if c.type in RANGED:
                val=-1 if free else 1.3
            if c.type=='突击':
                val+=5 if not acts.get('attack') else -7
            if c.guard and cover:
                val-=protect+(8 if urgent else 1)
            if c.name in ('装甲抢修车','魔药师','御医','协同作战官','弹药补给车','装甲作战参谋') and free:
                val-=5
            if c.type=='常规' and v.front and not c.guard and c.atk<=1:
                val-=2
            if foe.i in acts.get('attack',()):
                val=-1
            offer(val,'move',c,row=v.front)

    for c in spend+[own]:
        acts=options.get(c.i)
        if not acts or c.name in bad:
            continue
        n=c.name
        cost=c.skill if c is own else c.cost
        if own.hp<=LIFE.get(n,0):
            continue
        selfhit=0 if pope and n.startswith('反转仪式') else SELF.get(n,0)
        if selfhit>=life:
            continue
        bonus=(1.25 if n in p['core'] else 0)+(1 if n in p['keep'] and v.turn<=3 else 0)
        if cost<v.mana and any(x!=c and x.cost==v.mana-cost for x in spend):
            bonus+=1.2
        if selfhit and (urgent or life-selfhit<=5):
            bonus-=6
        if acts.get('deploy') or acts.get('frontDeploy'):
            val=3+c.atk*1.18+min(5,c.hp)*.68+bonus
            if c.guard:
                val+=3 if not cover else .6
                if urgent:
                    val+=7
            if c.type in RANGED:
                val+=2.8
            if n in CHARGE:
                val+=6+c.atk*.5
            if mobile and '闪电战' in c.tags:
                val+=3+c.atk
            if n=='摩托化步兵':
                val+=4
            if n=='轻型坦克排' and lethal:
                val+=35
            if n in ('雷霆法师','脉冲炮手','俯冲轰炸机','烈焰法师','刑部尚书','帝王伊菈','电子战指挥官','灾厄收容官','御史大夫','咒术导师','御前密探','冰霜法师','突击工兵'):
                val+=min(7,high*1.45) if enemies else -1.6
            if n in ('御医','魔药师','收容技术员','御厨','禁军统领','街区防空炮组'):
                val+=6 if urgent else 1
            if n=='终末执行者':
                val+=healthiest.atk*2 if healthiest and own.hp>4 else -8
            if n in ('翰林学士','街区老兵','符文学者','临时工兵','宫女'):
                val+=2 if friends else -2
            if n in ('传令官','钦天监监正','圣堂执事','星象导师','户部尚书','太傅'):
                val+=draw*(2 if hand<6 and v.left>2 else -1)
            if n=='召唤师':
                val+=2*min(2,free-1)
            if n=='教皇-歌伊' and any(x.name.startswith('反转仪式') for x in v.hand):
                val+=5
            if own.name in ('废弃军械库','无人之城') and len(friends)==1 and not urgent and n not in CHARGE:
                val-=4
            if acts.get('deploy'):
                offer(val,'deploy',c,row=v.rear)
            if acts.get('frontDeploy'):
                offer(val+1,'deploy',c,row=v.front,front=True)
            continue
        if acts.get('arm'):
            # 只依据公开威胁、手牌张数和公开弃牌，预付后不循环撤销。
            score=hold+bonus
            if n in ('全城固守','神圣仪式-神圣裁决'):
                score+=min(12,high*(2.5 if urgent else 1.1)) if enemies else -2
            elif n=='紧急封锁':
                score+=4 if not v.front and any(t.type not in RANGED for t in enemies) else -2
            elif n=='魔法反制':
                score+=min(4,v.other_hand)-min(2,v.shown.count('魔力泉涌'))
            else:
                score+=1 if v.other_hand and v.turn>=3 else -2
            offer(score,'arm',c)
            continue
        op='skill' if c==own else 'play'
        if not acts.get(op):
            continue
        for ti in acts.get('targets') or (None,):
            t=by[ti] if ti is not None else None
            val=1.
            burn=finisher.get(c.i,0)
            if n=='世界归零':
                val=(burn if burn>=target else burn*.65)+sum(map(worth,enemies))*.6-sum(map(worth,friends))*.6
                if face and not lethal:
                    val-=12
            elif n=='摧毁':
                val=high
            elif burn:
                val=burn*race+(4 if n.endswith('慈悲圣言') and urgent else 0)
            elif n in REPEAT:
                if t not in friends or not can(t) or t.atk<=0:
                    continue
                reachable=t in face or (t.attacks and (t in v.front or t.type in RANGED or t.name in CHARGE[:2]))
                if not reachable and t not in ready and not t.attacks:
                    continue
                val=t.atk*(race+1.65 if reachable else 1.5)+combo
                if n=='绝境反攻':
                    val+=len(ready)+2
                if n=='绝境突围' and not reachable:
                    val+=4
                if reachable and damage+t.atk>=target:
                    val+=38
            elif n in BOOST:
                attackers=ready if n!='雷霆突袭' else flash
                if not friends or not attackers and n in ('军令','反转仪式-血色祭典','雷霆突袭'):
                    continue
                val=BOOST[n]*(len(attackers)*3.3+len(face)*race)+combo
                if n=='雷霆突袭':
                    val+=4*min(3,len(flash))
                if n=='接续攻势':
                    val+=draw*3 if v.left and hand<9 else 0
                if n=='金銮殿':
                    val+=nfoes*2.7
                if n=='黎明的誓约':
                    val+=nfoes*(3 if urgent else 1)
                if n not in ('军令','雷霆突袭','反转仪式-血色祭典','接续攻势'):
                    val+=len(friends)*1.4
                if not lethal and not used and free and any(x.name in CHARGE and x.cost+cost<=v.mana for x in spend):
                    val*=.48
            elif n in ('禁书塔','奥术飞弹','廷杖','异常诊疗','空地协同'):
                dmg=2 if n in ('禁书塔','异常诊疗') else 3
                val=min(dmg,t.hp)*1.6+(worth(t)*trade if hit(t,dmg)>=t.hp else t.atk*.4)
                if n=='空地协同':
                    val+=sum(5 for u in ready if '装甲' in u.tags)
            elif n in ('湮灭术','诏狱','定向释放','弹劾'):
                if n=='湮灭术' and t.protected:
                    continue
                val=worth(t)*trade+(4 if t.guard else 0)
                if n!='湮灭术':
                    val=t.atk*(2.3 if urgent else 1.55)*(not t.frozen)+(4 if n=='定向释放' else 0)
            elif n in ('毁灭宣告','抄家','异端审判'):
                val=(high*2+2 if nfoes else -4)+(nfoes if n=='异端审判' else 0)
            elif n in ('学院决斗场','魔药爆炸','元素风暴','饱和炮击','文明的葬礼'):
                dmg={'学院决斗场':1,'魔药爆炸':2,'饱和炮击':3,'文明的葬礼':max(1,min(5,(32-own.hp)//5))}.get(n,2)
                def sweep(u):
                    return (worth(u)+2 if hit(u,dmg)>=u.hp else min(u.hp+u.shield,dmg)*1.2)
                val=sum(map(sweep,enemies))
                if n in ('学院决斗场','魔药爆炸'):
                    val-=sum(map(sweep,friends))
                if n=='饱和炮击':
                    val+=len(armor)*1.6
                if n=='文明的葬礼' and own.hp<=15:
                    val+=3*race
                if val<=0:
                    continue
            elif n in ('进击的帝王','反转仪式-终末钟鸣'):
                val=sum(worth(u) for u in enemies if not u.protected)
                if n=='进击的帝王':
                    val-=sum(worth(u) for u in friends if not u.protected)
                if val<5 and not (expanded and pope and n=='反转仪式-终末钟鸣' and target<=5):
                    continue
            elif n in ('灾厄投放','反转仪式-荆棘圣冠','反转仪式-亵渎圣典'):
                val=nfoes*(4 if n.endswith('圣典') else 3.3)
                if not enemies:
                    continue
            elif n in ('钢铁防线','独行之路','帝国装甲工厂','神圣仪式-天之爱怜'):
                val=worth(t)*.7+min(t.maximum-t.hp,2)+(2 if t.guard else 0)-t.shield*.6
                if n=='独行之路':
                    if len(friends)!=1:
                        continue
                    val+=6+4*(t in ready)
            elif n=='战地大修':
                val=sum(2+min(4,u.maximum-u.hp) for u in armor)
                if not armor:
                    continue
            elif n in ('血色补给','学院图书馆','御书房','灾厄数据回收','魔力泉涌','虎符','紧急征召令','圣廷大典'):
                count=2 if n in ('血色补给','灾厄数据回收','紧急征召令') else 1
                if hand>=10 or (v.left<count and n not in ('紧急征召令','圣廷大典')):
                    continue
                val=draw*(max(1,8-hand)+count)
                if n in ('魔力泉涌','虎符'):
                    val+=4
            elif n in ('俸禄','圣城赈济','神圣仪式-大地母亲','神圣仪式-圣泉洗礼','文明重启','白金大教堂'):
                val=(10 if urgent else 2)+(3 if n=='白金大教堂' else 0)
            elif n in ('晨曦修道院','残城防线','地下祭祀厅'):
                val=draw*max(0,7-hand)
            elif n=='神圣仪式-殉道之誓':
                val=6 if free and v.turn>=4 else 1
            elif n in ('净化术','全域净化协议','异常保护协议','反转仪式-逆位圣泉'):
                val=sum(3*u.frozen+min(2,u.maximum-u.hp) for u in friends)
            if burn and (burn>=target or lethal and n!='世界归零'):
                val+=90 if burn>=target else 30
            offer(val+bonus,op,c,t)
    return answer
