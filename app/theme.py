"""现代扁平化主题：配色、样式表与矢量图标。"""

from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

FONT_FAMILY = "Microsoft YaHei UI"

COLORS = {
    "accent": "#2f6feb",
    "accent_hover": "#245ecb",
    "accent_soft": "#e8f0fe",
    "accent_text": "#1a56db",
    "window": "#f4f6f8",
    "panel": "#ffffff",
    "sidebar": "#f7f8fb",
    "notelist": "#ffffff",
    "border": "#e3e6ec",
    "border_strong": "#d3d8e0",
    "text": "#1f2328",
    "text_muted": "#6b7280",
    "text_faint": "#9aa1ab",
    "hover": "#f4f6f8",
    "selected": "#e8f0fe",
    "danger": "#d64545",
    "ok": "#1e8e3e",
    # 四种文字颜色
    "black": "#000000",
    "red": "#d0021b",
    "blue": "#1a73e8",
    "green": "#1e8e3e",
    "shadow": "rgba(15, 23, 42, 0.06)",
    # 滚动条：静止时是一枚柔和的蓝灰胶囊，悬停/拖动才染上主色
    "scroll_thumb": "#c3cede",
    "scroll_thumb_hover": "#9fb1cd",
    "scroll_track": "rgba(47, 111, 235, 0.07)",
}


def app_font(size: int = 10, bold: bool = False) -> QFont:
    font = QFont(FONT_FAMILY, size)
    font.setBold(bold)
    font.setHintingPreference(QFont.PreferFullHinting)
    return font


