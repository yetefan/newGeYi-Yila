# -*- encoding: utf-8 -*-
"""菜单拆分（2026-11-12）：公开菜单只留用户指令，管理指令整体挪进「伊菈管理菜单」。

为什么要有测试：菜单是**唯一**自己介绍自己的地方，拆错的表现不是报错，
而是「普通人被刷半屏管理指令」或者「群管找不到开关」——两种都要等有人抱怨才会发现。
"""

from __future__ import annotations

import copy
import os
import tempfile
import unittest

_SCRATCH = tempfile.mkdtemp(prefix='geyi_menu_split_tests_')
os.environ.setdefault('GEYI_DATA_DIR', _SCRATCH)

from newGeYi.routing.commands import CommandRouter  # noqa: E402

CONFIG = {
    'triggers': ['伊菈'], 'worldbook_enabled': True, 'active_enabled': True,
    'active_shadow': True, 'memory_curator_enabled': True,
    'image_enabled': True, 'voice_enabled': True, 'private_enabled': True,
    'sponsor_tier1_ids': ['111'], 'sponsor_tier2_ids': [],
}


class _Store:
    def get_setting(self, key, default=None):
        return default


class _Perms:
    def __init__(self, master=False, admin=False):
        self.master = master
        self.admin = admin

    def is_master(self, msg):
        return self.master

    def is_group_admin(self, msg):
        return self.admin


class _Session:
    def as_text(self):
        return 'h:qq:onebot:group:-:1'


class _Msg:
    def __init__(self, text='', is_group=True, sender_id='10001'):
        self.text = text
        self.is_group = is_group
        self.sender_id = sender_id
        self.session = _Session()


class _Runtime:
    def __init__(self, perms):
        self.config = copy.deepcopy(CONFIG)
        self.gateway = None
        self.store = _Store()
        self.permissions = perms
        self.replies: list[str] = []
        self.video_context = None

    def reply(self, msg, text):
        self.replies.append(text)


