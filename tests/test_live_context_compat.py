"""实时上下文清理兼容和剧情空间隔离的离线回归。"""
import unittest
from newGeYi.context.live_context import LiveContextStore


class LiveContextCompatibilityTest(unittest.TestCase):
    def test_clear_alias_does_not_affect_other_sessions(self):
        live = LiveContextStore()
        live.append('group-a', 1, 'user', 'a')
        live.append('group-b', 1, 'user', 'b')
        live.clear('group-a')
        self.assertEqual(live.snapshot('group-a', 2), [])
        self.assertEqual([r['content'] for r in live.snapshot('group-b', 2)], ['b'])
        live.clear_session('group-b')
        self.assertEqual(live.snapshot('group-b', 2), [])

    def test_assistant_reply_keeps_yila_label_and_story_scope(self):
        live = LiveContextStore()
        live.append('group', 1, 'user', 'daily', space_id='chat')
        live.append_assistant('group', 2, 'story reply', space_id='story:one')
        self.assertEqual([r['content'] for r in live.snapshot('group', 3, space_id='chat')], ['daily'])
        story = live.snapshot('group', 3, space_id='story:one')
        self.assertEqual([r['content'] for r in story], ['story reply'])
        self.assertEqual(story[0]['sender_name'], '伊菈')
        self.assertEqual(story[0]['metadata'], {'space_id': 'story:one'})