def stylesheet() -> str:
    c = COLORS
    try:
        from .paths import resource_path
        check_path = resource_path(os.path.join("assets", "check.png")).replace("\\", "/")
        check_image = (f'image: url("{check_path}");'
                       if os.path.exists(check_path) else "")
    except Exception:  # pragma: no cover - 资源缺失时退化成纯色勾选块
        check_image = ""
    return f"""
    * {{
        font-family: "{FONT_FAMILY}";
        font-size: 10pt;
        color: {c['text']};
    }}
    QMainWindow, QDialog {{ background: {c['window']}; }}
    QWidget#Header {{ background: {c['panel']}; border-bottom: 1px solid {c['border']}; }}
    QWidget#Sidebar {{ background: {c['sidebar']}; border-right: 1px solid {c['border']}; }}
    QFrame#NavRail {{ background: {c['sidebar']}; border: none; border-right: 1px solid {c['border']}; }}
    QToolButton#NavButton {{
        background: transparent; border: none; border-radius: 10px;
        color: {c['text_muted']}; padding: 5px 2px 4px 2px; font-size: 8.5pt;
    }}
    QToolButton#NavButton:hover {{ background: {c['hover']}; color: {c['text']}; }}
    QToolButton#NavButton:checked {{ background: {c['accent_soft']}; color: {c['accent_text']}; }}
    QToolButton#NavButton:disabled {{ color: {c['text_faint']}; }}
    QFrame#NavRail QToolButton#NavButton {{
        font-size: 7.5pt; padding: 4px 0px 3px 0px; border-radius: 9px;
    }}
    QWidget#TabStrip {{ background: {c['panel']}; border-bottom: 1px solid {c['border']}; }}
    QTabBar#OpenTabs {{ background: transparent; border: none; }}
    QTabBar#OpenTabs::tab {{
        background: transparent; color: {c['text_muted']}; border: none;
        padding: 7px 15px; margin: 7px 2px 0px 2px; border-radius: 8px;
        min-width: 92px;
    }}
    QTabBar#OpenTabs::tab:hover {{ background: {c['hover']}; color: {c['text']}; }}
    QTabBar#OpenTabs::tab:selected {{
        background: {c['accent_soft']}; color: {c['accent_text']}; font-weight: 600;
    }}
    QTabBar#OpenTabs QToolButton {{ border: none; background: transparent; padding: 0px; }}
    QFrame#LibraryHeader {{ background: {c['panel']}; border-bottom: 1px solid {c['border']}; }}
    QWidget#LibraryBody {{ background: {c['window']}; }}
    QFrame#LibraryTree {{ background: {c['panel']}; border: none; border-right: 1px solid {c['border']}; }}
    QFrame#LibraryTools {{
        background: #f1f8f2; border: 1px solid #dcecdf; border-radius: 12px;
    }}
    QFrame#FolderCard, QFrame#NoteTile {{
        background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 12px;
    }}
    QFrame#FolderCard:hover, QFrame#NoteTile:hover {{
        border: 1px solid #b9cff7; background: #fbfcff;
    }}
    QFrame#FolderCard[dragTarget="true"] {{
        border: 1px solid {c['accent']}; background: {c['accent_soft']};
    }}
    QLabel#SectionTitle {{ font-size: 11pt; font-weight: 600; color: {c['text']}; }}
    QLabel#SectionHint {{ color: {c['text_faint']}; font-size: 9pt; }}
    QLabel#CardTitle {{ font-size: 10.5pt; font-weight: 600; }}
    QLabel#CardMeta {{ color: {c['text_faint']}; font-size: 8.5pt; }}
    QLabel#CardSnippet {{ color: {c['text_muted']}; font-size: 9pt; }}
    QLabel#Breadcrumb {{ color: {c['text_muted']}; font-size: 9.5pt; }}
    QPushButton#BreadcrumbButton {{
        background: transparent; border: none; padding: 3px 5px;
        color: {c['text_muted']}; border-radius: 6px;
    }}
    QPushButton#BreadcrumbButton:hover {{ background: {c['hover']}; color: {c['text']}; }}
    QTreeWidget#FolderTree {{
        background: transparent; border: none; outline: none;
        show-decoration-selected: 1;
    }}
    QTreeWidget#FolderTree::item {{
        padding: 5px 4px; border-radius: 6px; color: {c['text_muted']};
    }}
    QTreeWidget#FolderTree::item:hover {{ background: {c['hover']}; color: {c['text']}; }}
    QTreeWidget#FolderTree::item:selected {{
        background: {c['accent_soft']}; color: {c['accent_text']};
    }}
    QScrollArea#LibraryScroll {{ background: transparent; border: none; }}
    QWidget#LibraryContent {{ background: {c['window']}; }}
    QLabel#Toast {{
        background: rgba(31, 35, 40, 232); color: white; border-radius: 9px;
        padding: 8px 16px; font-size: 9.5pt;
    }}
    QWidget#NoteListPane {{ background: transparent; border: none; }}
    QFrame#NoteFlyoutPanel {{
        background: {c['notelist']};
        border: 1px solid {c['border_strong']};
        border-radius: 12px;
    }}
    QWidget#EditorPane {{ background: {c['window']}; }}
    QWidget#EditorToolbar {{ background: {c['panel']}; border-bottom: 1px solid {c['border']}; }}
    QWidget#PageCard {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    QWidget#Placeholder {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 12px; }}

    QLabel#AppTitle {{ font-size: 13pt; font-weight: 600; }}
    QLabel#PaneTitle {{ font-size: 11pt; font-weight: 600; color: {c['text']}; }}
    QLabel#PaneHint {{ color: {c['text_faint']}; font-size: 9pt; }}
    QLabel#Muted {{ color: {c['text_muted']}; }}
    QLabel#Empty {{ color: {c['text_faint']}; font-size: 10pt; }}

    QLineEdit {{
        background: {c['panel']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 6px 10px;
        selection-background-color: {c['accent_soft']};
        selection-color: {c['text']};
    }}
    QLineEdit:focus {{ border: 1px solid {c['accent']}; }}
    QLineEdit#SearchBox {{
        background: {c['window']};
        border: 1px solid transparent;
        border-radius: 9px;
        padding: 7px 12px 7px 34px;
    }}
    QLineEdit#SearchBox:focus {{ background: {c['panel']}; border: 1px solid {c['accent']}; }}
    QLineEdit#TitleEdit {{
        border: none; background: transparent; padding: 2px 0;
        font-size: 17pt; font-weight: 600;
    }}

    QListWidget {{ background: transparent; border: none; outline: none; }}
    QListWidget::item {{ border: none; margin: 0px; padding: 0px; }}
    QListWidget::item:selected {{ background: transparent; }}
    QListWidget::item:hover {{ background: transparent; }}

    QPushButton {{
        background: {c['panel']};
        border: 1px solid {c['border_strong']};
        border-radius: 8px;
        padding: 6px 14px;
    }}
    QPushButton:hover {{ background: {c['hover']}; }}
    QPushButton:pressed {{ background: {c['border']}; }}
    QPushButton#Primary {{
        background: {c['accent']}; color: white; border: none; font-weight: 600;
        padding: 7px 16px;
    }}
    QPushButton#Primary:hover {{ background: {c['accent_hover']}; }}
    QPushButton#Ghost {{
        background: transparent; border: 1px solid {c['border']};
        color: {c['text_muted']}; padding: 5px 10px;
    }}
    QPushButton#Ghost:hover {{ background: {c['hover']}; color: {c['text']}; }}
    QPushButton#Chip {{
        background: {c['accent_soft']}; color: {c['accent_text']};
        border: none; border-radius: 11px; padding: 3px 10px; font-size: 9pt;
    }}
    QPushButton#Chip:hover {{ background: #dbe7fd; }}
    QPushButton#ToolButton {{
        background: transparent; border: none; border-radius: 7px; padding: 5px;
    }}
    QPushButton#ToolButton:hover {{ background: {c['hover']}; }}
    QPushButton#ToolButton:checked {{ background: {c['accent_soft']}; }}

    QToolBar {{ background: transparent; border: none; spacing: 1px; }}
    QToolBar::separator {{ background: {c['border_strong']}; width: 1px; margin: 6px 5px; }}
    QToolButton {{
        background: transparent; border: none; border-radius: 6px; padding: 4px 6px;
    }}
    QToolButton:hover {{ background: {c['hover']}; }}
    QToolButton:checked {{ background: {c['accent_soft']}; color: {c['accent_text']}; }}

    QMenuBar {{ background: {c['panel']}; border-bottom: 1px solid {c['border']}; padding: 2px 6px; }}
    QMenuBar::item {{ padding: 5px 11px; border-radius: 6px; background: transparent; }}
    QMenuBar::item:selected {{ background: {c['hover']}; }}
    QMenu {{
        background: {c['panel']}; border: 1px solid {c['border']};
        border-radius: 10px; padding: 6px;
    }}
    QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c['accent_soft']}; color: {c['accent_text']}; }}
    QMenu::separator {{ height: 1px; background: {c['border']}; margin: 5px 8px; }}
    QMenu::icon {{ padding-left: 8px; }}

    QComboBox {{
        background: {c['panel']}; border: 1px solid {c['border']};
        border-radius: 8px; padding: 5px 10px; min-width: 72px;
    }}
    QComboBox:hover {{ border: 1px solid {c['border_strong']}; }}
    QComboBox::drop-down {{ border: none; width: 18px; }}
    QComboBox QAbstractItemView {{
        background: {c['panel']}; border: 1px solid {c['border']};
        border-radius: 8px; padding: 4px; selection-background-color: {c['accent_soft']};
        selection-color: {c['accent_text']}; outline: none;
    }}

    QSpinBox {{
        background: {c['panel']}; border: 1px solid {c['border']};
        border-radius: 8px; padding: 5px 8px;
    }}

    QScrollBar:vertical {{
        background: transparent; width: 12px; margin: 4px 3px 4px 0px; border: none;
    }}
    QScrollBar:vertical:hover {{ background: {c['scroll_track']}; border-radius: 4px; }}
    QScrollBar::handle:vertical {{
        background: {c['scroll_thumb']}; border-radius: 4px; min-height: 40px;
        margin: 0px 2px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {c['scroll_thumb_hover']}; }}
    QScrollBar::handle:vertical:pressed {{ background: {c['accent']}; }}
    QScrollBar:horizontal {{
        background: transparent; height: 12px; margin: 0px 4px 3px 4px; border: none;
    }}
    QScrollBar:horizontal:hover {{ background: {c['scroll_track']}; border-radius: 4px; }}
    QScrollBar::handle:horizontal {{
        background: {c['scroll_thumb']}; border-radius: 4px; min-width: 40px;
        margin: 2px 0px;
    }}
    QScrollBar::handle:horizontal:hover {{ background: {c['scroll_thumb_hover']}; }}
    QScrollBar::handle:horizontal:pressed {{ background: {c['accent']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QScrollBar::up-arrow, QScrollBar::down-arrow,
    QScrollBar::left-arrow, QScrollBar::right-arrow {{ image: none; width: 0; height: 0; }}

    QSplitter::handle {{ background: transparent; }}
    QSplitter::handle:horizontal {{ width: 1px; background: {c['border']}; }}

    QStatusBar {{ background: {c['panel']}; border-top: 1px solid {c['border']}; }}
    QStatusBar::item {{ border: none; }}

    QTextEdit {{ background: transparent; border: none; }}
    QTextEdit#Body {{ padding: 4px 2px; }}

    QCheckBox {{ spacing: 8px; }}
    QCheckBox::indicator {{
        width: 16px; height: 16px; border-radius: 5px;
        border: 1px solid {c['border_strong']}; background: {c['panel']};
    }}
    QCheckBox::indicator:checked {{ background: {c['accent']}; border: 1px solid {c['accent']}; {check_image} }}

    QMessageBox, QInputDialog {{ background: {c['panel']}; }}
    """


