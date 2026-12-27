"""四宫格目录和出版社、虾头榜共用的分栏版式。"""
from __future__ import annotations

import logging
from pathlib import Path

from . import theme

logger = logging.getLogger('newGeYi.menu_card')

W = 1600
CARD_W_GAP = 28

# 报告卡片还在用这些名字，统一指向新配色，免得两张图各画各的。
GOLD = theme.SILVER
GOLD_DIM = theme.SILVER_DIM
CREAM = theme.CREAM
MUTED = theme.MUTED
LINE = theme.LINE
CARD = theme.CARD
PETAL = [theme.RUBY_DEEP, theme.RUBY]

# 公开菜单只列常用指令，完整管理项保留在「伊菈管理菜单」。
from .departments import draw_directory, sections

GROUPS = sections('', {})


def _font(size: int, bold: bool = False):
    """报告卡片还在调用这个名字，实际走共用的字体选择。"""
    return theme.font(size, bold)


def _lerp(a, b, t):
    return theme.lerp(a, b, t)


def _chip_rows(draw, chips, font, inner_w):
    rows, row, used = [], [], 0
    for chip in chips:
        box = draw.textbbox((0, 0), chip, font=font)
        width = box[2] - box[0] + 32
        if row and used + width > inner_w:
            rows.append(row)
            row, used = [], 0
        row.append((chip, width))
        used += width + 10
    if row:
        rows.append(row)
    return rows


def render_menu_card(channel: str, states: dict, dest: Path) -> str:
    """画菜单并保存到 dest。成功返回路径，任何失败都返回空串（调用方改发文字）。

    states 的键：worldbook / memory / image / voice，值是已经算好的「开」「关」之类的短词。
    """
    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: F401
    except Exception:  # noqa: BLE001 - 没有画图库就退回文字，不影响菜单本身
        logger.warning('画菜单失败：Pillow 不可用')
        return ''
    try:
        return _render(channel, states, dest)
    except Exception:  # noqa: BLE001 - 画图出错不能让「伊菈菜单」没反应
        logger.exception('画菜单失败')
        return ''


def _render(channel: str, states: dict, dest: Path) -> str:
    return draw_directory(dest, states.get('page', ''), states)


def render_sections(dest: Path, title: str, groups, footer: str, states=None, *, appendix=None) -> str:
    """主菜单和玩法菜单共用三栏卡片、家纹和页脚。"""
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new('RGB', (8, 8)))
    left, top = 100, 258
    card_w = (W - left * 2 - CARD_W_GAP * 2) // 3
    inner_w = card_w - 56
    head = theme.title_font(30)
    chip_font = theme.font(22)
    note_font = theme.font(19)
    laid = []
    for title_text, note_text, chips in groups:
        rows = _chip_rows(probe, chips, chip_font, inner_w)
        laid.append((title_text, note_text, rows,
                     80 + (40 if note_text else 0) + len(rows) * 52 + 20))
    row_heights = [max(c[3] for c in laid[i:i+3]) for i in range(0, len(laid), 3)]
    bottom = top + sum(row_heights) + CARD_W_GAP * max(0,len(row_heights) - 1)
    height = bottom + 246 + (appendix.height if appendix else 0)

    img = theme.background(W, height)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((28, 28, W - 28, height - 28), radius=14,
                        outline=theme.SILVER_DIM + (200,), width=1)
    theme.notched_frame(img, 46, 46, W - 46, height - 46)

    # 左上：家纹在前，标题在后，像信笺抬头
    theme.crest(img, 160, 130, 50)
    tx = 240
    theme.gradient_text(img, title, theme.title_font(76), tx, 68,
                        (236, 240, 246), (150, 156, 168))
    d = ImageDraw.Draw(img)
    d.text((tx + 8, 172), 'H O U S E   W R E N', font=theme.english_font(20),
           fill=theme.SILVER_DIM + (255,))
    d.line((tx + 8, 206, tx + 320, 206), fill=theme.SILVER_DIM + (160,), width=1)
    theme.moon(img, 1420, 130, 38)

    pill_font = theme.font(18)
    pills = [] if states is None else ['世界书  %s' % states.get('worldbook', '关'),
             '记忆  %s' % states.get('memory', '关'),
             '图片  %s' % states.get('image', '关'),
             '语音  %s' % states.get('voice', '关')]
    x = 1280
    d = ImageDraw.Draw(img)
    for pill in reversed(pills):
        box = d.textbbox((0, 0), pill, font=pill_font)
        w = box[2] - box[0] + 30
        x -= w
        d.rounded_rectangle((x, 119, x + w, 149), radius=15,
                            outline=theme.SILVER_DIM + (180,), width=1)
        d.text((x + 15, 123), pill, font=pill_font, fill=theme.SILVER + (255,))
        x -= 10

    cards = Image.new('RGBA', img.size, (0, 0, 0, 0))
    cd = ImageDraw.Draw(cards)
    rects = []
    for i, _card in enumerate(laid):
        col, row = i % 3, i // 3
        x0 = left + col * (card_w + CARD_W_GAP)
        y0 = top + sum(row_heights[:row]) + CARD_W_GAP * row
        rect = (x0, y0, x0 + card_w, y0 + row_heights[row])
        rects.append(rect)
        cd.rounded_rectangle(rect, radius=12, fill=CARD, outline=LINE + (255,), width=1)
    img.alpha_composite(cards)
    d = ImageDraw.Draw(img)

    for (title_text, note_text, rows, _), (x0, y0, _x1, _y1) in zip(laid, rects):
        d.polygon([(x0 + 30, y0 + 40), (x0 + 38, y0 + 32), (x0 + 46, y0 + 40), (x0 + 38, y0 + 48)],
                  fill=theme.RUBY + (255,))
        d.text((x0 + 58, y0 + 24), title_text, font=head, fill=theme.SILVER + (255,))
        cy = y0 + 78
        if note_text:
            d.text((x0 + 28, cy), note_text, font=note_font, fill=MUTED + (255,))
            cy += 42
        for row_i, row in enumerate(rows):
            cx = x0 + 28
            for chip, width in row:
                cy0 = cy + row_i * 52
                d.rounded_rectangle((cx, cy0, cx + width, cy0 + 40),
                                    radius=20, outline=LINE + (255,), width=1)
                d.text((cx + 16, cy0 + 6), chip, font=chip_font, fill=CREAM + (255,))
                cx += width + 10

    if appendix:
        appendix.draw(img, bottom)
        bottom += appendix.height
    theme.divider(img, bottom + 92, W // 2)
    theme.paper_plane(img, 245, bottom + 98)
    theme.tarot_fan(img, W - 205, bottom + 118)
    footer_font = theme.font(18)
    d = ImageDraw.Draw(img)
    box = d.textbbox((0, 0), footer, font=footer_font)
    d.text(((W - (box[2] - box[0])) // 2, bottom + 132), footer, font=footer_font,
           fill=theme.SILVER_DIM + (255,))

    dest.parent.mkdir(parents=True, exist_ok=True)
    img.convert('RGB').save(dest, 'PNG', optimize=True)
    return str(dest.resolve())
