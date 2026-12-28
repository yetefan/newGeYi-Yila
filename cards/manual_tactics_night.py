"""长夜守望与诸神黄昏。所有判断只看本席牌面与合法动作。"""


def keep(v, p, c, cheap):
    n, route = c.name, p['route']
    if n in ('街区守卫', '前线联络员', '绝望传播者', '失落医师', '废墟掠夺者'):
        return True
    if n in ('火力校准员', '禁区爆破手', '定向释放'):
        return cheap and (n != '定向释放' or route == 'lock' or not v.first)
    if n == '亡灵法师':
        return not v.first and cheap and any(x.name in ('街区守卫', '禁区爆破手') for x in v.hand)
    if n == '独行之路':
        return any(x.name in ('废墟掠夺者', '绝望传播者', '失落医师') for x in v.hand)
    if n in ('过载指令', '绝境突围'):
        return any(x.name == '废墟掠夺者' for x in v.hand) and route in ('lone', 'rush')
    if n in ('毁灭宣告', '异常诊疗'):
        return n == '异常诊疗' or (cheap and not v.first)
    if n in ('血色补给', '灾厄逆流', '黎明的誓约', '灾厄投放', '紧急封锁'):
        return False


def adjust(s, c, t, op):
    v, n, route = s.v, c.name, s.p['route']
    home, hp = s.own.name, s.own.hp
    allies, foes = len(s.friends), len(s.enemies)
    if op == 'attack':
        if t.type == '场地':
            if n == '废墟掠夺者' and allies == 1 and not c.silent:
                return 10
            if n == '火力校准员' and foes >= 2 and not s.urgent:
                return 6
            return 3 if route in ('rush', 'burn') and not s.urgent else 0
        # 先让亡语随从换掉火力点，撤离站接牌，复活或魔像要占用后线。
        falls = (c.type != '狙击' and not c.immune and t.atk+c.weak >= c.hp+c.shield+c.resist)
        if falls:
            space = s.free + (c in v.rear)
            revive = any(x.name == '亡灵法师' and not x.silent for x in s.friends)
            score = 5 if space and revive else 0
            if n == '禁区爆破手' and foes > 1 and not c.silent:
                score += 5
            if n == '炼金导师' and not c.silent:
                score += 5 if space else -5
            if home == '紧急撤离站' or n == '遗物回收者':
                score += 3 if v.left > 2 and len(v.hand) < 8 else -5
            return score
        if n == '火力校准员' and foes >= 2 and t.hp+t.shield+t.resist == c.atk+1 and not t.immune:
            return 6
    if op == 'move':
        if n == '废墟掠夺者' and allies == 1:
            return 8
        if n == '航路引导员' and any('守望者' in x.tags for x in s.face):
            return -6
        if not s.free and c.type == '常规' and not c.guard and any(
                x.name in ('炼金导师', '亡灵法师') for x in s.friends):
            return 7
    if op == 'deploy':
        if allies == 1 and s.friends[0].name == '废墟掠夺者' and s.ready:
            return -20  # 先吃到独行攻击，再增援
        if n == '前线联络员':
            return -6 if len(v.hand) >= 9 or v.left <= 2 else 4
        if n == '脉冲炮手':
            return min(12, 4*sum(not x.immune and x.hp+x.shield+x.resist <= 2+x.weak for x in s.enemies))
        if n == '航路引导员':
            return 5 if any(x in s.ready and '守望者' in x.tags for x in v.rear) else 0
        if n in ('亡灵法师', '断后者', '灾厄携带者', '废墟救援者'):
            return 7 if s.ready and (s.free >= 2 or n != '亡灵法师') else 0
        if n in ('屏障架构师', '救世主-伊菈'):
            return 2*min(4, allies)
        if n == '终末执行者' and foes and hp > 4:
            a = max(s.enemies, key=lambda x:x.hp).atk
            return 65 if a >= s.target else 4 if a >= 3 else -7
        if n in ('灾厄实验体', '灾厄观测员', '余烬屏障师', '失频干扰员') and hp <= 15:
            return 5
        if n == '末日记录员' and (v.left <= 2 or len(v.hand) >= 9):
            return -12
        if n == '失序指挥官' and s.face and not s.urgent:
            return -8
        if home == '废弃军械库' and allies == 1 and route == 'lone' and not s.urgent:
            return -5 if s.friends[0].atk >= 4 else 0
    if op == 'play':
        if n == '过载指令' and t and t.name == '废墟掠夺者' and allies == 1:
            return 10
        if n == '黎明的誓约':
            return -12 if not allies and not s.urgent else min(7, 2*foes+allies)
        if n == '灾厄投放':
            return -8 if foes <= 1 else 3
        if n == '血色补给' and not s.lethal:
            if s.life <= s.danger+3 or len(v.hand) >= 9 or v.left <= 2:
                return -100
            return 7 if 15 < hp <= 18 and not s.own.shield and home == '黑雨城区' and foes else 0
        if n == '灾厄逆流' and hp > 21 and not s.lethal and s.target > 5:
            return -9
        if n == '毁灭宣告' and not s.urgent and max((x.atk for x in s.enemies), default=0) < 3:
            return -12
    return 0
