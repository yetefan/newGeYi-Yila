"""生活系统离线测试，所有状态写入临时库，模型与 QQ 发送均为替身。"""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from newGeYi.models import ModelResult
from newGeYi.runtime.life import DAY, Life, due
from newGeYi.tests.test_private_turns import make_private_msg
from newGeYi.runtime.app import Runtime


class LifeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.rt = Runtime()
        self.addCleanup(self.rt.store.close)
        self.addCleanup(self.rt.relationship.shutdown)
        self.addCleanup(self.rt.scheduler.shutdown)
        self.life = Life(self.rt, Path(self.tmp.name) / 'life.db')
        self.rt.life = self.rt.prompt_builder.life = self.life
        self.life.setup()
        self.life.worker = Mock()
        self.rt.config['owner_ids'] = ['111']
        self.rt.reply = Mock()
        self.rt.gateway = Mock()
        self.rt.gateway.chat.return_value = ModelResult(True, json.dumps({'经历':'窗边读书','成长':'读完夹书签'}))
        self.msg = make_private_msg('111', '伊菈生活')
        self.day = DAY*20000
        self.hours = [8,12,17,22]

    def test_schedule(self):
        self.assertEqual(due(None,self.day,self.hours),[(self.day,'初次开局')])
        self.assertFalse(due(self.day,self.day+100,self.hours))
        self.assertEqual(due(self.day,self.day+18*3600,self.hours),[(self.day+17*3600,'合并补算')])
        many = due(self.day,self.day+11*DAY+23*3600,self.hours)
        self.assertEqual([kind for _,kind in many], ['较早经历摘要']+['逐日补算']*3)

    def test_inputs_and_privacy(self):
        self.life.tick(self.day)
        self.rt.gateway.chat.return_value = ModelResult(True,json.dumps({'经历':'只给朋友看的日记'}))
        self.life.tick(self.day+8*3600)
        self.life.tick(self.day+8*3600)
        self.assertEqual(self.rt.gateway.chat.call_count,2)
        group = replace(self.msg,is_group=True)
        self.assertNotIn('只给朋友',self.life.visible(group))
        self.assertIn('只给朋友',self.life.visible(self.msg))
        self.assertIn('窗边读书',str(self.rt.prompt_builder.build(group)))
        self.assertNotIn('只给朋友',str(self.rt.prompt_builder.build(group)))
        self.life.tick(self.day+12*3600)
        public_request = self.rt.gateway.chat.call_args.args[0]
        self.assertNotIn('只给朋友',str(public_request.messages))

    def test_owner_commands_and_consent(self):
        def command(msg,text):
            self.assertTrue(self.rt.commands.try_handle(replace(msg,text='伊菈生活'+text)))
            return self.rt.reply.call_args.args[-1]
        self.assertIn('主人',command(replace(self.msg,sender_id='222'),'暂停'))
        self.assertIn('私聊',command(replace(self.msg,is_group=True),'暂停'))
        self.assertIn('已暂停',command(self.msg,'暂停'))
        self.life.tick(self.day)
        self.rt.gateway.chat.assert_not_called()
        self.assertIn('已恢复',command(self.msg,'恢复'))
        self.assertIn('保存',command(self.msg,'预算 1'))
        self.life.tick(self.day)
        self.life.tick(self.day+8*3600)
        self.assertEqual(self.rt.gateway.chat.call_count,1)
        self.rt.config['private_enabled'] = True
        self.rt.sleep.phase = Mock(return_value='awake')
        with patch('newGeYi.runtime.life.PrivateActivePlanner._in_quiet', return_value=False) as quiet:
            self.check_consent(command)
            self.assertTrue(quiet.called)

    def check_consent(self, command):
        self.rt.make_proactive_event = Mock()
        self.life.share(self.day,'读完啦')
        self.rt.make_proactive_event.assert_not_called()
        command(self.msg,'允许联系')
        self.life.share(self.day,'读完啦')
        self.life.share(self.day+800,'又读完啦')
        self.assertEqual(self.rt.make_proactive_event.return_value.send.call_count,1)
        command(self.msg,'取消联系')
        self.life.share(self.day+DAY,'读完啦')
        self.assertEqual(self.rt.make_proactive_event.return_value.send.call_count,1)

    def test_interrupted_request_does_not_rebill(self):
        self.life.reserve(self.day)
        restarted = Life(self.rt,self.life.path)
        restarted.tick(self.day+100)
        restarted.tick(self.day+700)
        self.rt.gateway.chat.assert_not_called()
        with restarted.db() as db:
            self.assertEqual(db.execute('SELECT status FROM calls').fetchone()[0],'中断')
