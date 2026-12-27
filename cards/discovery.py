"""Serialized by core.game. Every key lives in the current server's once ledger."""
from datetime import datetime, timedelta

# cooldown days, initial percent, failure increment in percentage points
RULES = {
    1: ((1, 3), (40, 80), (5, 10)),
    2: ((2, 5), (30, 60), (4, 8)),
    3: ((3, 7), (20, 50), (3, 6)),
    4: ((5, 10), (10, 30), (2, 5)),
    5: ((7, 14), (5, 20), (1, 3)),
    6: ((10, 21), (1, 10), (1, 2)),
}


def cycle(success, rule, rng):
    cooldown, initial, _ = rule
    return dict(last=success.isoformat() if success else None,
                until=(success + timedelta(days=rng.randint(*cooldown))).isoformat() if success else None,
                chance=rng.randint(*initial))


def discover(g, user, text, rng):
    if not g.sw['系统'] or not g.sw['发现']:
        return []
    acquired = []
    offset = timedelta(hours=8 - g.cfg['offset'])
    now = datetime.fromisoformat(g.ts) + offset
    day = now.date().isoformat()
    for c, card in g.cards.items():
        if not g.available(c, '发现') or not any(w and w in text for w in card['words']):
            continue
        if g.one('select 1 from items where s=? and u=? and c=?', g.s, user, c):
            continue
        rule = RULES[card['star']]
        key = 'discover:v2:' + c
        daily = f'try:v2:{user}:{c}'
        state = g.seen(key)
        # 保留所有历史首获；仅关键词首获及来源缺失的旧记录视为已发现。
        if state is None and c in g.found and g.found[c].get('source') in ('发现', None, ''):
            try:
                previous = datetime.fromisoformat(g.found[c]['ts']) + offset
            except (TypeError, ValueError, KeyError):
                previous = None
            state = cycle(previous, rule, rng)
            g.record(key, state)
        if state and state['until'] and now < datetime.fromisoformat(state['until']):
            continue
        if g.seen(daily) == day:
            continue
        g.record(daily, day)
        if state and rng.randint(1, 100) > state['chance']:
            state['chance'] = min(100, state['chance'] + rng.randint(*rule[2]))
            g.record(key, state)
            continue
        entry = g.receive(user, c, '发现')
        entry['first_discovery'] = state is None
        acquired.append(entry)
        g.record(key, cycle(now, rule, rng))
    return acquired
