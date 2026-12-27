"""Keep replay material separate from the message IDs used to award points."""

import base64
import logging
import re
import threading
import time
from io import BytesIO

log = logging.getLogger(__name__)


def snapshot(r, core=False):
    return {**{k: r[k] for k in ('mid', 'uid', 'name', 'ts', 'text')}, 'core': core}


def thumbnail(data):
    from PIL import Image

    with Image.open(BytesIO(base64.b64decode(data.split(',', 1)[1]))) as im:
        if im.width * im.height > 16000000:
            return ''
        im.thumbnail((480, 300))
        out = BytesIO()
        im.convert('RGB').save(out, 'JPEG', quality=78)
        return base64.b64encode(out.getvalue()).decode('ascii')


def nearby(r, authors, mids, anchor):
    # Short reactions can be meaningful even from people who never scored.
    if r.get('forwards') or not r['text'] or len(r['text']) > 600 or not anchor or not r['ts']:
        return False
    if abs(r['ts'] - anchor) > 90:
        return False
    if r.get('reply_to'):
        return r['reply_to'] in mids
    return (
        r['uid'] in authors
        or abs(r['ts'] - anchor) <= 15
        or bool(re.search(r'哈哈|[？?！!]{2,}|绷不住|笑死|离谱|虾头|好家伙|逆天', r['text']))
    )


class SceneRecorder:
    def __init__(self, runtime, ledger):
        self.r = runtime
        self.db = ledger
        self.lock = threading.Lock()
        self.pending = {}

    @staticmethod
    def key(msg):
        return msg.session.as_text(), msg.memory_space_id, msg.space_generation

    def build(self, msg, rows, data):
        indices = sorted({i - 1 for i in data['rows']})
        core = [rows[i] for i in indices]
        forwarded = any(r.get('forwarded') for r in core)
        authors = {r['uid'] for r in core}
        mids = {r['mid'] for r in core if r['mid']}
        source = rows if forwarded else self.r.records.recent(msg, include_later=True)
        if not forwarded:
            positions = [i for i, r in enumerate(source) if r['mid'] and r['mid'] in mids]
            if len(positions) != len(core):
                source, positions = rows, indices
        else:
            positions = indices
        selected = set(positions)
        last = max(positions)
        extra = set()
        for i in positions:
            for j in range(max(0, i - 4), min(len(source), i + 4)):
                if j not in selected and nearby(source[j], authors, mids, source[i]['ts']):
                    extra.add(j)
        # Bound unrelated material even if the scored lines are far apart.
        extra = sorted(extra, key=lambda j: min(abs(j - i) for i in positions))[:10]
        result = []
        media_budget = 5
        for j in sorted(selected.union(extra)):
            r = source[j]
            item = snapshot(r, j in selected)
            for url in r.get('images', [])[:media_budget]:
                try:
                    data_url = self.r.images._cache_get(url)
                    if isinstance(data_url, str) and data_url.startswith('data:image/'):
                        preview = thumbnail(data_url)
                        if preview:
                            item.setdefault('pictures', []).append(preview)
                            media_budget -= 1
                except Exception:
                    log.debug('回放缩略图不可用', exc_info=True)
            result.append(item)
        remaining = 3 - sum(j > last for j in extra)
        follow = None
        if not forwarded and remaining > 0 and source[last]['ts'] + 90 >= time.time():
            follow = (authors, mids, source[last]['ts'], remaining)
        return result, follow

    def watch(self, msg, eid, follow):
        key = self.key(msg)
        with self.lock:
            self.pending.pop(key, None)
            if follow:
                if len(self.pending) >= 128:
                    self.pending.pop(next(iter(self.pending)))
                self.pending[key] = (eid, *follow)

    def observe(self, msg, record):
        if not msg.is_group or not record['mid']:
            return
        key = self.key(msg)
        with self.lock:
            pending = self.pending.get(key)
            if not pending:
                return
            eid, authors, mids, anchor, left = pending
            if record['ts'] > anchor + 90:
                del self.pending[key]
                return
            if record['ts'] < anchor or not nearby(record, authors, mids, anchor):
                return
            if left == 1:
                del self.pending[key]
            else:
                self.pending[key] = (eid, authors, mids, anchor, left - 1)
        self.db.append_scene(key[0], eid, snapshot(record))
