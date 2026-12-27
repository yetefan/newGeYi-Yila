# -*- coding: utf-8 -*-
"""Role profiles and secret files must not import upstream identity or leak via panel."""
import copy
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from newGeYi.tests import test_panel as panel_fixture
from newGeYi.routing.private_active_compose import load_private_active_profile, build_messages
from newGeYi.runtime import sponsors


class UpgradeProfileSecurityTest(unittest.TestCase):
    setUp = panel_fixture.PanelTest.setUp
    tearDown = panel_fixture.PanelTest.tearDown
    call = panel_fixture.PanelTest.call

    def test_saved_profile_uses_only_explicit_role_material(self):
        profile = {
            'seeds': [{'id':'independent-seed','text':'独立世界的测试花园刚下过小雨。','when':'any'}],
            'templates': {'1':'想起约定：{commitment}', '2':'想起经历：{episode}',
                          '3':'经历：{episode}，话题：{topic}', '4':'还惦记约定：{commitment}',
                          '5':'想聊经历：{episode}，话题：{topic}'},
            'generic_templates': {'4':['测试角色在花园看见新开的花。'], '5':['测试角色想分享花园的新事。']},
            'stage_tone': {'4':'独立角色的含蓄语气。','5':'独立角色的亲近语气。'},
            'world_rule':'只使用独立世界的测试花园，不加入其它世界设定。'
        }
        rev = self.call('config_get', request_id='profile-read')['data']['revision']
        result = self.call('config_save', request_id='profile-save', revision=rev,
                           patch={'private_active_profile':profile}, confirm=True)
        self.assertTrue(result['ok'], result)
        normalized, error = load_private_active_profile(self.runtime.config)
        self.assertFalse(error)
        messages = build_messages('你是测试角色，住在独立世界。', 4,
                                  normalized['seeds'][0][1], {}, '', [], [], 1795428000, 72,
                                  profile=normalized, config=self.runtime.config)
        body = json.dumps(messages, ensure_ascii=False)
        self.assertIn('独立世界', body)
        self.assertIn('独立角色的含蓄语气', body)
        for old in ('歌伊', '清泉镇', '猎人公会', '头纱', '教会院落'):
            self.assertNotIn(old, body)
        self.runtime.config['private_active_profile'] = {}
        self.assertTrue(load_private_active_profile(self.runtime.config)[1])

    def test_panel_schema_and_preview_never_open_private_key_file(self):
        path = self.temp / 'drawing-credentials.json'
        sentinel = 'PRIVATE-DRAWING-FILE-CONTENT-123456'
        inline = 'PRIVATE-INLINE-DRAWING-TOKEN-654321'
        path.write_text(json.dumps({'nai':sentinel}), encoding='utf-8')
        self.runtime.config.update({'image_nai_keys_file':str(path), 'image_nai_api_key':inline})
        read_text, read_bytes = Path.read_text, Path.read_bytes
        def guarded_text(p, *args, **kwargs):
            if p == path:
                raise AssertionError('panel must never read secret file')
            return read_text(p, *args, **kwargs)
        def guarded_bytes(p, *args, **kwargs):
            if p == path:
                raise AssertionError('panel must never read secret file')
            return read_bytes(p, *args, **kwargs)
        with patch.object(Path, 'read_text', guarded_text), patch.object(Path, 'read_bytes', guarded_bytes):
            cfg = self.call('config_get', request_id='secret-config')
            overview = self.call('overview', request_id='secret-overview')
            preview = self.call('debug_preview', request_id='secret-preview', session_key=self.key,
                                text='伊菈你好', sender_id='42', sender_name='测试者', is_group=True)
        for response in (cfg, overview, preview):
            self.assertTrue(response['ok'], response)
            body = json.dumps(response, ensure_ascii=False)
            self.assertNotIn(sentinel, body)
            self.assertNotIn(inline, body)
        self.assertNotIn('image_nai_api_key', cfg['data']['schema'])
        self.assertNotIn('image_nai_keys_file', cfg['data']['schema'])

    def test_missing_material_shows_pending_without_changing_switches(self):
        self.runtime.config.update({'private_active_enabled': True, 'private_active_profile': {},
                                    'image_gen_enabled': True, 'image_director_prompt': '',
                                    'image_director_prompt_file': '', 'image_portrait_dir': ''})
        before = copy.deepcopy(self.runtime.config)
        result = self.call('overview', request_id='pending-features')
        self.assertTrue(result['ok'], result)
        features = result['data']['features']
        self.assertTrue(features['private_active']['enabled'])
        self.assertFalse(features['private_active']['ready'])
        self.assertEqual(features['private_active']['reason'], '待角色资料')
        self.assertNotIn('image_gen', features)
        self.assertEqual(before, self.runtime.config)

    def test_sponsor_migration_preserves_permanent_and_explicit_expiry(self):
        loaded = {'sponsor_tier1_ids':['11111'], 'sponsor_tier2_ids':['22222'],
                  'sponsor_expiry':{'22222':'2030-01-31'}}
        merged = copy.deepcopy(self.runtime.config)
        merged.update(copy.deepcopy(loaded))
        out = sponsors.migrate_expiry(loaded, merged)
        self.assertNotIn('11111', out['sponsor_expiry'])
        self.assertEqual(out['sponsor_expiry']['22222'], '2030-01-31')
        self.assertEqual(sponsors.tier_of(out, '11111'), 1)
        self.assertTrue(out['sponsor_expiry_migrated'])
        again = sponsors.migrate_expiry(copy.deepcopy(out), copy.deepcopy(out))
        self.assertEqual(out['sponsor_expiry'], again['sponsor_expiry'])
