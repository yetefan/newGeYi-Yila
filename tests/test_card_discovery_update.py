"""Temporary card ledgers only. No QQ, cloud, or production state."""
from datetime import datetime, timedelta
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from newGeYi.cards.commands import dispatch, parse
from newGeYi.cards.core import game
from newGeYi.cards.discovery import apply_words, PERSONAL_HOURS, RULES
from newGeYi.runtime.media import MediaSender, UploadRejected
from . import test_cards as fixtures


class Discovery(unittest.TestCase):
    def setUp(self):
        area = TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.path = Path(area.name)
        self.start = datetime(2026, 12, 1, 23, 55)
        self.high = Mock()
        self.high.randint.side_effect = lambda lo, hi: hi
        self.low = Mock()
        self.low.randint.side_effect = lambda lo, hi: lo
        with game(self.path, now=self.start) as g:
            self.ids = fixtures.Cards().fill(g)

    def at(self, **delta):
        return game(self.path, now=self.start + timedelta(**delta))

    def test_acquisitions_do_not_consume_first_discovery(self):
        with self.at() as g:
            for i, method in enumerate(('抽卡','兑换','管理员','成就','活动','系列集齐')):
                c = self.ids[i]
                g.receive('1', c, method, discovery_rng=self.high)
                state = g.seen('discover:v2:' + c)
                self.assertEqual(state['until'], (self.start + timedelta(days=RULES[i+1][0][1])).isoformat())
                self.assertFalse(g.discover('2', f'词{i}!'))
                self.assertIsNone(g.seen('try:v2:2:' + c))
            self.assertIsNone(g.seen('discover:personal:1'))
        with self.at(days=3) as g:
            entry, = g.discover('2','词0!',self.high)
            self.assertTrue(entry['first_discovery'])
            self.assertFalse(entry['first'])
            self.assertEqual(g.found[self.ids[0]]['source'], '抽卡')

    def test_private_timer_and_multiple_matches(self):
        with self.at() as g:
            self.assertEqual(len(g.discover('1','词0! 词1!',self.high)), 1)
            self.assertEqual(g.seen('discover:personal:1'), (self.start+timedelta(hours=PERSONAL_HOURS[1])).isoformat())
            self.assertEqual(len(g.items('1')),1)
            self.assertEqual(len(g.discover('2','词2!',self.low)),1)
            self.assertEqual(g.seen('discover:personal:2'), (self.start+timedelta(hours=PERSONAL_HOURS[0])).isoformat())
        with self.at(hours=11, minutes=59) as g:
            self.assertFalse(g.discover('1','词3!',self.high))
            self.assertIsNone(g.seen('try:v2:1:' + self.ids[3]))
        with self.at(hours=12) as g:
            self.assertEqual(len(g.discover('1','词3!',self.high)),1)
        with game(self.path, server='共享',now=self.start) as g:
            self.assertFalse(g.discover('1','词4!'))

    def test_refresh_never_shortens_and_failure_keeps_bonus(self):
        c = self.ids[0]
        with self.at() as g:
            g.discover('1','词0!',self.high)
        with self.at(hours=1) as g:
            g.receive('5',c,'抽卡',discovery_rng=self.low)
            self.assertEqual(g.seen('discover:v2:'+c)['until'],(self.start+timedelta(days=3)).isoformat())
        with self.at(days=3) as g:
            self.assertFalse(g.discover('2','词0!',self.high))
            self.assertIsNone(g.seen('discover:personal:2'))
            g.receive('6',c,'管理员',discovery_rng=self.high)
            self.assertEqual(g.seen('discover:v2:'+c)['chance'],90)
        with self.at(days=6) as g:
            self.assertFalse(g.discover('3','词0!',self.high))
            self.assertEqual(g.seen('discover:v2:'+c)['chance'],100)

    def test_atomicity_and_replay(self):
        with self.assertRaises(RuntimeError):
            with self.at() as g:
                g.discover('1','词0!',self.low)
                raise RuntimeError('rollback')
        with self.at() as g:
            self.assertIsNone(g.seen('discover:personal:1'))
            self.assertIsNone(g.seen('discover:v2:'+self.ids[0]))
            self.assertTrue(dispatch(g,'1',[],text='词0!',message='same'))
        with self.at(days=2) as g:
            self.assertIsNone(dispatch(g,'1',[],text='词2!',message='same'))
            self.assertEqual(len(g.items('1')),1)

    def test_author_edits_win(self):
        with patch('newGeYi.cards.discovery._word_updates',return_value={
            'a':dict(name='甲',before=['旧'],after=['新'])}):
            for name, old, expected in [('甲','旧','新'),('甲','作者改词','作者改词'),('乙','旧','旧')]:
                row = dict(name=name,words=[old])
                apply_words({'a':row})
                self.assertEqual(row['words'],[expected])

    def test_streak_does_not_double_issue(self):
        for day in range(8):
            with self.at(days=day) as g:
                g.cfg.update(daily=1,streak=7,extra=10)
                self.assertEqual(g.player('1',active=True)['temp'],11 if day>=6 else 1)
        with self.at(days=8) as g:
            g.cfg.update(daily=1,streak=7,extra=10)
            read = lambda: dispatch(g,'1',parse('抽卡次数'))['text']
            before = read()
            self.assertIn('连续活跃 8 天',before)
            self.assertIn('临时 1 ',before)
            self.assertIn('普通群聊',before)
            for _ in range(2):
                dispatch(g,'1',[],text='普通聊天')
            self.assertIn('临时 11 ',read())
            self.assertNotIn('普通群聊',read())


class Delivery(unittest.TestCase):
    @patch('newGeYi.runtime.media.sleep')
    def test_card_send_history(self, sleep):
        with TemporaryDirectory() as d:
            path = Path(d)/'card.png'
            path.write_bytes(b'card')
            sender = MediaSender(SimpleNamespace())
            msg = SimpleNamespace(is_group=True,session=SimpleNamespace(target_id='11'),
                                  sender_id='12', event=SimpleNamespace(bot_info=SimpleNamespace(id=13)))
            row = dict(user_id='13',group_id='11',time=int(time.time())+1,message=[
                dict(type='at',data=dict(qq='12')),
                dict(type='image',data=dict(file=hashlib.md5(b'card').hexdigest()+'.png'))])
            def send():
                sender.image(msg,path,preserve=True,mention_sender=True)
            sender.llbot=Mock(return_value=dict(messages=[row]))
            sender.send_images=Mock(side_effect=UploadRejected)
            send()
            self.assertEqual(sender.send_images.call_count,1)
            row['message'][0]['data']['qq']='14'
            sender.send_images=Mock(side_effect=[UploadRejected,None])
            with self.assertRaises(TimeoutError):
                send()
            self.assertEqual(sender.send_images.call_count,1)
            sender.llbot=Mock(return_value=dict(messages=[]))
            sender.send_images=Mock(side_effect=[UploadRejected,None])
            with self.assertRaises(TimeoutError):
                send()
            self.assertEqual(sender.send_images.call_count,1)
            sender.send_images=Mock(side_effect=TimeoutError)
            with self.assertRaises(TimeoutError):
                send()
            self.assertEqual(sender.send_images.call_count,1)