class MenuSplitTest(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.render_patch = patch('newGeYi.presentation.report_card.render_reports', return_value=[])
        self.render_patch.start()
        self.addCleanup(self.render_patch.stop)

    def test_menu_cache(self):
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path
        from unittest.mock import patch, Mock

        def draw(channel, states, dest):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b'png')
            return str(dest)

        router = CommandRouter(_Runtime(_Perms()))
        with tempfile.TemporaryDirectory() as folder, \
                patch('newGeYi.config.get_state_dir', return_value=Path(folder)), \
                patch('newGeYi.presentation.menu_card.render_menu_card', side_effect=draw) as render:
            router.warm_menus()
            normal, board = router.menu_image(), router.menu_image(True)
            self.assertNotEqual(normal, board)
            self.assertEqual(render.call_count, 2)
            router.r.config['voice_enabled'] = False
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(router.menu_image, [False] * 12))
            self.assertEqual(len(set(results)), 1)
            self.assertNotEqual(results[0], normal)
            self.assertEqual(render.call_count, 3)
            render.call_args.args[2].unlink()
            self.assertNotEqual(router.menu_image(), results[0])
            self.assertEqual(render.call_count, 4)
            router.r.gateway = Mock()
            router.r.gateway.current_summary.return_value = '新渠道'
            self.assertTrue(router.menu_image())
            self.assertEqual(render.call_count, 4)
            router.r.config['voice_enabled'] = True
            render.side_effect = None
            render.return_value = ''
            self.assertEqual(router.menu_image(), '')
            render.side_effect = draw
            self.assertTrue(router.menu_image())
            self.assertEqual(render.call_count, 6)

    def _router(self, **perms):
        router = CommandRouter(_Runtime(_Perms(**perms)))
        router.menu_image = lambda: ''  # Text-menu contract; card rendering has separate coverage.
        return router

    def _send(self, text, **perms):
        runtime = _Runtime(_Perms(**perms))
        router = CommandRouter(runtime)
        router.menu_image = lambda: ''
        router.try_handle(_Msg(text if text.startswith('伊菈') else '伊菈' + text))
        return '\n'.join(runtime.replies)

    # ---------- 公开菜单 ----------
    def test_public_menu_lists_user_commands(self):
        text = self._router()._cmd_menu(None)
        for word in ('伊菈状态', '今日用量', '我的记忆', '叫我', '共同经历', '我的约定',
                     '剧情模式', '世界书状态'):
            self.assertIn(word, text, '公开菜单少了用户指令：%s' % word)

    # 私聊专用的玩法（2026-11-21 起整体挪进「伊菈私聊菜单」）
    PRIVATE_ONLY = ('关系', '今日额度', '群聊记忆开', '剧情篇章', '新建剧情', '续接剧情', '重开剧情', '剧情回顾',
                    '删除回顾', '沉浸模式开', '沉浸状态', '设定角色', '旁白', '撤回旁白', '剧情摘要',
                    '允许主动私聊', '关闭主动私聊', '主动私聊状态', '暂时安静', '恢复陪聊', '陪聊状态', '陪聊模式')

    def test_public_menu_has_no_private_only_commands(self):
        text = self._router()._cmd_menu(None)
        for word in ('今日额度', '新建剧情', '剧情回顾', '沉浸模式开', '设定角色', '旁白 ', '撤回旁白',
                     '允许主动私聊', '陪聊模式', '群聊记忆开'):
            self.assertNotIn(word, text, '私聊专用指令不该出现在公开菜单：%s' % word)

    def test_public_menu_points_to_private_menu(self):
        self.assertIn('伊菈私聊菜单', self._router()._cmd_menu(None))

    # ---------- 私聊菜单 ----------
    def test_private_menu_lists_every_private_only_command(self):
        text = self._router()._cmd_private_menu(None)
        for word in self.PRIVATE_ONLY:
            self.assertIn(word, text, '私聊菜单少了指令：%s' % word)

    def test_private_menu_has_no_admin_commands_or_thanks(self):
        text = self._router()._cmd_private_menu(None)
        for word in ('渠道状态', '切换渠道', '设置key', '赞助加', '重载设定', '本群被动', '鸣谢'):
            self.assertNotIn(word, text, '管理内容不该出现在私聊菜单：%s' % word)
        self.assertIn('伊菈菜单', text)                                    # 有回到主菜单的指路

    def test_private_menu_command_opens_in_private_and_hints_in_group(self):
        for alias in ('伊菈私聊菜单', '私聊菜单'):
            runtime = _Runtime(_Perms())
            CommandRouter(runtime).try_handle(_Msg(alias if alias.startswith('伊菈') else '伊菈' + alias, is_group=False))
            self.assertIn('旁白', ''.join(runtime.replies), alias)
        runtime = _Runtime(_Perms())
        CommandRouter(runtime).try_handle(_Msg('伊菈私聊菜单', is_group=True))
        reply = ''.join(runtime.replies)
        self.assertIn('私聊', reply)
        self.assertNotIn('旁白', reply)                                    # 群里不展开私聊玩法

    def test_every_private_command_in_the_menu_is_actually_handled(self):
        """菜单里写的指令不能是死的：私聊菜单列出的每个命令名，路由里都得有对应分支。"""
        import inspect
        source = inspect.getsource(CommandRouter)
        for word in ('剧情篇章', '新建剧情', '续接剧情', '重开剧情', '剧情回顾', '删除回顾', '沉浸模式开',
                     '设定角色', '撤回旁白', '剧情摘要', '允许主动私聊', '暂时安静', '陪聊模式', '今日额度'):
            self.assertIn(word, source, '菜单里写了但路由里没有：%s' % word)

    def test_public_menu_shows_only_group_reply_switches(self):
        text = self._router()._cmd_menu(None)
        from newGeYi.presentation.menu_card import GROUPS
        for word in ('伊菈本群主动 开/关', '伊菈本群被动 开/关'):
            self.assertIn(word, text)
            self.assertIn(word, GROUPS[3][2])
        for word in ('渠道状态', '切换渠道', '设置key', '静默列表', '重载设定',
                     '赞助加', '重置上下文', '休眠时间', '导出记忆', '设置群背景'):
            self.assertNotIn(word, text, '管理指令不该出现在公开菜单：%s' % word)

    def test_public_menu_points_to_admin_menu(self):
        self.assertIn('伊菈管理菜单', self._router()._cmd_menu(None))

    # ---------- 管理菜单 ----------
    def test_admin_menu_lists_admin_commands(self):
        text = self._router()._cmd_admin_menu(None)
        for word in ('本群被动', '本群主动', '设置群背景', '渠道状态', '切换渠道',
                     '设置key', '静默列表', '赞助名单', '休眠时间', '导出记忆',
                     '剧情模式列表', '当前渠道'):
            self.assertIn(word, text, '管理菜单少了指令：%s' % word)

    def test_admin_menu_has_no_thanks(self):
        """鸣谢只属于公开菜单：管理菜单是骰主自己看的，不需要。"""
        self.assertNotIn('鸣谢', self._router()._cmd_admin_menu(None))

    # ---------- 权限 ----------
    def test_normal_user_cannot_see_admin_menu(self):
        text = self._send('伊菈管理菜单')
        self.assertIn('群管和骰主', text)
        self.assertNotIn('渠道状态', text)

    def test_group_admin_can_see_admin_menu(self):
        text = self._send('管理菜单', admin=True)
        self.assertIn('本群被动', text)
        self.assertIn('渠道状态', text)

    def test_master_can_see_admin_menu(self):
        text = self._send('管理员菜单', master=True)
        self.assertIn('本群被动', text)

    def test_public_menu_is_open_to_everyone(self):
        text = self._send('伊菈菜单')
        self.assertIn('伊菈菜单', text)
        self.assertNotIn('群管和骰主才', text)

    def test_private_message_can_open_admin_menu_as_master(self):
        runtime = _Runtime(_Perms(master=True))
        CommandRouter(runtime).try_handle(_Msg('伊菈管理菜单', is_group=False))
        self.assertIn('本群被动', '\n'.join(runtime.replies))


if __name__ == '__main__':
    unittest.main()
