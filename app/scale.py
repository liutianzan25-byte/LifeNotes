"""文档缩放：整体放大 / 缩小时，字体与图片按同一比例缩放，排版（换行位置）保持不变。

LifeNotes 把「规范 HTML」（100% 比例）存进数据库，编辑器里显示的是按当前缩放比例
换算过的 HTML。保存时再换算回 100%，因此缩放不会污染原始数据。
"""

from __future__ import annotations

import re

_FONT_SIZE_RE = re.compile(r"font-size:\s*([0-9]+(?:\.[0-9]+)?)pt")
_WIDTH_ATTR_RE = re.compile(r'(\bwidth=")([0-9]+)(")')
_HEIGHT_ATTR_RE = re.compile(r'(\bheight=")([0-9]+)(")')
_STYLE_SIZE_RE = re.compile(r"(width|height)\s*:\s*([0-9]+(?:\.[0-9]+)?)px")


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
