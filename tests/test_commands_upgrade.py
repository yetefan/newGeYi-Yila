"""Command integration contracts retained while absorbing upstream features (offline)."""
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('GEYI_DATA_DIR', tempfile.mkdtemp(prefix='yila_commands_import_'))
from newGeYi.models import IncomingMessage, SessionKey
from newGeYi.routing.commands import CommandRouter
from newGeYi.memory.repository import MemoryRepository
from newGeYi.storage.database import SQLiteStore


def message(text, group=False, sender='10', mentioned=False):
    return IncomingMessage(SessionKey('bot', 'qq', 'onebot', 'group' if group else 'private',
        host_id='host' if group else '-', target_id='100' if group else sender),
        'm1', sender, '测试用户', text, text, group, mentioned, None, None)


class CommandUpgradeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='yila_commands_case_')
        self.store = SQLiteStore(str(Path(self.tmp.name) / 'memory.sqlite3'))
        self.replies = []
        self.master = False
        self.admin = False
        self.config = {'immersion_enabled': True, 'narrator_enabled': True,
                       'memory_private_enabled': True, 'galgame_enabled': False}
        self.memory = MemoryRepository(self.store, self.config)
        self.r = types.SimpleNamespace(store=self.store, memory=self.memory, config=self.config,
            permissions=types.SimpleNamespace(is_master=lambda m: self.master,
                                              is_group_admin=lambda m: self.admin),
            reply=lambda msg, text: self.replies.append(text))
        self.cmd = CommandRouter(self.r)

    def tearDown(self):
        self.store._conn().close()
        self.tmp.cleanup()

    def test_old_bare_generic_commands_stay_chat(self):
        for group in (False, True):
            for text in ('菜单', '状态', '记忆', '忘了我', '今日用量', '用量'):
                self.assertFalse(self.cmd.try_handle(message(text, group=group)), text)
        self.assertEqual(self.replies, [])

    def test_private_story_commands_require_role_prefix(self):
        self.assertTrue(self.cmd.try_handle(message('伊菈沉浸模式开')))
        self.assertIn('已进入沉浸模式', self.replies[-1])
        self.assertTrue(self.cmd.try_handle(message('伊菈设定角色 测试旅行者')))
        self.assertIn('测试旅行者', self.replies[-1])
        self.assertTrue(self.cmd.try_handle(message('伊菈沉浸状态')))
        self.assertIn('测试旅行者', self.replies[-1])
        self.assertTrue(self.cmd.try_handle(message('伊菈我的约定')))
        self.assertIn('暂无记录', self.replies[-1])

    def test_group_story_switch_checks_permission_with_and_without_prefix(self):
        self.assertFalse(self.cmd.try_handle(message('新建剧情 测试', group=True)))
        self.assertEqual(self.replies, [])
        self.assertTrue(self.cmd.try_handle(message('伊菈新建剧情 测试', group=True)))
        self.assertIn('群管或骰主', self.replies[-1])
        self.admin = True
        self.assertTrue(self.cmd.try_handle(message('伊菈新建剧情 测试', group=True)))
        self.assertIn('已新开', self.replies[-1])
        self.assertTrue(self.cmd.try_handle(message('伊菈沉浸模式开', group=True)))
        self.assertIn('只支持私聊', self.replies[-1])

    def test_extra_commands_run_before_new_and_old_dispatch(self):
        calls = []
        self.cmd.extra_commands.handle = lambda msg, text: calls.append(text) or 'extra handled'
        self.assertTrue(self.cmd.try_handle(message('伊菈沉浸模式开')))
        self.assertEqual(calls, ['沉浸模式开'])
        self.assertEqual(self.replies[-1], 'extra handled')

    def test_reset_clears_local_live_context_and_upstream_caches(self):
        calls = []
        self.r.live_context = types.SimpleNamespace(clear=lambda key: calls.append(('live', key)))
        self.r.images = types.SimpleNamespace(clear_session=lambda key: calls.append(('image', key)))
        self.r.private_turns = types.SimpleNamespace(clear_session=lambda key: calls.append(('turn', key)))
        msg = message('伊菈清空上下文')
        self.store.add_turn(msg.session.as_text(), 'user', '旧上下文')
        self.assertTrue(self.cmd.try_handle(msg))
        self.assertEqual(self.store.recent_turns(msg.session.as_text()), [])
        self.assertEqual([kind for kind, key in calls], ['live', 'image', 'turn'])
        self.assertTrue(all(key == msg.session.as_text() for kind, key in calls))

    def test_old_and_new_memory_deletion_share_page_cas(self):
        msg = message('伊菈记忆')
        key = msg.session.as_text()
        self.store.add_user_fact(key, '10', '喜欢热茶')
        self.cmd._cmd_view_my_memory(msg)
        self.assertTrue(self.cmd.try_handle(message('伊菈删除记忆 1')))
        self.assertEqual(self.memory.visible_user_facts(msg), [])
        self.assertIn('划掉', self.replies[-1])

    def test_stale_memory_page_does_not_delete_updated_fact(self):
        msg = message('伊菈记忆')
        self.store.add_user_fact(msg.session.as_text(), '10', '喜欢热茶')
        self.cmd._cmd_view_my_memory(msg)
        row = self.memory.visible_user_facts(msg)[0]
        snapshot = self.memory.snapshot_user_fact_correction(msg, row['id'])
        self.assertEqual(self.memory.confirm_user_fact_correction(msg, snapshot, '喜欢凉茶'), 'ok')
        self.cmd._cmd_delete_memory(msg, '1')
        self.assertEqual(self.memory.visible_user_facts(msg)[0]['fact'], '喜欢凉茶')

    def test_picture_menu_and_report_escape_action_parameters(self):
        path = str(Path(self.tmp.name) / '图,[CQ:face,id=1].png')
        with patch('newGeYi.presentation.menu_card.render_menu_card', return_value=path):
            code = self.cmd.menu_image()
        self.assertEqual(code.count('[CQ:'), 1)
        self.assertIn('&#44;', code)
        self.assertIn('&#91;CQ:face', code)
        with patch('newGeYi.presentation.report_card.render_report', return_value=path):
            code = self.cmd._report_image('报告\n第一行\n第二行')
        self.assertEqual(code.count('[CQ:'), 1)
        self.assertIn('&#44;', code)

    def test_status_reports_missing_proactive_profile(self):
        self.config['private_active_enabled'] = True
        self.r.private_active = types.SimpleNamespace(
            planner=types.SimpleNamespace(profile_error=lambda: '缺少角色日常种子'))
        self.assertTrue(self.cmd.try_handle(message('伊菈主动私聊状态')))
        self.assertIn('角色资料未就绪：缺少角色日常种子', self.replies[-1])


if __name__ == '__main__':
    unittest.main()
