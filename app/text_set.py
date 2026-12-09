"""文字集：正文里的一块「收纳箱」，把不想显示在正文里的文字折叠成一张卡片。

卡片是一张位图：上方是内容的几行预览，右上角一支小铅笔（点它就编辑），
底部横排显示标题。卡片独占一行，同一行可以并排放多张。

本模块只负责常量与绘制（不依赖编辑器），编辑窗口在 ``text_set_dialog.py``。
"""

from __future__ import annotations

import re

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen

from . import theme
from .metrics import rows_to_px

TEXT_SET_URL_PREFIX = "lnset://"
TEXT_SET_RE = re.compile(r"lnset://([A-Za-z0-9_\-]+)")

# 卡片尺寸：宽度 120（820 页宽一行约放 6 张），高度固定 4 行（4 × 20px）
CARD_WIDTH = 120
CARD_HEIGHT = rows_to_px(4)
MIN_CARD_WIDTH = 120
MAX_CARD_WIDTH = 560

PAD = 6.0
PENCIL_SIZE = 13.0          # 右上角铅笔按钮的边长（设计坐标）
PILL_HEIGHT = 14.0

CARD_BG = "#fbfcfe"
CARD_BORDER = "#e2e8f1"
PREVIEW_COLOR = "#5b6472"
PILL_BG = "#f2f5fa"
PILL_BORDER = "#dde4ee"
PENCIL_BG = "#eef3fa"
MAX_PREVIEW_LINES = 4


def card_size() -> QSize:
    return QSize(CARD_WIDTH, CARD_HEIGHT)


def pencil_rect(width: float = CARD_WIDTH, height: float = CARD_HEIGHT) -> QRectF:
    """铅笔按钮在卡片里的位置（设计坐标，原点在卡片左上角）。"""
    return QRectF(width - PAD - PENCIL_SIZE, PAD - 2.0, PENCIL_SIZE, PENCIL_SIZE)


def plain_text(html: str, limit: int = 600) -> str:
    """把文字集的富文本压成纯文本，用来在卡片上做几行预览。"""
    from PySide6.QtGui import QTextDocumentFragment

    try:
        text = QTextDocumentFragment.fromHtml(html or "").toPlainText()
    except Exception:  # noqa: BLE001
        text = re.sub(r"<[^>]+>", " ", html or "")
    return text[:limit]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\u200b", " ")).strip()


def _wrap_text(text: str, metrics: QFontMetrics, width: int, max_lines: int) -> list[str]:
    """按宽度逐字换行，最多 max_lines 行；放不下时最后一行加省略号。"""
    text = _clean(text)
    if not text or max_lines <= 0:
        return []
    lines: list[str] = []
    current = ""
    truncated = False
    for char in text:
        candidate = current + char
        if metrics.horizontalAdvance(candidate) <= width:
            current = candidate
            continue
        lines.append(current)
        current = char
        if len(lines) == max_lines:
            truncated = True
            current = ""
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    elif current:
        truncated = True
    if truncated and lines:
        last = lines[-1]
        while last and metrics.horizontalAdvance(last + "…") > width:
            last = last[:-1]
        lines[-1] = (last + "…") if last else "…"
    return lines[:max_lines]


def _draw_pencil(painter: QPainter, rect: QRectF, color: QColor) -> None:
    """右上角的小铅笔按钮。"""
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(PENCIL_BG))
    painter.drawRoundedRect(rect, rect.height() * 0.32, rect.height() * 0.32)

    size = rect.height() * 0.52
    painter.save()
    painter.translate(rect.center())
    painter.rotate(45.0)
    painter.setBrush(color)
    painter.drawRoundedRect(
        QRectF(-size * 0.17, -size * 0.5, size * 0.34, size * 0.7), 1.2, 1.2)
    tip = QPainterPath()
    tip.moveTo(-size * 0.17, size * 0.2)
    tip.lineTo(size * 0.17, size * 0.2)
    tip.lineTo(0.0, size * 0.5)
    tip.closeSubpath()
    painter.drawPath(tip)
    painter.restore()


def render_card(title: str, preview: str = "", width: int = CARD_WIDTH,
                height: int = CARD_HEIGHT, scale: float = 1.0) -> QImage:
    """把文字集画成一张卡片位图（矢量绘制，任意缩放下都清晰）。"""
    width = max(MIN_CARD_WIDTH, int(width))
    height = max(80, int(height))
    scale = max(0.2, float(scale))
    image = QImage(int(round(width * scale)), int(round(height * scale)),
                   QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.TextAntialiasing, True)
    painter.scale(scale, scale)

    body = QRectF(0.5, 0.5, width - 1.0, height - 1.0)
    radius = max(8.0, min(12.0, height * 0.1))
    painter.setBrush(QColor(CARD_BG))
    painter.setPen(QPen(QColor(CARD_BORDER), 1.0))
    painter.drawRoundedRect(body, radius, radius)

    # 右上角铅笔（点它进入编辑）
    _draw_pencil(painter, pencil_rect(width, height), QColor(PREVIEW_COLOR))

    # 底部标题胶囊
    title = _clean(title) or "文字集"
    pill_h = min(PILL_HEIGHT, height * 0.22)
    pill_y = height - PAD - pill_h
    pill_font = QFont(theme.FONT_FAMILY, 1)
    pill_font.setPointSizeF(max(6.5, min(8.5, height * 0.065)))
    pill_font.setBold(True)
    painter.setFont(pill_font)
    pill_metrics = QFontMetrics(pill_font)
    pill_text = pill_metrics.elidedText(title, Qt.ElideRight, int(width - 2 * PAD - 4))
    pill_w = min(width - 2 * PAD, max(36.0, pill_metrics.horizontalAdvance(pill_text) + 16.0))
    pill = QRectF(PAD, pill_y, pill_w, pill_h)
    painter.setBrush(QColor(PILL_BG))
    painter.setPen(QPen(QColor(PILL_BORDER), 1.0))
    painter.drawRoundedRect(pill, 5.0, 5.0)
    painter.setPen(QColor(PREVIEW_COLOR))
    painter.drawText(pill, Qt.AlignCenter, pill_text)

    # 内容预览（在铅笔和标题之间）
    font = QFont(theme.FONT_FAMILY, 1)
    font.setPointSizeF(max(7.0, min(8.5, height * 0.058)))
    painter.setFont(font)
    metrics = QFontMetrics(font)
    line_h = metrics.lineSpacing()
    text_w = int(width - 2 * PAD - PENCIL_SIZE - 4)
    avail_h = pill_y - PAD - 4.0
    max_lines = max(1, min(MAX_PREVIEW_LINES, int(avail_h // line_h)))
    lines = _wrap_text(preview, metrics, text_w, max_lines)
    if lines:
        painter.setPen(QColor(PREVIEW_COLOR))
        for index, line in enumerate(lines):
            painter.drawText(
                QRectF(PAD, PAD + index * line_h, text_w, line_h),
                Qt.AlignLeft | Qt.AlignVCenter, line,
            )

    painter.end()
    return image
