# -*- encoding: utf-8 -*-
"""Daily-report integration checks; all models, clocks and adapters are offline."""
from contextlib import closing
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if 'newGeYi' not in sys.modules:
    package = types.ModuleType('newGeYi')
    package.__path__ = [str(ROOT)]
    sys.modules['newGeYi'] = package
os.environ.setdefault('GEYI_DATA_DIR', tempfile.mkdtemp(prefix='yila_daily_tests_'))
from newGeYi.models import IncomingMessage, SessionKey, ModelResult  # noqa: E402 - load plugin after isolated test setup
from newGeYi.runtime.daily_report import BJ, DailyReportService, parse_json  # noqa: E402 - load plugin after isolated test setup

DAY = '2026-11-23'
START = datetime(2026, 11, 23, tzinfo=BJ).timestamp()
PUBLISH = datetime(2026, 11, 23, 18, tzinfo=BJ).timestamp()
SESSION = SessionKey('bot-a', 'qq', 'onebot', 'group', '', '10001')

class Settings:
    def __init__(self): self.values = {}
    def get_setting(self, key, default=''): return self.values.get(key, default)
    def set_setting(self, key, value): self.values[key] = value

class Gateway:
    def __init__(self): self.calls = []
    def chat(self, req, **kwargs):
        self.calls.append((req, kwargs))
        content = json.loads(req.messages[-1]['content'])
        messages = content.get('messages', [])
        if messages:
            uid = messages[0]['sender_id']
            quote = messages[0]['ref']
            data = {'topics':[{'title':'周末跑团', 'summary':'大家讨论开团时间，尚未决定。',
                               'participant_ids':[uid,'invented'], 'comment':'角色卡还没写完，冒险倒是先排上了呢。'}],
                    'people':[{'sender_id':uid,'keywords':['开团磁铁','拖延预备役'],
                               'description':'询问开团安排。','comment':'喊人的速度这么快，交卡时也要一样哦。'},
                              {'sender_id':'invented','keywords':['编造'],
                               'description':'不应出现','comment':'不应显示'}],
                    'quotes':[{'ref':quote,'comment':'先把人喊齐，困难留给明天的自己嘛。'},
                              {'ref':'missing','comment':'不应出现'}, {'ref':quote,'comment':'重复不显示'}],
                    'overview':{'headline':'冒险先行，角色卡待定','subtitle':'热情与进度各走各的',
                                'categories':[{'label':'开团热情','weight':70,'comment':'嘴上已经拯救世界，角色卡还躺着呢。'},
                                              {'label':'时间协调','weight':30,'comment':'先约上，起床的事明天再商量。'}],
                                'comment':'哼哼，喊开团时倒是一个比一个精神，角色卡也请拿出这点气势嘛。'}}
        else:
            data = content['notes'][0]
        return ModelResult(True, json.dumps(data, ensure_ascii=False))

class Adapter:
    def __init__(self, result=None):
        self.calls = []
        self.result = result
    def send(self, *args, **kwargs):
        self.calls.append((args,kwargs))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

def message(mid='m1', session=SESSION, received_at=START+12*3600, text='周六晚上有人一起开团吗？', bot=False):
    return IncomingMessage(session, mid, 'u1', '小岚', text, text,
                           session.session_type=='group', False, None, None,
                           sender_is_bot=bot, received_at=received_at)

