"""Strict command-prefix isolation across all core command families."""
import os
import tempfile
import types
import unittest
from unittest.mock import patch

os.environ.setdefault('GEYI_DATA_DIR', tempfile.mkdtemp(prefix='strict_prefix_'))
from newGeYi.routing.commands import CommandRouter
from newGeYi.presentation.menu_card import GROUPS


class StrictPrefixTest(unittest.TestCase):
    def setUp(self):
        self.replies = []
        self.writes = []
        self.master = False
        self.admin = False
        self.store = types.SimpleNamespace(set_setting=lambda key, val: self.writes.append((key, val)),
            get_setting=lambda key, default='': default)
        self.runtime = types.SimpleNamespace(config={}, store=self.store,
            permissions=types.SimpleNamespace(is_master=lambda msg: self.master,
                is_group_admin=lambda msg: self.admin),
            reply=lambda msg, text: self.replies.append(text))
        self.router = CommandRouter(self.runtime)
        self.router.menu_image = lambda: ''

    def msg(self, text, group=False, mentioned=False):
        return types.SimpleNamespace(text=text, raw_text=text, sender_id='10', sender_is_bot=False,
            sender_name='用户', is_group=group, mentioned_bot=mentioned,
            session=types.SimpleNamespace(as_text=lambda: 'bot:qq:onebot:private:-:10', target_id='10'))

    def test_every_unprefixed_command_family_is_rejected_without_side_effects(self):
        families = ('菜单','状态','记忆','忘了我','确认忘了我','记住 喜欢茶','叫我 小明','我的称呼',
            '共同经历','我的约定','纠正经历 1 内容','删除约定 1','剧情篇章','新建剧情 一天',
            '剧情模式开','沉浸模式开','设定角色 旅行者','旁白 继续','旁白：去花园','撤回旁白',
            '剧情摘要','陪聊模式 专注','暂时安静','主动私聊状态','允许主动私聊','群聊记忆关',
            '世界书状态','今日额度','本群其他AI 列表','AI过滤 高','赞助加 1','修正记忆 1 新内容',
            '确认修正','取消修正','预览表情 开心','绘图菜单','画图 花园','自拍','.nai help',
            '.voice test','.voice status','.bili wander')
        for group in (False,True):
            for text in families:
                for mentioned in (False,True):
                    with self.subTest(text=text,group=group,mentioned=mentioned):
                        self.assertFalse(self.router.try_handle(self.msg(text,group,mentioned)))
        self.assertEqual(self.replies,[])
        self.assertEqual(self.writes,[])

    def test_name_in_parameter_or_after_mention_never_counts_as_prefix(self):
        for text in ('叫我 伊菈','旁白 伊菈去花园','请 伊菈菜单','@伊菈 菜单','@other 伊菈菜单',
                     '[CQ:at,qq=1]伊菈菜单','前面叙述 伊菈菜单','小伊菈菜单','伊菈'):
            self.assertFalse(self.router.try_handle(self.msg(text,mentioned=True)),text)
        self.assertEqual(self.replies,[])

    def test_name_separator_variants_are_supported(self):
        for text in ('伊菈菜单','伊菈 菜单','伊菈：菜单','伊菈: 菜单','  伊菈 菜单  '):
            self.assertTrue(self.router.try_handle(self.msg(text)),text)
            self.assertIn('伊菈菜单',self.replies[-1])

    def test_prefixed_commands_preserve_master_and_group_permissions(self):
        self.assertTrue(self.router.try_handle(self.msg('伊菈赞助名单')))
        self.assertIn('只有我家主人和骰主',self.replies[-1])
        self.assertTrue(self.router.try_handle(self.msg('伊菈本群主动开',group=True)))
        self.assertIn('只有我家主人和骰主',self.replies[-1])
        self.admin=True
        self.assertTrue(self.router.try_handle(self.msg('伊菈：本群主动开',group=True)))
        self.assertEqual(len(self.writes),1)
        self.assertEqual(self.writes[0][1],'1')

    def test_retired_commands_fall_through(self):
        for text in ('伊菈绘图菜单', '伊菈摸鱼', '伊菈自拍', '伊菈绘图切换 5', '伊菈博物馆'):
            self.assertFalse(self.router.try_handle(self.msg(text)), text)

    def test_dot_voice_aliases_are_removed_even_after_name(self):
        self.master=True
        for text in ('伊菈.voice test','伊菈 .voice status','伊菈.nai help','伊菈.bili wander'):
            self.assertFalse(self.router.try_handle(self.msg(text)),text)

    def test_menu_chips_all_have_full_prefix(self):
        for title,note,chips in GROUPS:
            for chip in chips:
                self.assertTrue(chip.startswith('伊菈'),(title,chip))

    def test_dynamic_help_examples_do_not_rewrite_user_payload(self):
        self.router.r.store=types.SimpleNamespace(get_background=lambda key:'旁白 伊菈不应被改写')
        self.assertIn('旁白 伊菈不应被改写',self.router._cmd_group_background_view(self.msg('伊菈群背景')))
        for method in ('_cmd_menu','_cmd_private_menu','_cmd_admin_menu'):
            text=getattr(self.router,method)(self.msg('伊菈菜单'))
            for line in text.splitlines():
                if line.startswith('[') and '] ' in line:
                    body=line.split('] ',1)[1]
                    for item in body.split(' | '):
                        self.assertTrue(item.startswith('伊菈'),(method,item))


if __name__=='__main__':
    unittest.main()
