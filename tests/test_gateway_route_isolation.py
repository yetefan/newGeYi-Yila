"""Foreground/background gateway route isolation regressions (offline)."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[2]
if 'newGeYi' not in sys.modules:
    package = types.ModuleType('newGeYi')
    package.__path__ = [str(ROOT / 'newGeYi')]
    sys.modules['newGeYi'] = package
os.environ.setdefault('GEYI_DATA_DIR', tempfile.mkdtemp(prefix='geyi_gateway_lanes_'))

from newGeYi.models import ModelRequest, ModelResult  # noqa: E402 - load plugin after isolated test setup
from newGeYi.providers.llm_gateway import RoutingLLMGateway  # noqa: E402 - load plugin after isolated test setup
from newGeYi.tests.test_gateway_failover import FakeStore  # noqa: E402 - load plugin after isolated test setup


def provider(name, kinds, priority):
    return {'name': name, 'endpoint': f'https://{name}.invalid/v1/chat/completions',
            'api_key': f'key-{name}', 'model': f'model-{name}', 'kinds': kinds,
            'priority': priority}


class RouteIsolationTest(unittest.TestCase):
    def test_comic_follows_live_selection_instead_of_cached_background_order(self):
        providers = [provider('first', ['chat', 'memory_curate'], 1) | {'model': 'gemini-first'},
                     provider('second', ['chat', 'memory_curate'], 2) | {'model': 'gemini-second'},
                     provider('manual', ['chat'], 3) | {'manual_only': True, 'model': 'gpt-4o'}]
        gateway = RoutingLLMGateway(FakeStore(), {
            'providers': providers, 'background_provider_order': ['second', 'first']})
        calls = []

        def accept(p, state, request, kind, session, **kwargs):
            calls.append((p.name, p.model))
            self.assertTrue(all(state is not other for _, other in gateway.foreground._pairs))
            return ModelResult(ok=True, model=p.model)

        gateway.background._call_provider = accept
        req = ModelRequest(messages=[], model='', provider_order=('second',), vision_required=True)
        self.assertTrue(gateway.chat(req, kind='comic').ok)
        gateway.foreground.switch_to('second')
        self.assertTrue(gateway.chat(req, kind='comic').ok)
        gateway.foreground.switch_to('manual')
        self.assertTrue(gateway.chat(req, kind='comic').ok)
        self.assertTrue(gateway.chat(req, kind='memory_curate').ok)
        gateway.reload({'providers': [providers[0] | {'model': 'gemini-updated'}]})
        self.assertTrue(gateway.chat(req, kind='comic').ok)
        self.assertEqual(calls, [('first', 'gemini-first'), ('second', 'gemini-second'),
                                 ('manual', 'gpt-4o'), ('second', 'gemini-second'), ('first', 'gemini-updated')])

    def test_comic_follows_automatic_chat_failover_without_switching_background(self):
        providers = [provider('one', ['chat', 'memory_curate'], 1) | {'model': 'gpt-4o'},
                     provider('two', ['chat', 'memory_curate'], 2) | {'model': 'gemini-second'}]
        gateway = RoutingLLMGateway(FakeStore(), {
            'providers': providers, 'background_provider_order': ['one', 'two'],
            'failover': {'fail_threshold': 1, 'failure_grace_seconds': 0},
        })
        first, state = gateway.foreground._pairs[0]
        gateway.foreground._mark_failure(first, state, 'http_401', 'chat')
        self.assertEqual(gateway.foreground._current_name, 'two')
        self.assertEqual(gateway.background._current_name, 'one')
        gateway.background._call_provider = lambda p, *a, **k: ModelResult(ok=True, model=p.model)
        req = ModelRequest(messages=[], model='', vision_required=True)
        self.assertEqual(gateway.chat(req, kind='comic').model, 'gemini-second')
        self.assertEqual(gateway.chat(req, kind='memory_curate').model, 'gpt-4o')

    def test_comic_text_only_chat_never_gets_image_requests(self):
        text = provider('text', ['chat'], 1)
        vision = provider('vision', ['memory_curate'], 2) | {'model': 'gemini-vision'}
        other = provider('other', ['memory_curate'], 3) | {'model': 'gpt-4o'}
        gateway = RoutingLLMGateway(FakeStore(), {'providers': [text, vision, other]})
        calls = []

        def accept(p, *args, **kwargs):
            calls.append(p.name)
            return ModelResult(ok=True, model=p.model)

        gateway.background._call_provider = accept
        self.assertTrue(gateway.chat(ModelRequest(messages=[], model=''), kind='comic').ok)
        req = ModelRequest(messages=[], model='', vision_required=True, provider_order=('other',))
        self.assertTrue(gateway.chat(req, kind='comic').ok)
        gateway.reload({'providers': [text]})
        self.assertEqual(gateway.chat(req, kind='comic').error_code, 'no_provider')
        self.assertEqual(calls, ['text', 'other'])

    def test_comic_failure_preserves_chat_health_and_uses_one_deadline(self):
        store = FakeStore()
        gateway = RoutingLLMGateway(store, {
            'providers': [provider('live', ['chat', 'memory_curate'], 1),
                          provider('backup', ['memory_curate'], 2)],
            'failover': {'full_cycles': 1, 'fail_threshold': 1, 'failure_grace_seconds': 0},
        })
        calls = []

        def respond(p, url, body, retries, *args, **kwargs):
            calls.append((p.name, kwargs.get('deadline', args[0] if args else None)))
            return ModelResult(ok=p.name == 'backup', model=p.model,
                               error_code='http_429' if p.name == 'live' else '')

        gateway.background._request_provider = respond
        req = ModelRequest(messages=[], model='', total_timeout_seconds=180, provider_order=('backup',))
        for _ in range(2):
            self.assertTrue(gateway.chat(req, kind='comic').ok)
        self.assertEqual([name for name, _ in calls], ['live', 'backup'] * 2)
        self.assertTrue(calls[0][1])
        self.assertEqual(calls[0][1], calls[1][1])
        self.assertEqual([call['kind'] for call in store.api_calls], ['comic'] * 4)
        self.assertEqual(gateway.foreground._current_name, 'live')
        self.assertTrue(gateway.foreground._pairs[0][1].healthy)
        self.assertEqual(gateway.foreground._pairs[0][1].fail_count, 0)
        self.assertFalse(gateway.background._pairs[0][1].healthy)

    def test_narrator_rides_the_foreground_lane_never_the_background_group(self):
        """旁白用前台模型组（骰主定）：不能被「未配置调用类型」拦下，也不能落到后台组。"""
        gw = RoutingLLMGateway(FakeStore(), {'providers': [
            provider('front', ['chat'], 1), provider('glm', ['memory_curate', 'scene', 'affection'], 2)]})
        attempted = []

        def attempt(provider_obj, _state, _req, _kind, _session, **_kwargs):
            attempted.append(provider_obj.name)
            return ModelResult(ok=True, text='旁白', model=provider_obj.model)

        gw.foreground._call_provider = attempt
        gw.background._call_provider = attempt
        result = gw.chat(ModelRequest(messages=[], model='ignored'), kind='narrator')
        self.assertTrue(result.ok, result.error_message)
        self.assertEqual(['front'], attempted)

    def test_explicit_background_order_overrides_legacy_pins_and_current(self):
        cfg = {
            'providers': [
                provider('front', ['chat'], 1),
                provider('glm', ['memory_curate', 'scene', 'affection'], 90),
                provider('relay', ['memory_curate', 'scene', 'affection'], 80),
                provider('official', ['memory_curate', 'scene', 'affection'], 2),
                provider('extra-backup', ['scene'], 1),
            ],
            'background_provider_order': ['glm', 'relay', 'official'],
            'curate_provider': 'official', 'scene_provider': 'official',
            'affection_provider': 'official',
        }
        gw = RoutingLLMGateway(FakeStore(), cfg)
        gw.background._current_name = 'official'
        names = [p.name for p, _ in gw.background._ordered_pairs('scene')]
        self.assertEqual(names, ['glm', 'relay', 'official'])
        self.assertNotIn('extra-backup', names)
        self.assertEqual(gw.foreground.provider_names(), ['front'])
        attempted = []

        def attempt(provider_obj, _state, _req, _kind, _session, **_kwargs):
            attempted.append(provider_obj.name)
            if provider_obj.name == 'glm':
                return ModelResult(ok=False, error_code='http_500')
            return ModelResult(ok=True, text='ok', model=provider_obj.model)

        gw.background._call_provider = attempt
        result = gw.chat(ModelRequest(messages=[], model='ignored'), kind='scene')
        self.assertTrue(result.ok)
        self.assertEqual(attempted, ['glm', 'relay'])

    def test_backend_all_down_soft_selects_official_then_recovers_to_glm(self):
        providers = [provider('front', ['chat'], 1),
                     provider('glm', ['scene', 'memory_curate'], 2),
                     provider('relay', ['scene', 'memory_curate'], 3),
                     provider('official', ['scene', 'memory_curate'], 4)]
        gw = RoutingLLMGateway(FakeStore(), {
            'providers': providers,
            'background_provider_order': ['glm', 'relay', 'official'],
            'failover': {'lock_last_resort': True, 'retry_before_hold_seconds': 0,
                         'full_cycles': 1, 'cooldown_base_seconds': 0,
                         'failure_grace_seconds': 0, 'fail_threshold': 1},
        })
        self.assertTrue(gw.foreground.config['failover']['lock_last_resort'])
        attempted = []

        def fail_all(provider_obj, _state, _req, _kind, _session, **_kwargs):
            attempted.append(provider_obj.name)
            return ModelResult(ok=False, error_code='http_500')

        gw.background._call_provider = fail_all
        request = ModelRequest(messages=[], model='ignored')
        result = gw.chat(request, kind='scene')
        self.assertFalse(result.ok)
        self.assertEqual(attempted, ['glm', 'relay', 'official'])
        self.assertEqual(gw.background._current_name, 'official')
        self.assertEqual(gw.background._hold_name, '')
        self.assertEqual(gw.foreground._current_name, 'front')
        self.assertTrue(gw.foreground.config['failover']['lock_last_resort'])

        for _provider, state in gw.background._pairs:
            state.healthy = True
            state.fail_count = 0
            state.cooldown_until = 0
        recovered_attempts = []

        def recover_first(provider_obj, _state, _req, _kind, _session, **_kwargs):
            recovered_attempts.append(provider_obj.name)
            return ModelResult(ok=True, text='recovered', model=provider_obj.model)

        gw.background._call_provider = recover_first
        result = gw.chat(request, kind='scene')
        self.assertTrue(result.ok)
        self.assertEqual(recovered_attempts, ['glm'])
        self.assertEqual(gw.background._hold_name, '')
        self.assertEqual(gw.foreground._current_name, 'front')

    def test_lanes_persist_switch_and_health_independently(self):
        store = FakeStore()
        cfg = {'providers': [provider('front-a', ['chat'], 1),
                             provider('front-b', ['chat'], 2),
                             provider('back-a', ['memory_curate', 'scene'], 1),
                             provider('back-b', ['memory_curate', 'scene'], 2)]}
        gw = RoutingLLMGateway(store, cfg)
        gw.foreground.switch_to('front-b')
        gw.background.switch_to('back-b')
        self.assertEqual(store.get_setting('gw.foreground.current'), 'front-b')
        self.assertEqual(store.get_setting('gw.background.current'), 'back-b')
        restored = RoutingLLMGateway(store, cfg)
        self.assertEqual(restored.foreground._current_name, 'front-b')
        self.assertEqual(restored.background._current_name, 'back-b')
        self.assertNotEqual(restored.foreground._history, restored.background._history)

    def test_chat_only_cannot_satisfy_background_and_invalid_order_fails_closed(self):
        request = ModelRequest(messages=[{'role': 'user', 'content': 'x'}], model='m')
        chat_only = RoutingLLMGateway(FakeStore(), {'providers': [provider('front', ['chat'], 1)]})
        result = chat_only.chat(request, kind='memory_curate')
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, 'no_provider')
        self.assertEqual(chat_only.foreground.provider_names(), ['front'])

        invalid = RoutingLLMGateway(FakeStore(), {
            'providers': [provider('front', ['chat'], 1), provider('back', ['scene'], 2)],
            'background_provider_order': ['missing'],
        })
        result = invalid.chat(request, kind='scene')
        self.assertFalse(result.ok)
        self.assertIn('missing', result.error_message)
        self.assertEqual(invalid.foreground.provider_names(), ['front'])
        self.assertIn('missing', invalid.background.status_text())

        empty = RoutingLLMGateway(FakeStore(), {'providers': [],
                                                 'background_provider_order': ['back']})
        result = empty.chat(request, kind='scene')
        self.assertFalse(result.ok)
        self.assertIn('back', result.error_message)

        non_array = RoutingLLMGateway(FakeStore(), {'providers': [provider('front', ['chat'], 1)],
                                                     'background_provider_order': 'front'})
        result = non_array.chat(request, kind='scene')
        self.assertFalse(result.ok)
        self.assertIn('必须是', result.error_message)

        manual = provider('manual-back', ['scene'], 2)
        manual['manual_only'] = True
        manual_order = RoutingLLMGateway(FakeStore(), {'providers': [provider('front', ['chat'], 1), manual],
                                                        'background_provider_order': ['manual-back']})
        result = manual_order.chat(request, kind='scene')
        self.assertFalse(result.ok)
        self.assertIn('manual_only', result.error_message)

    def test_backend_timeouts_are_health_failures_but_legacy_exemption_remains(self):
        cfg = {'providers': [provider('front', ['chat'], 1),
                             provider('back', ['scene'], 2)]}
        gw = RoutingLLMGateway(FakeStore(), cfg)
        self.assertFalse(gw.background._health_exempt('scene', 'timeout'))
        self.assertFalse(gw.background._health_exempt('memory_curate', 'connection_error'))
        # Directly constructed gateway keeps the historical curation exemption.
        from newGeYi.providers.llm_gateway import LLMGateway
        legacy = LLMGateway(FakeStore(), cfg)
        self.assertTrue(legacy._health_exempt('memory_curate', 'timeout'))

    def test_background_provider_kind_is_strict_within_lane(self):
        cfg = {'providers': [provider('chat-memory', ['chat', 'memory_curate'], 1),
                             provider('scene-only', ['scene'], 2)]}
        gw = RoutingLLMGateway(FakeStore(), cfg)
        self.assertEqual([p.name for p, _ in gw.background._ordered_pairs('scene')], ['scene-only'])
        self.assertEqual([p.name for p, _ in gw.background._ordered_pairs('memory_curate')],
                         ['chat-memory'])
        self.assertEqual(gw.background._ordered_pairs('affection'), [])

    def test_unknown_call_kind_fails_closed(self):
        gw = RoutingLLMGateway(FakeStore(), {'providers': [provider('front', None, 1)]})
        result = gw.chat(ModelRequest(messages=[], model='m'), kind='future_background_job')
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, 'no_provider')

    def test_legacy_generic_config_keeps_both_routes_with_separate_state(self):
        cfg = {'providers': [provider('legacy-generic', None, 1)],
               'failover': {'lock_last_resort': True}}
        gw = RoutingLLMGateway(FakeStore(), cfg)
        self.assertEqual(gw.foreground.provider_names(), ['legacy-generic'])
        self.assertEqual(gw.background.provider_names(), ['legacy-generic'])
        self.assertIsNot(gw.foreground._pairs[0][1], gw.background._pairs[0][1])
        self.assertTrue(gw.foreground.config['failover']['lock_last_resort'])
        self.assertFalse(gw.background.config['failover']['lock_last_resort'])


if __name__ == '__main__':
    unittest.main()
