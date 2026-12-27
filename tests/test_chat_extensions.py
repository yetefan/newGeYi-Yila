"""Offline checks through the normal chat, command, prompt and panel entry points."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from newGeYi.tests import test_private_turns as fixtures
from newGeYi.memory import checkpoints, immersion, spaces
from newGeYi.panel import Panel
from newGeYi.runtime.private_turns import _append_message


class ChatFeatureTests(unittest.TestCase):
    setUp = fixtures.PrivateTurnsTest.setUp
    tearDown = fixtures.PrivateTurnsTest.tearDown

    def message(self, text, **changes):
        return replace(fixtures.make_private_msg(self.uid, text), **changes)

    def test_quote_scope_and_prompt(self):
        msg = self.message('图书馆见', memory_space_id='chat')
        quotes = self.rt.message_activity
        first = quotes.resolve(msg, self.rt.store)
        self.rt._remember_user_turn(first)
        quotes.clear(msg.session.as_text())
        reply = replace(msg, raw_text='[OP:reply,id=m1]伊菈，几点？', text='伊菈，几点？', message_id='m2')
        resolved = quotes.resolve(reply, self.rt.store)
        merged = _append_message([resolved, replace(msg, message_id='m3', text='明天也行')])
        self.assertIn('测试用户：图书馆见', self.rt.prompt_builder.build(merged)[-1]['content'])
        for different in (replace(reply, space_generation=1), replace(reply, memory_space_id='story:other'),
                          replace(reply, session=replace(reply.session, target_id='different'))):
            self.assertNotIn('图书馆见', quotes.resolve(different, self.rt.store).quote_context)

    def test_qq_event_routes_quote_and_shows_reason_in_panel(self):
        def event(text, mid):
            return SimpleNamespace(base_info={'self_id':'bot1','platform':{'platform':'qq','sdk':'onebot'}},
                                   bot_info=SimpleNamespace(id='bot1',hash='bot1'),
                                   data=SimpleNamespace(message=text,user_id=self.uid,message_id=mid,
                                                        sender={'name':'访客'}))
        self.rt.config['private_enabled'] = False
        with patch.object(self.rt.private_turns, 'offer') as offer:
            self.rt.handle_message(event('窗台上有一把铜钥匙', 'q1'), None)
            self.rt.config['private_enabled'] = True
            self.rt.handle_message(event('[CQ:reply,id=q1]伊菈帮我看看', 'q2'), None)
            quoted = offer.call_args.args[0]
        self.assertIn('访客：窗台上有一把铜钥匙', quoted.quote_context)
        panel = Panel(self.rt)
        try:
            records = {r['id']:r['steps'] for r in panel._overview()['status']['reply_activity']}
            self.assertIn('私聊回复已关闭', records['q1'])
            self.assertIn('等待私聊续句', records['q2'])
        finally:
            panel.close()

    def test_adapter_quote_requires_matching_local_speaker_and_scope(self):
        msg = self.message('明天一起去', memory_space_id='chat')
        key = msg.session.as_text()
        response = {'active': True, 'data': {'message_id': 'qq7', 'message': '下午三点',
                                             'sender': {'user_id': 'bot42'}}}
        event = SimpleNamespace(base_info={'self_id': 'bot42'}, get_msg=lambda **kwargs: response)
        reply = replace(msg, event=event, raw_text='[CQ:reply,id=qq7]接着讲',
                        quote_context='引用的原文不可用，请勿猜测内容。')
        activity = self.rt.message_activity
        self.assertEqual(activity.adapter_quote(reply, self.rt.store), reply)
        self.rt.store.add_turn(key, 'assistant', '下午三点', metadata={'space_id':'chat','space_generation':0})
        self.assertEqual(activity.adapter_quote(reply, self.rt.store).quote_context, '伊菈：下午三点')
        response['data']['sender']['user_id'] = 'different'
        self.assertEqual(activity.adapter_quote(reply, self.rt.store), reply)

    def test_independent_forks_from_one_checkpoint(self):
        msg = self.message('test')
        key = msg.session.as_text()
        original = spaces.new_story(self.rt.store, key, '原章')
        self.rt._remember_user_turn(replace(msg, text='共同起点', memory_space_id=original))
        checkpoints.command(self.rt, msg, '剧情存档', '起点')
        created = []
        for text in ('走左边', '走右边'):
            checkpoints.command(self.rt, msg, '剧情分支', '起点')
            space = spaces.current_space(self.rt.store, key)
            self.rt._remember_user_turn(replace(msg, text=text, memory_space_id=space))
            created.append(space)
        self.assertNotEqual(*created)
        self.assertEqual(checkpoints.inherited(self.rt.store, key, created[0]),
                         checkpoints.inherited(self.rt.store, key, created[1]))
        for space, own, other in [(created[0], '走左边', '走右边'), (created[1], '走右边', '走左边')]:
            rows = self.rt.prompt_builder._private_history(replace(msg, memory_space_id=space), 100)
            self.assertIn(own, [r['content'] for r in rows])
            self.assertNotIn(other, [r['content'] for r in rows])

    def test_named_checkpoint_freezes_the_story(self):
        msg = self.message('test')
        key = msg.session.as_text()
        original = spaces.new_story(self.rt.store, key, '原章')
        def say(text):
            row = replace(msg, text=text, memory_space_id=original)
            self.rt._remember_user_turn(row)
        def command(text):
            with patch.object(self.rt, 'reply') as reply:
                self.assertTrue(self.rt.commands.try_handle(replace(msg, text='伊菈'+text)))
                return reply.call_args.args[1]
        immersion.create_card(self.rt.store, key, original)
        say('存档前有一扇蓝门')
        self.assertIn('已保存', command('剧情存档 蓝门'))
        say('原章后来开了红门')
        self.assertIn('已使用', command('剧情存档 蓝门'))
        self.assertIn('蓝门', command('剧情存档列表'))
        self.assertIn('独立分支', command('剧情分支 蓝门'))
        branch = spaces.current_space(self.rt.store, key)
        self.assertNotEqual(branch, original)
        self.assertIsNotNone(immersion.get_card(self.rt.store, key, branch))
        turn = replace(msg, memory_space_id=branch)
        messages = self.rt.prompt_builder.build(turn)
        context = '\n'.join(m['content'] for m in messages)
        self.assertIn('存档前有一扇蓝门', context)
        self.assertNotIn('原章后来开了红门', context)
        self.assertIn('存档已删除', command('删除剧情存档 蓝门'))
        self.assertTrue(checkpoints.inherited(self.rt.store, key, branch))
        self.assertEqual(spaces.resume_story(self.rt.store, key, '原章'), original)

    def test_group_member_cannot_change_checkpoints(self):
        msg = self.message('伊菈剧情存档 小路', is_group=True)
        with patch.object(self.rt.commands, '_story_switch_allowed', return_value=False), patch.object(self.rt, 'reply') as reply:
            self.assertTrue(self.rt.commands.try_handle(msg))
            self.assertIn('群管', reply.call_args.args[1])
