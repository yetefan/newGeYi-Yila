"""Fixed character clock and user-clock boundary regressions (offline)."""
import os
import tempfile
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

os.environ.setdefault('GEYI_DATA_DIR', tempfile.mkdtemp(prefix='yila_character_time_'))

from newGeYi.context.character_time import beijing_datetime, character_datetime
from newGeYi.routing import private_active_compose as compose
from newGeYi.routing.private_active import PrivateActivePlanner
from newGeYi.models import ModelResult

BEIJING = timezone(timedelta(hours=8))


def stamp(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=BEIJING).timestamp()


def config():
    return {'private_active_llm_enabled': True, 'private_active_profile': {
        'seeds': [{'id': 'morning-tea', 'text': '她刚泡好了早茶。', 'when': 'morning'},
                  {'id': 'noon-tea', 'text': '她正在吃午饭。', 'when': 'noon'},
                  {'id': 'afternoon-book', 'text': '她正在读下午的书。', 'when': 'afternoon'},
                  {'id': 'evening-stars', 'text': '她刚看过晚上的星星。', 'when': 'evening'},
                  {'id': 'any-book', 'text': '她翻了一页书。', 'when': 'any'}],
        'templates': {'1': '{commitment}', '2': '{episode}', '3': '{episode}{topic}',
                      '4': '{commitment}', '5': '{episode}{topic}'},
        'generic_templates': {'4': ['今天有点小事想说。'], '5': ['今天有点小事想说。']}}}


class FirstChoice:
    def choice(self, items):
        return items[0]


class CharacterTimeTest(unittest.TestCase):
    def test_clock_fixed_eight_hour_difference_across_days_and_years(self):
        for now in (stamp(2026,11,23,3), stamp(2027,1,1,1), stamp(2026,7,1,10)):
            china, local = beijing_datetime(now), character_datetime(now)
            self.assertEqual(china.replace(tzinfo=None)-local.replace(tzinfo=None), timedelta(hours=8))
        self.assertEqual(character_datetime(stamp(2027,1,1,1)).strftime('%Y-%m-%d %H:%M'), '2026-12-31 17:00')

    def test_clock_ignores_server_localtime(self):
        now = stamp(2026,11,23,15)
        with patch('time.localtime', side_effect=AssertionError('character clock cannot use server localtime')):
            self.assertEqual(character_datetime(now).hour,7)
            self.assertEqual(beijing_datetime(now).hour,15)

    def test_beijing_morning_is_character_early_morning_not_morning_seed(self):
        now=stamp(2026,11,23,9)
        local=character_datetime(now)
        self.assertEqual(local.hour,1)
        self.assertEqual(compose.period_of(local.hour),'night')
        profile,error=compose.load_private_active_profile(config())
        self.assertFalse(error)
        self.assertEqual(compose.pick_seed(local.hour,rng=FirstChoice(),seeds=profile['seeds'])[0],'any-book')

    def test_uk_0700_selects_morning_seed_in_actual_compose(self):
        cfg=config()
        requests=[]
        gateway=types.SimpleNamespace(chat=lambda request,**kwargs: (
            requests.append(request) or ModelResult(ok=True,text='早茶泡好了，杯子还热着，我想和你随便聊两句。')))
        runtime=types.SimpleNamespace(config=cfg,gateway=gateway,store=None,load_role_prompt=lambda:'你是伊菈。')
        composer=compose.ProactiveComposer(runtime,cfg)
        text,seed=composer.compose('test',4,{},'',72*3600,now=stamp(2026,11,23,15),rng=FirstChoice())
        self.assertTrue(text)
        self.assertEqual(seed,'morning-tea')
        system=requests[0].messages[0]['content']
        self.assertIn('伊菈当地现在是11月23日 07:00（清晨',system)
        self.assertIn('北京时间是11月23日 15:00',system)
        self.assertNotIn('她刚看过晚上的星星',system)

    def test_build_messages_labels_cross_day_without_double_shift(self):
        system=compose.build_messages('你是伊菈。',4,'她翻了一页书。',{},'',[],[],stamp(2027,1,1,3),72)[0]['content']
        self.assertIn('伊菈当地现在是12月31日 19:00（晚上',system)
        self.assertIn('北京时间是01月01日 03:00',system)

    def test_user_daily_boundary_stays_beijing_when_character_is_previous_day(self):
        from newGeYi.routing.private_active import _today
        now=stamp(2027,1,1,3)
        bj=beijing_datetime(now)
        server=time.struct_time((bj.year,bj.month,bj.day,bj.hour,bj.minute,0,bj.weekday(),bj.timetuple().tm_yday,-1))
        with patch('newGeYi.routing.private_active.time.localtime',return_value=server):
            self.assertEqual(_today(now),'20270101')
        self.assertEqual(character_datetime(now).strftime('%Y%m%d'),'20261231')

    def test_user_quiet_hours_stay_beijing_not_character_time(self):
        cfg={'private_active_quiet_start':23,'private_active_quiet_end':8}
        planner=PrivateActivePlanner(types.SimpleNamespace(),cfg)
        for hour,expected in ((1,True),(7,True),(8,False),(15,False),(22,False),(23,True)):
            now=stamp(2026,11,23,hour)
            # Existing scheduler uses deployment server localtime (Beijing); do not shift its clock.
            bj=beijing_datetime(now)
            server=time.struct_time((bj.year,bj.month,bj.day,bj.hour,bj.minute,0,bj.weekday(),bj.timetuple().tm_yday,-1))
            with patch('newGeYi.routing.private_active.time.localtime',return_value=server):
                self.assertEqual(planner._in_quiet(now),expected,hour)
        self.assertEqual(cfg,{'private_active_quiet_start':23,'private_active_quiet_end':8})

if __name__=='__main__':
    unittest.main()
