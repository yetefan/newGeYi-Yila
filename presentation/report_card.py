# -*- encoding: utf-8 -*-
"""把报告原文排成黑红银卡片；长报告使用 render_reports 完整分页。

render_report 保留旧单页契约，render_reports 全部成功才返回路径列表。
超出总量保护时明确拒绝，不截断正文；调用方可完整回退文字。
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from . import theme

logger = logging.getLogger('newGeYi.report_card')
W = 1080
MAX_LINES = 48
MAX_PAGES = 20
MAX_CHARS = 20000
MARGIN = 64


def render_report(text: str, dest: Path, notes: dict | None = None) -> str:
    """兼容旧单页入口：放不下一页或绘制失败返回空串。"""
    paths = _render_reports(text, dest, notes, single=True)
    return paths[0] if paths else ''


def render_reports(text: str, dest: Path, notes: dict | None = None) -> list[str]:
    """完整换行、分页；单页用 dest，多页用 stem-01.png 等，失败返回 []。

    notes 的键是正文完整行，值画在该行末尾的小字中，不加入原文。
    正文与实际显示的 notes 合计最多 20000 字、20 页；超过限制记录明确原因，
    不生成或返回部分结果。调用方应将原文完整回退，而非仅发送第一页。
    """
    return _render_reports(text, dest, notes, single=False)


def _title_of(lines: list) -> tuple:
    if not lines:
        return '伊菈', []
    head = lines[0].strip()
    boxed = re.fullmatch(r'-{2,}\s*(.+?)\s*-{2,}', head)
    if boxed:
        return boxed.group(1).strip() or '伊菈', lines[1:]
    if head.startswith('【') and head.endswith('】') and 1 < len(head) <= 24:
        return head.strip('【】').strip() or '伊菈', lines[1:]
    return '伊菈', lines


def _wrap(draw, value: str, font, width: int) -> list[str]:
    """按实测字宽换行，优先单词/空白边界；超宽单词才按字形宽度拆开。

    不删除空格或标点，拼回结果与输入完全相同。中英文均按像素宽度判断。
    """
    if not value:
        return ['']
    def fits(s):
        box = draw.textbbox((0, 0), s, font=font)
        return box[2] - box[0] <= width
    rows, current = [], ''
    for token in re.findall(r'[A-Za-z0-9_]+|\s+|[^A-Za-z0-9_\s]', value):
        if fits(current + token):
            current += token
            continue
        if current:
            rows.append(current)
            current = ''
        if fits(token):
            current = token
            continue
        for char in token:
            if current and not fits(current + char):
                rows.append(current)
                current = ''
            current += char
    if current:
        rows.append(current)
    return rows or ['']


def _layout(text: str, notes: dict, draw, body_font, note_font, title_font):
    raw = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    title, body = _title_of(raw)
    # The title is repeated in each header; its rows also use measured wrapping.
    title_rows = _wrap(draw, title, title_font, W - MARGIN * 2 - 180)
    if len(title_rows) > MAX_LINES:
        raise ValueError('报告标题超过单页行数上限，未截断，请完整发送原文')
    rows = []
    chars = len(text)
    for line in body:
        note = str(notes.get(line) or '')
        chars += len(note)
        if chars > MAX_CHARS:
            raise ValueError(f'报告超过 {MAX_CHARS} 字总量上限，未截断，请完整发送原文')
        rows.extend(('body', row) for row in _wrap(draw, line, body_font, W - MARGIN * 2 - 72))
        if note:
            rows.extend(('note', row) for row in _wrap(draw, note, note_font, W - MARGIN * 2 - 110))
    if chars > MAX_CHARS:
        raise ValueError(f'报告超过 {MAX_CHARS} 字总量上限，未截断，请完整发送原文')
    if not rows or not any(row.strip() for _, row in rows):
        return title_rows, []
    pages = [rows[i:i + MAX_LINES] for i in range(0, len(rows), MAX_LINES)]
    if len(pages) > MAX_PAGES:
        raise ValueError(f'报告超过 {MAX_PAGES} 页上限，未截断，请完整发送原文')
    return title_rows, pages


def _render_reports(text, dest, notes, *, single):
    try:
        from PIL import Image, ImageDraw
        text, notes, dest = str(text or ''), notes or {}, Path(dest)
        if len(text) > MAX_CHARS:
            raise ValueError(f'报告超过 {MAX_CHARS} 字总量上限，未截断，请完整发送原文')
        body_font, note_font, title_font = theme.font(24, bold=True), theme.font(16), theme.title_font(42)
        probe = ImageDraw.Draw(Image.new('RGB', (8, 8)))
        title_rows, pages = _layout(text, notes, probe, body_font, note_font, title_font)
        if pages and text.startswith('【伊菈的小本本 · 记忆档案】'):
            pages = [[row for part in pages for row in part]]
        if not pages or (single and len(pages) > 1):
            return []
        # Compute every page before writing, so layout failure cannot yield a partial report.
        images = [_draw_page(title_rows, rows, i + 1, len(pages), body_font, note_font, title_font)
                  for i, rows in enumerate(pages)]
        paths = [dest if len(pages) == 1 else dest.with_name(f'{dest.stem}-{i + 1:02d}.png')
                 for i in range(len(pages))]
        dest.parent.mkdir(parents=True, exist_ok=True)
        for image, path in zip(images, paths):
            image.convert('RGB').save(path, 'PNG', optimize=True)
        return [str(path.resolve()) for path in paths]
    except (ImportError, ValueError) as exc:
        logger.warning('画报告失败：%s', exc)
        return []
    except Exception:
        logger.exception('画报告失败；未返回部分结果，请完整发送原文')
        return []


def _draw_page(title_rows, rows, page, total, body_font, note_font, title_font):
    from PIL import Image, ImageDraw
    head_h = 190 + max(0, len(title_rows) - 1) * 52
    foot_h = 230
    height = head_h + sum(40 if kind == 'body' else 24 for kind, _ in rows) + foot_h
    img = theme.background(W, height)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((28, 28, W - 28, height - 28), radius=14,
                        outline=theme.SILVER_DIM + (200,), width=1)
    theme.notched_frame(img, 46, 46, W - 46, height - 46)
    theme.crest(img, MARGIN + 40, 104, 34)
    for i, line in enumerate(title_rows):
        theme.gradient_text(img, line, title_font, MARGIN + 92, 72 + i * 52,
                            (236, 240, 246), (150, 156, 168))
    theme.moon(img, W - 130, 104, 28)
    card = Image.new('RGBA', img.size, (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle(
        (MARGIN, head_h - 20, W - MARGIN, height - foot_h + 12),
        radius=12, fill=theme.CARD, outline=theme.LINE + (255,), width=1)
    img.alpha_composite(card)
    d = ImageDraw.Draw(img)
    y = head_h
    for kind, line in rows:
        is_note = kind == 'note'
        d.text((MARGIN + 36 + (38 if is_note else 0), y), line,
               font=note_font if is_note else body_font,
               fill=(theme.MUTED if is_note else theme.CREAM) + (255,))
        y += 24 if is_note else 40
    theme.divider(img, height - 112, W // 2)
    theme.paper_plane(img, 200, height - 108)
    theme.tarot_fan(img, W - 175, height - 90)
    if total > 1:
        label = f'第 {page} / {total} 页'
        box = d.textbbox((0, 0), label, font=note_font)
        d.text(((W - (box[2] - box[0])) // 2, height - 72), label,
               font=note_font, fill=theme.SILVER_DIM + (255,))
    return img


def _render(text: str, dest: Path, notes: dict) -> str:
    """旧内部入口兼容。"""
    return render_report(text, dest, notes)
