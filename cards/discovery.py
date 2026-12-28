"""Serialized by core.game. Every key lives in the current server's once ledger."""
from datetime import datetime, timedelta
from functools import lru_cache
import json
import logging
from pathlib import Path

# cooldown days, initial percent, failure increment in percentage points
RULES = {
    1: ((1, 3), (40, 80), (5, 10)),
    2: ((2, 5), (30, 60), (4, 8)),
    3: ((3, 7), (20, 50), (3, 6)),
    4: ((5, 10), (10, 30), (2, 5)),
    5: ((7, 14), (5, 20), (1, 3)),
    6: ((10, 21), (1, 10), (1, 2)),
}
PERSONAL_HOURS = (6, 12)


@lru_cache(maxsize=1)
def _word_updates():
    # Private asset. Only apply to the exact original wording, never to a later author edit.
    path = Path(__file__).with_name('assets') / 'discovery-words.json'
    try:
        rows = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(rows, dict) or not all(
            isinstance(v, dict) and isinstance(v.get('name'), str)
            and isinstance(v.get('before'), list) and isinstance(v.get('after'), list)
            and v['after'] and all(isinstance(w, str) and w.strip() for w in v['after'])
            for v in rows.values()
        ):
            raise ValueError
        return rows
    except (OSError, ValueError):
        logging.getLogger(__name__).warning('未载入发现词修订，继续使用原卡库词条')
        return {}


def apply_words(cards):
    for cid, change in _word_updates().items():
        card = cards.get(cid)
        if card and card.get('name') == change['name'] and card.get('words') == change['before']:
            card['words'] = list(change['after'])


def beijing(g):
    return datetime.fromisoformat(g.ts) + timedelta(hours=8 - g.cfg['offset'])


def cycle(success, rule, rng):
    cooldown, initial, _ = rule
    return dict(last=success.isoformat() if success else None,
                until=(success + timedelta(days=rng.randint(*cooldown))).isoformat() if success else None,
                chance=rng.randint(*initial))


def acquired(g, user, cid, source, rng):
    """Same transaction as ownership. Ordinary receipts only move the card deadline."""
    now = beijing(g)
    rule = RULES[g.cards[cid]['star']]
    key = 'discover:v2:' + cid
    prior = g.seen(key)
    if source == '发现':
        state = cycle(now, rule, rng)
        hours = rng.randint(*PERSONAL_HOURS)
        g.record('discover:personal:' + user, (now + timedelta(hours=hours)).isoformat())
    else:
        # A v2 record from before this change represents a real keyword discovery.
        state = prior or cycle(None, rule, rng)
        if prior is None:
            state['discovered'] = g.found[cid].get('source') in ('发现', None, '')
        until = now + timedelta(days=rng.randint(*rule[0]))
        state['until'] = max(state.get('until') or '', until.isoformat())
    g.record(key, state)


def discover(g, user, text, rng):
    if not g.sw['系统'] or not g.sw['发现']:
        return []
    now = beijing(g)
    if (g.seen('discover:personal:' + user) or '') > now.isoformat():
        return []
    offset = timedelta(hours=8 - g.cfg['offset'])
    day = now.date().isoformat()
    hits = []
    for c, card in g.cards.items():
        size = max((len(w) for w in card['words'] if w and w in text), default=0)
        if size and g.available(c, '发现'):
            hits.append((size, c))
    for _, c in sorted(hits, key=lambda hit: -hit[0]):
        card = g.cards[c]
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
        first = state is None or not state.get('discovered', True)
        if not first and rng.randint(1, 100) > state['chance']:
            state['chance'] = min(100, state['chance'] + rng.randint(*rule[2]))
            g.record(key, state)
            continue
        entry = g.receive(user, c, '发现', discovery_rng=rng)
        entry['first_discovery'] = first
        return [entry]
    return []
