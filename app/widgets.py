"""现代界面组件：左侧分组栏、文档列表浮层、对话框等。"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .theme import COLORS

ALL_GROUP = "__all__"
UNGROUPED = "__ungrouped__"


# ----------------------------------------------------------------- 分组侧栏
class GroupRow(QWidget):
    def __init__(self, text: str, count: int, *, icon_name: str = "folder",
                 parent=None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.selected = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(8)
        self.icon_label = QLabel(self)
        self.icon_label.setPixmap(theme.icon(icon_name, COLORS["text_muted"], 18).pixmap(18, 18))
        self.icon_label.setFixedWidth(20)
        layout.addWidget(self.icon_label)
        self.text_label = QLabel(text, self)
        self.text_label.setFont(theme.app_font(10))
        layout.addWidget(self.text_label, 1)
        self.count_label = QLabel(str(count), self)
        self.count_label.setStyleSheet(
            f"color: {COLORS['text_faint']}; background: {COLORS['window']};"
            "border-radius: 9px; padding: 1px 8px; font-size: 9pt;"
        )
        self.count_label.setVisible(count > 0)
        layout.addWidget(self.count_label)

    def set_selected(self, selected: bool) -> None:
        self.selected = selected
        color = COLORS["accent_text"] if selected else COLORS["text"]
        self.text_label.setStyleSheet(f"color: {color};")
        self.icon_label.setPixmap(
            theme.icon("folder", COLORS["accent"] if selected else COLORS["text_muted"], 18)
            .pixmap(18, 18)
        )
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.selected:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(COLORS["accent_soft"]))
            painter.drawRoundedRect(self.rect().adjusted(4, 1, -4, -1), 8, 8)


class GroupSidebar(QWidget):
    groupSelected = Signal(object)          # 分组 id / ALL_GROUP / UNGROUPED
    groupClicked = Signal(object)           # 点击分组（包括已经选中的那个）：打开文档列表
    addGroupRequested = Signal()
    renameGroupRequested = Signal(int)
    deleteGroupRequested = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("分组", self)
        title.setObjectName("PaneTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.add_btn = QToolButton(self)
        self.add_btn.setIcon(theme.icon("plus", COLORS["text_muted"], 18))
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.clicked.connect(self.addGroupRequested.emit)
        header.addWidget(self.add_btn)
        layout.addLayout(header)

        self.list = QListWidget(self)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.currentItemChanged.connect(self._on_current_changed)
        self.list.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self.list, 1)

        self.list.setMinimumWidth(180)

    # ------------------------------------------------------------- 数据填充
    def set_groups(self, groups: list[dict], total: int, ungrouped: int) -> None:
        current = self.current_key()
        self.list.blockSignals(True)
        self.list.clear()
        entries = [(ALL_GROUP, "全部文档", total, "doc")]
        for group in groups:
            entries.append((group["id"], group["name"], group["note_count"], "folder"))
        if ungrouped:
            entries.append((UNGROUPED, "未分组", ungrouped, "folder"))
        for key, name, count, icon_name in entries:
            item = QListWidgetItem(self.list)
            row = GroupRow(name, count, icon_name=icon_name)
            item.setSizeHint(row.sizeHint())
            item.setData(Qt.UserRole, key)
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
        self.list.blockSignals(False)
        self.select_key(current if current is not None else ALL_GROUP)

    def select_key(self, key) -> None:
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.data(Qt.UserRole) == key:
                self.list.setCurrentItem(item)
                return
        if self.list.count():
            self.list.setCurrentRow(0)

    def current_key(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def current_name(self) -> str:
        item = self.list.currentItem()
        if item is None:
            return "全部文档"
        row = self.list.itemWidget(item)
        return row.text_label.text() if row else "全部文档"

    def _on_current_changed(self, current: QListWidgetItem, _previous) -> None:
        for i in range(self.list.count()):
            item = self.list.item(i)
            row = self.list.itemWidget(item)
            if row is not None:
                row.set_selected(item is current)
        if current is not None:
            self.groupSelected.emit(current.data(Qt.UserRole))

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        self.groupClicked.emit(item.data(Qt.UserRole))


# ----------------------------------------------------------------- 文档列表
class NoteCard(QWidget):
    def __init__(self, note: dict, parent=None) -> None:
        super().__init__(parent)
        self.note_id = int(note["id"])
        self.selected = False
        self._title = note.get("title") or "未命名文档"
        self._snippet = (note.get("snippet") or note.get("content_text") or "").strip()
        self._snippet = " ".join(self._snippet.split())
        self._meta = note.get("meta") or ""
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(3)
        self.title_label = QLabel(self._title, self)
        title_font = theme.app_font(10)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        layout.addWidget(self.title_label)
        self.snippet_label = QLabel("", self)
        self.snippet_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 9pt;")
        self.snippet_label.setVisible(bool(self._snippet))
        layout.addWidget(self.snippet_label)
        self.meta_label = QLabel(self._meta, self)
        self.meta_label.setStyleSheet(f"color: {COLORS['text_faint']}; font-size: 8.5pt;")
        self.meta_label.setVisible(bool(self._meta))
        layout.addWidget(self.meta_label)

        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        height = 40
        if self._snippet:
            height += 18
        if self._meta:
            height += 17
        return QSize(220, height)

    def update_note(self, note: dict) -> None:
        """就地更新卡片文字（自动保存时避免整列表重建）。"""
        self._title = note.get("title") or "未命名文档"
        snippet = (note.get("snippet") or note.get("content_text") or "").strip()
        self._snippet = " ".join(snippet.split())
        self._meta = note.get("meta") or ""
        self.title_label.setVisible(True)
        self.snippet_label.setVisible(bool(self._snippet))
        self.meta_label.setVisible(bool(self._meta))
        self.resizeEvent(None)  # 触发省略号重新计算
        self.updateGeometry()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def set_selected(self, selected: bool) -> None:
        self.selected = selected
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        width = max(60, self.width() - 28)
        metrics = self.fontMetrics()
        self.title_label.setText(metrics.elidedText(self._title, Qt.ElideRight, width))
        if self._snippet:
            self.snippet_label.setText(
                self.snippet_label.fontMetrics().elidedText(self._snippet, Qt.ElideRight, width)
            )
        if self._meta:
            self.meta_label.setText(
                self.meta_label.fontMetrics().elidedText(self._meta, Qt.ElideRight, width)
            )
        if event is not None:
            super().resizeEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect().adjusted(6, 3, -6, -3)
        if self.selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(COLORS["accent_soft"]))
            painter.drawRoundedRect(rect, 10, 10)
            painter.setBrush(QColor(COLORS["accent"]))
            painter.drawRoundedRect(QRect(rect.left(), rect.top() + 8, 3, rect.height() - 16), 2, 2)
        elif self.underMouse():
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(COLORS["hover"]))
            painter.drawRoundedRect(rect, 10, 10)


class NoteListPane(QWidget):
    noteActivated = Signal(int)
    noteContextMenuRequested = Signal(int, QPoint)
    clearSearchRequested = Signal()
    newNoteRequested = Signal()
    closeRequested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("NoteListPane")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self.title_label = QLabel("全部文档", self)
        self.title_label.setObjectName("PaneTitle")
        self.title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title_label.setMinimumWidth(0)
        header.addWidget(self.title_label)
        self.count_label = QLabel("", self)
        self.count_label.setObjectName("PaneHint")
        header.addWidget(self.count_label)
        header.addStretch(1)
        self.clear_btn = QToolButton(self)
        self.clear_btn.setText("清除")
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        self.clear_btn.setStyleSheet(
            f"QToolButton {{ color: {COLORS['accent_text']}; border: none;"
            f" background: transparent; padding: 2px 6px; }}"
            f"QToolButton:hover {{ background: {COLORS['hover']}; border-radius: 6px; }}"
        )
        self.clear_btn.setVisible(False)
        self.clear_btn.clicked.connect(self.clearSearchRequested.emit)
        header.addWidget(self.clear_btn)
        self.add_btn = QToolButton(self)
        self.add_btn.setIcon(theme.icon("plus", COLORS["text_muted"], 18))
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.clicked.connect(self.newNoteRequested.emit)
        header.addWidget(self.add_btn)
        self.close_btn = QToolButton(self)
        self.close_btn.setIcon(theme.icon("back", COLORS["text_muted"], 18))
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.clicked.connect(self.closeRequested.emit)
        header.addWidget(self.close_btn)
        layout.addLayout(header)

        self.list = QListWidget(self)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.itemClicked.connect(self._on_item_clicked)
        self.list.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.list, 1)

        self.empty_label = QLabel("这个分组还没有文档\n点击右上角 ＋ 新建一篇", self)
        self.empty_label.setObjectName("Empty")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setVisible(False)
        layout.addWidget(self.empty_label)

    def set_notes(self, notes: list[dict], title: str, *, searching: bool = False,
                  search_text: str = "") -> None:
        current = self.current_note_id()
        self.list.blockSignals(True)
        self.list.clear()
        for note in notes:
            item = QListWidgetItem(self.list)
            card = NoteCard(note)
            item.setSizeHint(card.sizeHint())
            item.setData(Qt.UserRole, card.note_id)
            self.list.addItem(item)
            self.list.setItemWidget(item, card)
        self.list.blockSignals(False)
        self.title_label.setText(title)
        self.count_label.setText(f"· {len(notes)} 篇")
        self.clear_btn.setVisible(searching)
        self.empty_label.setVisible(not notes)
        self.empty_label.setText(
            f"没有找到与“{search_text}”匹配的文档" if searching else "这个分组还没有文档\n点击右上角 ＋ 新建一篇"
        )
        if current is not None:
            self.select_note(current)

    def update_note(self, note_id: int, note: dict) -> bool:
        for i in range(self.list.count()):
            item = self.list.item(i)
            if int(item.data(Qt.UserRole)) == note_id:
                card = self.list.itemWidget(item)
                if card is not None:
                    card.update_note(note)
                    item.setSizeHint(card.sizeHint())
                return True
        return False

    def current_note_id(self) -> Optional[int]:
        item = self.list.currentItem()
        return int(item.data(Qt.UserRole)) if item is not None else None

    def select_note(self, note_id: int) -> bool:
        for i in range(self.list.count()):
            item = self.list.item(i)
            if int(item.data(Qt.UserRole)) == note_id:
                self.list.blockSignals(True)
                self.list.setCurrentItem(item)
                self.list.blockSignals(False)
                self._update_selection(item)
                self.list.scrollToItem(item)
                return True
        return False

    def _update_selection(self, current: Optional[QListWidgetItem]) -> None:
        for i in range(self.list.count()):
            item = self.list.item(i)
            card = self.list.itemWidget(item)
            if card is not None:
                card.set_selected(item is current)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        self._update_selection(item)
        self.noteActivated.emit(int(item.data(Qt.UserRole)))

    def _on_context_menu(self, pos: QPoint) -> None:
        item = self.list.itemAt(pos)
        if item is None:
            return
        self.noteContextMenuRequested.emit(int(item.data(Qt.UserRole)),
                                           self.list.viewport().mapToGlobal(pos))


class NoteFlyout(QFrame):
    """浮动的文档列表（抽屉）：

    点左侧分组时从最左侧浮出，盖住分组栏、不挡正文，取代原来的“中间一栏”。
    它是编辑区的覆盖层，不占布局宽度，所以出现 / 消失都不会改变正文排版。
    """

    closed = Signal()
    SHADOW = 10                    # 自绘阴影的宽度（同时用作外边距）

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("NoteFlyout")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFrameShape(QFrame.NoFrame)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.SHADOW, self.SHADOW, self.SHADOW, self.SHADOW)
        outer.setSpacing(0)
        self.panel = QFrame(self)
        self.panel.setObjectName("NoteFlyoutPanel")
        self.panel.setAttribute(Qt.WA_StyledBackground, True)
        panel_layout = QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)
        self.note_pane = NoteListPane(self.panel)
        self.note_pane.closeRequested.connect(self.closed.emit)
        panel_layout.addWidget(self.note_pane)
        outer.addWidget(self.panel)

        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        """在面板周围画一圈很淡的阴影（比 QGraphicsDropShadowEffect 稳，不会盖住顶部栏）。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        panel = self.panel.geometry()
        panel_rect = QRectF(panel).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(Qt.NoPen)
        for index in range(self.SHADOW, 0, -1):
            alpha = 4 + int(10 * (1 - index / self.SHADOW))
            painter.setBrush(QColor(15, 23, 42, alpha))
            painter.drawRoundedRect(panel_rect.adjusted(-index, -index + 3, index, index + 3),
                                    12 + index, 12 + index)
        painter.end()


