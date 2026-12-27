"""Offline role profile boundaries; runtime state is redirected before package import."""
import os
import tempfile
import unittest
os.environ.setdefault('GEYI_DATA_DIR', tempfile.mkdtemp(prefix='yila_profile_test_'))
from newGeYi.routing.private_active_compose import load_private_active_profile, ProactiveComposer, pick_seed, build_messages
from newGeYi.routing.private_active import PrivateActivePlanner, PrivateActiveService
from newGeYi.tests.test_private_active_profile_fixture import profile_config
from newGeYi.tests.test_private_active import FakeStore, FakeRuntime, SESSION, UID, BASE, HOUR
from newGeYi.runtime.narrator import NARRATOR_SYSTEM, validate_narration


class ProfileBoundaryTest(unittest.TestCase):
    def test_missing_or_wrong_profile_disables_service_and_composer(self):
        for profile in (None, {}, [], 'file.json'):
            cfg = {'private_active_enabled': True, 'private_active_profile': profile}
            planner = PrivateActivePlanner(FakeStore(), cfg)
            self.assertFalse(planner.enabled())
            self.assertIn('资料', planner.profile_error() if isinstance(profile, (dict,type(None))) else '资料')
            self.assertIsNone(planner.decide(SESSION, UID, 'chat', 5, now=BASE, silence=100*HOUR)[0])
            runtime = FakeRuntime(**cfg)
            runtime.config.update(cfg)
            runtime.gateway = object()
            self.assertFalse(ProactiveComposer(runtime).enabled())
            self.assertEqual([], PrivateActiveService(runtime, cfg).tick(now=BASE))

    def test_profile_removed_before_delivery_cannot_send_stale_text(self):
        runtime = FakeRuntime(private_active_enabled=True)
        service = PrivateActiveService(runtime, runtime.config)
        runtime.config['private_active_profile'] = {}
        from newGeYi.tests.test_private_active import _msg
        self.assertFalse(service._deliver(_msg(''), '旧计划', 'chat'))
        self.assertEqual([], runtime.replies)

    def test_validated_owned_copy_and_periods(self):
        cfg = profile_config()
        profile, error = load_private_active_profile(cfg)
        self.assertEqual('', error)
        cfg['private_active_profile']['seeds'][0]['text'] = 'changed'
        self.assertNotEqual('changed', profile['seeds'][0][1])
        self.assertEqual(('', ''), pick_seed(9, seeds=()))
        self.assertEqual(('', ''), pick_seed(9, seeds=(('x','a','evening'),)))

    def test_rejects_partial_empty_and_invalid_structures(self):
        changes = [
            ('seeds', []), ('seeds', [{'id':'same','text':'x','when':'any'}]*2),
            ('seeds', [{'id':'x','text':'x','when':'night'}]),
            ('seeds', [{'id':'x','text':'x','when':'any','extra':1}]),
            ('templates', {'1':'only {commitment}'}), ('generic_templates', {'4':[], '5':['x']}),
            ('styles', []), ('stage_tone', {'4':'x'}), ('world_rule', 1),
        ]
        for key, value in changes:
            with self.subTest(key=key,value=value):
                cfg = profile_config()
                cfg['private_active_profile'][key]=value
                self.assertTrue(load_private_active_profile(cfg)[1])
        cfg=profile_config()
        cfg['private_active_profile']['surprise']=True
        self.assertTrue(load_private_active_profile(cfg)[1])

    def test_template_fields_are_exact_without_object_access_or_format_specs(self):
        for bad in ('{commitment.__class__}', '{commitment[0]}', '{commitment!r}', '{commitment:>9}',
                    '{unknown}', '{0}', '{}', '{commitment', 'missing slot'):
            cfg=profile_config()
            cfg['private_active_profile']['templates']['1']=bad
            self.assertTrue(load_private_active_profile(cfg)[1],bad)
        cfg=profile_config()
        cfg['private_active_profile']['generic_templates']['4']=['{episode}']
        self.assertTrue(load_private_active_profile(cfg)[1])

    def test_no_unconverted_event_opener_is_available(self):
        cfg=profile_config()
        cfg.pop('relationship_event_texts')
        cfg['private_active_enabled']=True
        p=PrivateActivePlanner(FakeStore(),cfg)
        state={'pending_event':'F','event_started_at':BASE-100*HOUR}
        self.assertEqual((None,'no_event'),p.decide_event(SESSION,UID,'chat',3,state,now=BASE))
        cfg['relationship_event_texts']={'F':{'ready':True,'title':'测试','guide':'测试演出','judge_criteria':'认真回应','opener':'只用转换后的开场'}}
        self.assertEqual(('F','只用转换后的开场'),p.decide_event(SESSION,UID,'chat',3,state,now=BASE))

    def test_generic_prompt_does_not_invent_foreign_world(self):
        messages=build_messages('你是伊菈。',4,'用户提供的小事',{},'',[],[],BASE,72)
        text=messages[0]['content']
        for foreign in ('歌伊','清泉镇','你的世界没有手机'):
            self.assertNotIn(foreign,text)
        self.assertIn('用户提供的小事',text)


