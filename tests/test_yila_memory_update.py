"""伊菈本地记忆改动的离线用例。只用虚构发言、替身网关和内存数据库。"""
from dataclasses import replace
from types import SimpleNamespace
import json
import time
import unittest

from newGeYi.memory.curator import MemoryCurator
from newGeYi.memory.repository import MemoryRepository
from newGeYi.memory.retrieval import previous_question
from newGeYi.memory import immersion, spaces, story_recap
from newGeYi.models import IncomingMessage, ModelResult, SessionKey
from newGeYi.routing.commands import CommandRouter
from newGeYi.storage.database import SQLiteStore


class MemoryUpdate(unittest.TestCase):
    def setUp(self):
        self.db = SQLiteStore(':memory:')
        self.addCleanup(self.db.close)
        session = SessionKey('test', 'qq', 'onebot', 'group', '-', '8')
        self.key = session.as_text()
        self.msg = IncomingMessage(session, 'm', '1', '甲', '然后呢？', '', True, True, None, None)
        self.cfg = {'memory_inject_facts': 1}
        self.repo = MemoryRepository(self.db, self.cfg)
        self.curator = MemoryCurator(self.cfg, self.db, SimpleNamespace())

    def say(self, uid, line, space='chat'):
        return self.db.buffer_append(self.key, 'user', line, uid,
                                     metadata={'space_id': space, 'sender_id': uid})

    def process(self, items, expire=()):
        def model(request, **kwargs):
            result = {'user_facts': items, 'expired_fact_ids': list(expire)}
            return ModelResult(ok=True, text=json.dumps(result, ensure_ascii=False))
        self.curator.gateway.chat = model
        stats = self.curator.run_once(self.key)
        self.assertEqual(stats['error'], '')
        return stats

    def test_consumes_all_25_and_leaves_no_gap(self):
        items = []
        for i in range(25):
            uid = str(i+1)
            line = f'我收藏第{i}套明信片'
            rid = self.say(uid, line)
            items.append(dict(user_id=uid, fact=line[1:], quote=line, source_record_id=rid))
        self.assertEqual(self.process(items)['facts'], len(items))
        self.assertEqual(self.curator.cursor(self.key), rid)
        self.assertEqual(self.db.count_user_facts(self.key), 25)
        self.assertEqual(self.db.buffer_pending(self.key, rid), 0)

    def test_requires_matching_speaker_text_and_polarity(self):
        line = '我喜欢蓝莓'
        rid = self.say('1', line)
        self.say('2', '我喜欢苹果')
        negated = self.say('1', '我不喜欢椰子')
        third = self.say('1', '我朋友喜欢龙眼')
        a = dict(user_id='1', fact='喜欢蓝莓', quote=line, source_record_id=rid)
        items = [a, dict(a, user_id='2'), dict(user_id='2', fact='喜欢蓝莓'),
                 dict(a, quote='我喜欢西瓜'), dict(a, source_record_id=True),
                 dict(a, quote='喜欢椰子', fact='喜欢椰子', source_record_id=negated),
                 dict(a, quote='喜欢龙眼', fact='喜欢龙眼', source_record_id=third),
                 dict(a, quote='', fact='喜欢香蕉')]
        result = self.process(items)
        self.assertEqual((result['facts'], result['refused']), (1, 7))
        self.assertEqual(self.db.list_user_facts(self.key, '2'), [])

    def test_quote_with_final_punctuation_and_legacy_negation(self):
        line = '我朋友喜欢龙眼。我喜欢蓝莓！我不喜欢椰子。'
        rid = self.say('1', line)
        result = self.process([
            dict(user_id='1', fact='喜欢蓝莓', quote='我喜欢蓝莓！', source_record_id=rid),
            dict(user_id='1', fact='喜欢椰子'), dict(user_id='1', fact='喜欢龙眼'),
            dict(user_id='1', fact='喜欢椰子', quote='喜欢椰子。', source_record_id=rid),
        ])
        self.assertEqual((result['facts'], result['refused']), (1, 3))
        self.assertTrue(self.db.find_user_fact(self.key, '1', '喜欢蓝莓'))

    def test_expiry_needs_live_replacement_in_same_scope_for_same_owner(self):
        ids = [self.db.add_user_fact(key, uid, '喜欢喝红茶', source=source)
               for key, uid, source in ((self.key, '1', 'inferred'), (self.key, '2', 'inferred'),
                                        ('global', '1', 'inferred'), (self.key, '1', 'explicit'))]
        self.say('2', '今天休息')
        line = '我不再喝红茶，改喝乌龙茶了'
        rid = self.say('1', line)
        item = dict(user_id='1', fact='喜欢喝乌龙茶', source_record_id=rid, quote=line)
        self.assertEqual(self.process([item], ids)['expired'], 1)
        active = {r['id'] for r in self.db.list_user_facts(self.key, limit=20)}
        self.assertNotIn(ids[0], active)
        self.assertTrue({ids[1], ids[3]} <= active)
        self.assertTrue(self.db.find_user_fact('global', '1', '喜欢喝红茶'))

    def test_claim_alone_cannot_expire_and_omitted_ids_are_ineligible(self):
        ids = set()
        for n in range(13):
            for i in range(5):
                ids.add(self.db.add_user_fact(self.key, str(n), f'藏书{i}'))
            self.say(str(n), '周末看书')
        text, offered = self.curator._known_facts_block(self.key, {str(n) for n in range(13)})
        self.assertEqual(len(offered), 60)
        self.assertTrue(all(f'[ID={fid}]' in text for fid in offered))
        self.assertTrue(all(f'[ID={fid}]' not in text for fid in ids - offered))
        self.assertEqual(self.process([], ids)['expired'], 0)
        self.assertEqual(self.db.count_user_facts(self.key), 65)

    def test_change_in_number_or_negation_is_not_a_duplicate(self):
        self.cfg['memory_fuzzy_dedup_threshold'] = 0.3
        self.db.add_user_fact(self.key, '1', '每天早上八点上班')
        self.db.add_user_fact(self.key, '1', '喜欢喝咖啡')
        items = []
        for line, fact in [('我现在每天早上九点上班', '每天早上九点上班'), ('我不喜欢喝咖啡', '不喜欢喝咖啡')]:
            items.append(dict(user_id='1', fact=fact, source_record_id=self.say('1', line), quote=line))
        self.assertEqual(self.process(items)['facts'], 2)

    def test_recent_question_precedes_current_record_and_ignores_interjections(self):
        self.db.add_user_fact(self.key, '1', '海边旅行在舟山')
        self.db.add_user_fact(self.key, '1', '桌游比赛在杭州')
        for _ in range(410):
            self.say('2', '闲聊')
        self.say('1', '海边旅行去哪里？')
        self.say('2', '桌游比赛去哪？')
        current = self.say('1', self.msg.text)
        self.say('1', '桌游比赛去哪？')
        msg = replace(self.msg, memory_record_id=current)
        question, weight = previous_question(self.db, msg, time.time())
        self.assertIn('海边旅行', question)
        self.assertTrue(0 < weight < 0.9)
        self.assertEqual(self.repo.recall(msg)['facts'][0]['fact'], '海边旅行在舟山')
        for other in (replace(msg, sender_id='3'), replace(msg, space_generation=2),
                      replace(msg, text='今晚吃点什么？')):
            self.assertEqual(previous_question(self.db, other, time.time()), ('', 0.0))

    def test_switch_keeps_reality_out_and_does_not_touch_real_facts(self):
        self.db.add_user_fact(self.key, '1', '真人喜爱高山茶')
        self.db.set_user_impression('1', '喜欢运动的骑行爱好者', scope='group')
        sid = spaces.new_story(self.db, self.key, '雪国')
        msg = replace(self.msg, memory_space_id=sid)
        self.assertEqual(self.repo.recall(msg)['facts'], [])
        block = self.repo.build_block(msg)
        self.assertNotIn('高山茶', block)
        self.assertNotIn('骑行爱好者', block)
        self.assertEqual(self.db.list_user_facts(self.key, '1')[0]['hit_count'], 0)
        quote = '我是雪国侯爵'
        item = dict(user_id='1', fact='雪国侯爵', quote=quote, source_record_id=self.say('1', quote, sid))
        self.assertEqual(self.process([item])['facts'], 0)
        spaces.pause_story(self.db, self.key)
        self.assertIn('高山茶', self.repo.build_block(self.msg))

    def test_stop_during_request_never_advances_cursor(self):
        self.say('1', '我喜欢冰茶')
        def late(request, **kwargs):
            self.assertIs(request.cancel_event, self.curator._stop)
            self.curator.stop()
            return ModelResult(ok=True, text='{"user_facts":[{"user_id":"1","fact":"喜欢冰茶"}]}')
        self.curator.gateway.chat = late
        self.assertEqual(self.curator.run_once(self.key)['error'], 'stopped')
        self.assertEqual(self.curator.cursor(self.key), 0)
        self.assertEqual(self.db.count_user_facts(self.key), 0)


