# -*- encoding: utf-8 -*-
"""场景提示词隔离、持久化与面板并发保存回归。"""
import unittest

from newGeYi.context.prompt_profiles import load_scene_prompts
from newGeYi.models import IncomingMessage, SessionKey
from newGeYi.tests import test_panel as fixtures


class ScenePromptTest(unittest.TestCase):
    setUp = fixtures.PanelTest.setUp
    tearDown = fixtures.PanelTest.tearDown
    call = fixtures.PanelTest.call

    def message(self, uid, group=False):
        session = SessionKey('bot', 'qq', 'onebot', 'group' if group else 'private', '', '123' if group else uid)
        return IncomingMessage(session, 'test', uid, '访客', '你好', '你好', group, False, None, None)

    def test_scene_selection_and_no_other_scene_leak(self):
        self.runtime.config.update(owner_ids=['100'], memory_enabled=False, worldbook_enabled=False)
        b = self.runtime.prompt_builder
        b.set_role_prompt('共同底稿')
        b.set_scene_prompts({'owner_private': 'OWNER_ONLY', 'group': 'GROUP_ONLY', 'other_private': 'OTHER_ONLY'})
        for uid, group, expected in [('100', False, 'OWNER_ONLY'), ('200', False, 'OTHER_ONLY'),
                                      ('100', True, 'GROUP_ONLY'), ('200', True, 'GROUP_ONLY')]:
            text = b.build(self.message(uid, group))[0]['content']
            self.assertIn('共同底稿', text)
            self.assertIn(expected, text)
            for other in {'OWNER_ONLY', 'GROUP_ONLY', 'OTHER_ONLY'} - {expected}:
                self.assertNotIn(other, text)

    def test_environment_owner_and_exempt_not_owner(self):
        self.runtime.config.update(owner_ids=[], galgame_exempt_ids=['200'])
        self.runtime.permissions._extra_owners = '100'
        b = self.runtime.prompt_builder
        self.assertEqual(b.prompt_scope(self.message('100')), 'owner_private')
        self.assertEqual(b.prompt_scope(self.message('200')), 'other_private')
        self.assertEqual(b.prompt_scope(self.message('100', True)), 'group')

    def test_save_clear_persist_and_cross_scope_revision(self):
        common = self.panel.prompt_get()
        info = self.panel.prompt_get({'scope': 'owner_private'})
        saved = self.call('prompt_save', scope='owner_private', revision=info['revision'],
                          text='主人专属', confirm=True)
        self.assertTrue(saved['ok'], saved)
        self.assertEqual(load_scene_prompts(self.temp)['owner_private'], '主人专属')
        self.assertEqual(self.panel.prompt_get()['revision'], common['revision'])
        group = self.panel.prompt_get({'scope': 'group'})
        wrong = self.call('prompt_save', request_id='cross', scope='group', revision=saved['data']['revision'],
                          text='wrong', confirm=True)
        self.assertEqual(wrong['code'], 'revision_conflict')
        cleared = self.call('prompt_save', request_id='clear', scope='owner_private',
                            revision=saved['data']['revision'], text='', confirm=True)
        self.assertTrue(cleared['ok'], cleared)
        self.assertEqual(load_scene_prompts(self.temp)['owner_private'], '')
        self.assertEqual(self.panel.prompt_get({'scope': 'group'})['revision'], group['revision'])
        self.assertEqual((self.temp / 'role_prompt.owner_private.webui.txt.bak-auto').read_text(encoding='utf-8'), '主人专属')

    def test_invalid_scope_cannot_be_path(self):
        for scope in ('../config', '', [], None):
            response = self.call('prompt_get', scope=scope)
            self.assertEqual(response['code'], 'invalid_scope')

    def test_debug_matches_scene_and_does_not_write(self):
        self.runtime.config['owner_ids'] = ['100']
        self.runtime.prompt_builder.set_scene_prompts({'owner_private': 'OWNER_ONLY'})
        before = self.runtime.store._conn().total_changes
        result = self.call('debug_preview', session_key='bot:qq:onebot:private:-:100', sender_id='100',
                           text='你好', is_group=False)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['data']['prompt_scope'], 'owner_private')
        self.assertIn('OWNER_ONLY', result['data']['messages'][0]['content'])
        self.assertEqual(self.runtime.store._conn().total_changes, before)

    def test_schema_public_and_new_controls_validated(self):
        schema = self.panel.config_get()['schema']
        self.assertNotIn('reaction_access_token', schema)
        self.assertEqual(schema['owner_ids']['type'], 'array')
        self.assertEqual(schema['emote_min_gap_seconds']['min'], 0)
        self.assertTrue(schema['panel_local_port']['reload_required'])


if __name__ == '__main__':
    unittest.main()