class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='daily_service_')
        self.addCleanup(self.tmp.cleanup)
        avatar = patch('newGeYi.runtime.daily_report.AvatarCache.get', return_value='')
        avatar.start()
        self.addCleanup(avatar.stop)
        self.adapter = Adapter()
        self.runtime = types.SimpleNamespace(config={}, store=Settings(), gateway=Gateway(),
            load_role_prompt=lambda: '当前群聊人设：示例人物，语气轻快。',
            proc=types.SimpleNamespace(Proc_data={'bot_info_dict':{'bot-a':object()}}),
            make_proactive_event=Mock(side_effect=lambda _bot:self.adapter),
            permissions=types.SimpleNamespace(is_master=lambda msg:False,is_group_admin=lambda msg:False))
        self.service = DailyReportService(self.runtime, self.tmp.name)
        self.runtime.store.set_setting('daily_report.enabled:'+SESSION.as_text(),'1')

    def test_dec29_reads_dec28_evening_after_legacy_midnight_delivery(self):
        key = SESSION.as_text()
        start = datetime(2026, 12, 28, 17, 30, tzinfo=BJ)
        end = start + timedelta(days=1)
        samples = [
            ('before', start.timestamp() - .001), ('boundary', start.timestamp()),
            ('late', start.timestamp() + 6*3600 - .001), ('old_cut', start.timestamp() + 6*3600),
            ('midnight', start.timestamp() + 6.5*3600), ('last', end.timestamp() - .001),
            ('tomorrow', end.timestamp()),
        ]
        store = self.service.store
        for mid, ts in samples:
            self.assertTrue(self.service.record(message(mid, received_at=ts, text='素材'+mid)))
        previous = '2026-12-28'
        current = '2026-12-29'
        self.assertTrue(store.claim(key, previous))
        self.assertTrue(store.mark_generated(key, previous, {'saved': '原稿'}, 'old.png'))
        self.assertTrue(store.mark_sending(key, previous))
        self.assertTrue(store.mark_sent(key, previous))
        sent = store.get_report(key, previous)
        with closing(sqlite3.connect(store.path)) as db:
            db.execute('PRAGMA user_version=1')
            for mid, ts in samples:
                legacy = (datetime.fromtimestamp(ts, BJ) + timedelta(minutes=30)).date().isoformat()
                db.execute('UPDATE messages SET day=? WHERE message_id=?', (legacy, mid))
            db.commit()
        class Cutover(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 12, 29, 0, 16, tzinfo=BJ)
        with patch('newGeYi.storage.daily_report_store.datetime', Cutover):
            self.service = DailyReportService(self.runtime, self.tmp.name)
        store = self.service.store
        self.assertEqual([x[0] for x in samples[1:-1]],
                         [m['message_id'] for m in store.day_messages(key, current)])
        self.assertEqual(['tomorrow'], [m['message_id'] for m in store.day_messages(key, '2026-12-30')])
        self.assertEqual(sent, store.get_report(key, previous))
        self.service.tick(end.timestamp() - .001)
        self.assertIsNone(store.get_report(key, current))
        self.service.tick(end.timestamp())
        ready = store.get_report(key, current)
        self.assertEqual('generated', ready['state'])
        self.assertEqual(5, ready['report_json']['stats']['messages'])
        self.assertTrue(Path(ready['image_path']).is_file())
        self.assertFalse(self.adapter.calls)
        self.service.tick(end.timestamp() + 1800)
        DailyReportService(self.runtime, self.tmp.name).tick(end.timestamp() + 1810)
        self.assertEqual(1, len(self.adapter.calls))
        self.assertEqual(1, len(self.runtime.gateway.calls))
        self.assertEqual('sent', store.get_report(key, current)['state'])
        self.assertEqual(sent, store.get_report(key, previous))
        self.assertEqual([], store.pending_rewards())

    def test_opt_in_required_for_collection_boards_and_evening(self):
        self.runtime.store.values.clear()
        key=SESSION.as_text()
        self.adapter.get_group_list=lambda: {'active':True,'data':[{'id':'10001','name':'新群'}]}
        self.assertFalse(self.service.record(message()))
        for title in ('斗图榜','闲人榜','我的斗图榜','我的闲人榜'):
            self.assertIn('关闭',self.service.board(message(title),None))
        self.service.tick(PUBLISH)
        self.assertEqual([],self.adapter.calls)
        self.assertEqual([],self.runtime.gateway.calls)
        self.runtime.permissions.is_group_admin=lambda msg:True
        self.assertIn('已开启',self.service.command(message(),'本群日报开'))
        self.assertTrue(self.service.record(message()))
        self.runtime.store.set_setting('group_disabled:'+key,'1')
        self.assertFalse(self.service.enabled(key,'10001'))
        self.service.tick(PUBLISH+3600)
        self.assertEqual([],self.adapter.calls)


    def test_evening_end_to_end_real_png_and_restart_dedup(self):
        self.assertTrue(self.service.record(message()))
        self.assertFalse(self.service.record(message()))
        self.service.record(message('late',received_at=PUBLISH-1800.001))
        self.service.record(message('today',received_at=PUBLISH))
        self.service.tick(PUBLISH-1800)
        ready = self.service.store.get_report(SESSION.as_text(), DAY)
        self.assertEqual('generated', ready['state'])
        self.assertTrue(Path(ready['image_path']).is_file())
        self.service = DailyReportService(self.runtime, self.tmp.name)
        self.service.tick(PUBLISH-.001)
        self.assertEqual([], self.adapter.calls)
        self.service.tick(PUBLISH)
        self.assertEqual(1,len(self.adapter.calls))
        row = self.service.store.get_report(SESSION.as_text(), DAY)
        self.assertEqual('sent', row['state'])
        self.assertEqual(2,row['report_json']['stats']['messages'])
        self.assertEqual(1,sum(row['report_json']['stats']['hourly'][12:13]))
        self.assertTrue(Path(row['image_path']).is_file())
        from PIL import Image
        with Image.open(row['image_path']) as img:
            self.assertEqual(1080,img.width)
        args,kw=self.adapter.calls[0]
        self.assertEqual(('group','10001'),args[:2])
        self.assertTrue(args[2].startswith('[CQ:image,file=file:///'))
        self.assertEqual({},kw)
        self.service.tick(PUBLISH+5)
        restarted = DailyReportService(self.runtime,self.tmp.name)
        restarted.tick(PUBLISH+20)
        self.assertEqual(1,len(self.adapter.calls))
        self.assertEqual(1,len(self.runtime.gateway.calls))
        report=row['report_json']
        self.assertEqual(['小岚'],report['topics'][0]['participants'])
        self.assertEqual(1,len(report['people']))
        self.assertEqual(1,len(report['quotes']))
        self.assertEqual('周六晚上有人一起开团吗？',report['quotes'][0]['text'])
        self.assertEqual('u1',report['quotes'][0]['sender_id'])
        self.assertTrue(report['quotes'][0]['comment'])
        self.assertTrue(report['people'][0]['keywords'])
        self.assertTrue(report['people'][0]['comment'])
        self.assertTrue(report['topics'][0]['comment'])
        self.assertEqual(100,sum(x['weight'] for x in report['overview']['categories']))
        self.assertTrue(report['overview']['comment'])
        self.assertNotIn('coverage_note',report)
        self.assertIn('当前群聊人设',self.runtime.gateway.calls[0][0].messages[0]['content'])

    def test_private_bots_and_disabled_groups_not_recorded(self):
        private=SessionKey('bot-a','qq','onebot','private','','u1')
        self.assertFalse(self.service.record(message(session=private)))
        self.assertFalse(self.service.record(message(bot=True)))
        self.runtime.store.set_setting('daily_report.enabled:'+SESSION.as_text(),'0')
        self.assertFalse(self.service.record(message()))
        self.runtime.store.set_setting('daily_report.enabled:'+SESSION.as_text(),'1')
        self.runtime.config['daily_report_groups']=['different']
        self.assertFalse(self.service.record(message()))
        self.runtime.config['daily_report_groups']=['10001']
        self.assertTrue(self.service.record(message()))
        self.runtime.config['daily_report_enabled']=False
        self.service.tick(PUBLISH)
        self.assertFalse(self.adapter.calls)

    def test_each_group_has_its_own_report_and_original_bot(self):
        other=SessionKey('bot-a','qq','onebot','group','','10002')
        missing=SessionKey('missing-bot','qq','onebot','group','','10003')
        for session in [SESSION,other,missing]:
            self.runtime.store.set_setting("daily_report.enabled:"+session.as_text(),"1")
            self.service.record(message(session=session))
        self.service.tick(PUBLISH)
        self.assertEqual({'10001','10002'},{call[0][1] for call in self.adapter.calls})
        self.assertIsNone(self.service.store.get_report(missing.as_text(),DAY))
        self.assertEqual(2,len(self.runtime.gateway.calls))
        self.assertEqual({'bot-a'},{c.args[0] for c in self.runtime.make_proactive_event.call_args_list})

    def test_pre_send_failures_backoff_then_recover(self):
        self.service.record(message())
        gateway=self.runtime.gateway
        self.runtime.gateway=Mock()
        self.runtime.gateway.chat.return_value=ModelResult(False,error_code='offline')
        self.service.tick(PUBLISH)
        row=self.service.store.get_report(SESSION.as_text(),DAY)
        self.assertEqual(('failed',1),(row['state'],row['failures']))
        self.service.tick(PUBLISH+59)
        self.assertEqual(1,self.runtime.gateway.chat.call_count)
        self.assertEqual([],self.adapter.calls)
        self.runtime.gateway=gateway
        self.service.tick(PUBLISH+60)
        self.assertEqual(1,len(self.adapter.calls))
        self.assertEqual('sent',self.service.store.get_report(SESSION.as_text(),DAY)['state'])

    def test_hung_call_expires_and_cancels(self):
        cancel = threading.Event()
        release = threading.Event()
        try:
            with self.assertRaises(TimeoutError):
                self.service._bounded_call(lambda: release.wait(5), 0.01, cancel)
            self.assertTrue(cancel.is_set())
            self.assertEqual(self.service._bounded_call(lambda: 'ok', 1), 'ok')
        finally:
            release.set()

    def test_fourth_attempt_without_reload(self):
        self.service.record(message())
        real = self.runtime.gateway
        self.runtime.gateway = Mock()
        self.runtime.gateway.chat.return_value = ModelResult(False, error_code='timeout')
        for offset in (0, 60, 180, 1079):
            self.service.tick(PUBLISH+offset)
        self.assertEqual(self.runtime.gateway.chat.call_count, 3)
        self.runtime.gateway = real
        self.service.tick(PUBLISH+1080)
        self.service.tick(PUBLISH+1085)
        self.assertEqual(len(self.adapter.calls), 1)
        self.assertEqual(self.service.store.get_report(SESSION.as_text(), DAY)['attempts'], 4)

    def test_retry_resumes_with_full_day_rankings(self):
        from dataclasses import replace
        self.runtime.config.update(daily_report_chunk_chars=4000)
        for i in range(12):
            self.service.record(message(str(i),text='字'*600,received_at=START+i))
        pictures = replace(message('pictures',text='图 [CQ:image,file=a][OP:image,file=b][CQ:face,id=3]'),
                           sender_id='u2',sender_name='小图')
        self.service.record(pictures)
        self.service.record(pictures)
        gateway = self.runtime.gateway
        original = gateway.chat
        def fail_second(req, **kw):
            if req.request_id == 'daily-report-1-0':
                return ModelResult(False,error_code='timeout')
            return original(req, **kw)
        gateway.chat = fail_second
        self.service.tick(PUBLISH)
        self.assertFalse(self.adapter.calls)
        gateway.chat = original
        self.service.tick(PUBLISH+60)
        self.assertEqual(sum(r.request_id=='daily-report-0-0' for r,_ in gateway.calls), 1)
        report = self.service.store.get_report(SESSION.as_text(), DAY)['report_json']
        self.assertEqual(report['rankings']['pictures'][0]['count'],2)
        self.assertEqual(report['rankings']['pictures'][0]['sender_id'],'u2')
        self.assertEqual([x['count'] for x in report['rankings']['characters']],[7200,1])
        self.assertEqual(report['stats']['characters'],7201)
        self.assertEqual(len(self.adapter.calls),1)

    def test_unknown_delivery_never_retried_after_restart(self):
        self.adapter.result=TimeoutError('response lost')
        self.service.record(message())
        self.service.tick(PUBLISH)
        row=self.service.store.get_report(SESSION.as_text(),DAY)
        self.assertEqual('sending',row['state'])
        self.assertEqual('TimeoutError',row['error'])
        DailyReportService(self.runtime,self.tmp.name).tick(PUBLISH+3601)
        self.assertEqual(1,len(self.adapter.calls))
        with patch('newGeYi.runtime.daily_report.datetime') as clock:
            clock.now.return_value = datetime(2026,11,24)
            self.assertIn('结果未知',self.service.command(message(),'日报状态'))

    def test_live_clock_backoff_and_sent_at_follow_send_return(self):
        self.service.record(message())
        key = SESSION.as_text()
        with patch('time.time', return_value=PUBLISH) as clock:
            def send(*args, **kwargs):
                clock.return_value += 90
                return self.adapter.result

            self.adapter.send = Mock(side_effect=send)
            self.adapter.result = {'status':'failed', 'retcode':1, 'message':'secret-example'}
            with self.assertLogs('newGeYi.daily_report', level='INFO') as logs:
                self.service.tick()
            self.assertNotIn('secret-example', str(logs.output))
            self.assertIn('retcode=1', str(logs.output))
            self.assertEqual(PUBLISH+150, self.service.store.get_report(key,DAY)['next_attempt_at'])
            self.service.tick()
            self.assertEqual(1, self.adapter.send.call_count)
            clock.return_value = PUBLISH+150
            self.adapter.result = None
            self.service.tick()
            self.assertEqual(PUBLISH+240, self.service.store.get_report(key,DAY)['sent_at'])
            self.assertEqual(1, len(self.runtime.gateway.calls))

    def test_explicit_rejection_reuses_png_and_model_result(self):
        self.adapter.result={'status':'failed','retcode':1}
        self.service.record(message())
        self.service.tick(PUBLISH)
        self.assertEqual('failed',self.service.store.get_report(SESSION.as_text(),DAY)['state'])
        self.adapter.result={'retcode':0}
        self.service.tick(PUBLISH+60)
        self.assertEqual(2,len(self.adapter.calls))
        self.assertEqual(1,len(self.runtime.gateway.calls))
        self.assertEqual(self.adapter.calls[0],self.adapter.calls[1])

    def test_lost_claim_prevents_send(self):
        self.service.record(message())
        with patch.object(self.service.store,'mark_sending',return_value=False):
            self.service.tick(PUBLISH)
        self.assertEqual([],self.adapter.calls)

    def test_cached_dispatch_and_reward_retry(self):
        self.runtime.cards = Mock()
        self.runtime.cards.report.side_effect = [False, True]
        self.service.record(message())
        self.service.tick(PUBLISH - 1800)
        with patch.object(self.service, '_summarize', side_effect=AssertionError), patch(
                'newGeYi.runtime.daily_report.render_daily_report', side_effect=AssertionError):
            self.service._dispatch(self.service.store.ready(
                datetime.fromtimestamp(PUBLISH+21600, BJ).date().isoformat()), PUBLISH)
        self.assertEqual(len(self.adapter.calls), 1)
        self.assertEqual(len(self.service.store.pending_rewards()), 1)
        self.service.tick(PUBLISH + 61)
        self.assertEqual(len(self.adapter.calls), 1)
        self.assertFalse(self.service.store.pending_rewards())

    def test_start_idempotent_and_stoppable(self):
        with patch.object(self.service,'tick') as tick:
            self.service.start()
            thread=self.service._thread
            self.service.start()
            self.assertIs(thread,self.service._thread)
            self.service.stop()
            self.assertFalse(thread.is_alive())
            self.assertTrue(tick.called)

    def test_catchup_defaults_only_yesterday_and_skip_empty_groups(self):
        self.runtime.config['daily_report_catchup_days']=1
        self.service.record(message(received_at=START-86400))
        self.service.tick(PUBLISH)
        self.assertEqual([],self.adapter.calls)
        self.assertEqual([],self.runtime.gateway.calls)

    def test_empty_or_departed_groups_do_not_send(self):
        self.runtime.store.set_setting('daily_report.enabled:bot-a:qq:onebot:group:-:10002','1')
        self.runtime.store.set_setting('daily_report.enabled:bot-a:qq:onebot:group:-:left-group','1')
        self.adapter.get_group_list=lambda: {'active':True,'data':[
            {'id':'10001','name':'固定群一'}, {'id':'10002','name':'安静群'}]}
        self.service.record(message())
        self.service.record(message(session=SessionKey('bot-a','qq','onebot','group','','left-group')))
        self.service.tick(PUBLISH+3600)
        self.assertEqual({'10001'},{x[0][1] for x in self.adapter.calls})
        self.assertEqual(1,len(self.runtime.gateway.calls))
        self.assertIsNone(self.service.store.get_report('bot-a:qq:onebot:group:-:10002',DAY))
        self.service.tick(PUBLISH+3610)
        self.assertEqual(1,len(self.adapter.calls))

    def test_startup_recovers_interrupted_generation_without_waiting_lease(self):
        self.service.record(message())
        key=SESSION.as_text()
        self.service.store.claim(key,DAY,now=PUBLISH,lease_seconds=3600)
        restarted=DailyReportService(self.runtime,self.tmp.name)
        restarted.tick(PUBLISH+10)
        self.assertEqual('sent',restarted.store.get_report(key,DAY)['state'])
        self.assertEqual(1,len(self.adapter.calls))

    def test_chunking_and_sample_note_keep_full_statistics(self):
        self.runtime.config.update(daily_report_chunk_chars=4000,daily_report_max_chunks=1)
        for i in range(80):
            self.service.record(message(str(i),text='讨论开团时间。'*80,received_at=START+i))
        self.service.tick(PUBLISH)
        row=self.service.store.get_report(SESSION.as_text(),DAY)
        self.assertEqual(80,row['report_json']['stats']['messages'])
        self.assertTrue(row['report_json']['sampled'])
        self.assertTrue(row['report_json']['provenance']['sampled'])
        self.assertNotIn('coverage_note',row['report_json'])
        self.assertEqual(1,len(self.runtime.gateway.calls))

    def test_self_once_by_qq_and_send_day(self):
        from newGeYi.runtime.daily_report import rankings, daily_trend
        event=types.SimpleNamespace(base_info={'self_id':123456})
        raw='你好！[OP:image,file=x][CQ:image,file=y]'
        key=SESSION.as_text()
        with patch('newGeYi.runtime.daily_report.time.time',return_value=PUBLISH-1801):
            self.assertTrue(self.service.record_self(SESSION,event,raw,'out1'))
            self.assertFalse(self.service.record_self(SESSION,event,raw,'out1'))
            self.assertFalse(self.service.record(message('echo',bot=True)))
        rows=self.service.store.day_messages(key,DAY)
        self.assertEqual(len(rows),1)
        for metric in ('pictures','characters'):
            self.assertEqual(rankings(rows)[metric],[dict(sender_id='123456',name='伊菈',count=2)])
            self.assertEqual(daily_trend(self.service.store,key,'123456',metric,datetime.fromtimestamp(PUBLISH-1).date())[1][-1],2)
        self.runtime.store.set_setting('daily_report.enabled:'+key,'0')
        self.assertFalse(self.service.record_self(SESSION,event,raw,'out2'))

    def test_seven_calendar_days_and_group_commands(self):
        from dataclasses import replace
        from newGeYi.routing.commands import CommandRouter
        from newGeYi.runtime.daily_report import daily_trend
        key = SESSION.as_text()
        self.service.record(replace(message('p', received_at=START-23401, text='甲[OP:image,file=x]'),sender_id='12345'))
        self.service.record(message('other',received_at=START))
        self.service.record(replace(message('t',received_at=PUBLISH,text='今天！[CQ:image,file=b][CQ:image,file=c]'),sender_id='12345'))
        for metric,expected in [('pictures',[1,0,2]), ('characters',[1,0,2])]:
            days,values,name = daily_trend(self.service.store,key,'12345',metric,datetime(2026,11,24).date())
            self.assertEqual(values,[None]*4+expected)
            self.assertEqual(days[-1],'2026-11-24')
        self.runtime.daily_report=self.service
        self.runtime.reply=Mock()
        router=CommandRouter(self.runtime)
        with patch('newGeYi.runtime.daily_report.datetime', wraps=datetime) as clock:
            clock.now.return_value=datetime(2026,11,24,12)
            for cmd in ('斗图榜','伊菈昨日闲人榜','我的斗图榜','闲人榜 [OP:at,id=12345]','字数榜','消息榜','我的消息榜','昨日我的字数榜'):
                self.assertTrue(router.try_handle(replace(message(text=cmd),sender_id='12345')))
                self.assertIn('[CQ:image,file=',self.runtime.reply.call_args.args[1])
            self.runtime.store.set_setting('daily_report.enabled:'+key,'0')
            self.assertTrue(router.try_handle(message(text='斗图榜')))
            self.assertIn('关闭',self.runtime.reply.call_args.args[1])
        self.assertEqual([],self.runtime.gateway.calls)

    def test_four_daily_boards_and_daily_peaks(self):
        from dataclasses import replace
        from newGeYi.runtime.daily_report import daily_trend, rankings
        key = SESSION.as_text()
        for mid, uid, body, stamp in [
                ('1','a','甲[CQ:image,file=x][OP:image,file=y]',START),
                ('2','b','乙乙乙乙',START+1), ('3','b','[CQ:face,id=3]',START+2),
                ('4','a','甲',PUBLISH)]:
            self.service.record(replace(message(mid,received_at=stamp,text=body),sender_id=uid))
        boards=rankings(self.service.store.day_messages(key,DAY))
        self.assertEqual([x['count'] for x in boards['messages']],[2,1])
        self.assertEqual([x['count'] for x in boards['characters']],[4,1])
        self.assertEqual([x['count'] for x in boards['pictures']],[2])
        self.assertEqual([x['count'] for x in boards['leisure']],[80,52.5])
        end=datetime.fromtimestamp(PUBLISH+21600, BJ).date()
        self.assertEqual(daily_trend(self.service.store,key,'a','leisure',end)[1][-2:],[52.5,80])
        self.assertEqual(daily_trend(self.service.store,key,'a','messages',end)[1][-2:],[1,1])
        rows=[dict(sender_id=str(i),char_count=i,image_count=i) for i in range(10)]
        self.assertTrue(all(len(board)==5 for board in rankings(rows).values()))

    def test_group_toggle_permissions(self):
        self.assertIn('只有群管',self.service.command(message(),'本群日报关'))
        self.assertTrue(self.service.enabled(SESSION.as_text(),'10001'))
        self.runtime.permissions.is_group_admin=lambda msg:True
        self.assertIn('关闭',self.service.command(message(),'本群日报关'))
        self.assertFalse(self.service.enabled(SESSION.as_text(),'10001'))

    def test_claim_generation_fences_stale_worker(self):
        key=SESSION.as_text()
        self.assertTrue(self.service.store.claim(key,DAY,now=0,lease_seconds=1))
        self.assertTrue(self.service.store.claim(key,DAY,now=2))
        self.assertFalse(self.service.store.mark_generated(key,DAY,{},'old.png',attempt=1))
        self.assertFalse(self.service.store.mark_failed(key,DAY,'stale',attempt=1))
        self.assertTrue(self.service.store.mark_generated(key,DAY,{},'new.png',attempt=2))
        self.assertFalse(self.service.store.mark_sending(key,DAY,attempt=1))
        self.assertTrue(self.service.store.mark_sending(key,DAY,attempt=2))

    def test_live_persona_reloaded_and_missing_editorial_repaired(self):
        self.service.record(message())
        rows=self.service.store.day_messages(SESSION.as_text(),DAY)
        fixture=types.SimpleNamespace(messages=[{'content':json.dumps({'messages':[
            {'sender_id':rows[0]['sender_id'],'ref':str(rows[0]['id'])}]})}])
        valid=Gateway().chat(fixture).text
        self.runtime.load_role_prompt=Mock(return_value='这是当前网页覆盖的人设')
        self.runtime.gateway=Mock()
        self.runtime.gateway.chat.side_effect=[ModelResult(True,'{"topics": [], "people": []}'),
                                               ModelResult(True,valid)]
        report=self.service._summarize(rows,SESSION.as_text(),DAY)
        self.assertTrue(report['overview']['comment'])
        self.assertEqual(2,self.runtime.gateway.chat.call_count)
        req=self.runtime.gateway.chat.call_args_list[0].args[0]
        self.assertIn('这是当前网页覆盖的人设',req.messages[0]['content'])
        self.assertIn('本次任务',req.messages[0]['content'])
        self.runtime.load_role_prompt.return_value='已更新的群聊人设'
        self.assertIn('已更新的群聊人设',self.service._editor_system())
        self.runtime.load_role_prompt.return_value=''
        with self.assertRaises(ValueError):
            self.service._editor_system()

    def test_avatars_use_only_verified_sender_and_original_bot_ids(self):
        self.runtime.proc.Proc_data['bot_info_dict']['bot-a']=types.SimpleNamespace(id='333')
        self.service.avatars.get=Mock(side_effect=lambda uid:'/cached/'+uid+'.png')
        report={'people':[{'sender_id':'111'}], 'quotes':[{'sender_id':'111'},{'sender_id':'222'}]}
        self.service._attach_avatars(report,SESSION)
        self.assertEqual('/cached/111.png',report['people'][0]['avatar_path'])
        self.assertEqual('/cached/222.png',report['quotes'][1]['avatar_path'])
        self.assertEqual('/cached/333.png',report['narrator_avatar_path'])
        self.assertEqual(['111','222','333'],[c.args[0] for c in self.service.avatars.get.call_args_list])

    def test_multi_chunk_merge_retains_comments_and_keywords(self):
        self.runtime.config.update(daily_report_chunk_chars=4000,daily_report_max_chunks=12)
        for i in range(12):
            self.service.record(message(str(i),text='周六开团前需要补齐角色卡。'*35,received_at=START+i))
        rows=self.service.store.day_messages(SESSION.as_text(),DAY)
        report=self.service._summarize(rows,SESSION.as_text(),DAY)
        self.assertGreater(len(self.runtime.gateway.calls),1)
        merged=json.loads(self.runtime.gateway.calls[-1][0].messages[-1]['content'])
        self.assertTrue(merged['notes'][0]['topics'][0]['comment'])
        self.assertTrue(merged['notes'][0]['people'][0]['keywords'])
        self.assertTrue(merged['notes'][0]['overview']['comment'])
        self.assertTrue(report['overview']['comment'])

    def test_invalid_model_schema_rejected(self):
        for value in ['not json','[]','{"topics": [], "people": "bad"}',
                      '{"topics": [{"participant_ids": 3}]}']:
            with self.assertRaises(ValueError):
                parse_json(value)
        self.assertEqual([],parse_json('```json\n{"topics": []}\n```')['topics'])