class NarratorIdentityTest(unittest.TestCase):
    def test_narrator_uses_supplied_world_and_rejects_yila_speech(self):
        for foreign in ('歌伊','清泉镇','院长不批','小修女'):
            self.assertNotIn(foreign,NARRATOR_SYSTEM)
        self.assertIn('世界资料',NARRATOR_SYSTEM)
        self.assertTrue(validate_narration('伊菈轻声说：我们出发吧。',stage=5,gated_terms=[],allowed_text=''))
        self.assertTrue(validate_narration('伊菈的内心有些忐忑。',stage=5,gated_terms=[],allowed_text=''))
        self.assertEqual('',validate_narration('窗外起了风，树叶轻轻响起来。',stage=5,gated_terms=[],allowed_text=''))

class ActiveQuotaRaceTest(unittest.TestCase):
    def race(self, event_mode, accepted):
        import threading
        import types
        from newGeYi.runtime.private_gate import PrivateGate
        from newGeYi.tests.test_private_active import FakeRelationship, _msg
        runtime = FakeRuntime(private_active_enabled=True, private_active_llm_enabled=False,
                              private_daily_quota=1, private_daily_quota_global=1,
                              private_min_interval=0, private_burst_max=0)
        gate = PrivateGate(runtime.store, runtime.config)
        runtime.private_gate = gate
        entered_send, release_send = threading.Event(), threading.Event()
        passive_attempted, passive_done = threading.Event(), threading.Event()
        outcomes, errors = {}, []
        real_lock = gate._lock

        class ObservedRLock:
            def __enter__(self):
                if threading.current_thread().name == 'passive-competitor':
                    passive_attempted.set()
                real_lock.acquire()
                return self
            def __exit__(self, *_):
                real_lock.release()

        gate._lock = ObservedRLock()
        attempts = []
        runtime.relationship = FakeRelationship(stage=3 if event_mode else 4,
                                                pending_event='F' if event_mode else '')
        if event_mode:
            runtime.relationship.proactive_state = lambda uid: {
                'stage': 3, 'pending_event': 'F', 'event_started_at': BASE - 100 * HOUR,
                'event_turns': 0, 'event_attempts': 0, 'event_last_at': 0}
            runtime.relationship.mark_event_attempt = lambda uid, now: attempts.append(uid)
        service = PrivateActiveService(runtime, runtime.config, runtime.episodes)
        msg = _msg('今天聊过了')
        service._space_of = lambda session: 'chat'
        service.planner.note_user_message(SESSION, '嗯', now=BASE - 100 * HOUR)

        def reply(_msg, text):
            entered_send.set()
            if not release_send.wait(2):
                raise TimeoutError('test release missing')
            runtime.replies.append(text)
            return types.SimpleNamespace(accepted=accepted, error='')
        runtime.reply = reply

        def active():
            try:
                outcomes['active'] = service._tick_one(SESSION, msg, BASE)
            except BaseException as exc:
                errors.append(exc)

        def passive():
            try:
                # The production passive queue uses the same gate lock around allow/commit.
                with gate._lock:
                    allowed, why = gate.allow(msg, check_trigger=False)
                    outcomes['passive'] = (allowed, why)
                    if allowed:
                        gate.commit(SESSION)
            except BaseException as exc:
                errors.append(exc)
            finally:
                passive_done.set()

        active_thread = threading.Thread(target=active, name='active-delivery')
        passive_thread = threading.Thread(target=passive, name='passive-competitor')
        active_thread.start()
        try:
            self.assertTrue(entered_send.wait(2), 'active never entered send')
            passive_thread.start()
            self.assertTrue(passive_attempted.wait(2), 'passive never attempted gate lock')
            self.assertFalse(passive_done.wait(.05), 'passive raced through an uncommitted active send')
        finally:
            release_send.set()
            active_thread.join(2)
            if passive_thread.ident is not None:
                passive_thread.join(2)
        self.assertFalse(active_thread.is_alive())
        self.assertFalse(passive_thread.is_alive())
        self.assertEqual([], errors)
        self.assertEqual(1, gate.used_today(SESSION))
        self.assertEqual(1, gate.used_today_global())
        if accepted:
            self.assertTrue(outcomes['active'])
            self.assertEqual((False, 'quota_user'), outcomes['passive'])
            self.assertEqual([UID] if event_mode else [], attempts)
        else:
            self.assertEqual('', outcomes['active'])
            self.assertEqual((True, ''), outcomes['passive'])
            self.assertEqual([], attempts)

    def test_periodic_send_reserves_last_quota_until_accepted_commit(self):
        self.race(event_mode=False, accepted=True)

    def test_event_send_reserves_last_quota_until_accepted_commit(self):
        self.race(event_mode=True, accepted=True)

    def test_rejected_periodic_send_releases_last_quota_to_passive(self):
        self.race(event_mode=False, accepted=False)

    def test_rejected_event_send_releases_last_quota_to_passive(self):
        self.race(event_mode=True, accepted=False)


if __name__=='__main__':
    unittest.main()
