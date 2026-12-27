import base64
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from PIL import Image

from newGeYi.context.forwards import FAILED, Records, row
from newGeYi.context.images import ImageContext
from newGeYi.models import ModelResult
from newGeYi.presentation.shrimp_card import render
from newGeYi.runtime.app import Runtime
from newGeYi.runtime.shrimp import MENU, Shrimp, validate
from newGeYi.storage.shrimp import BJ, PERIODS, WEEK, Ledger, start
from newGeYi.tests.test_forwards import message


def vote(*pairs):
    return {
        'title': '催债式告白',
        'summary': '群友们在接梗',
        'reason': '这是调侃',
        'comment': '真有你的。',
        'rows': [p[0] for p in pairs],
        'scores': list(map(list, pairs)),
    }


class BoardTest(TestCase):
    @patch('newGeYi.presentation.shrimp_replay.avatar', return_value=None)
    def test_long_legacy_replay_paginates(self, avatar):
        from newGeYi.presentation.shrimp_replay import cards

        rows = [row(str(i), '10001', '甲', 1700000000, '说了很长的一段话。' * 6) for i in range(18)]
        body = validate(vote((1, 25)), rows, {1})
        body.update(rows=rows, number=12)
        sizes = [page.size for page in cards([body], True, [])]
        self.assertGreater(len(sizes), 1)
        self.assertTrue(all(w == 1100 and h <= 2415 for w, h in sizes))

    def test_zero_participant_hidden_in_mixed_event(self):
        self.add('围观', '2', '10002')
        self.result((1, 35), (2, 0))
        self.s.score(message('[OP:reply,id=2]伊菈评虾头', '10'), '评虾头')
        self.assertIn('没有', self.s.query(self.m, '虾头记录 @10002'))
        with patch('newGeYi.presentation.shrimp_replay.avatar', return_value=None):
            self.assertEqual('', self.s.query(self.m, '虾头记录 @10001'))
        self.assertIn('[CQ:image', self.r.reply.call_args.args[1])
        with self.s.db.open() as db:
            self.assertEqual(self.s.db.scene(db, 1)[-1]['text'], '围观')

    def test_zero_hidden_promotion_and_admin_number(self):
        self.result((1, 0))
        for _ in range(2):
            self.assertNotIn('#', self.s.score(self.m, '评虾头'))
        self.r.gateway.chat.assert_called_once()
        for cmd in ('虾头名场面', '虾头事件 1', '虾头事件 催债式告白', '我的虾头记录', '虾头记录 @10001'):
            self.assertIn('没有', self.s.query(message(cmd), cmd))
        self.add('另一件事', '2', '10002')
        self.result((2, 33))
        self.assertIn('#1《', self.s.score(message('[OP:reply,id=2]伊菈评虾头', '10'), '评虾头'))
        self.result((1, 42))
        self.assertIn('#2《', self.s.score(self.m, '复审'))
        self.assertIn('同名', self.s.query(self.m, '虾头事件 催债式告白'))
        self.r.permissions.is_master.return_value = True
        self.s.query(self.m, '虾头修正 1 10002 11')
        self.assertEqual(self.ranks()[1][:2], ('10002', 11))
        self.result((1, 0))
        self.assertNotIn('#', self.s.score(self.m, '复审'))
        self.assertIn('没有', self.s.query(self.m, '虾头事件 2'))
        self.assertIn('没有', self.s.query(self.m, '虾头记录 @10001'))
        with patch('newGeYi.presentation.shrimp_replay.avatar', return_value=None):
            self.assertEqual('', self.s.query(message('我的虾头记录', uid='10002'), '我的虾头记录'))
        self.assertIn('[CQ:image', self.r.reply.call_args.args[1])

    def test_replay_context_does_not_consume_other_evidence(self):
        self.add('前文', '2', '10002')
        self.add('计分的那句', '3', '10003')
        self.add('第一条反应', '4', '10004')
        self.result((3, 45))
        with patch('newGeYi.runtime.shrimp_scene.time.time', return_value=1700000000):
            self.s.score(message('[OP:reply,id=3]伊菈评虾头', '10'), '评虾头')
        self.add('第二条反应', '5', '10005')
        self.r.records.recent(message('外群', '6', group='77777'), True)
        self.r.records.recent(replace(message('另一空间', '7'), memory_space_id='story'), True)
        self.r.records.recent(replace(message('过期', '8'), received_at=1700000120), True)
        self.s = Shrimp(self.r, self.folder)
        with self.s.db.open() as db:
            rows = self.s.db.scene(db, 1)
            self.assertEqual([r['mid'] for r in rows], ['1', '2', '3', '4', '5'])
            self.assertEqual([r['mid'] for r in rows if r['core']], ['3'])
            self.assertIsNone(self.s.db.find(db, self.room, ['m:2', 'm:4', 'm:5']))
        self.result((2, 15))
        self.assertIn('#2《', self.s.score(message('[OP:reply,id=2]伊菈评虾头', '11'), '评虾头'))

    @patch('newGeYi.presentation.shrimp_replay.avatar', return_value=None)
    def test_image_queries_no_model(self, avatar):
        self.result((1, 50))
        self.s.score(self.m, '评虾头')
        self.add('#1《催债式告白》 真有你的。', '21', '10003')
        for raw in (
            '虾头名场面',
            '虾头名场面 1',
            '虾头名场面 第一名',
            '虾头事件 1',
            '虾头事件 催债式告白',
            '[OP:reply,id=1]伊菈回放',
            '[OP:reply,id=21]伊菈看看当时发生了什么',
        ):
            msg = message(raw, '22')
            self.r.reply.reset_mock()
            self.s.process(msg)
            self.assertIn('[CQ:image,file=', self.r.reply.call_args.args[1], raw)
        self.r.gateway.chat.assert_called_once()
        self.assertIn('没有', self.s.query(self.m, '虾头名场面 第二名'))
        with Image.open(next(self.folder.glob('report-shrimp-*.png'))) as im:
            im.verify()

    def test_cached_image_in_replay(self):
        buf = BytesIO()
        Image.new('RGB', (800, 600)).save(buf, 'PNG')
        self.r.images._cache_get.return_value = (
            'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()
        )
        self.add('[CQ:image,url=https://example.com/image]', '2', '10001')
        self.s.commit(self.m, self.r.records.recent(self.m), {2}, dict(vote((2, 15)), original_media=True))
        with self.s.db.open() as db:
            scene = self.s.db.scene(db, 1)
        self.assertNotIn('example.com', str(scene))
        with Image.open(BytesIO(base64.b64decode(scene[-1]['pictures'][0]))) as im:
            self.assertLessEqual(im.height, 300)

    def test_default_off_and_manual_control(self):
        def other(text):
            return message(text, group='77777')

        room = other('').session.as_text()
        self.assertFalse(self.s.db.enabled(room))
        self.r.records.recent(other('原文'), True)
        for text in (
            '虾头榜',
            '虾头榜菜单',
            '我的虾头值',
            '虾头撤销 1',
            '[OP:reply,id=1]伊菈评虾头',
            '[OP:reply,id=1]伊菈复审',
        ):
            self.assertTrue(self.s.route(other(text)))
            self.s.process(other(text))
        self.assertFalse(self.s.route(other('[OP:reply,id=1]伊菈你看他')))
        self.r.reply.assert_not_called()
        self.r.scheduler.submit.assert_not_called()
        self.r.gateway.chat.assert_not_called()
        self.r.permissions.is_master.return_value = False
        self.s.route(other('伊菈开启虾头榜'))
        self.assertFalse(self.s.db.enabled(room))
        self.r.permissions.is_master.return_value = True
        self.s.route(other('伊菈开启虾头榜'))
        self.assertTrue(Shrimp(self.r, self.folder).db.enabled(room))
        self.s.route(other('伊菈虾头榜状态'))
        self.assertIn('已开启', self.r.reply.call_args.args[1])
        self.s.route(other('伊菈关闭虾头榜'))
        self.assertFalse(self.s.db.enabled(room))
        self.assertTrue(self.s.db.enabled(self.room))

    def test_paused_room_blocks_inflight_scores_and_weekly_notices(self):
        self.result((1, 80))
        self.s.score(self.m, '评虾头')
        msg = message('另一条', '2')
        self.r.records.recent(msg, True)
        self.s.db.set_enabled(self.room, False, 1700000000)
        self.r.reply.assert_not_called()
        self.assertEqual(self.s.query(self.m, '我的虾头值'), '')
        self.assertEqual(self.s.score(self.m, '复审'), '')
        self.r.gateway.chat.assert_called_once()
        with self.s.db.open() as db:
            end = db.execute('SELECT next_week FROM rooms').fetchone()[0] + WEEK
        self.s.tick(end)
        self.assertIsNone(self.s.db.settle(self.room, end))
        self.s.db.set_enabled(self.room, True, end)
        self.s.tick(end)
        self.r.make_proactive_event.assert_not_called()
        self.assertEqual(self.ranks()[0][1], 80)

    def test_public_menu_only_shows_enabled_board(self):
        from newGeYi.presentation.departments import STATS, sections
        from newGeYi.routing.commands import CommandRouter
        from newGeYi.runtime.instance import Instance

        self.r.instance = Instance()
        router = CommandRouter(self.r)
        for enabled in (False, True, False):
            self.s.db.set_enabled(self.room, enabled, 1700000000)
            self.assertIn('伊菈统计社', router._cmd_menu(self.m))
            state = router._directory_state(STATS, router._shrimp_visible(self.m))
            self.assertEqual('虾头榜' in str(sections(STATS, state)), enabled)

    def test_runtime_queue_and_worldbook_prompt(self):
        runtime = Runtime()
        self.addCleanup(runtime.store.close)
        runtime.shrimp = Shrimp(runtime, self.folder)
        runtime.shrimp.db.set_enabled('default:qq:onebot:group:-:87654', True, 1700000000)
        runtime.gateway = Mock()
        runtime.gateway.chat.return_value = ModelResult(True, json.dumps(vote((1, 46))))
        runtime.router = Mock()
        runtime.scheduler = Mock()
        runtime.group_profile = Mock()
        runtime.group_profile.allow.return_value = (True, '')
        runtime.reply = Mock()
        runtime.prompt_builder.set_role_prompt('测试人设伊菈')

        def receive(mid, text):
            event = SimpleNamespace(
                base_info={'self_id': '10003'},
                platform={'platform': 'qq'},
                data=SimpleNamespace(
                    message=text, group_id=87654, user_id=12345, message_id=mid, sender={'name': '甲'}
                ),
            )
            runtime.handle_message(event, None)

        receive('1', '测试对话')
        receive('2', '[OP:reply,id=1][OP:at,id=12345]伊菈评虾头')
        msg = runtime.scheduler.submit.call_args.args[0]
        self.assertEqual(runtime.scheduler.submit.call_args.kwargs['kind'], 'shrimp')
        runtime.process_job(msg, 'shrimp')
        self.assertIn('+46', runtime.reply.call_args.args[1])
        request = runtime.gateway.chat.call_args.args[0]
        self.assertIn('测试人设伊菈', str(request.messages))
        self.assertIn('测试对话', str(request.messages))
        runtime.process_job(msg, 'shrimp')
        runtime.gateway.chat.assert_called_once()

    def test_weekly_delivery_once(self):
        self.result((1, 80))
        self.s.score(self.m, '评虾头')
        with self.s.db.open() as db:
            end = db.execute('SELECT next_week FROM rooms').fetchone()[0] + WEEK
        with patch.object(self.s, 'picture') as send:
            self.s.tick(end)
            self.s.tick(end)
            send.assert_called_once()

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.r = Mock(config={})
        self.r.is_resting.return_value = False
        self.r.group_profile.allow.return_value = (True, '')
        self.r.records = Records(self.r)
        self.r.prompt_builder.build.side_effect = lambda *a, **kw: [{'role': 'user', 'content': '测试'}]
        self.s = Shrimp(self.r, self.folder)
        self.r.shrimp = self.s
        self.m = message('[OP:reply,id=1]伊菈评虾头', '10', '10004')
        self.room = self.m.session.as_text()
        self.s.db.set_enabled(self.room, True, 1700000000)
        self.add('原文', '1', '10001')

    def add(self, text, mid, uid):
        self.r.records.recent(message(text, mid, uid), True)

    def ranks(self, room=None):
        with self.s.db.open() as db:
            return self.s.db.ranks(db, room or self.room)

    def result(self, *pairs):
        self.r.gateway.chat.return_value = ModelResult(True, json.dumps(vote(*pairs)))

    def test_zero_restart_and_duplicate(self):
        self.result((1, 0))
        self.assertIn('+0', self.s.score(self.m, '评虾头'))
        self.s = Shrimp(self.r, self.folder)
        self.assertIn('未重复', self.s.score(self.m, '你看他'))
        self.assertFalse(self.ranks())
        self.r.gateway.chat.assert_called_once()

    def test_joint_review_and_isolation(self):
        self.add('接话', '2', '10002')
        self.result((1, 45), (2, 90))
        m = message('[CQ:reply,id=2]伊菈你看他', '3')
        self.s.score(m, '你看他')
        self.assertEqual([r[1] for r in self.ranks()], [90, 45])
        self.assertFalse(self.ranks(message('a', group='77777').session.as_text()))
        self.s.score(self.m, '评虾头')
        self.r.gateway.chat.assert_called_once()
        self.result((1, 75), (2, 10))
        self.assertIn('-80', self.s.score(m, '复审'))
        self.assertEqual([r[1] for r in self.ranks()], [75, 10])
        self.assertIn('一虾惊人', self.s.query(m, '虾头值 @10002'))

    def test_personal_points_shared_but_boards_and_messages_local(self):
        other = message('我的虾头值', group='77777')
        room_b = other.session.as_text()
        self.s.db.set_enabled(room_b, True, 1700000000)
        self.result((1, 100))
        self.s.score(self.m, '评虾头')
        profile = self.s.query(other, '我的虾头值')
        for label in ('今日', '本周', '本月', '历史'):
            self.assertIn(label + ' 100分 · 1次 · 最高100分（本群 0分）', profile)
        self.assertIn('一虾惊人', profile)
        self.assertNotIn('虾头大满贯', profile)
        self.assertNotIn('原文', profile)
        self.assertFalse(self.ranks(room_b))
        self.assertIn('没有', self.s.query(other, '虾头事件 1'))
        self.assertIn('没有', self.s.query(other, '虾头记录 @10001'))
        self.assertIn('没有', self.s.query(other, '虾头名场面'))
        self.r.records.recent(message('B群消息', group='77777'), True)
        self.result((1, 30))
        self.s.score(message('[OP:reply,id=1]伊菈评虾头', '2', group='77777'), '评虾头')
        self.assertEqual(self.ranks()[0][1], 100)
        self.assertEqual(self.ranks(room_b)[0][1], 30)
        self.assertIn('历史 130分 · 2次 · 最高100分（本群 100分）', self.s.query(self.m, '虾头值 @10001'))
        self.result((1, 20))
        self.s.score(self.m, '复审')
        self.assertIn('历史 50分 · 2次 · 最高30分（本群 30分）', self.s.query(other, '我的虾头值'))
        self.r.permissions.is_master.return_value = True
        self.s.query(self.m, '虾头撤销 1')
        self.assertIn('历史 30分 · 1次 · 最高30分（本群 0分）', self.s.query(self.m, '虾头值 @10001'))
        self.assertEqual(self.r.gateway.chat.call_count, 3)

    def test_cross_group_milestone_and_legacy_upgrade(self):
        t = int(datetime(2026, 6, 1, 12, tzinfo=BJ).timestamp())
        rooms = [self.room, message('a', group='77777').session.as_text()]
        self.s.db.set_enabled(rooms[1], True, t)
        for i in range(10):
            body = validate(vote((1, 100)), [row(str(i), '10001', '群友', t, '文本')], {1})
            _, notices = self.s.db.save(rooms[i % 2], body, '10001', '引用', t + i, ['m:' + str(i)])
            self.assertEqual('深海霸主' in ''.join(notices), i == 9)
        with self.s.db.open(True) as db:
            db.execute("DELETE FROM awards WHERE title IN ('一虾惊人','深海霸主')")
            db.execute('INSERT INTO awards VALUES(?,?,?,?)', (self.room, '10001', '一虾惊人', t))
            db.execute('PRAGMA user_version=0')
        for _ in range(2):
            self.s = Shrimp(self.r, self.folder)
            profile = self.s.query(self.m, '虾头值 @10001')
            self.assertEqual(profile.count('一虾惊人'), 1)
            self.assertEqual(profile.count('深海霸主'), 1)
            self.assertIn('历史 1000分 · 10次 · 最高100分（本群 500分）', profile)
            with self.s.db.open() as db:
                stats = self.s.db.profile(db, '10001', self.room, t + 86400)
                self.assertEqual(stats['今日'][0], 0)
                self.assertEqual(stats['本周'][0], 1000)

    def test_owner(self):
        self.result((1, 42))
        self.s.score(self.m, '评虾头')
        self.r.permissions.is_master.return_value = False
        self.assertIn('仅主人', self.s.query(self.m, '虾头撤销 1'))
        self.r.permissions.is_master.return_value = True
        self.s.query(self.m, '虾头修正 1 @10001 65')
        self.s.query(self.m, '虾头改归属 1 10001 10005')
        self.assertEqual(self.ranks()[0][:2], ('10005', 65))
        self.s.query(self.m, '虾头撤销 1')
        self.assertFalse(self.ranks())
        with self.s.db.open() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM changes').fetchone()[0], 3)
        self.r.gateway.chat.assert_called_once()

    def test_only_manual_scoring(self):
        with patch('newGeYi.runtime.shrimp.threading.Thread') as thread:
            self.s.start()
            thread.assert_called_once_with(target=self.s.loop, daemon=True, name='shrimp-week')
        self.add('伊菈的话', '2', '10003')
        self.r.gateway.chat.assert_not_called()
        self.assertFalse(self.ranks())
        self.result((2, 95))
        self.s.score(message('[OP:reply,id=2]伊菈评虾头', '4'), '评虾头')
        self.r.gateway.chat.assert_called_once()
        self.assertEqual(self.ranks()[0][:2], ('10003', 95))

    def test_validation(self):
        rows = self.r.records.recent(self.m)
        for data in [
            vote((1, 101)),
            vote((1, True)),
            vote((1, -1)),
            vote((2, 50)),
            vote((10001, 42)),
            vote((1, 1), (1, 2)),
            vote((1, 3.8)),
        ]:
            with self.assertRaises(ValueError):
                validate(data, rows, {1})
        with self.assertRaises(ValueError):
            validate(vote((1, 60)), rows, {2})

    @patch('newGeYi.context.forwards.api')
    def test_forward(self, api):
        self.add('[CQ:forward,id=f]', '2', '10009')
        m = message('[OP:reply,id=2]伊菈评虾头', '9')
        api.return_value = None
        self.assertEqual(self.s.score(m, '评虾头'), FAILED)
        self.r.gateway.chat.assert_not_called()
        api.return_value = {
            'messages': [
                {'sender': {'user_id': 10005}, 'content': '同群', 'group_id': 88888, 'time': 1700000000},
                {'sender': {'user_id': 10006}, 'content': '跨群', 'group_id': 99999},
                {'content': '未知'},
            ]
        }
        self.result((1, 20), (2, 70), (3, 80))
        self.s.score(m, '评虾头')
        self.assertEqual([r[:2] for r in self.ranks()], [('10006', 70), ('10005', 20)])
        self.add('[CQ:forward,id=g]', '3', '10009')
        self.s.score(message('[OP:reply,id=3]伊菈你看他', '5'), '你看他')
        self.r.gateway.chat.assert_called_once()

    @patch('newGeYi.context.forwards.api')
    def test_forward_batch(self, api):
        self.add('[CQ:forward,id=abc]', '2', '10009')
        m = message('[OP:reply,id=2]伊菈评虾头', '10')
        origin = message('', group='77777').session.as_text()
        self.s.db.set_enabled(origin, True, 1700000000)
        api.return_value = {
            'messages': [
                {
                    'sender': {'user_id': 10005},
                    'content': '第一件',
                    'group_id': 77777,
                    'time': 1700000000,
                    'message_id': '456',
                },
                {
                    'sender': {'user_id': 10005},
                    'content': '第二件',
                    'message_type': 'private',
                    'time': 1700000001,
                },
                {'sender': {'user_id': 10006}, 'content': '第三件', 'time': 1700000002},
            ]
        }

        def result(*items):
            self.r.gateway.chat.return_value = ModelResult(
                True, json.dumps({'events': items, 'comment': '总评'})
            )

        result(vote((1, 25)), vote((2, 101)))
        self.assertIn('没有变化', self.s.score(m, '评虾头'))
        self.assertFalse(self.ranks(origin))
        result(vote((1, 25)), vote((2, 30)), vote((3, 0)))
        self.assertEqual(self.s.score(m, '评虾头'), '')
        self.assertIn('[CQ:image', self.r.reply.call_args.args[1])
        self.assertEqual(self.ranks(origin)[0][:2], ('10005', 25))
        self.assertEqual(self.ranks()[0][:2], ('10005', 30))
        with self.s.db.open() as db:
            self.assertEqual(self.s.db.profile(db, '10005', origin, 1700000000)['历史'], [55, 2, 30, 25])
            self.assertFalse(self.s.db.numbered(db, origin, 1))
            self.assertEqual(len(self.s.db.highlights(db, self.room)), 2)
            self.assertFalse(self.s.db.numbered(db, self.room, 3))
        self.s.score(m, '评虾头')
        other = message('[CQ:forward,id=abc]', '9', group='77777')
        self.r.records.recent(other, True)
        self.assertIn(
            '未重复', self.s.score(message('[OP:reply,id=9]伊菈评虾头', '11', group='77777'), '评虾头')
        )
        self.assertEqual(self.r.gateway.chat.call_count, 2)
        choices = self.s.replay(m, '查看虾头现场')
        self.assertIn('#2', choices)
        self.assertNotIn('#3', choices)
        self.assertIn('指定', self.s.score(m, '复审'))
        self.result((1, 12))
        self.assertIn('复审后', self.s.score(m, '复审 第2件'))
        self.assertEqual(self.ranks()[0][:2], ('10005', 12))
        self.assertEqual(self.ranks(origin)[0][:2], ('10005', 25))

    def test_shared_avatar_cache(self):
        from newGeYi.presentation.shrimp_card import avatar
        from newGeYi.presentation.shrimp_replay import photos

        cache = self.folder / 'daily_reports' / 'avatars'
        cache.mkdir(parents=True)
        Image.new('RGB', (128, 128), 'red').save(cache / '10001.png')
        with (
            patch('newGeYi.config.get_state_dir', return_value=self.folder),
            patch('newGeYi.presentation.daily_report_avatars.build_opener') as opener,
        ):
            self.assertEqual(avatar('10001').size, (62, 62))
            self.assertEqual(photos(['10001'])['10001'].getpixel((0, 0)), (255, 0, 0))
            opener.return_value.open.assert_not_called()
            opener.return_value.open.side_effect = TimeoutError
            self.assertIsNone(avatar('10002'))
            calls = opener.return_value.open.call_args_list
            self.assertEqual([c.args[0].host for c in calls], ['q1.qlogo.cn', 'q2.qlogo.cn'])

    def test_picture_context(self):
        self.add('[OP:image,url=https://example.com/a][OP:face,id=14]', '2', '10002')
        self.result((2, 55))
        self.r.images.plan_for.return_value = {
            'items': [{'ref': 'https://example.com/a', 'sender_id': '10002'}],
            'urls': ['data:image/png;base64,test'],
        }
        m = message('[OP:reply,id=2]伊菈评虾头', '4')
        self.s.score(m, '评虾头')
        self.r.prompt_builder.build.assert_not_called()
        target = self.r.images.plan_for.call_args.args[0]
        self.assertIn('第2行的附件', str(self.r.gateway.chat.call_args.args[0].messages))
        self.assertEqual(ImageContext({}).collect(target)['refs'], ['https://example.com/a'])
        self.assertFalse(self.ranks())

    def test_reduced_request_keeps_review_evidence(self):
        self.r.prompt_builder.role_prompt = '原有人设'
        self.result((1, 25))
        self.s.score(self.m, '评虾头')
        self.r.gateway.chat.side_effect = [
            ModelResult(False, error_code='http_400', error_message='context_too_long'),
            ModelResult(True, json.dumps(vote((1, 12)))),
        ]
        self.assertIn('-13', self.s.score(self.m, '复审，补充依据'))
        full, reduced = [call.args[0].messages for call in self.r.gateway.chat.call_args_list[-2:]]
        self.assertIn('原有人设', full[0]['content'])
        self.assertNotIn('原有人设', reduced[0]['content'])
        self.assertEqual(full[1], reduced[1])
        self.assertIn('补充依据', reduced[1]['content'])
        self.assertEqual(self.ranks()[0][1:3], (12, 1))

    def test_refused_message_never_retries_or_awards_points(self):
        self.r.prompt_builder.role_prompt = '原有人设'
        self.add('测试消息', '2', '10002')
        msg = message('[OP:reply,id=2]伊菈评虾头', '3')
        for category, hint in [
            ('content_rejected', '内容限制'),
            ('bad_request', '具体原因不明'),
            ('invalid_image', '图片'),
            ('invalid_parameter', '参数'),
        ]:
            self.r.gateway.chat.reset_mock()
            self.r.gateway.chat.return_value = ModelResult(
                False, error_code='http_400', error_message=category
            )
            answer = self.s.score(msg, '评虾头')
            self.assertIn(hint, answer)
            self.assertNotIn('复审', answer)
            self.r.gateway.chat.assert_called_once()
        with self.s.db.open() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM events').fetchone()[0], 0)
        self.assertFalse(self.ranks())

    def test_failed_first_review_recovers(self):
        failed = ModelResult(False, error_code='http_400')
        self.r.gateway.chat.side_effect = [
            failed,
            ModelResult(True, json.dumps(vote((1, 27)))),
            ModelResult(True, json.dumps(vote((1, 13)))),
        ]
        self.assertIn('HTTP 400', self.s.score(self.m, '评虾头'))
        with self.s.db.open() as db:
            self.assertFalse(self.s.db.find(db, self.room, ['m:1']))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM events').fetchone()[0], 0)
        self.r.group_profile.allow.return_value = (False, '')
        self.assertIn('额度', self.s.score(self.m, '复审'))
        self.r.group_profile.allow.return_value = (True, '')
        self.assertIn('#1《', self.s.score(self.m, '复审'))
        self.assertIn('未重复', self.s.score(self.m, '评虾头'))
        self.assertIn('-14', self.s.score(self.m, '复审，之前是玩笑'))
        self.assertEqual(self.ranks()[0][1:3], (13, 1))
        self.assertIn('之前是玩笑', str(self.r.gateway.chat.call_args.args[0].messages))
        self.r.prompt_builder.build.assert_not_called()

    def test_compact_retry_keeps_author_and_context(self):
        self.add('目标发言', '2', '10002')
        msg = message('[OP:reply,id=2]伊菈评虾头', '3')
        self.r.gateway.chat.side_effect = [
            ModelResult(False, error_code='http_400', error_message='context_too_long'),
            ModelResult(True, json.dumps(vote((1, 23)))),
        ]
        self.assertIn('+23', self.s.score(msg, '评虾头'))
        self.assertEqual(self.ranks()[0][:2], ('10002', 23))
        requests = [call.args[0].messages for call in self.r.gateway.chat.call_args_list]
        self.assertEqual([x['role'] for x in requests[0]], ['system', 'user'])
        self.assertIn('目标行[2]', requests[0][0]['content'])
        self.assertIn('目标行[1]', requests[1][0]['content'])
        self.assertIn('目标发言', requests[1][1]['content'])
        self.assertNotIn('原文', requests[1][1]['content'])
        self.assertIn('未重复', self.s.score(msg, '评虾头'))
        self.assertEqual(self.r.gateway.chat.call_count, 2)

    def test_failed_review_preserves_score(self):
        self.result((1, 38))
        self.s.score(self.m, '评虾头')
        self.r.gateway.chat.return_value = ModelResult(False, error_code='timeout')
        self.assertIn('超时', self.s.score(self.m, '复审'))
        self.assertEqual(self.ranks()[0][1], 38)
        self.add('评分请求失败', '3', '10003')
        self.assertIn('原消息', self.s.score(message('[OP:reply,id=3]伊菈复审', '4'), '复审'))
        self.assertEqual(self.r.gateway.chat.call_count, 2)

    def test_query_commands_without_generation(self):
        for cmd in [
            '伊菈评虾头。',
            '伊菈你看他',
            '伊菈这不得加分？',
            '伊菈这虾头多少分？',
            '伊菈评一下这段',
            '伊菈复审',
        ]:
            self.assertTrue(self.s.command(message('[OP:reply,id=1]' + cmd)))
        self.assertFalse(self.s.command(message('伊菈你看他')))
        with patch.object(self.s, 'picture') as pic:
            for cmd in [
                *PERIODS,
                '虾头榜菜单',
                '虾头名场面',
                '我的虾头值',
                '虾头值 [OP:at,id=10001]',
                '虾头记录 [CQ:at,qq=10001] 第2页',
                '虾头事件 156',
            ]:
                m = message(cmd)
                self.assertTrue(self.s.command(m), cmd)
                self.s.process(m)
            self.assertEqual(pic.call_count, 6)
        self.r.gateway.chat.assert_not_called()

    @patch('newGeYi.presentation.shrimp_replay.avatar', return_value=None)
    def test_history_pages(self, avatar):
        for i in range(12):
            rows = [
                row(str(i), '10005', '小月', 1700000000 + i, '甲'),
                row('b' + str(i), '10006', '阿云', 1700000000 + i, '乙'),
            ]
            body = validate(vote((1, max(1, 11 - i)), (2, 90)), rows, {1})
            self.s.db.save(self.room, body, '10001', '引用', 1700001000 - i, [])
        with self.s.db.open() as db:
            recent = self.s.db.history(db, self.room, '10005', 1, False)
            high = self.s.db.history(db, self.room, '10005', 1, True)
            self.assertEqual(recent['events'][0]['number'], 12)
            self.assertEqual(high['events'][0]['number'], 1)
            self.assertEqual(high['peak'], 11)
            self.assertEqual(high['count'], 12)
            self.assertEqual(high['total'], 67)
            self.assertEqual(
                [e['number'] for e in self.s.db.history(db, self.room, '10005', 2, True)['events']],
                [12, 11],
            )
        self.assertFalse(self.s.command(message('下一页')))
        for mid, (cmd, page, order) in enumerate(
            [
                ('虾头记录 [CQ:at,qq=10005]', 1, '时间'),
                ('虾头记录 @10005 按数值 第2页', 2, '数值'),
                ('[OP:reply,id=51][OP:at,id=10003]上一页', 1, '数值'),
                ('[CQ:reply,id=52]下一页', 2, '数值'),
                ('[OP:reply,id=53]第1页', 1, '数值'),
            ],
            50,
        ):
            self.r.reply.reset_mock()
            self.s.process(message(cmd, '95'))
            self.r.reply.assert_called_once()
            out = self.r.reply.call_args.args[1]
            self.assertTrue(out.startswith('[CQ:image'))
            self.assertTrue(out.endswith(f'虾头记录 10005 按{order} 第{page}页'))
            self.add(out, str(mid), '10003')
        self.assertIn('共有 2 页', self.s.query(self.m, '虾头记录 @10005 第3页'))
        self.add(out, '77', '10009')
        self.assertFalse(self.s.query(message('[OP:reply,id=77]下一页'), '下一页'))
        self.r.gateway.chat.assert_not_called()

    def test_default_board_changes_at_noon(self):
        noon = int(datetime(2026, 12, 18, 12, tzinfo=BJ).timestamp())
        for i, score in enumerate([20, 7]):
            body = validate(vote((1, score)), self.r.records.recent(self.m), {1})
            self.s.db.save(self.room, body, '10001', '引用', noon - 1 + i, [])
        with (
            patch.object(self.s, 'picture') as pic,
            patch('newGeYi.runtime.shrimp.time.time', return_value=noon),
        ):
            for cmd in ('虾头榜', '今日虾头榜', '本周虾头榜', '月度虾头榜'):
                self.s.process(message(cmd))
            daily, alias, weekly, monthly = [call.args[1:] for call in pic.call_args_list]
            self.assertEqual(daily, alias)
            self.assertEqual(daily[0], '今日虾头榜')
            self.assertEqual(daily[1][0][1], 7)
            self.assertEqual(weekly[1][0][1], 27)
            self.assertIn('2026-12-19 12:00', daily[-1])
            self.assertIn('2026-12-21 12:00', weekly[-1])
            self.assertIn('2027-01-01 12:00', monthly[-1])
        self.r.gateway.chat.assert_not_called()

    def test_boundary_and_settlements(self):
        t = int(datetime(2026, 6, 1, 12, tzinfo=BJ).timestamp())
        for p in ['week', 'month', 'day']:
            self.assertEqual(start(t, p), t)
            self.assertLess(start(t - 1, p), t)
        for i in range(10):
            body = validate(vote((1, 100)), [row(str(i), '10001', '小虾', t, '文本')], {1})
            self.s.db.save(self.room, body, '10001', '引用', t + i * WEEK, ['m:' + str(i)])
            end = t + (i + 1) * WEEK
            self.assertTrue(self.s.db.settle(self.room, end))
            self.assertIsNone(Ledger(self.s.db.path).settle(self.room, end))
        with self.s.db.open() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM awards').fetchone()[0], 7)
            self.assertEqual(db.execute('SELECT count(*) FROM weeks').fetchone()[0], 10)

    def test_concurrent_save(self):
        def save(_):
            body = validate(vote((1, 25)), self.r.records.recent(self.m), {1})
            self.s.db.save(self.room, body, '10001', '引用', 1700000000, ['m:1'])

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(save, range(8)))
        self.assertEqual(self.ranks()[0][1:3], (25, 1))

    @patch('newGeYi.presentation.shrimp_card.avatar', return_value=Image.new('RGB', (62, 62)))
    def test_render(self, avatar):
        for menu in [MENU, None]:
            path = self.folder / 'card.png'
            render(
                path,
                '虾头榜菜单' if menu else '虾头榜',
                [('10001', 46, 1, 46, '伊菈')] * 10,
                [{'id': 1, 'title': '他超爱的', 'comment': '真有你的。', 'scores': {'10001': 46}}],
                [],
                menu,
            )
            with Image.open(path) as im:
                self.assertEqual(im.width, 1600 if menu else 1100)
                if menu:
                    self.assertLess(im.height, 900)
                im.verify()
