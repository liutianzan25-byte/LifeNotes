"""文档缩放：整体放大 / 缩小时，字体与图片按同一比例缩放，排版（换行位置）保持不变。

LifeNotes 把「规范 HTML」（100% 比例）存进数据库，编辑器里显示的是按当前缩放比例
换算过的 HTML。保存时再换算回 100%，因此缩放不会污染原始数据。

规范 HTML 里的正文字体只有一种：字号 11pt、字体 Microsoft YaHei。
历史数据 / 外部粘贴带来的其它字号与字体在读写规范 HTML 时统一收敛回来。
"""

from __future__ import annotations

import re

from .metrics import BODY_POINT_SIZE

_FONT_SIZE_RE = re.compile(r"font-size:\s*([0-9]+(?:\.[0-9]+)?)pt")
_WIDTH_ATTR_RE = re.compile(r'(\bwidth=")([0-9]+)(")')
_HEIGHT_ATTR_RE = re.compile(r'(\bheight=")([0-9]+)(")')
_STYLE_SIZE_RE = re.compile(r"(width|height)\s*:\s*([0-9]+(?:\.[0-9]+)?)px")

BODY_FONT_FAMILY = "Microsoft YaHei"
_ANY_FONT_SIZE_RE = re.compile(r'font-size:\s*[^;"\'}]+', re.IGNORECASE)
_ANY_FONT_FAMILY_RE = re.compile(r'font-family:\s*[^;"}]+', re.IGNORECASE)


def normalize_body_font(html: str) -> str:
    """把正文里所有字号 / 字体收敛成本软件唯一的一种。

    旧版本存过 10pt，缩放往返也会留下 10.99pt 这类零头，外部粘贴还会带进
    16px 与一长串网页字体；这些都会让同一篇文档里出现大小不一的字。
    """
    if not html:
        return html or ""
    size = f"{BODY_POINT_SIZE:g}"
    result = _ANY_FONT_SIZE_RE.sub(f"font-size:{size}pt", html)
    return _ANY_FONT_FAMILY_RE.sub(f"font-family:'{BODY_FONT_FAMILY}'", result)


def _round_font(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def scale_html(html: str, factor: float) -> str:
    """把 HTML 中的字号与图片尺寸按 factor 缩放。

    factor == 1 时原样返回，保证规范 HTML 与显示 HTML 完全一致。
    """
    if not html:
        return html or ""
    if abs(factor - 1.0) < 1e-9:
        return html

    def font_repl(match: re.Match) -> str:
        size = float(match.group(1)) * factor
        return f"font-size:{_round_font(size)}pt"

    def style_repl(match: re.Match) -> str:
        prop, value = match.group(1), float(match.group(2)) * factor
        return f"{prop}:{_round_font(value)}px"

    def width_repl(match: re.Match) -> str:
        return f"{match.group(1)}{max(1, int(round(int(match.group(2)) * factor)))}{match.group(3)}"

    def height_repl(match: re.Match) -> str:
        return f"{match.group(1)}{max(1, int(round(int(match.group(2)) * factor)))}{match.group(3)}"

    result = _FONT_SIZE_RE.sub(font_repl, html)
    result = _STYLE_SIZE_RE.sub(style_repl, result)
    result = _WIDTH_ATTR_RE.sub(width_repl, result)
    result = _HEIGHT_ATTR_RE.sub(height_repl, result)
    return result


def unscale_html(html: str, factor: float) -> str:
    """scale_html 的逆运算。"""
    if abs(factor) < 1e-9:
        return html
    return scale_html(html, 1.0 / factor)
