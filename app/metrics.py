"""正文的固定行高单位。

图片行、文字集卡片等“对象”的上下长度都按这个单位计算：
一行 = 100% 比例下 11pt 正文的标准行高（当前字体约 20px）。
画布内部的图片仍可自由摆放；图片说明跟随图片，不单独占行。
"""

from __future__ import annotations

LINE_HEIGHT = 20
MIN_ROWS = 3                 # 图片行 / 文字集等对象的最小高度：3 行
MAX_ROWS = 60
BODY_POINT_SIZE = 11.0       # 正文默认字号；图片说明也锁死用这个值


def rows_to_px(rows: int) -> int:
    rows = max(MIN_ROWS, min(MAX_ROWS, int(rows)))
    return rows * LINE_HEIGHT


def px_to_rows(px: float, minimum: int = MIN_ROWS) -> int:
    try:
        value = float(px)
    except (TypeError, ValueError):
        value = 0.0
    rows = int(round(value / float(LINE_HEIGHT)))
    return max(minimum, min(MAX_ROWS, rows))
