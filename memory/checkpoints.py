"""Named, immutable story checkpoints, scoped to one conversation."""
import json

from ..context import scene
from . import immersion, story_ledger
from .spaces import current_space, new_story
from .worldbook import set_story_mode


def _load(store, key, default):
    raw = store.get_setting(key)
    return json.loads(raw) if raw else default


def inherited(store, session, space):
    if not space.startswith('story:'):
        return []
    return _load(store, 'story.branch:' + session + ':' + space, [])


def command(runtime, msg, action, name):
    store = runtime.store
    session = msg.session.as_text()
    key = 'story.checkpoints:' + session + ':index'
    with store.transaction():
        points = _load(store, key, {})
        if action == '剧情存档列表':
            return '剧情存档：' + ('、'.join(points) or '暂无')
        if not name or len(name) > 40:
            return '请在命令后写 1～40 字的存档名。'
        if action == '删除剧情存档':
            if name not in points:
                return '当前会话没有这个存档。'
            del points[name]
            store.set_setting(key, json.dumps(points, ensure_ascii=False))
            return '存档已删除，已有篇章仍可续接。'
        if action == '剧情存档':
            space = current_space(store, session)
            if space == 'chat':
                return '先进入要保存的剧情篇章。'
            if name in points:
                return '这个名字已使用，请换个名字或先删除旧存档。'
            if len(points) >= 30:
                return '本会话已有 30 个存档，请先删除一个。'
            rows = store.recent_turns(session, limit=100)
            rows = [r for r in rows if (r.get('metadata') or {}).get('space_id') == space]
            if msg.is_group:
                live = runtime.live_context.snapshot(session, before_source_seq=msg.arrival_seq,
                                                     window_seconds=7200, max_messages=30, space_id=space)
                if live:
                    rows = live
            lines = inherited(store, session, space) + [
                (str(r.get('sender_name') or ('伊菈' if r['role'] == 'assistant' else '用户'))[:64]
                 + '：' + str(r['content'])[:600]) for r in rows[-30:]]
            brief = scene.get_brief(store, session) or {}
            scene_text = brief.get('text', '') if brief.get('space_id') == space else ''
            points[name] = {'scene': scene_text, 'lines': lines[-30:], 'card': immersion.get_card(store, session, space),
                            'ledger': story_ledger.get_ledger(store, session, space)}
            store.set_setting(key, json.dumps(points, ensure_ascii=False))
            return '已保存。发「伊菈剧情分支 ' + name + '」可从这里另开一章。'
        point = points.get(name)
        if point is None:
            return '当前会话没有这个存档，发「伊菈剧情存档列表」查看。'
        space = new_story(store, session, name + ' · 分支')
        set_story_mode(store, session, msg.sender_id, True)
        store.set_setting('story.branch:' + session + ':' + space, json.dumps(point['lines'], ensure_ascii=False))
        if point.get('scene') and not scene.save_brief(store, session, point['scene'], 0):
            raise RuntimeError('保存分支场景失败')
        if point['card']:
            store.set_setting(immersion.card_key(session, space), json.dumps(point['card'], ensure_ascii=False))
        if point['ledger']:
            ledger = point['ledger']
            ledger['history'] = []
            story_ledger.save_ledger(store, session, space, ledger)
        return '已从「' + name + '」进入独立分支。发「伊菈剧情篇章」查看或切回原篇章。'