class StoryProgress(unittest.TestCase):
    def setUp(self):
        self.db = SQLiteStore(':memory:')
        self.addCleanup(self.db.close)
        self.sent = []
        self.rt = SimpleNamespace(store=self.db, config={},
                                  permissions=SimpleNamespace(is_master=lambda m: False,
                                                              is_group_admin=lambda m: False),
                                  reply=lambda msg, text: self.sent.append(text))
        self.router = CommandRouter(self.rt)
        self.session = SessionKey('test', 'qq', 'onebot', 'private', '-', '3')
        self.key = self.session.as_text()

    def command(self, content, group=False):
        text = '伊菈' + content
        session = replace(self.session, session_type='group') if group else self.session
        msg = IncomingMessage(session, 'm', '3', '乙', text, text, group, False, None, None)
        self.assertTrue(self.router.try_handle(msg), content)
        return self.sent[-1]

    def test_named_checkpoint_is_frozen_and_branches_are_independent(self):
        self.command('沉浸模式开 迷城')
        for field in ('物品 银钥匙', '去向 旧王城', '待办 寻找守门人'):
            self.command('剧情进度 ' + field)
        self.command('剧情存档 城门')
        self.command('剧情分支 城门')
        self.command('剧情进度 物品 铜钥匙')
        self.command('剧情分支 城门')
        status = self.command('共演状态')
        for term in ('银钥匙', '旧王城', '寻找守门人'):
            self.assertIn(term, status)
        self.assertNotIn('铜钥匙', status)
        self.command('剧情进度 待办 清除')
        self.assertNotIn('寻找守门人', self.command('剧情进度'))
        card = immersion.get_card(self.db, self.key, spaces.current_space(self.db, self.key))
        self.assertIn('银钥匙', immersion.card_block(card))
        self.command('回日常')
        self.assertEqual(spaces.current_space(self.db, self.key), 'chat')
        self.assertFalse(story_recap.recall_block(self.db, self.key, 'chat', '午饭吃什么'))
        self.command('续接剧情 2')
        self.assertIn('铜钥匙', self.command('剧情进度'))
        self.assertIn('寻找守门人', self.command('剧情进度'))
        self.db.purge_user_facts(self.key, '3')
        self.assertNotIn('铜钥匙', self.command('剧情进度'))
        self.assertNotIn('城门', self.command('剧情存档列表'))

    def test_private_only_and_length_limit(self):
        self.assertIn('私聊', self.command('剧情进度 物品 罗盘', group=True))
        self.assertIn('沉浸', self.command('剧情进度 物品 罗盘'))
        self.command('沉浸模式开')
        self.assertIn('120', self.command('剧情进度 物品 ' + '金' * 121))
        self.assertNotIn('金', self.command('剧情进度'))
        self.rt.config['immersion_enabled'] = False
        self.assertIn('没有开放', self.command('剧情进度'))
