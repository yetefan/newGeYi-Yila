"""Fork-specific upgrade contracts: isolation, corrections, ready events, turn metadata."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import json
import tempfile
import unittest

from newGeYi.memory.repository import MemoryRepository
from newGeYi.models import IncomingMessage, SessionKey
from newGeYi.relationship.stages import EVENTS, load_event_catalog, build_relation_block
from newGeYi.relationship.state import Params, params_from_config
from newGeYi.storage.database import SQLiteStore


class MemoryVisibilityAndCorrectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='yila_correction_contract_')
        self.addCleanup(self.tmp.cleanup)
        self.store = SQLiteStore(str(Path(self.tmp.name) / 'state.db'))
        self.addCleanup(self.store.close)
        self.config = {'memory_private_enabled': True, 'memory_private_to_group': False,
                       'memory_cross_group_enabled': True, 'galgame_enabled': True}
        self.repo = MemoryRepository(self.store, self.config)
        self.stage_allows_cross = False
        self.repo.relation_policy = lambda msg: {'cross': self.stage_allows_cross}
        self.msg = IncomingMessage(
            SessionKey('bot','qq','onebot','private','-','123456'), '1', '123456', '测试用户',
            '我的记忆', '我的记忆', False, False, None, None, 1, False)
        self.session = self.msg.session.as_text()
        self.group = SessionKey('bot','qq','onebot','group','-','555555').as_text()
        self.own = self.store.add_user_fact(self.session,'123456','喜欢红茶',keywords=['旧同义词'])
        self.public = self.store.add_user_fact(self.group,'123456','喜欢散步')
        self.global_fact = self.store.add_user_fact('global','123456','喜欢音乐')
        self.foreign = self.store.add_user_fact(self.session,'654321','别人的事实')

    def ids(self):
        return {row['id'] for row in self.repo.visible_user_facts(self.msg)}

    def test_relation_gate_cannot_be_bypassed_by_explicit_sharing(self):
        self.repo.set_share_override(self.session, True)
        self.assertEqual(self.ids(), {self.own})
        self.assertIsNone(self.repo.snapshot_user_fact_correction(self.msg, self.public))
        self.stage_allows_cross = True
        self.assertEqual(self.ids(), {self.own,self.public,self.global_fact})

    def test_share_off_still_applies_after_relation_unlock(self):
        self.stage_allows_cross = True
        self.repo.set_share_override(self.session, False)
        self.assertEqual(self.ids(), {self.own})

    def test_unbound_relation_callback_is_fail_closed(self):
        self.repo.relation_policy = None
        self.assertEqual(self.ids(), {self.own})

    def test_missing_foreign_or_out_of_scope_facts_are_not_editable(self):
        for fid in (self.foreign, self.public, 999999):
            self.assertIsNone(self.repo.snapshot_user_fact_correction(self.msg, fid))
            self.assertEqual(self.repo.expire_visible_user_fact(self.msg, fid), 'forbidden')

    def test_correction_updates_normalization_drops_old_keywords_and_invalidates_tasks(self):
        snap = self.repo.snapshot_user_fact_correction(self.msg,self.own)
        epoch = self.store.forget_epoch()
        self.assertEqual(self.repo.confirm_user_fact_correction(self.msg,snap,'喜欢绿茶'),'ok')
        row = self.repo.visible_user_facts(self.msg)[0]
        self.assertEqual(row['fact'],'喜欢绿茶')
        self.assertFalse(row['keywords'])
        self.assertIsNone(self.store.find_user_fact(self.session,'123456','喜欢红茶'))
        self.assertIsNotNone(self.store.find_user_fact(self.session,'123456','喜欢绿茶'))
        self.assertGreater(self.store.forget_epoch(),epoch)
        self.assertGreater(self.store.forget_generation(self.session,'123456'),snap['generation'])
        self.assertEqual(self.repo.confirm_user_fact_correction(self.msg,snap,'再次修改'),'stale')

    def test_permission_rechecked_when_share_changes_before_confirmation(self):
        self.stage_allows_cross = True
        snap = self.repo.snapshot_user_fact_correction(self.msg,self.public)
        self.repo.set_share_override(self.session,False)
        self.assertEqual(self.repo.confirm_user_fact_correction(self.msg,snap,'修改后的事实'),'forbidden')

    def test_epoch_change_after_forget_rejects_snapshot(self):
        snap = self.repo.snapshot_user_fact_correction(self.msg,self.own)
        self.store.set_setting('memory.forget_epoch',self.store.forget_epoch()+1)
        self.assertEqual(self.repo.confirm_user_fact_correction(self.msg,snap,'修改后的事实'),'stale')

    def test_duplicate_is_rejected_without_advancing_generation(self):
        self.store.add_user_fact(self.session,'123456','喜欢绿茶')
        snap = self.repo.snapshot_user_fact_correction(self.msg,self.own)
        self.assertEqual(self.repo.confirm_user_fact_correction(self.msg,snap,'喜欢绿茶'),'duplicate')
        self.assertEqual(self.store.forget_epoch(),snap['forget_epoch'])

    def test_snapshot_cannot_be_reused_by_another_sender_or_session(self):
        snap = self.repo.snapshot_user_fact_correction(self.msg,self.own)
        foreign = replace(self.msg,sender_id='654321')
        self.assertEqual(self.repo.confirm_user_fact_correction(foreign,snap,'修改'),'forbidden')
        other = replace(self.msg,session=SessionKey('otherbot','qq','onebot','private','-','123456'))
        self.assertEqual(self.repo.confirm_user_fact_correction(other,snap,'修改'),'forbidden')

    def test_stale_page_cannot_delete_changed_fact(self):
        self.assertEqual(self.repo.expire_visible_user_fact(self.msg,self.own,expected_fact='旧页面'),'stale')
        self.assertEqual(self.repo.expire_visible_user_fact(self.msg,self.own,expected_fact='喜欢红茶'),'ok')
        self.assertNotIn(self.own,self.ids())
        self.assertIn(self.public,{r['id'] for r in self.store.list_user_facts(self.group,'123456')})

    def test_group_does_not_receive_private_memory_without_reverse_permission(self):
        group_msg = replace(self.msg,session=SessionKey('bot','qq','onebot','group','-','555555'),is_group=True)
        self.assertNotIn(self.own,{r['id'] for r in self.repo.visible_user_facts(group_msg)})
        self.config['memory_private_to_group']=True
        self.assertIn(self.own,{r['id'] for r in self.repo.visible_user_facts(group_msg)})


class EventReadinessAndForkPolicyTest(unittest.TestCase):
    def test_default_policy_preserves_existing_ab_and_fork_numbers(self):
        p=Params()
        self.assertEqual(p.event_stages,{4:'A',5:'B'})
        self.assertEqual(p.thresholds,(0,15,50,110,190,280))
        self.assertEqual(p.min_days,(0,1,3,7,14,21))
        self.assertEqual(p.daily_cap,(12,12,12,10,9,8))
        self.assertEqual(p.tag_daily_limit,2)
        self.assertEqual(set(EVENTS),{'A','B'})

    def test_unready_or_incomplete_event_does_not_replace_default_gates(self):
        for item in ({'title':'标题','guide':'测试说明','judge_criteria':'完成条件'},
                     {'ready':True,'title':'标题','guide':'测试说明'}):
            config={'relationship_event_texts':{'C':item},'galgame_event_stages':{'1':'C'}}
            self.assertNotIn('C',load_event_catalog(config))
            self.assertEqual(params_from_config(config).event_stages,{4:'A',5:'B'})

    def test_ready_external_event_is_used_in_prompt_only_when_selected(self):
        entry={'ready':True,'title':'用户提供的事件','guide':'用户提供的演出说明',
               'judge_criteria':'用户提供的完成判据','opener':'用户提供的开场白'}
        config={'relationship_event_texts':{'C':entry},'galgame_event_stages':{'1':'C'}}
        events=load_event_catalog(config)
        self.assertEqual(params_from_config(config).event_stages,{1:'C',4:'A',5:'B'})
        self.assertNotIn(entry['guide'],build_relation_block(0,event_key='C'))
        self.assertIn(entry['guide'],build_relation_block(0,event_key='C',event_catalog=events))
        self.assertEqual(events['C']['opener'],entry['opener'])
        self.assertNotIn('C',EVENTS,'external catalog must not mutate global defaults')

    def test_default_role_prose_has_no_foreign_world_or_stale_family_name(self):
        from newGeYi.relationship.judge import JUDGE_SYSTEM
        from newGeYi.memory.immersion import IMMERSION_CLAUSE
        text=JUDGE_SYSTEM+IMMERSION_CLAUSE+''.join(str(e) for e in EVENTS.values())
        for word in ('歌伊','清泉镇','逐影','雷恩家族','怪物潮','教会'):
            self.assertNotIn(word,text)


class ConfigurableDisclosureTest(unittest.TestCase):
    def setUp(self):
        from newGeYi.relationship.service import RelationshipService
        from types import SimpleNamespace
        self.tmp = tempfile.TemporaryDirectory(prefix='yila_disclosure_contract_')
        self.store = SQLiteStore(str(Path(self.tmp.name) / 'state.db'))
        self.config = {'galgame_enabled': True, 'galgame_shadow': False,
                       'galgame_owner_exempt': False,
                       'galgame_event_stages': {'4': 'F', '5': 'B'},
                       'relationship_event_texts': {'F': {
                           'ready': True, 'title': '合成旧信事件',
                           'guide': '仅依据这份测试记录讲述旧信。',
                           'judge_criteria': '已讲述旧信且收到随后回应。',
                           'disclosure_patterns': ['我把旧信', '收进抽屉'],
                       }}}
        class Gateway:
            def chat(self, *args, **kwargs):
                return SimpleNamespace(ok=True, text=json.dumps({
                    'delta': 0, 'tag': 'neutral', 'advance_level': 0,
                    'mood': '', 'event_done': True, 'event_deferred': False, 'note': ''}))
        self.service = RelationshipService(self.config, self.store, Gateway())
        self.uid = '123456'
        self.msg = IncomingMessage(
            SessionKey('bot','qq','onebot','private','-',self.uid), '1', self.uid, '测试用户',
            '我愿意听你说这封信', '我愿意听你说这封信', False, False, None, None, 1, False)
        self.service.force_stage(self.uid,3)
        rel=self.service.load(self.uid)
        rel.affection=190
        rel.days_active=14
        rel.flags.update(pending_event='F',event_turns=3)
        self.service.save(rel)

    def tearDown(self):
        self.service._pool.submit(self.store.close).result(timeout=5)
        self.service._pool.shutdown(wait=True)
        self.store.close()
        self.tmp.cleanup()

    def reply(self, text, reply, at, received=None):
        incoming=replace(self.msg,text=text,raw_text=text,received_at=at if received is None else received)
        self.service.after_reply(incoming,reply,history=(),now=at,delivered_at=at)
        self.service._pool.submit(lambda: None).result(timeout=5)
        return self.service.load(self.uid)

    def test_non_geyi_disclosure_then_response_can_complete(self):
        first=self.reply('我愿意听你说这封信','我把旧信收进抽屉了。',100)
        self.assertEqual(first.stage,3,'the input preceding disclosure cannot complete it')
        self.assertEqual(first.flags.get('event_F_disclosure'),'我把旧信收进抽屉了。')
        final=self.reply('谢谢你愿意讲给我听','嗯，谢谢你听我说。',101)
        self.assertEqual(final.stage,4)
        self.assertTrue(final.flags.get('event_F_done'))

    def test_unrevealed_or_prequeued_input_cannot_complete_disclosure_event(self):
        rel=self.reply('我愿意听你说这封信','今天读了一会儿书。',99)
        self.assertEqual(rel.stage,3)
        self.assertFalse(rel.flags.get('event_F_disclosure'))
        self.reply('你可以慢慢讲','我把旧信收进抽屉了。',100)
        rel=self.reply('这是提前排队的另一条消息','嗯。',101,received=99)
        self.assertEqual(rel.stage,3)
        self.assertFalse(rel.flags.get('event_F_done'))
        self.assertEqual(rel.flags.get('event_F_response_turns'),0)

    def test_event_without_patterns_uses_generic_criteria(self):
        del self.config['relationship_event_texts']['F']['disclosure_patterns']
        rel=self.reply('谢谢你愿意把信的事情告诉我','嗯，我也愿意告诉你。',100)
        self.assertEqual(rel.stage,4,'no author-specific childhood regex is implied')

    def test_invalid_patterns_do_not_silently_disable_required_gate(self):
        self.config['relationship_event_texts']['F']['disclosure_patterns']=['[invalid']
        self.assertNotIn('F',load_event_catalog(self.config))
        self.assertEqual(params_from_config(self.config).event_stages,{4:'A',5:'B'})


class ConcurrentTurnMetadataTest(unittest.TestCase):
    def test_sequence_allocation_is_atomic_and_metadata_survives(self):
        with tempfile.TemporaryDirectory(prefix='yila_turn_contract_') as temp:
            store=SQLiteStore(str(Path(temp)/'state.db'))
            def write_turn(index):
                try:
                    return store.add_turn('test:session','user',str(index),metadata={'index':index})
                finally:
                    store.close()
            with ThreadPoolExecutor(max_workers=6) as pool:
                seqs=list(pool.map(write_turn,range(40)))
            self.assertEqual(len(set(seqs)),40)
            rows=store.recent_turns('test:session',100)
            self.assertEqual(len(rows),40)
            self.assertEqual({row['metadata']['index'] for row in rows},set(range(40)))
            store.close()

    def test_outer_transaction_rollback_also_rolls_back_turn(self):
        with tempfile.TemporaryDirectory(prefix='yila_turn_rollback_') as temp:
            store=SQLiteStore(str(Path(temp)/'state.db'))
            try:
                with self.assertRaises(RuntimeError):
                    with store.transaction():
                        store.add_turn('test:session','user','应回滚',metadata={'space_id':'story:test'})
                        raise RuntimeError('rollback')
                self.assertEqual(store.recent_turns('test:session'),[])
            finally:
                store.close()