# ------------------------------------------------------------------ 图标绘制
def _start(size: int):
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2.0)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    return pixmap, painter


def _finish(pixmap: QPixmap, painter: QPainter) -> QIcon:
    painter.end()
    return QIcon(pixmap)


def _pen(color: str, width: float = 1.7) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def icon(name: str, color: str | None = None, size: int = 20, accent: str | None = None) -> QIcon:
    """用 QPainter 画出的扁平线框图标。"""
    color = color or COLORS["text_muted"]
    accent = accent or COLORS["accent"]
    pixmap, p = _start(size)
    s = float(size)
    p.setPen(_pen(color))
    p.setBrush(Qt.NoBrush)

    if name == "bold":
        font = QFont(FONT_FAMILY, int(s * 0.62))
        font.setBold(True)
        p.setFont(font)
        p.drawText(QRectF(0, 0, s, s), Qt.AlignCenter, "B")
    elif name == "underline":
        font = QFont(FONT_FAMILY, int(s * 0.62))
        p.setFont(font)
        p.drawText(QRectF(0, -s * 0.06, s, s), Qt.AlignCenter, "U")
        p.drawLine(QPointF(s * 0.28, s * 0.78), QPointF(s * 0.72, s * 0.78))
    elif name == "table":
        rect = QRectF(s * 0.15, s * 0.2, s * 0.7, s * 0.6)
        p.drawRoundedRect(rect, 2.5, 2.5)
        p.drawLine(QPointF(rect.left(), s * 0.4), QPointF(rect.right(), s * 0.4))
        p.drawLine(QPointF(rect.left(), s * 0.6), QPointF(rect.right(), s * 0.6))
        p.drawLine(QPointF(s * 0.38, rect.top()), QPointF(s * 0.38, rect.bottom()))
        p.drawLine(QPointF(s * 0.62, rect.top()), QPointF(s * 0.62, rect.bottom()))
    elif name == "image":
        rect = QRectF(s * 0.14, s * 0.2, s * 0.72, s * 0.6)
        p.drawRoundedRect(rect, 3, 3)
        path = QPainterPath(QPointF(s * 0.2, s * 0.72))
        path.lineTo(QPointF(s * 0.4, s * 0.46))
        path.lineTo(QPointF(s * 0.55, s * 0.64))
        path.lineTo(QPointF(s * 0.66, s * 0.54))
        path.lineTo(QPointF(s * 0.8, s * 0.72))
        p.drawPath(path)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(s * 0.62, s * 0.36), s * 0.055, s * 0.055)
        p.setBrush(Qt.NoBrush)
    elif name == "undo" or name == "redo":
        p.save()
        if name == "redo":
            p.translate(s, 0)
            p.scale(-1, 1)
        path = QPainterPath()
        path.moveTo(QPointF(s * 0.74, s * 0.7))
        path.cubicTo(QPointF(s * 0.72, s * 0.34), QPointF(s * 0.4, s * 0.24),
                     QPointF(s * 0.22, s * 0.4))
        p.drawPath(path)
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        head = QPainterPath(QPointF(s * 0.16, s * 0.44))
        head.lineTo(QPointF(s * 0.34, s * 0.3))
        head.lineTo(QPointF(s * 0.36, s * 0.52))
        head.closeSubpath()
        p.drawPath(head)
        p.restore()
    elif name == "save":
        rect = QRectF(s * 0.18, s * 0.16, s * 0.64, s * 0.68)
        p.drawRoundedRect(rect, 3, 3)
        p.drawLine(QPointF(s * 0.35, s * 0.16), QPointF(s * 0.35, s * 0.42))
        p.drawLine(QPointF(s * 0.65, s * 0.16), QPointF(s * 0.65, s * 0.42))
        p.drawLine(QPointF(s * 0.35, s * 0.42), QPointF(s * 0.65, s * 0.42))
        p.drawLine(QPointF(s * 0.35, s * 0.62), QPointF(s * 0.65, s * 0.62))
        p.drawLine(QPointF(s * 0.35, s * 0.76), QPointF(s * 0.65, s * 0.76))
    elif name == "search":
        p.drawEllipse(QPointF(s * 0.44, s * 0.44), s * 0.24, s * 0.24)
        p.drawLine(QPointF(s * 0.62, s * 0.62), QPointF(s * 0.82, s * 0.82))
    elif name == "plus":
        p.drawLine(QPointF(s * 0.5, s * 0.22), QPointF(s * 0.5, s * 0.78))
        p.drawLine(QPointF(s * 0.22, s * 0.5), QPointF(s * 0.78, s * 0.5))
    elif name == "folder":
        path = QPainterPath(QPointF(s * 0.14, s * 0.3))
        path.lineTo(QPointF(s * 0.4, s * 0.3))
        path.lineTo(QPointF(s * 0.48, s * 0.4))
        path.lineTo(QPointF(s * 0.86, s * 0.4))
        path.lineTo(QPointF(s * 0.86, s * 0.78))
        path.lineTo(QPointF(s * 0.14, s * 0.78))
        path.closeSubpath()
        p.drawPath(path)
    elif name == "trash":
        p.drawLine(QPointF(s * 0.2, s * 0.3), QPointF(s * 0.8, s * 0.3))
        p.drawLine(QPointF(s * 0.4, s * 0.3), QPointF(s * 0.4, s * 0.2))
        p.drawLine(QPointF(s * 0.6, s * 0.3), QPointF(s * 0.6, s * 0.2))
        p.drawLine(QPointF(s * 0.4, s * 0.2), QPointF(s * 0.6, s * 0.2))
        path = QPainterPath(QPointF(s * 0.27, s * 0.3))
        path.lineTo(QPointF(s * 0.33, s * 0.82))
        path.lineTo(QPointF(s * 0.67, s * 0.82))
        path.lineTo(QPointF(s * 0.73, s * 0.3))
        p.drawPath(path)
    elif name == "doc":
        p.drawRoundedRect(QRectF(s * 0.24, s * 0.14, s * 0.52, s * 0.72), 3, 3)
        for i in range(3):
            y = s * (0.36 + i * 0.16)
            p.drawLine(QPointF(s * 0.34, y), QPointF(s * 0.66, y))
    elif name == "word":
        p.drawRoundedRect(QRectF(s * 0.2, s * 0.14, s * 0.6, s * 0.72), 3, 3)
        font = QFont(FONT_FAMILY, int(s * 0.42))
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(accent))
        p.drawText(QRectF(s * 0.2, s * 0.14, s * 0.6, s * 0.72), Qt.AlignCenter, "W")
    elif name == "file-html":
        p.drawRoundedRect(QRectF(s * 0.2, s * 0.14, s * 0.6, s * 0.72), 3, 3)
        font = QFont(FONT_FAMILY, int(s * 0.42))
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(accent))
        p.drawText(QRectF(s * 0.2, s * 0.14, s * 0.6, s * 0.72), Qt.AlignCenter, "<>")
    elif name == "bullets":
        for i in range(3):
            y = s * (0.28 + i * 0.22)
            p.setBrush(QColor(color))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(s * 0.22, y), s * 0.055, s * 0.055)
            p.setBrush(Qt.NoBrush)
            p.setPen(_pen(color, 1.6))
            p.drawLine(QPointF(s * 0.4, y), QPointF(s * 0.82, y))
    elif name == "clear-format":
        font = QFont(FONT_FAMILY, int(s * 0.58))
        font.setBold(True)
        p.setFont(font)
        p.setPen(_pen(color))
        p.drawText(QRectF(-s * 0.06, 0, s, s), Qt.AlignCenter, "A")
        p.setPen(_pen(COLORS["danger"], 1.8))
        p.drawLine(QPointF(s * 0.2, s * 0.78), QPointF(s * 0.8, s * 0.22))
    elif name == "image-row":
        # 两张并排的图片
        for offset in (0.06, 0.54):
            rect = QRectF(s * offset, s * 0.24, s * 0.4, s * 0.52)
            p.drawRoundedRect(rect, 2.5, 2.5)
            path = QPainterPath(QPointF(rect.left() + s * 0.05, rect.bottom() - s * 0.08))
            path.lineTo(QPointF(rect.center().x(), rect.top() + s * 0.18))
            path.lineTo(QPointF(rect.right() - s * 0.05, rect.bottom() - s * 0.08))
            p.drawPath(path)
    elif name == "caption":
        # 图片说明：一个带小尾巴的对话气泡 + 两行文字
        rect = QRectF(s * 0.14, s * 0.2, s * 0.72, s * 0.46)
        p.drawRoundedRect(rect, 3, 3)
        p.drawLine(QPointF(s * 0.28, s * 0.36), QPointF(s * 0.72, s * 0.36))
        p.drawLine(QPointF(s * 0.28, s * 0.5), QPointF(s * 0.6, s * 0.5))
        path = QPainterPath(QPointF(s * 0.32, s * 0.66))
        path.lineTo(QPointF(s * 0.3, s * 0.82))
        path.lineTo(QPointF(s * 0.46, s * 0.66))
        p.drawPath(path)
    elif name == "resize":
        p.drawRect(QRectF(s * 0.24, s * 0.24, s * 0.52, s * 0.52))
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        for point in (QPointF(s * 0.24, s * 0.24), QPointF(s * 0.76, s * 0.24),
                      QPointF(s * 0.24, s * 0.76), QPointF(s * 0.76, s * 0.76)):
            p.drawRect(QRectF(point.x() - s * 0.075, point.y() - s * 0.075, s * 0.15, s * 0.15))
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(color))
    elif name == "page-width":
        p.drawRect(QRectF(s * 0.26, s * 0.18, s * 0.48, s * 0.64))
        p.drawLine(QPointF(s * 0.36, s * 0.34), QPointF(s * 0.64, s * 0.34))
        p.drawLine(QPointF(s * 0.36, s * 0.48), QPointF(s * 0.64, s * 0.48))
        p.drawLine(QPointF(s * 0.36, s * 0.62), QPointF(s * 0.54, s * 0.62))
        p.drawLine(QPointF(s * 0.08, s * 0.18), QPointF(s * 0.08, s * 0.82))
        p.drawLine(QPointF(s * 0.92, s * 0.18), QPointF(s * 0.92, s * 0.82))
    elif name == "zoom-in":
        p.drawEllipse(QPointF(s * 0.44, s * 0.44), s * 0.26, s * 0.26)
        p.drawLine(QPointF(s * 0.63, s * 0.63), QPointF(s * 0.84, s * 0.84))
        p.drawLine(QPointF(s * 0.32, s * 0.44), QPointF(s * 0.56, s * 0.44))
        p.drawLine(QPointF(s * 0.44, s * 0.32), QPointF(s * 0.44, s * 0.56))
    elif name == "zoom-out":
        p.drawEllipse(QPointF(s * 0.44, s * 0.44), s * 0.26, s * 0.26)
        p.drawLine(QPointF(s * 0.63, s * 0.63), QPointF(s * 0.84, s * 0.84))
        p.drawLine(QPointF(s * 0.32, s * 0.44), QPointF(s * 0.56, s * 0.44))
    elif name == "up":
        p.drawLine(QPointF(s * 0.26, s * 0.62), QPointF(s * 0.5, s * 0.38))
        p.drawLine(QPointF(s * 0.5, s * 0.38), QPointF(s * 0.74, s * 0.62))
    elif name == "back":
        p.drawLine(QPointF(s * 0.62, s * 0.24), QPointF(s * 0.36, s * 0.5))
        p.drawLine(QPointF(s * 0.36, s * 0.5), QPointF(s * 0.62, s * 0.76))
    elif name == "down":
        p.drawLine(QPointF(s * 0.26, s * 0.4), QPointF(s * 0.5, s * 0.64))
        p.drawLine(QPointF(s * 0.5, s * 0.64), QPointF(s * 0.74, s * 0.4))
    elif name == "close":
        p.drawLine(QPointF(s * 0.3, s * 0.3), QPointF(s * 0.7, s * 0.7))
        p.drawLine(QPointF(s * 0.7, s * 0.3), QPointF(s * 0.3, s * 0.7))
    elif name == "panes":
        # 左右分栏（隐藏 / 显示侧栏）
        p.drawRoundedRect(QRectF(s * 0.12, s * 0.24, s * 0.3, s * 0.52), 2, 2)
        p.drawRoundedRect(QRectF(s * 0.48, s * 0.24, s * 0.4, s * 0.52), 2, 2)
    elif name == "home":
        path = QPainterPath(QPointF(s * 0.14, s * 0.48))
        path.lineTo(QPointF(s * 0.5, s * 0.16))
        path.lineTo(QPointF(s * 0.86, s * 0.48))
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.24, s * 0.42), QPointF(s * 0.24, s * 0.82))
        p.drawLine(QPointF(s * 0.76, s * 0.42), QPointF(s * 0.76, s * 0.82))
        p.drawLine(QPointF(s * 0.24, s * 0.82), QPointF(s * 0.76, s * 0.82))
        p.drawRect(QRectF(s * 0.42, s * 0.62, s * 0.16, s * 0.2))
    elif name == "export":
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.56, s * 0.68, s * 0.26), 3, 3)
        p.drawLine(QPointF(s * 0.5, s * 0.18), QPointF(s * 0.5, s * 0.62))
        p.drawLine(QPointF(s * 0.32, s * 0.4), QPointF(s * 0.5, s * 0.22))
        p.drawLine(QPointF(s * 0.68, s * 0.4), QPointF(s * 0.5, s * 0.22))
        p.drawLine(QPointF(s * 0.16, s * 0.68), QPointF(s * 0.16, s * 0.84))
        p.drawLine(QPointF(s * 0.16, s * 0.84), QPointF(s * 0.84, s * 0.84))
        p.drawLine(QPointF(s * 0.84, s * 0.68), QPointF(s * 0.84, s * 0.84))
    elif name == "keyboard":
        p.drawRoundedRect(QRectF(s * 0.1, s * 0.24, s * 0.8, s * 0.54), 4, 4)
        for row, count in enumerate((3, 4, 3)):
            y = s * (0.36 + row * 0.13)
            start = s * (0.23 if count == 3 else 0.2)
            for index in range(count):
                x = start + index * s * 0.14
                p.drawRect(QRectF(x, y, s * 0.08, s * 0.06))
        p.drawLine(QPointF(s * 0.31, s * 0.66), QPointF(s * 0.69, s * 0.66))
    elif name == "settings":
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.14, s * 0.14)
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.28, s * 0.28)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            p.drawLine(QPointF(s * 0.5 + dx * s * 0.28, s * 0.5 + dy * s * 0.28),
                       QPointF(s * 0.5 + dx * s * 0.41, s * 0.5 + dy * s * 0.41))
    elif name == "folder-plus":
        path = QPainterPath(QPointF(s * 0.12, s * 0.3))
        path.lineTo(QPointF(s * 0.38, s * 0.3))
        path.lineTo(QPointF(s * 0.46, s * 0.4))
        path.lineTo(QPointF(s * 0.82, s * 0.4))
        path.lineTo(QPointF(s * 0.82, s * 0.78))
        path.lineTo(QPointF(s * 0.12, s * 0.78))
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.5, s * 0.5), QPointF(s * 0.5, s * 0.7))
        p.drawLine(QPointF(s * 0.4, s * 0.6), QPointF(s * 0.6, s * 0.6))
    elif name == "batch":
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.26, s * 0.46, s * 0.58), 3, 3)
        p.drawRoundedRect(QRectF(s * 0.3, s * 0.16, s * 0.54, s * 0.58), 3, 3)
        p.drawLine(QPointF(s * 0.42, s * 0.36), QPointF(s * 0.72, s * 0.36))
        p.drawLine(QPointF(s * 0.42, s * 0.5), QPointF(s * 0.72, s * 0.5))
        p.drawLine(QPointF(s * 0.42, s * 0.64), QPointF(s * 0.62, s * 0.64))
    elif name == "markdown":
        p.drawRoundedRect(QRectF(s * 0.18, s * 0.14, s * 0.64, s * 0.72), 3, 3)
        font = QFont(FONT_FAMILY, int(s * 0.42))
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(accent))
        p.drawText(QRectF(s * 0.18, s * 0.14, s * 0.64, s * 0.72), Qt.AlignCenter, "M")
    elif name == "chevron-right":
        p.drawLine(QPointF(s * 0.4, s * 0.26), QPointF(s * 0.64, s * 0.5))
        p.drawLine(QPointF(s * 0.64, s * 0.5), QPointF(s * 0.4, s * 0.74))
    elif name == "up-level":
        p.drawLine(QPointF(s * 0.5, s * 0.82), QPointF(s * 0.5, s * 0.2))
        p.drawLine(QPointF(s * 0.26, s * 0.42), QPointF(s * 0.5, s * 0.18))
        p.drawLine(QPointF(s * 0.74, s * 0.42), QPointF(s * 0.5, s * 0.18))
        p.drawLine(QPointF(s * 0.18, s * 0.84), QPointF(s * 0.82, s * 0.84))
    elif name == "move":
        p.drawRoundedRect(QRectF(s * 0.12, s * 0.3, s * 0.36, s * 0.46), 2.5, 2.5)
        p.drawLine(QPointF(s * 0.5, s * 0.5), QPointF(s * 0.86, s * 0.5))
        p.drawLine(QPointF(s * 0.72, s * 0.36), QPointF(s * 0.86, s * 0.5))
        p.drawLine(QPointF(s * 0.72, s * 0.64), QPointF(s * 0.86, s * 0.5))
    elif name == "text-set":
        # 文字集：折叠起来的文字卡片
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.18, s * 0.72, s * 0.64), 3, 3)
        p.setBrush(Qt.NoBrush)
        for index in range(3):
            y = s * (0.34 + index * 0.14)
            p.drawLine(QPointF(s * 0.26, y), QPointF(s * 0.62, y))
    else:
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.3, s * 0.3)
    return _finish(pixmap, p)


def color_icon(color: str, size: int = 18) -> QIcon:
    """颜色选择用的圆形色块图标。"""
    pixmap, p = _start(size)
    s = float(size)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.34, s * 0.34)
    return _finish(pixmap, p)
