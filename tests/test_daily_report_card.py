# -*- encoding: utf-8 -*-
"""每日群聊日报图片：离线真实渲染，不启动插件或连接外部服务。"""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

import importlib.util
import types

# 插件根 __init__ 会加载 main；独立命名空间保留相对导入 theme 的行为，
# 避免图像测试意外创建真实 Runtime/数据库，且不污染其他测试的 newGeYi 包。
_NAMESPACE = '_geyi_daily_card_offline'
_MAIN_WAS_LOADED = 'newGeYi.main' in sys.modules
package = types.ModuleType(_NAMESPACE)
package.__path__ = [str(Path(__file__).resolve().parents[1] / 'presentation')]
sys.modules[_NAMESPACE] = package
spec = importlib.util.spec_from_file_location(
    _NAMESPACE + '.daily_report_card', Path(package.__path__[0]) / 'daily_report_card.py')
card = importlib.util.module_from_spec(spec)
spec.loader.exec_module(card)
theme = card.theme


def fixture():
    return {
        'date': '2026-11-23', 'group_name': '日报测试群',
        'coverage_note': '覆盖范围：2026-11-23 00:00—24:00（北京时间）；仅包含实际收到的群消息。',
        'stats': {'messages': 276, 'participants': 18, 'images': 31,
                  'characters': 4302, 'hourly': list(range(24))},
        'topics': [{'title': '周末跑团安排', 'summary': '大家讨论开团时间，最后暂定周六晚上。',
                    'participants': ['阿岚', '小满']}],
        'people': [{'name': '阿岚', 'label': '话题发起人', 'description': '发起跑团时间讨论。'},
                   {'name': '小满', 'label': '参与讨论', 'description': '确认了自己的空闲时间。'}],
        'quotes': [{'sender': '小满', 'text': '那就周六见！'}],
        'closing': '今天的安排已经记下，期待下一次相聚。',
    }


class DailyReportCardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='geyi_daily_card_')
        self.addCleanup(self.tmp.cleanup)
        self.dest = Path(self.tmp.name) / 'nested' / 'daily.png'

    def render_size(self, report):
        output = card.render_daily_report(report, self.dest)
        self.assertEqual(output, str(self.dest.resolve()))
        with Image.open(output) as image:
            self.assertEqual(image.format, 'PNG')
            self.assertEqual(image.mode, 'RGB')
            self.assertEqual(image.width, 1080)
            self.assertLessEqual(image.height, card.MAX_HEIGHT)
            # 真实绘制：银色标题、暗色底和红宝石色装饰，不是空白画布。
            self.assertGreater(len(image.getcolors(maxcolors=1000000)), 100)
            return image.size

    def test_podium_handles_sparse_boards_and_long_names(self):
        for count in range(6):
            with self.subTest(count=count):
                report = fixture()
                entries = [dict(name='群友' * 30, count=95.25-i) for i in range(count)]
                report['rankings'] = {'leisure': entries, 'messages': [dict(name='甲', count=10)]}
                normalized = card._normalize(report)
                height, ops = card._layout(normalized)
                _, y, panel = next(op for op in ops if op[0] == 'rankings')
                self.assertEqual(panel.width, card.W - 140)
                self.assertLess(y + panel.height, height)
                if count:
                    self.assertEqual(panel.getpixel((311 if count == 2 else 470, 60)), (242, 202, 136, 255))
        self.render_size(report)

    def test_real_render_and_input_not_mutated(self):
        report = fixture()
        before = copy.deepcopy(report)
        width, height = self.render_size(report)
        self.assertEqual(report, before)
        self.assertGreater(height, 1400)
        self.assertEqual(width, card.W)
        self.assertEqual('newGeYi.main' in sys.modules, _MAIN_WAS_LOADED)

    def test_long_text_expands_height_without_dropping_content(self):
        report = fixture()
        short_height = self.render_size(report)[1]
        summary = '这是一段需要完整保留的群聊总结，包含英文 LongUnbrokenIdentifier123456789。' * 12
        report['topics'][0]['summary'] = summary
        report['quotes'][0]['text'] = '这是群友原话。' * 35
        report['people'][1]['name'] = '很长的群友昵称' * 6
        height, operations = card._layout(card._normalize(report))
        rendered = ''.join(op[2] for op in operations if op[0] == 'text')
        self.assertIn(summary, rendered)
        self.assertIn(report['quotes'][0]['text'], rendered)
        self.assertGreater(self.render_size(report)[1], short_height + 200)
        self.assertEqual(self.render_size(report)[1], height)

    def test_empty_sections_are_explicit_and_not_fabricated(self):
        report = fixture()
        report.update(topics=[], people=[], quotes=[], closing='')
        report['stats'] = {'messages': 0, 'participants': 0, 'images': 0,
                           'characters': 0, 'hourly': [0] * 24}
        _, operations = card._layout(card._normalize(report))
        rendered = ''.join(op[2] for op in operations if op[0] == 'text')
        self.assertIn('暂无可整理的话题回顾。', rendered)
        self.assertIn('暂无可引用的群聊原话。', rendered)
        self.assertIn('当前记录中没有可统计的小时消息。', rendered)
        self.assertNotIn('最热闹时段', rendered)
        self.render_size(report)

    def test_wrap_preserves_newlines_and_long_unbroken_strings(self):
        draw = ImageDraw.Draw(Image.new('RGB', (1, 1)))
        face = theme.font(24)
        value = '中文测试' * 10 + 'abcdefghijk' * 5
        rows = card._wrap(draw, value + '\n第二段', face, 300)
        self.assertEqual(''.join(rows), value + '第二段')
        self.assertTrue(all(draw.textlength(row, font=face) <= 300 for row in rows))
        self.assertEqual(rows[-1], '第二段')

    def test_comment_punctuation_does_not_start_a_new_line(self):
        draw = ImageDraw.Draw(Image.new('RGB', (1, 1)))
        face = theme.font(21)
        width = draw.textlength('四个汉字', font=face)
        rows = card._wrap(draw, '四个汉字。还有吐槽！', face, width)
        self.assertEqual('四个汉字。还有吐槽！', ''.join(rows))
        self.assertTrue(all(not row.startswith(('。','！')) for row in rows))
        self.assertTrue(all(draw.textlength(row,font=face)<=width for row in rows))

    def test_abnormal_input_returns_empty_without_allocating_canvas(self):
        invalid = []
        for key, value in [('date', '2026-02-30'), ('group_name', '字' * 101),
                           ('topics', [{'summary': '字' * 901}]),
                           ('quotes', [{'text': '字' * 361}]),
                           ('people', [{}] * 7), ('topics', [{}] * 7)]:
            report = fixture()
            report[key] = value
            invalid.append(report)
        for hourly in ([0] * 23, [-1] * 24, ['3'] * 24):
            report = fixture()
            report['stats']['hourly'] = hourly
            invalid.append(report)
        invalid.extend([None, {}, {'date': '20261123'}])
        with patch.object(card.theme, 'background') as background:
            for report in invalid:
                with self.subTest(report=str(report)[:80]), self.assertLogs(card.logger, level='ERROR'):
                    self.assertEqual(card.render_daily_report(report, self.dest), '')
            background.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_new_comments_keywords_and_complete_overview(self):
        report = fixture()
        report['topics'][0]['comment'] = '日程还没定，气势倒是先开团了。'
        report['people'][0].update(keywords=['鸽子预备役', '规则考据'], comment='骰子还没扔，规矩倒背得挺熟。')
        report['quotes'][0]['comment'] = '这句先记下，下周可别装失忆。'
        report['overview'] = {
            'headline': '一群人的冒险，九个人的档期', 'subtitle': '开团热情满格，排期仍在施法。',
            'categories': [{'label': '跑团筹备', 'weight': 70, 'comment': '讨论的时长已经够跑完序章。'},
                           {'label': '日常闲聊', 'weight': 30, 'comment': '正事可以等，接梗不能输。'}],
            'comment': '哼，嘴上一个比一个能打，约个时间倒像在挑战最终首领。明天可要兑现呀。'}
        before = copy.deepcopy(report)
        _, ops = card._layout(card._normalize(report))
        texts = ''.join(op[2] for op in ops if op[0] == 'text')
        for value in [report['topics'][0]['comment'], report['people'][0]['comment'],
                      report['quotes'][0]['comment'], '鸽子预备役 · 规则考据',
                      report['overview']['headline'], report['overview']['subtitle'],
                      report['overview']['comment'], '话题印象']:
            self.assertIn(value, texts)
        self.assertNotIn(report['closing'], texts)
        self.assertTrue(any(op[0] == 'proportions' for op in ops))
        self.assertTrue(any(op[0] == 'bubble' for op in ops))
        self.assertEqual(4, sum(op[0] == 'avatar' for op in ops))
        self.render_size(report)
        self.assertEqual(report, before)

    def test_coverage_note_never_appears_and_old_label_still_works(self):
        report = fixture()
        report['coverage_note'] = '仅统计插件在线期间收到的群友消息'
        normalized = card._normalize(report)
        _, ops = card._layout(normalized)
        texts = ''.join(op[2] for op in ops if op[0] == 'text')
        self.assertNotIn('仅统计', texts)
        self.assertNotIn('coverage_note', normalized)
        self.assertIn('话题发起人', texts)
        without = copy.deepcopy(report)
        without.pop('coverage_note')
        self.assertEqual(card._layout(card._normalize(without))[0], card._layout(normalized)[0])

    def test_avatar_local_image_crop_and_placeholder(self):
        source = Path(self.tmp.name) / 'wide.png'
        wide = Image.new('RGB', (300, 100), (255, 0, 0))
        ImageDraw.Draw(wide).rectangle((100, 0, 199, 99), fill=(0, 220, 0))
        wide.save(source)
        img = Image.new('RGBA', (100, 100), (0, 0, 0, 255))
        card._avatar(img, (10, 10, 80), str(source), '阿岚')
        # 等比居中裁剪应取绿色中间方块，不能把两侧红色压扁进头像。
        self.assertEqual((0, 220, 0), img.getpixel((50, 50))[:3])
        self.assertEqual((0, 220, 0), img.getpixel((25, 50))[:3])
        self.assertEqual((0, 0, 0), img.getpixel((10, 10))[:3])
        report = fixture()
        report['people'][0]['avatar_path'] = str(source)
        report['quotes'][0]['avatar_path'] = str(source)
        self.render_size(report)
        for path in [str(Path(self.tmp.name) / 'missing.png'), 'https://invalid/avatar.png', r'\\host\share\avatar.png']:
            target = Image.new('RGBA', (100, 100), (0, 0, 0, 255))
            card._avatar(target, (10, 10, 80), path, '岚')
            self.assertNotEqual((0, 0, 0), target.getpixel((30, 50))[:3])
        bad = Path(self.tmp.name) / 'corrupt.png'
        bad.write_bytes(b'not an image')
        report['people'][0]['avatar_path'] = str(bad)
        report['quotes'][0]['avatar_path'] = str(bad)
        self.render_size(report)

    def test_new_field_limits_reject_invalid_data(self):
        invalid = []
        for value in ['wrong', ['a'] * 7, ['x' * 41]]:
            report = fixture()
            report['people'][0]['keywords'] = value
            invalid.append(report)
        for value in [-1, 101, True, '30']:
            report = fixture()
            report['overview'] = {'categories': [{'label':'跑团', 'weight':value}]}
            invalid.append(report)
        report = fixture()
        report['topics'][0]['comment'] = '字' * 301
        invalid.append(report)
        report = fixture()
        report['quotes'][0]['avatar_path'] = 'x' * 2049
        invalid.append(report)
        for report in invalid:
            with self.assertLogs(card.logger, level='ERROR'):
                self.assertEqual('', card.render_daily_report(report, self.dest))

    def test_file_write_failure_returns_empty(self):
        # 把目标设为已存在目录，真实文件系统保存失败需保持返回约定。
        with self.assertLogs(card.logger, level='ERROR'):
            self.assertEqual(card.render_daily_report(fixture(), Path(self.tmp.name)), '')


if __name__ == '__main__':
    unittest.main()
