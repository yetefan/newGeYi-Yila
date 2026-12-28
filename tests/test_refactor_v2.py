"""Only isolated state trees, synthetic actors and deterministic draws."""
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import json
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from unittest.mock import Mock, patch

from newGeYi import config
from newGeYi.cards.core import game
from newGeYi.cards.discovery import RULES
from newGeYi.cards.service import Cards
from newGeYi.runtime.app import Runtime
from newGeYi.runtime.instance import Instance
from newGeYi.storage.snapshots import BackupWorker, create, restore, snapshots
from newGeYi.storage.database import SQLiteStore
from newGeYi.tools.prepare_instance import prepare
from . import test_cards as fixtures


class V2(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def test_auto_retention_scope(self):
        db = SQLiteStore(str(self.root / 'geyi.sqlite3'))
        db.close()
        manual = create(self.root, 'yila')
        folder = manual.parent
        protected = [manual / 'manifest.json']
        for name in ('cards/backups/manual.zip', 'backups-v2/other/auto-1/manifest.json',
                     'archive/restore-point', 'backups-v2/yila/auto-2/manifest.json'):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{}', encoding='utf8')
            protected.append(path)
        for suffix, kind, owner in [('3','manual','yila'), ('4','automatic','other'),
                                    ('5','automatic','yila')]:
            path = folder / ('auto-' + suffix) / 'manifest.json'
            path.parent.mkdir()
            path.write_text(json.dumps(dict(format=1, instance=owner, kind=kind,
                                            snapshot='auto-3' if suffix == '5' else path.parent.name)))
            protected.append(path)
        original = [p.read_bytes() for p in protected]
        worker = BackupWorker(self.root, 'yila', {})
        def once():
            worker.stop.clear()
            with patch.object(worker.stop, 'wait', side_effect=lambda delay: worker.stop.set()):
                worker.run()
        once()
        first, = snapshots(folder)
        once()
        self.assertEqual(snapshots(folder), [first])
        for _ in range(7):
            create(self.root, 'yila', automatic=True)
        self.assertFalse(first.exists())
        self.assertEqual(len(snapshots(folder)), 7)
        create(self.root, 'yila', keep=0, automatic=True)
        self.assertEqual(len(snapshots(folder)), 8)
        create(self.root, 'yila', keep=2, automatic=True)
        self.assertEqual(len(snapshots(folder)), 2)
        self.assertEqual([p.read_bytes() for p in protected], original)

    def test_retired_config_archive(self):
        path = self.root / 'config.json'
        old = dict(image_enabled=True, image_gen_enabled=True, image_prompt_private='test')
        path.write_text(json.dumps(old), 'utf8')
        with patch.object(config, 'get_config_path', return_value=path):
            current = config.load_config()
            self.assertTrue(current['image_enabled'])
            self.assertNotIn('image_gen_enabled', current)
            self.assertNotIn('image_prompt_private', current)
            config.save_config(current)
        archived, = (self.root / 'retired-config').glob('*.json')
        self.assertEqual(json.loads(archived.read_text('utf8')), old)

    def test_concurrent_discovery(self):
        with game(self.root) as g:
            fixtures.Cards().fill(g)
        def attempt(user):
            with game(self.root) as g:
                return g.discover(user, '词0!')
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(attempt, ('71', '72')))
        self.assertEqual(sum(map(len, results)), 1)
        self.assertTrue(next(entry for result in results for entry in result)['first_discovery'])

    def test_discovery(self):
        start = datetime(2026, 12, 1, 23, 55)
        rng = Mock()
        rng.randint.side_effect = lambda low, high: high
        with game(self.root, now=start) as g:
            ids = fixtures.Cards().fill(g)
            for i, card in enumerate(ids[:6]):
                word = f'词{i}!'
                # Each discovery starts a per-player wait across all cards.
                entry, = g.discover('1' if not i else str(10+i), word, rng)
                self.assertEqual('secret', entry['mark'])
                cycle = g.seen('discover:v2:' + card)
                self.assertEqual(cycle['chance'], RULES[i+1][1][1])
                self.assertEqual(datetime.fromisoformat(cycle['until']), start + timedelta(days=RULES[i+1][0][1]))
                self.assertFalse(g.discover('2', word, rng))
                self.assertIsNone(g.seen('try:v2:2:' + card))
        key = 'discover:v2:' + ids[0]
        with game(self.root, now=start + timedelta(days=3)) as g:
            self.assertFalse(g.discover('1', '词0!', rng))
            self.assertEqual(g.seen(key)['chance'], 80)
            self.assertFalse(g.discover('2', '词0!', rng))
            self.assertFalse(g.discover('2', '词0!', rng))
            self.assertEqual(g.seen(key)['chance'], 90)
            g.record(key, dict(g.seen(key), chance=99))
            self.assertFalse(g.discover('3', '词0!', rng))
            self.assertEqual(g.seen(key)['chance'], 100)
            g.player('2')
            trade = g.trade('1', '2', next(x['i'] for x in g.items('1') if x['c'] == ids[0])).split('确认赠送 ')[1][:10]
            g.confirm('2', trade, True, '赠送')
        with game(self.root, now=start + timedelta(days=3, minutes=5)) as g:
            self.assertFalse(g.discover('1', '词0!', rng))  # gift restarted the card cooldown
        with game(self.root, now=start + timedelta(days=6, minutes=5)) as g:
            self.assertFalse(g.discover('2', '词0!', rng))
            entry, = g.discover('1', '词0!', rng)
            self.assertFalse(entry['first_discovery'])
            self.assertEqual(entry['mark'], '')
            self.assertEqual(g.seen(key)['chance'], 80)

    def test_legacy_and_rank(self):
        with game(self.root / 'cards') as g:
            c = fixtures.Cards().fill(g)[0]
            g.receive('1', c, '发现')
            # Recreate an old ledger that predates both cooldown records.
            g.q("delete from once where s=? and k in (?,?)",g.s,'discover:v2:'+c,'discover:personal:1')
            g.q('update found set ts=NULL')
        with game(self.root / 'cards') as g:
            rng = Mock()
            rng.randint.side_effect = lambda low, high: high
            self.assertFalse(g.discover('2', '词0!', rng))
            self.assertIsNone(g.seen('discover:v2:' + c)['last'])
            self.assertEqual(g.found[c]['u'], '1')
        service = Cards(SimpleNamespace(), self.root)
        for _ in range(2):
            self.assertTrue(service.report(SimpleNamespace(target_id='9'), '2026-12-01',
                                           {'messages':[{'sender_id':'1'}]}))
        with game(self.root / 'cards') as g:
            self.assertTrue(g.seen('日报结算:9:2026-12-01'))
            self.assertEqual(g.one("select count(*) from events where kind='发现'")[0], 1)

    def test_two_hosts(self):
        roots = []
        for i, name in enumerate(('甲', '乙')):
            host = self.root / str(i)
            prepare(host, 'test'+str(i), str(11+i), name, '10', 4000+i, 4100+i, 4200+i, 4300+i)
            state = host / 'plugin/data/newGeYi'
            roots.append(state)
            (state / 'role_prompt.webui.txt').write_text(name, 'utf8')
            self.assertFalse((state / 'geyi.sqlite3').exists())
            with patch.dict('os.environ', GEYI_DATA_DIR=str(state)):
                r = Runtime()
                self.assertEqual(r.load_role_prompt(), name)
                self.assertIs(r.gateway.foreground._semaphore, r.gateway.background._semaphore)
                self.assertEqual(r.config['triggers'], [name])
                self.assertFalse(r.config['galgame_exempt_ids'])
                self.assertFalse(r.config['api_endpoint'])
                self.assertFalse(any((r.press, r.cards, r.daily_report, r.shrimp, r.life)))
                self.assertFalse(r.commands._dispatch(SimpleNamespace(text='消息榜', is_group=True)))
                self.assertFalse(r.commands.try_handle(SimpleNamespace(text='伊菈卡牌社', is_group=True)))
                r.store.add_user_fact('global', '77', name)
                with r.store.transaction() as con:
                    con.execute("insert into user_relationship(user_id,affection) values('77',?)", (i+1,))
                r.store.close()
        a, b = [SQLiteStore(str(p / 'geyi.sqlite3')) for p in roots]
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        backup = create(roots[0], 'test0')
        a.purge_user_facts('global','77')
        self.assertEqual(a.count_user_facts('global','77'), 0)
        self.assertTrue(b.find_user_fact('global','77','乙'))
        self.assertEqual(b._conn().execute('select affection from user_relationship').fetchone()[0], 2)
        with self.assertRaises(ValueError):
            restore(backup, self.root / 'bad', 'test1')
        restore(backup, self.root / 'ok', 'test0')
        recovered = SQLiteStore(str(self.root / 'ok/geyi.sqlite3'))
        self.addCleanup(recovered.close)
        self.assertTrue(recovered.find_user_fact('global','77','甲'))
        self.assertFalse(a.find_user_fact('global','77','甲'))

    def test_card_worker_preserves_season(self):
        service = Cards(SimpleNamespace(), self.root)
        with game(self.root / 'cards') as g:
            self.assertTrue(g.cfg['battle']['switches']['竞技场'])
        with patch('newGeYi.cards.modes.season') as season, patch.object(
                service.stop, 'wait', side_effect=lambda seconds: service.stop.set()):
            service.worker()
            season.assert_called_once()

    def test_ownership(self):
        one = Instance('one','11','甲',(('12','乙'),))
        two = Instance('two','12','乙',(('11','甲'),), frozenset())
        def accepts(instance, target, sender='77', raw='普通聊天'):
            event = SimpleNamespace(bot_info=SimpleNamespace(id=target), data=SimpleNamespace(user_id=sender))
            return instance.accepts(event,raw,set(Runtime.AT_ID_RE.findall(raw)))
        self.assertTrue(accepts(one,'11',raw='[OP:at,id=11]'))
        self.assertFalse(accepts(two,'12',raw='[OP:at,id=11]'))
        self.assertFalse(accepts(one,'12'))
        self.assertFalse(accepts(one,'11','12'))
        self.assertFalse(accepts(two,'12',raw='甲菜单'))
        self.assertTrue(accepts(two,'12'))
        self.assertFalse(two.valid_host(SimpleNamespace(Proc_data={'bot_info_dict':{'a':object(),'b':object()}})))
