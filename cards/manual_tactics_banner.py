"""朝廷与帝国两组。仅按公开战线、本席手牌和合法行动调整优先级。"""
COURT = ("宫门", "御书房", "诏狱")
EMPIRE = ("帝国装甲工厂", "残城防线")
GUNS = ("远程", "狙击")


def keep(v, p, c, cheap):
    home = next(x.name for x in v.rear if x.type == "场地")
    n = c.name
    if home in COURT:
        if n in ("传令官", "羽林卫", "虎符"):
            return True
        if n in ("御前密探", "廷杖", "户部尚书"):
            return cheap or (not v.first and n == "廷杖")
        if n in ("圣旨", "军令", "金銮殿"):
            return p["route"] in ("banner", "swarm") and sum(
                x.cost <= 2 and x.type not in ("事件", "反制") for x in v.hand) >= 2
        if n == "禁军统领":
            return not v.first and cheap and p["route"] == "bastion"
    if home in EMPIRE:
        if n in ("临时征召兵", "街区反坦克手", "装甲掷弹兵", "突击工兵", "轻型装甲侦察车"):
            return True
        if n in ("中型坦克连", "街区防空炮组", "前线战斗机"):
            return cheap or n == "中型坦克连"
        if n in ("装甲抢修车", "弹药补给车", "战地大修"):
            return n != "战地大修" and any("装甲" in x.tags and x.cost <= 3 for x in v.hand)
        if n in ("雷霆突袭", "绝境反攻", "空地协同", "紧急征召令"):
            return False
    return None


def adjust(s, c, t, op):
    n, home, route = c.name, s.own.name, s.p["route"]
    if home not in COURT + EMPIRE:
        return 0.
    if op == "attack":
        if t == s.foe:
            return 3. if not s.urgent and (s.target <= 12 or s.life > s.danger+7) else 0.
        if n in ("史官", "临时征召兵", "羽林卫") and not c.immune and not c.silent and t.atk+c.weak >= c.hp+c.shield+c.resist:
            return -6. if n == "史官" and s.v.left < 2 else 3.
        if c.type == "狙击" and (t.guard or t.type in GUNS):
            return 3.
        return 0.
    if op == "move":
        if home in COURT and s.free < 2 and s.v.mana >= 7 and s.enemies and any(
                x.name == "宰相伊菈" for x in s.v.hand) and c.type not in GUNS and not c.guard:
            return 9.
        if n in ("中型坦克连", "装甲先锋营", "传令官") and not c.frozen:
            return 5.
        if c.guard and c.type not in GUNS:
            # 第二名守护可以前推。局势危险时，留下总部旁的最后一道守护。
            rear = s.v.rear
            guards = [x for x in rear if x.guard and abs(rear.index(x)-rear.index(s.own)) == 1]
            if guards == [c] and (s.urgent or s.enemies and s.own.shield < 4):
                return -12.
            return 7. if c.atk >= 2 and (s.free == 0 or s.life > s.danger+5) else 0.
        if n in ("御医", "弹药补给车", "装甲抢修车") and s.free:
            return -4.
        return 0.

    if home in COURT:
        if n == "宰相伊菈":
            return 9. if s.free >= 2 and s.enemies else -10.
        if n == "进击的帝王":
            return -10. if s.face and not s.urgent else 4.*sum(x.protected for x in s.friends)
        if n == "诏狱" or n == "弹劾":
            if t.frozen or t.atk == 0:
                return -100.
            return (3. if t in s.v.front or t.type in GUNS else -3.) - (3. if n == "诏狱" and t.atk < 3 else 0.)
        if n in ("御前密探", "御史大夫", "抄家", "帝王伊菈") and s.enemies:
            top = max(x.atk for x in s.enemies)
            high = [x for x in s.enemies if x.atk == top]
            if n in ("御前密探", "御史大夫"):
                return 6. if any(x.guard or x.shield or x.immune or x.protected for x in high) else 0.
            return -8. if all(x.protected for x in high) else 4. if top >= 4 else 0.
        if n in ("圣旨", "大将军"):
            return 3.*sum("武官" in x.tags for x in s.ready)
        if n == "金銮殿":
            return 2.*sum(x.atk > 0 for x in s.enemies) + (2. if len(s.friends) >= 2 else -3.)
        if n == "御书房":
            return -100. if s.v.left <= 2 or len(s.v.hand) >= 7 else 3. if len(s.v.hand) <= 2 else -3.
        if n == "虎符":
            return 8. if s.v.left else -100.
        if n in ("户部尚书", "禁军统领", "御医", "御厨") and (s.urgent or s.life <= 15):
            return 5.
        return 0.

    if n == "帝国装甲工厂":
        repair = min(2, t.maximum-t.hp)
        valuable = t.type in GUNS or t.guard or t.atk >= 4
        return 2.*repair + 3.*valuable - 2.*min(3, t.shield) - (3. if not repair and s.free and not valuable else 0.)
    if n == "雷霆突袭":
        # 后线近战需先移动，不能把尚无合法交战目标的部队算作齐射。
        active = [x for x in s.friends if "闪电战" in x.tags and not x.attacks and not x.frozen]
        able = sum(x in s.ready or x.type in GUNS or x in s.v.front or any(
            not u.mine for u in s.v.front) for x in active)
        return -100. if not able else 4.*min(3, able)
    if n in ("残城防线", "紧急征召令"):
        count = 1 if n == "残城防线" else 2+int(s.own.hp <= 15)
        return -100. if len(s.v.hand)+count-int(op == "play") > 10 else 4. if s.free and len(s.v.hand) < 3 else -3.
    if n in ("战地大修", "弹药补给车", "装甲作战参谋", "元首·盛世幻梦", "装甲抢修车"):
        armor = [x for x in s.friends if "装甲" in x.tags]
        if n == "战地大修":
            wounded = sum(min(4, x.maximum-x.hp) for x in armor)
            if len(armor) == 1 and wounded <= 2 and home == "帝国装甲工厂" and s.v.options.get(s.own.i):
                return -10.
            return 2.*min(wounded, 4) + (3. if len(armor) >= 2 else -2.)
        return 2.*min(3, len(armor)) if armor else -3.
    if n in ("轻型装甲侦察车", "俯冲轰炸机") and s.enemies:
        return 5. if any(x.atk >= 3 for x in s.enemies) else 1.
    if n == "中型坦克连" and s.v.turn <= 4 or n == "自行突击炮" and route == "siege":
        return 4.
    return 0.