# --------------------------------------------------------------------- 对话框
class GroupNameDialog(QDialog):
    """新建 / 重命名分组：要求填写分组名称。"""

    def __init__(self, parent=None, title: str = "新建分组", initial: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        label = QLabel("文件夹名称", self)
        label.setObjectName("PaneTitle")
        layout.addWidget(label)
        self.edit = QLineEdit(initial, self)
        self.edit.setPlaceholderText("例如：生活记录 / 工作经验 / 读书笔记")
        layout.addWidget(self.edit)
        self.hint = QLabel("", self)
        self.hint.setStyleSheet(f"color: {COLORS['danger']}; font-size: 9pt;")
        layout.addWidget(self.hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        ok = buttons.button(QDialogButtonBox.Ok)
        ok.setText("确定")
        ok.setObjectName("Primary")
        ok.setCursor(Qt.PointingHandCursor)
        cancel = buttons.button(QDialogButtonBox.Cancel)
        cancel.setText("取消")
        cancel.setObjectName("Ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.edit.returnPressed.connect(self._on_accept)
        self.edit.setFocus()

    def _on_accept(self) -> None:
        if not self.edit.text().strip():
            self.hint.setText("文件夹名称不能为空。")
            return
        self.accept()

    def name(self) -> str:
        return self.edit.text().strip()


class TableSizeDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("插入表格")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        title = QLabel("插入表格", self)
        title.setObjectName("PaneTitle")
        layout.addWidget(title)
        row = QHBoxLayout()
        row.addWidget(QLabel("行数", self))
        self.rows = QSpinBox(self)
        self.rows.setRange(1, 50)
        self.rows.setValue(3)
        row.addWidget(self.rows)
        row.addSpacing(12)
        row.addWidget(QLabel("列数", self))
        self.cols = QSpinBox(self)
        self.cols.setRange(1, 20)
        self.cols.setValue(3)
        row.addWidget(self.cols)
        row.addStretch(1)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        ok = buttons.button(QDialogButtonBox.Ok)
        ok.setText("插入")
        ok.setObjectName("Primary")
        cancel = buttons.button(QDialogButtonBox.Cancel)
        cancel.setText("取消")
        cancel.setObjectName("Ghost")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ImageSizeDialog(QDialog):
    """精确设置图片尺寸：按像素、按页宽百分比、原始大小或适应页宽。"""

    def __init__(self, *, current_width: int, current_height: int,
                 original_width: int, original_height: int, page_width: int,
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("图片尺寸")
        self.setMinimumWidth(460)
        self._current_width = max(1, current_width)
        self._current_height = max(1, current_height)
        self._original_width = max(1, original_width)
        self._original_height = max(1, original_height)
        self._page_width = max(1, page_width)
        self._mode = "px"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        title = QLabel("图片尺寸", self)
        title.setObjectName("PaneTitle")
        layout.addWidget(title)
        info = QLabel(
            f"当前 {self._current_width} × {self._current_height} 像素　·　"
            f"原始 {self._original_width} × {self._original_height} 像素　·　"
            f"页宽 {self._page_width} 像素", self)
        info.setObjectName("PaneHint")
        layout.addWidget(info)

        self.group = QButtonGroup(self)
        self.px_radio = QRadioButton("指定宽度（像素）", self)
        self.px_radio.setChecked(True)
        self.px_spin = QSpinBox(self)
        self.px_spin.setRange(16, max(4000, self._page_width * 2))
        self.px_spin.setValue(self._current_width)
        self.px_spin.setSuffix(" px")
        px_row = QHBoxLayout()
        px_row.addWidget(self.px_radio)
        px_row.addWidget(self.px_spin)
        px_row.addStretch(1)
        layout.addLayout(px_row)

        self.percent_radio = QRadioButton("按页宽百分比", self)
        self.percent_spin = QSpinBox(self)
        self.percent_spin.setRange(5, 200)
        self.percent_spin.setValue(max(5, min(200, int(round(
            self._current_width * 100 / self._page_width)))))
        self.percent_spin.setSuffix(" %")
        percent_row = QHBoxLayout()
        percent_row.addWidget(self.percent_radio)
        percent_row.addWidget(self.percent_spin)
        percent_row.addStretch(1)
        layout.addLayout(percent_row)

        self.original_radio = QRadioButton(
            f"原始大小（{self._original_width} px，超出页宽时自动缩小）", self)
        layout.addWidget(self.original_radio)
        self.fit_radio = QRadioButton("适应页宽（占满正文宽度）", self)
        layout.addWidget(self.fit_radio)

        for radio in (self.px_radio, self.percent_radio, self.original_radio, self.fit_radio):
            self.group.addButton(radio)
        self.px_radio.toggled.connect(self._sync_enabled)

        ratio = QLabel("提示：也可以直接在正文里拖动图片四角的控制点缩放（保持原始比例）。", self)
        ratio.setObjectName("PaneHint")
        ratio.setWordWrap(True)
        layout.addWidget(ratio)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        ok = buttons.button(QDialogButtonBox.Ok)
        ok.setText("确定")
        ok.setObjectName("Primary")
        cancel = buttons.button(QDialogButtonBox.Cancel)
        cancel.setText("取消")
        cancel.setObjectName("Ghost")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _sync_enabled(self) -> None:
        self.px_spin.setEnabled(self.px_radio.isChecked())
        self.percent_spin.setEnabled(self.percent_radio.isChecked())

    def result_values(self) -> tuple[str, int]:
        if self.percent_radio.isChecked():
            return "percent", int(self.percent_spin.value())
        if self.original_radio.isChecked():
            return "original", 0
        if self.fit_radio.isChecked():
            return "fit", 100
        return "px", int(self.px_spin.value())


class PageWidthDialog(QDialog):
    """自定义固定页宽。"""

    PRESETS = [(720, "窄（720 px）"), (820, "A4 宽度（820 px，默认）"),
               (960, "宽（960 px）"), (1140, "超宽（1140 px）")]

    def __init__(self, current: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("页面宽度")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        title = QLabel("固定页面宽度", self)
        title.setObjectName("PaneTitle")
        layout.addWidget(title)
        hint = QLabel("页面宽度固定后，放大 / 缩小只会让字体与图片一起变大变小，排版不会跑位。", self)
        hint.setObjectName("PaneHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.group = QButtonGroup(self)
        self._preset_radios = []
        for value, label in self.PRESETS:
            radio = QRadioButton(label, self)
            radio.setProperty("width", value)
            if value == current:
                radio.setChecked(True)
            self.group.addButton(radio)
            layout.addWidget(radio)
            self._preset_radios.append(radio)

        self.custom_radio = QRadioButton("自定义", self)
        self.custom_spin = QSpinBox(self)
        self.custom_spin.setRange(320, 2400)
        self.custom_spin.setValue(max(320, min(2400, current)))
        self.custom_spin.setSuffix(" px")
        custom_row = QHBoxLayout()
        custom_row.addWidget(self.custom_radio)
        custom_row.addWidget(self.custom_spin)
        custom_row.addStretch(1)
        layout.addLayout(custom_row)
        self.group.addButton(self.custom_radio)
        self.custom_radio.toggled.connect(self.custom_spin.setEnabled)
        self.custom_spin.setEnabled(self.custom_radio.isChecked())

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        ok = buttons.button(QDialogButtonBox.Ok)
        ok.setText("应用")
        ok.setObjectName("Primary")
        cancel = buttons.button(QDialogButtonBox.Cancel)
        cancel.setText("取消")
        cancel.setObjectName("Ghost")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def value(self) -> int:
        if self.custom_radio.isChecked():
            return int(self.custom_spin.value())
        for radio in self._preset_radios:
            if radio.isChecked():
                return int(radio.property("width"))
        return 820


class ImagePreviewDialog(QDialog):
    """大图预览：深色背景，按屏幕缩放，滚轮可缩放。"""

    def __init__(self, image: QImage, title: str = "", parent=None) -> None:
        super().__init__(parent)
        self._image = image
        self._scale = 1.0
        self.setWindowTitle(title or "查看图片")
        self.setStyleSheet("QDialog { background: #1b1d22; }")
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.label = QLabel(self)
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setMinimumSize(320, 240)
        layout.addWidget(self.label)
        self._refresh()
        self.resize(self.sizeHint())

    def _fit_scale(self) -> float:
        screen = self.screen()
        available = screen.availableGeometry() if screen is not None else QRect(0, 0, 1280, 800)
        max_w = max(320, available.width() - 140)
        max_h = max(240, available.height() - 200)
        size = self._image.deviceIndependentSize()
        if size.width() <= 0 or size.height() <= 0:
            return 1.0
        return min(max_w / size.width(), max_h / size.height(), 1.0)

    def _refresh(self) -> None:
        fit = self._fit_scale() * self._scale
        size = self._image.deviceIndependentSize()
        width = max(64, int(size.width() * fit))
        height = max(64, int(size.height() * fit))
        # 按屏幕设备像素出图，否则高分屏上 QLabel 会把逻辑像素拉大，看着发虚
        dpr = self.devicePixelRatioF()
        scaled = self._image.scaled(max(1, int(round(width * dpr))),
                                    max(1, int(round(height * dpr))),
                                    Qt.KeepAspectRatio, Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(dpr)
        self.label.setPixmap(QPixmap.fromImage(scaled))

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta:
            self._scale *= 1.15 if delta > 0 else (1 / 1.15)
            self._scale = max(0.2, min(4.0, self._scale))
            self._refresh()
            event.accept()
            return
        super().wheelEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.accept()
