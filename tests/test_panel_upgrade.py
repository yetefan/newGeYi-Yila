# -*- coding: utf-8 -*-
"""Upgrade-specific panel contract checks; only isolated in-memory config."""
import copy
import unittest
from newGeYi import config as C
from newGeYi.panel_helpers import EDITABLE_KEYS, SECRET_FIELDS, PanelError, Redactor, validate_patch


class UpgradePanelConfigTest(unittest.TestCase):
    def setUp(self):
        self.config = copy.deepcopy(C.DEFAULT_CONFIG)

    def test_new_public_profiles_are_editable_but_token_is_not(self):
        for key in ('private_active_profile', 'relationship_event_texts', 'galgame_event_stages',
                    'image_portraits', 'image_director_prompt', 'image_director_prompt_file',
                    'image_portrait_dir', 'image_nai_keys_file', 'background_provider_order'):
            self.assertIn(key, EDITABLE_KEYS)
        self.assertNotIn('image_nai_api_key', EDITABLE_KEYS)
        self.assertIn('image_nai_api_key', SECRET_FIELDS)
        with self.assertRaises(PanelError):
            validate_patch({'image_nai_api_key': 'never-browser-write'}, self.config)
        redactor = Redactor()
        redactor.update(dict(self.config, image_nai_api_key='drawing-secret-value'))
        self.assertNotIn('drawing-secret-value', str(redactor.clean({'image_nai_api_key':'drawing-secret-value'})))

    def test_clear_profile_replaces_old_keys(self):
        self.config['private_active_profile'] = {'world_rule': 'old rule', 'seeds': []}
        self.config['image_portraits'] = {'travel': {'file': 'old.png'}}
        result = validate_patch({'private_active_profile': {}, 'image_portraits': {}}, self.config)
        self.assertEqual(result['private_active_profile'], {})
        self.assertEqual(result['image_portraits'], {})
        self.assertEqual(self.config['private_active_profile']['world_rule'], 'old rule')

    def test_drawing_endpoint_and_portrait_shape_are_validated(self):
        for value in ('http://example.test/v1', 'https://u:p@example.test/v1',
                      'https://example.test/v1?token=x', 'https://example.test/v1#x'):
            with self.subTest(value=value), self.assertRaises(PanelError):
                validate_patch({'image_nai_api_base': value}, self.config)
        result = validate_patch({'image_nai_api_base': 'https://example.test/v1',
                                 'image_portraits': {'standard': {'file':'reference.png', 'anchor':'silver hair'}}}, self.config)
        self.assertEqual(result['image_portraits']['standard']['file'], 'reference.png')
        with self.assertRaises(PanelError):
            validate_patch({'image_portraits': {'standard': {'file': ['bad']}}}, self.config)
        with self.assertRaises(PanelError):
            validate_patch({'private_active_profile': {'templates': []}}, self.config)