class EntryTests(unittest.TestCase):
    def test_runtime_records_before_router_even_when_memory_disabled(self):
        from newGeYi.runtime.app import Runtime
        runtime=Runtime.__new__(Runtime)
        runtime._arrival_lock=threading.Lock()
        runtime._arrival_seq=0
        runtime.store=Settings()
        runtime.commands=types.SimpleNamespace(try_handle=lambda msg:False)
        runtime._mentioned=Mock(return_value=False)
        runtime._is_bot_sender=Mock(return_value=False)
        runtime._freeze_message_space=lambda msg:msg
        runtime._memory_tracking_on=lambda msg:False
        runtime.live_context=types.SimpleNamespace(append_user=Mock())
        runtime.group_profile=types.SimpleNamespace(refresh_async=Mock())
        runtime.images=types.SimpleNamespace(remember=Mock())
        runtime.router=types.SimpleNamespace(route=Mock())
        runtime.daily_report=types.SimpleNamespace(record=Mock())
        event=types.SimpleNamespace(data=types.SimpleNamespace(message='今天来开团',message_id='in1',
               group_id='10001',user_id='u1',sender={'name':'小岚'},host_id=''),
               bot_info=types.SimpleNamespace(hash='bot-a'),platform={'platform':'qq','sdk':'onebot'},base_info={})
        runtime.handle_message(event,None)
        runtime.daily_report.record.assert_called_once()
        runtime.router.route.assert_called_once()
        runtime.commands.try_handle=lambda msg:True
        runtime.daily_report.record.reset_mock()
        runtime.handle_message(event,None)
        runtime.daily_report.record.assert_not_called()
        runtime.store.set_setting('group_disabled:'+SESSION.as_text(),'1')
        runtime.commands.try_handle=Mock()
        runtime.handle_message(event,None)
        runtime.commands.try_handle.assert_not_called()
        runtime.is_resting=Mock()
        runtime.handle_poke(event,None)
        runtime.is_resting.assert_not_called()

if __name__=='__main__':
    unittest.main()
