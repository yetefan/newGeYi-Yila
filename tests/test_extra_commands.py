"""Offline correction and preview tests against an isolated real SQLite repository."""
import os
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

_SCRATCH = tempfile.mkdtemp(prefix='yila_extra_tests_')
os.environ.setdefault('GEYI_DATA_DIR', _SCRATCH)
from newGeYi.memory.repository import MemoryRepository  # noqa: E402 - load plugin after isolated test setup
from newGeYi.storage.database import SQLiteStore, normalize_fact  # noqa: E402 - load plugin after isolated test setup
from newGeYi.routing import extra_commands as module  # noqa: E402 - load plugin after isolated test setup


class ExtraTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='yila_extra_case_')
        self.store = SQLiteStore(str(Path(self.temp.name) / 'state.sqlite3'))
        self.db = self.store._conn()
        self.key = 'bot:qq:onebot:group:host:1'
        self.store.add_user_fact(self.key, '10', '旧内容', keywords=['旧关键词'])
        self.fid = self.store.list_user_facts(self.key, '10')[0]['id']
        self.msg = types.SimpleNamespace(sender_id='10', is_group=True, text='伊菈修正记忆',
            session=types.SimpleNamespace(as_text=lambda: self.key))
        self.pages = {'10|' + self.key: [(self.fid, '旧内容')]}
        self.master = True
        self.path = Path(self.temp.name) / '开心,图[CQ:face,id=1]&.png'
        self.path.write_bytes(b'preview fixture')
        renderer = types.SimpleNamespace(
            emote_table={'开心': {'desc': '开心时用'}, '缺图': {'desc': ''}},
            available_emotes=lambda: [('开心', '开心时用')],
            _find_emote=lambda name: self.path if name == '开心' else None)
        self.config = {'memory_private_enabled': True, 'memory_private_to_group': False}
        self.memory = MemoryRepository(self.store, self.config)
        runtime = types.SimpleNamespace(config=self.config, store=self.store, memory=self.memory,
            renderer=renderer, permissions=types.SimpleNamespace(is_master=lambda m: self.master))
        router = types.SimpleNamespace(r=runtime, _memory_pages=self.pages,
            _memory_page_key=lambda m: m.sender_id + '|' + m.session.as_text(),
            _memory_page=lambda m: self.pages.get(m.sender_id + '|' + m.session.as_text()),
            _cmd_emote_status=lambda m: '开关:开 冷却180秒 每小时6张 最近5条')
        self.helper = module.ExtraCommands(router)

    def tearDown(self):
        self.store._conn().close()
        self.temp.cleanup()

    def fact(self):
        return self.db.execute('SELECT fact FROM user_facts WHERE id=?', (self.fid,)).fetchone()[0]

    def test_confirmation_required_and_sql_text_is_literal(self):
        new = "喜欢 '茶'; DROP TABLE user_facts; --"
        result = self.helper.handle(self.msg, '修正记忆 1 ' + new)
        self.assertIn('旧内容', result)
        self.assertIn(new, result)
        self.assertEqual(self.fact(), '旧内容')
        epoch = self.store.forget_epoch()
        self.assertIn('好，改过来啦', self.helper.handle(self.msg, '确认修正'))
        self.assertEqual(self.fact(), new)
        self.assertNotIn('10|' + self.key, self.pages)
        row = self.db.execute('SELECT fact_norm,keywords FROM user_facts WHERE id=?', (self.fid,)).fetchone()
        self.assertEqual(row[0], normalize_fact(new))
        self.assertNotIn('旧关键词', row[1])
        self.assertGreater(self.store.forget_epoch(), epoch)

    def test_cancel_and_expiry_never_write(self):
        self.helper.handle(self.msg, '修正记忆 1 新内容')
        self.helper.handle(self.msg, '取消修正')
        self.assertIn('没有等着确认的', self.helper.handle(self.msg, '确认修正'))
        self.helper.handle(self.msg, '修正记忆 1 新内容')
        with patch.object(module.time, 'time', return_value=time.time() + 301):
            self.assertIn('5 分钟', self.helper.handle(self.msg, '确认修正'))
        self.assertEqual(self.fact(), '旧内容')

    def test_sender_and_session_binding(self):
        self.helper.handle(self.msg, '修正记忆 1 新内容')
        self.msg.sender_id = '20'
        self.assertIn('没有等着确认的', self.helper.handle(self.msg, '确认修正'))
        self.msg.sender_id = '10'
        self.msg.session.as_text = lambda: self.key + 'other'
        self.assertIn('没有等着确认的', self.helper.handle(self.msg, '确认修正'))
        self.assertEqual(self.fact(), '旧内容')

    def test_changed_expired_and_other_owner_rejected(self):
        for sql in ("UPDATE user_facts SET fact='被别人改了'", 'UPDATE user_facts SET valid_to=1',
                    "UPDATE user_facts SET user_id='20'"):
            self.db.execute("UPDATE user_facts SET fact='旧内容',valid_to=0,user_id='10'")
            self.helper.handle(self.msg, '修正记忆 1 新内容')
            self.db.execute(sql)
            self.assertIn('这次我没改', self.helper.handle(self.msg, '确认修正'))

    def test_forget_generation_change_prevents_confirmation(self):
        self.helper.handle(self.msg, '修正记忆 1 新内容')
        with self.store.transaction():
            self.store._advance_forget(self.key, '10', self.store._buffer_high_watermark())
        self.assertIn('这次我没改', self.helper.handle(self.msg, '确认修正'))
        self.assertEqual(self.fact(), '旧内容')

    def test_sharing_permission_rechecked_at_confirmation(self):
        private_key = 'bot:qq:onebot:private:-:10'
        self.msg.is_group = False
        self.msg.session.as_text = lambda: private_key
        self.pages['10|' + private_key] = [(self.fid, '旧内容')]
        self.assertIn('等你点头', self.helper.handle(self.msg, '修正记忆 1 新内容'))
        self.memory.set_share_override(private_key, False)
        self.assertIn('这次我没改', self.helper.handle(self.msg, '确认修正'))
        self.assertEqual(self.fact(), '旧内容')

    def test_relationship_permission_blocks_snapshot(self):
        self.msg.is_group = False
        self.msg.session.as_text = lambda: 'bot:qq:onebot:private:-:10'
        self.pages['10|' + self.msg.session.as_text()] = [(self.fid, '旧内容')]
        self.memory.relation_policy = lambda msg: {'cross': False}
        self.assertIn('只能改', self.helper.handle(self.msg, '修正记忆 1 新内容'))
        self.assertEqual(self.fact(), '旧内容')

    def test_nonfact_and_bad_index(self):
        self.assertIn('印象和总结', self.helper.handle(self.msg, '修正记忆 印象 新内容'))
        self.assertIn('这编号对不上或者过期啦', self.helper.handle(self.msg, '修正记忆 2 新内容'))

    def test_status_reports_each_existing_renderer_limit(self):
        renderer = self.helper.router.r.renderer
        renderer._lock = threading.Lock()
        renderer._cfg_num = lambda key, default: default
        renderer._emote_allowed = lambda *args: False
        renderer._emote_at = {self.key: [time.time()] * 6}
        renderer._recent_replies = {self.key: [True]}
        reason = self.helper.status_reason(self.msg)
        for text in ('还在歇着', '这小时的额度用满了', '刚回话时已经发过表情了'):
            self.assertIn(text, reason)
        renderer._emote_allowed = lambda *args: True
        self.assertIn('额度够，能发', self.helper.status_reason(self.msg))
        self.config['emote_enabled'] = False
        self.assertIn('现在自动表情：关着呢', self.helper.status_reason(self.msg))

    def test_preview_permissions_missing_and_throttle(self):
        self.master = False
        self.assertIn('只有', self.helper.handle(self.msg, '预览表情 开心'))
        self.master = True
        self.assertIn('图丢了', self.helper.handle(self.msg, '预览表情 缺图'))
        code = self.helper.handle(self.msg, '预览表情 开心')
        self.assertTrue(code.startswith('[CQ:image,file=file:///'))
        self.assertEqual(code.count('[CQ:'), 1)
        self.assertIn('&#44;', code)
        self.assertIn('&#91;CQ:face', code)
        self.assertIn('15 秒', self.helper.handle(self.msg, '预览表情 开心'))
        self.assertIn('冷却', self.helper.handle(self.msg, '表情列表'))


if __name__ == '__main__':
    unittest.main()
