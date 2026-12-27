"""共享图文排版、表情字符与页脚装饰。"""
from functools import lru_cache
from pathlib import Path
import unicodedata
from PIL import Image, ImageFont
from . import theme

CLOSING = "、。，！？；：）》」』】〕）…,.!?;:)]}"

@lru_cache(maxsize=24)
def face(size):
    return theme.title_font(size)


@lru_cache(maxsize=12)
def emoji_face(size):
    path = Path(theme.FONT_TITLE).with_name("seguiemj.ttf")
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return face(size)


def clusters(text):
    """Keep combining marks, emoji modifiers and joined glyphs together."""
    cluster = ""
    for ch in text:
        cp = ord(ch)
        modifier = (unicodedata.category(ch).startswith("M") or ch == "\u200d"
                    or 0x1F3FB <= cp <= 0x1F3FF or 0xE0020 <= cp <= 0xE007F)
        flags = len(cluster) == 1 and all(0x1F1E6 <= ord(c) <= 0x1F1FF for c in cluster + ch)
        if cluster and not (modifier or cluster.endswith("\u200d") or flags):
            yield cluster
            cluster = ""
        cluster += ch
    if cluster:
        yield cluster


def runs(text, size):
    current, buffer = None, ""
    for char in clusters(text):
        emoji = any(ord(c) >= 0x1F000 and ord(c) <= 0x1FAFF for c in char) or "\ufe0f" in char
        font = emoji_face(size) if emoji else face(size)
        if buffer and font is not current:
            yield buffer, current
            buffer = ""
        current = font
        buffer += char
    if buffer:
        yield buffer, current


def length(text, size):
    return sum(font.getlength(word) for word, font in runs(text, size))


def put(draw, x, y, text, size=28, color=theme.CREAM, align="left"):
    if align != "left":
        x -= length(text, size) / (2 if align == "center" else 1)
    for word, font in runs(text, size):
        draw.text((round(x), y + size), word, font=font, fill=color, anchor="ls")
        x += font.getlength(word)


def wrap(text, size, width):
    lines = []
    for paragraph in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = []
        for char in clusters(paragraph.expandtabs(4)):
            if line and length("".join(line) + char, size) > width:
                # Move the preceding glyph with punctuation which cannot start a line.
                keep = line.pop() if len(line) > 1 and char in CLOSING else ""
                lines.append("".join(line))
                line = [keep] if keep else []
            line.append(char)
        lines.append("".join(line))
    return lines


def fitted(text, size, width, limit):
    lines = wrap(text, size, width)
    if len(lines) > limit:
        line = list(clusters(lines[limit - 1]))
        while line and length("".join(line) + "…", size) > width:
            line.pop()
        lines = lines[:limit - 1] + ["".join(line) + "…"]
    return lines


def write_lines(draw, lines, x, y, size, step, color=theme.CREAM):
    for i, line in enumerate(lines):
        put(draw, x, y + i * step, line, size, color)


@lru_cache(maxsize=2)
def footer_art(renderer):
    art = Image.new("RGBA", (440, 380))
    renderer(art, 230, 180)
    art = art.crop(art.getbbox())
    art.thumbnail((148, 127), Image.Resampling.LANCZOS)
    return art
