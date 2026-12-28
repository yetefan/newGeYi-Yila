# -*- encoding: utf-8 -*-
"""Offline SQLite journal and report-delivery state tests; no runtime/config data."""
from __future__ import annotations

from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from newGeYi.models import IncomingMessage, SessionKey
from newGeYi.storage.daily_report_store import BJ, DailyReportStore

DAY = '2026-11-23'


def stamp(day=DAY, hour=0):
    return datetime.fromisoformat(day).replace(hour=hour).timestamp()


def message(mid='m1', **kw):
    base = IncomingMessage(
        session=SessionKey('bot', 'qq', 'onebot', 'group', '', 'group1'),
        message_id=mid, sender_id='u1', sender_name='测试群友', text='普通消息',
        raw_text='普通消息', is_group=True, mentioned_bot=False, event=None, proc=None)
    return replace(base, **kw)


class DailyReportStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'daily.sqlite3'
        self.store = DailyReportStore(self.path)
        self.key = message().session.as_text()

    def tearDown(self):
        self.tmp.cleanup()

    def test_switch_counts_old_messages_for_an_otherwise_silent_group(self):
        day = datetime.now(BJ).date()
        yesterday = (day - timedelta(days=1)).isoformat()
        evening = datetime.fromisoformat(yesterday).replace(hour=19, tzinfo=BJ).timestamp()
        other = SessionKey('bot', 'qq', 'onebot', 'group', '', 'other')
        for n in range(2):
            self.store.record(message(str(n)), now=evening+n)
        self.store.record(message('0', session=other), now=evening)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('UPDATE messages SET day=?', (yesterday,))
            db.execute('INSERT INTO pending_rewards VALUES(?,?)', (self.key, yesterday))
            db.execute('PRAGMA user_version=1')
            db.commit()
        store = DailyReportStore(self.path)
        rows = store.pending_days((day+timedelta(days=1)).isoformat(), day.isoformat())
        self.assertEqual({self.key: 2, other.as_text(): 1},
                         {m['session_key']: m['message_count'] for m in rows})
        self.assertEqual([(self.key, yesterday)], [tuple(r) for r in store.pending_rewards()])
        backup, = self.path.parent.glob('daily.sqlite3.before-1730-*')
        with closing(sqlite3.connect(backup)) as before, closing(sqlite3.connect(self.path)) as after:
            fields = ','.join(r[1] for r in before.execute('PRAGMA table_info(messages)') if r[1] != 'day')
            sql = 'SELECT ' + fields + ' FROM messages ORDER BY id'
            self.assertEqual(before.execute(sql).fetchall(), after.execute(sql).fetchall())
            self.assertEqual([('ok',)], after.execute('PRAGMA integrity_check').fetchall())
        self.assertEqual(2, len(DailyReportStore(self.path).day_messages(self.key, day.isoformat())))

    def test_switch_aborts_on_unexpected_message_loss(self):
        day = datetime.now(BJ).date()
        yesterday = (day - timedelta(days=1)).isoformat()
        self.store.record(message(), now=datetime.fromisoformat(yesterday).replace(hour=19, tzinfo=BJ))
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('UPDATE messages SET day=?', (yesterday,))
            db.execute('PRAGMA user_version=1')
            db.execute('CREATE TRIGGER simulate_loss AFTER UPDATE OF day ON messages '
                       'BEGIN DELETE FROM messages WHERE id=NEW.id; END')
            db.commit()
        with self.assertRaisesRegex(RuntimeError, '完整性'):
            DailyReportStore(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(1, db.execute('PRAGMA user_version').fetchone()[0])
            self.assertEqual([(yesterday,)], db.execute('SELECT day FROM messages').fetchall())

    def test_group_private_isolation_and_routing(self):
        self.assertTrue(self.store.record(message(), now=stamp()))
        private = message(session=SessionKey('bot','qq','onebot','private','','u1'), is_group=False)
        self.assertFalse(self.store.record(private, now=stamp()))
        self.assertFalse(self.store.record(replace(private, is_group=True), now=stamp()))
        row = self.store.day_messages(self.key, DAY)[0]
        self.assertEqual(('group1','bot','qq','onebot'),
                         tuple(row[x] for x in ('group_id','bot_hash','platform','sdk')))
        self.assertEqual('测试群友', row['sender_name'])

    def test_message_id_replay_but_not_repeated_words(self):
        self.assertTrue(self.store.record(message(), now=stamp()))
        self.assertFalse(self.store.record(message(), now=stamp()))
        self.assertTrue(self.store.record(message('m2'), now=stamp()))
        self.assertTrue(self.store.record(message(''), now=stamp()))
        self.assertTrue(self.store.record(message(''), now=stamp()))
        rows = DailyReportStore(self.path).day_messages(self.key, DAY)
        self.assertEqual(4, len(rows))
        self.assertEqual(4, len({r['message_id'] for r in rows}))
        other = message(session=SessionKey('bot','qq','onebot','group','','group2'))
        self.assertTrue(self.store.record(other, now=stamp()))

    def test_action_params_scrubbed_without_losing_prose(self):
        raw = '看看[CQ:image,file=https://cdn/x?token=secret]好看[OP:face,id=12]'
        self.store.record(message(text=raw, raw_text=raw), now=stamp())
        row = self.store.day_messages(self.key, DAY)[0]
        self.assertEqual('看看[图片]好看[表情]', row['text'])
        self.assertEqual((1,1), (row['image_count'],row['face_count']))
        self.assertNotIn('secret', row['text'])

    def test_received_at_local_day_boundaries_and_sort(self):
        start = stamp() - 23400
        end = datetime.fromisoformat(DAY) + timedelta(days=1, minutes=-390)
        for mid, ts in [('last',end.timestamp()), ('middle',start+1),
                        ('before',start-.001), ('first',start), ('tie',start)]:
            self.store.record(message(mid, received_at=ts), now=start+100)
        self.assertEqual(['first','tie','middle'],
                         [r['message_id'] for r in self.store.day_messages(self.key,DAY)])
        self.store.record(message('milliseconds', received_at=(start+2)*1000), now=start-1)
        self.assertEqual(4, len(self.store.day_messages(self.key,DAY)))
        self.store.record(message('nan', received_at=float('nan')), now=start+3)
        self.assertEqual(start+3,self.store.day_messages(self.key,DAY)[-1]['occurred_at'])

    def test_claim_concurrent_instances_and_expiry(self):
        stores = [DailyReportStore(self.path) for _ in range(8)]
        barrier = threading.Barrier(len(stores))
        def claim(store):
            barrier.wait()
            return store.claim(self.key, DAY, now=100, lease_seconds=10)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(claim, stores))
        self.assertEqual(1, sum(results))
        self.assertFalse(self.store.claim(self.key,DAY,now=109))
        self.assertTrue(DailyReportStore(self.path).claim(self.key,DAY,now=110))
        self.assertEqual(2,self.store.get_report(self.key,DAY)['attempts'])

    def test_failures_backoff_and_recovery(self):
        self.store.record(message(), now=stamp())
        now = 100.
        for failure in range(1,4):
            self.assertTrue(self.store.claim(self.key,DAY,now=now))
            self.assertTrue(self.store.mark_failed(self.key,DAY,'test error',now=now+1))
            row = self.store.get_report(self.key,DAY)
            self.assertEqual(failure,row['failures'])
            self.assertFalse(self.store.mark_failed(self.key,DAY,'duplicate',now=now+2))
            now = row['next_attempt_at']
            self.assertFalse(self.store.claim(self.key,DAY,now=now-.01))
        self.assertEqual(900, row['next_attempt_at'] - row['updated_at'])
        self.assertEqual(1, len(self.store.pending_days('2026-11-24')))
        self.store.recover_unsent()
        self.assertFalse(self.store.claim(self.key,DAY,now=now-1))
        self.assertTrue(self.store.claim(self.key,DAY,now=now))

    def test_generated_persistence_sending_uncertain_and_prune(self):
        self.store.record(message(), now=stamp())
        self.assertTrue(self.store.claim(self.key,DAY,now=100))
        self.assertTrue(self.store.mark_generated(self.key,DAY,{'topics':['测试']},'preview.png'))
        restarted = DailyReportStore(self.path)
        self.assertEqual({'topics':['测试']},restarted.get_report(self.key,DAY)['report_json'])
        self.assertTrue(restarted.mark_sending(self.key,DAY))
        self.assertFalse(restarted.mark_sending(self.key,DAY))
        self.assertFalse(restarted.mark_failed(self.key,DAY,'QQ outcome unknown',now=200))
        self.assertEqual('sending', restarted.get_report(self.key,DAY)['state'])
        self.assertFalse(DailyReportStore(self.path).claim(self.key,DAY,now=99999999))
        self.assertEqual([],restarted.pending_days('2026-11-24'))
        self.assertTrue(restarted.mark_sent(self.key,DAY,now=210))
        self.assertFalse(restarted.claim(self.key,DAY,now=999999999))
        self.assertEqual(1,restarted.prune('2026-11-24'))
        self.assertEqual([],restarted.day_messages(self.key,DAY))
        self.assertEqual('sent',DailyReportStore(self.path).get_report(self.key,DAY)['state'])

    def test_pending_day_bounds_and_wal(self):
        self.store.record(message('a'),now=stamp('2026-11-22'))
        self.store.record(message('b'),now=stamp())
        self.store.record(message('c'),now=stamp('2026-11-24'))
        self.assertEqual(['2026-11-22',DAY],
                         [r['day'] for r in self.store.pending_days('2026-11-24')])
        self.assertEqual([DAY],[r['day'] for r in self.store.pending_days('2026-11-24',DAY)])
        row = self.store.pending_days('2026-11-24',DAY)[0]
        self.assertEqual(1,row['message_count'])
        self.assertEqual('group1',row['group_id'])
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual('wal',conn.execute('PRAGMA journal_mode').fetchone()[0])

    def test_generated_can_be_reclaimed_and_reused_after_restart(self):
        self.assertTrue(self.store.claim(self.key,DAY,now=100,lease_seconds=10))
        self.assertTrue(self.store.mark_generated(self.key,DAY,'{"topics": []}','ready.png'))
        restarted = DailyReportStore(self.path)
        self.assertFalse(restarted.claim(self.key,DAY,now=109))
        self.assertTrue(restarted.claim(self.key,DAY,now=111))
        self.assertEqual('ready.png',restarted.get_report(self.key,DAY)['image_path'])
        self.assertTrue(restarted.mark_generated(self.key,DAY,{'topics':[]},'ready.png'))
        self.assertTrue(restarted.mark_sending(self.key,DAY))


if __name__ == '__main__':
    unittest.main()
