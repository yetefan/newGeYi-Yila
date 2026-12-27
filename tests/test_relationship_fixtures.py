"""Synthetic, explicit configuration for generic relationship engine regressions.

This is test data, never a default role/event configuration. Production A/B defaults
and the private local worldbook are covered separately.
"""
import json
import unittest
from pathlib import Path

from newGeYi.relationship.stages import load_event_catalog

_EVENT_TEXTS = {
    'C': {'title': '测试协助', 'guide': '测试剧情中邀请对方帮忙整理物品。',
          'judge_criteria': '对方明确协助后完成。'},
    'D': {'title': '测试茶点', 'guide': '测试剧情中邀请对方尝尝茶点。',
          'judge_criteria': '对方明确接受后完成。'},
    'E': {'title': '测试陪伴', 'guide': '测试剧情中邀请对方安静坐一会儿。',
          'judge_criteria': '对方明确陪伴后完成。'},
    'F': {'title': '雷声里的那扇门',
          'guide': '测试角色先说今天我这里打雷了……我有点害怕，再按合成记录提及小村遭怪物潮。',
          'judge_criteria': '测试角色已披露回忆且对方随后接住。',
          'after_disclosure': '你已经亲口讲过测试回忆。只有对方问及后续才继续，不要重开开场。',
          'exclude_worldbook_ids': ['origin-vague'],
          'disclosure_patterns': [
              r'小时候|小的时候|童年|还小|怪物潮|[七八78]岁',
              r'(?:把|将|让|叫)我|我(?:小时候|小的时候|还小|还?只?记得|被|当时|那时|躲|藏|在|听见|听到|[七八78]岁)|我的(?:爸妈|父母|妈妈|爸爸)',
              r'那扇门|门[^！？!?]{0,32}(?:别出声|别发出声音|不要出声|不许出声|别说话|不要说话)|(?:(?:把|将|让|叫)我|我被)[^。！？!?]{0,10}(?:藏|锁|关|带|躲)[^。！？!?]{0,10}地下室',
          ]},
    'G': {'title': '测试约定', 'guide': '测试剧情中邀请对方约定下一次见面。',
          'judge_criteria': '对方明确接受约定后完成。'},
}
EVENT_CONFIG = {
    'relationship_event_texts': {key: dict(value, ready=True) for key, value in _EVENT_TEXTS.items()},
    'galgame_event_stages': {'1': 'C', '2': 'D', '3': 'E', '4': 'F', '5': 'B'},
}
TEST_EVENTS = load_event_catalog(EVENT_CONFIG)
TEST_CONFIG = dict(EVENT_CONFIG,
    galgame_thresholds=[0, 15, 50, 110, 170, 280],
    galgame_min_days=[0, 1, 2, 5, 10, 15],
    galgame_daily_cap=[14, 14, 14, 12, 11, 10],
    galgame_tag_daily_limit=4,
    galgame_diminish_after=6,
    galgame_diminish_factor=0.75,
    galgame_event_bonus=4,
    memory_episodes_enabled=True,
    immersion_enabled=True,
    narrator_enabled=True,
)

def engine_params():
    from newGeYi.relationship.state import params_from_config
    p = params_from_config(TEST_CONFIG)
    # Stage factors are engine inputs, independent of the fork's old defaults.
    p.stage_factor = (1.0, 1.0, 0.95, 0.9, 0.85, 0.8)
    return p

def requires_original_geyi_worldbook(cls):
    """Original-author content checks must not misidentify any large custom book."""
    path = Path(__file__).resolve().parents[1] / 'data' / 'worldbook.json'
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
        entries = raw.get('entries', []) if isinstance(raw, dict) else raw
        ids = {entry.get('id') for entry in entries}
    except (OSError, ValueError, TypeError):
        ids = set()
    return unittest.skipUnless({'origin-brother', 'geo-range', 'friend-yuebai'} <= ids,
                               '此项只验证原歌伊成品；伊菈132条由独立验收覆盖')(cls)
