# -*- coding: utf-8 -*-
"""Offline report pagination checks; no Runtime, config or network needed."""
import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from newGeYi.presentation import report_card as report


class ReportPaginationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='yila_reports_')
        self.root = Path(self.temp.name)
        self.draw = ImageDraw.Draw(Image.new('RGB', (8, 8)))
        self.body = report.theme.font(24, bold=True)
        self.note = report.theme.font(16)
        self.title = report.theme.title_font(42)

    def tearDown(self):
        self.temp.cleanup()

    def layout(self, text, notes=None):
        return report._layout(text, notes or {}, self.draw, self.body, self.note, self.title)

    def test_hundred_lines_are_complete_ordered_and_limited_to_48_per_page(self):
        lines = [f'渠道 {i:03d}：测试模型，优先级 {i}' for i in range(100)]
        title, pages = self.layout('【伊菈渠道】\n' + '\n'.join(lines))
        self.assertEqual(title, ['伊菈渠道'])
        self.assertEqual([len(p) for p in pages], [48, 48, 4])
        self.assertEqual([text for page in pages for kind, text in page if kind == 'body'], lines)

    def test_long_artist_tokens_wrap_by_measured_width_without_losing_characters(self):
        text = ('artist:some_very_long_artist_name, artist:another_artist, ' * 40
                + 'a' * 300 + ' 精细色彩，柔和光线。')
        rows = report._wrap(self.draw, text, self.body, 400)
        self.assertGreater(len(rows), 5)
        self.assertEqual(''.join(rows), text)
        for row in rows:
            box = self.draw.textbbox((0, 0), row, font=self.body)
            self.assertLessEqual(box[2] - box[0], 400)

    def test_english_words_use_whole_word_breaks_where_possible(self):
        text = 'alpha beta gamma delta epsilon'
        rows = report._wrap(self.draw, text, self.body, 170)
        self.assertEqual(''.join(rows), text)
        for word in text.split():
            self.assertTrue(any(word in row for row in rows), word)

    def test_notes_and_blank_lines_survive_page_boundaries(self):
        lines = [f'记忆 {i:03d}' for i in range(55)]
        lines.insert(20, '')
        notes = {line: '记录时间：2026-11-24；' + '完整补充说明 ' * 15 for line in lines if line}
        _, pages = self.layout('【记忆】\n' + '\n'.join(lines), notes)
        self.assertGreater(len(pages), 2)
        entries = [entry for page in pages for entry in page]
        self.assertTrue(all(len(page) <= report.MAX_LINES for page in pages))
        self.assertEqual([text for kind,text in entries if kind=='body'], lines)
        i = 0
        for line in lines:
            self.assertEqual(entries[i], ('body', line))
            i += 1
            expected = notes.get(line, '')
            actual = ''
            while i < len(entries) and entries[i][0] == 'note':
                actual += entries[i][1]
                i += 1
            self.assertEqual(actual, expected)
        self.assertEqual(i, len(entries))

    def test_render_reports_returns_all_ordered_png_pages_with_page_numbers(self):
        text = '【渠道状态】\n' + '\n'.join(f'渠道 {i:03d} 正常' for i in range(55))
        captured = []
        original = report._draw_page
        def capture(title, rows, page, total, *fonts):
            captured.append((page, total))
            return original(title, rows, page, total, *fonts)
        with patch.object(report, '_draw_page', side_effect=capture):
            paths = report.render_reports(text, self.root / 'channels.png')
        self.assertEqual([Path(p).name for p in paths], ['channels-01.png', 'channels-02.png'])
        self.assertEqual(captured, [(1, 2), (2, 2)])
        for path in paths:
            with Image.open(path) as image:
                self.assertEqual(image.format, 'PNG')
                self.assertEqual(image.width, report.W)
                self.assertGreater(image.height, 400)

    def test_old_single_page_api_is_compatible_and_never_returns_partial_page(self):
        path = self.root / 'short.png'
        self.assertEqual(report.render_report('【状态】\n正常', path), str(path.resolve()))
        long_dest = self.root / 'long.png'
        self.assertEqual(report.render_report('\n'.join(['项目'] * 49), long_dest), '')
        self.assertFalse(long_dest.exists())
        self.assertEqual(len(report.render_reports('\n'.join(['项目'] * 49), long_dest)), 2)

    def test_limits_reject_entire_report_with_explicit_reason(self):
        for text, reason in [('长' * (report.MAX_CHARS+1), '字总量上限'),
                             ('\n'.join(['项目'] * (report.MAX_LINES*report.MAX_PAGES+1)), '页上限')]:
            with self.subTest(reason=reason), self.assertLogs(report.logger, logging.WARNING) as logs:
                self.assertEqual(report.render_reports(text, self.root / 'limit.png'), [])
            self.assertIn(reason, ' '.join(logs.output))
        self.assertFalse(list(self.root.glob('limit*.png')))

    def test_title_wrap_is_not_cut_off(self):
        title = '这是非常长的渠道状态标题' * 10
        title_rows, pages = self.layout('--- '+title+' ---\n正常')
        self.assertGreater(len(title_rows), 1)
        self.assertEqual(''.join(title_rows), title)
        self.assertEqual(pages, [[('body', '正常')]])

    def test_oversized_notes_are_rejected_before_rendering(self):
        with self.assertLogs(report.logger, logging.WARNING) as logs:
            paths = report.render_reports('正文', self.root/'notes-limit.png',
                                          {'正文': '备注' * report.MAX_CHARS})
        self.assertEqual(paths, [])
        self.assertIn('字总量上限', ' '.join(logs.output))
        self.assertFalse(list(self.root.glob('notes-limit*.png')))

    def test_draw_failure_returns_no_partial_list(self):
        with patch.object(report, '_draw_page', side_effect=RuntimeError('offline fixture')):
            with self.assertLogs(report.logger, logging.ERROR):
                self.assertEqual(report.render_reports('内容', self.root/'broken.png'), [])
        self.assertFalse((self.root/'broken.png').exists())
