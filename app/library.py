"""“我的文件”总览、文件夹页与树形文件浏览。

界面刻意保持轻量：顶部只有文件标签栏和一条页面栏，左侧只留五个功能图标。
所有文件夹都可以无限嵌套；文档和文件夹都能拖到文件夹卡片或左侧目录树上移动。
"""

from __future__ import annotations

import json
from typing import Optional

from PySide6.QtCore import QMimeData, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QDrag, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .database import Database
from .theme import COLORS

ITEM_MIME = "application/x-lifenotes-item"
CARD_WIDTH = 228
NOTE_CARD_WIDTH = 304


# ------------------------------------------------------------------ 流式布局
class FlowLayout(QLayout):
    """按可用宽度自动换行的布局（文件夹 / 文档卡片）。"""

    def __init__(self, parent=None, margin: int = 0, hspacing: int = 12,
                 vspacing: int = 12) -> None:
        super().__init__(parent)
        self.setContentsMargins(margin, margin, margin, margin)
        self._hspacing = hspacing
        self._vspacing = vspacing
        self._items = []

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientations()

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x = area.x()
        y = area.y()
        line_height = 0
        for item in self._items:
            hint = item.sizeHint()
            if hint.width() <= 0:
                continue
            if x > area.x() and x + hint.width() > area.right() + 1:
                x = area.x()
                y += line_height + self._vspacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._hspacing
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


# ------------------------------------------------------------------ 可拖动卡片
def _paint_drag_pixmap(widget: QWidget) -> QPixmap:
    pixmap = widget.grab()
    if pixmap.width() > 280:
        pixmap = pixmap.scaledToWidth(280, Qt.SmoothTransformation)
    return pixmap


def _start_item_drag(widget: QWidget, kind: str, item_id) -> None:
    drag = QDrag(widget)
    mime = QMimeData()
    mime.setData(ITEM_MIME, json.dumps(
        {"kind": kind, "id": item_id}, ensure_ascii=False).encode("utf-8"))
    drag.setMimeData(mime)
    pixmap = _paint_drag_pixmap(widget)
    if not pixmap.isNull():
        drag.setPixmap(pixmap)
        drag.setHotSpot(QPoint(min(40, pixmap.width() // 2), min(28, pixmap.height() // 2)))
    drag.exec(Qt.MoveAction)


def _drag_payload(event) -> Optional[tuple[str, object]]:
    mime = event.mimeData()
    if mime is None or not mime.hasFormat(ITEM_MIME):
        return None
    try:
        payload = json.loads(bytes(mime.data(ITEM_MIME)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    kind = payload.get("kind")
    item_id = payload.get("id")
    if kind not in ("folder", "note"):
        return None
    if kind == "folder" and item_id is not None:
        try:
            item_id = int(item_id)
        except (TypeError, ValueError):
            return None
    elif kind == "note":
        try:
            item_id = int(item_id)
        except (TypeError, ValueError):
            return None
    return str(kind), item_id


class _DragCard(QFrame):
    def __init__(self, kind: str, item_id, parent=None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.item_id = item_id
        self._press_pos = None
        self._dragging = False
        self._suppress_click = False
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAcceptDrops(True)

    # 拖动只从卡片本身开始；子标签全部设为鼠标穿透，避免抢走点击。
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position().toPoint()
            self._dragging = False
            self._suppress_click = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._press_pos is None or not (event.buttons() & Qt.LeftButton):
            return
        distance = (event.position().toPoint() - self._press_pos).manhattanLength()
        if distance >= QApplication.startDragDistance():
            self._dragging = True
            self._suppress_click = True
            _start_item_drag(self, self.kind, self.item_id)
            self._press_pos = None
            self._dragging = False
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        was_drag = self._dragging or self._suppress_click
        self._press_pos = None
        if event.button() == Qt.LeftButton and not was_drag and self.rect().contains(
                event.position().toPoint()):
            self.clicked()
        self._suppress_click = False
        super().mouseReleaseEvent(event)

    def clicked(self) -> None:
        pass

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self.context_requested(self.mapToGlobal(event.pos()))
        event.accept()

    def context_requested(self, global_pos: QPoint) -> None:
        pass

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        payload = _drag_payload(event)
        if payload is not None:
            self.setProperty("dragTarget", True)
            self._repolish()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self.setProperty("dragTarget", False)
        self._repolish()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        self.setProperty("dragTarget", False)
        self._repolish()
        payload = _drag_payload(event)
        if payload is None:
            event.ignore()
            return
        self.item_dropped(payload[0], payload[1])
        event.acceptProposedAction()

    def item_dropped(self, kind: str, item_id) -> None:
        pass

    def _repolish(self) -> None:
        style = self.style()
        style.unpolish(self)
        style.polish(self)
        self.update()


class FolderCard(_DragCard):
    activated = Signal(int)
    contextRequested = Signal(int, QPoint)
    itemDropped = Signal(str, object, int)

    def __init__(self, folder: dict, parent=None) -> None:
        super().__init__("folder", int(folder["id"]), parent)
        self.folder = dict(folder)
        self.setObjectName("FolderCard")
        self.setFixedSize(CARD_WIDTH, 132)
        self.setToolTip("")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(7)
        top = QHBoxLayout()
        top.setSpacing(8)
        icon = QLabel(self)
        icon.setPixmap(theme.icon("folder", COLORS["accent"], 30).pixmap(30, 30))
        icon.setFixedSize(32, 32)
        top.addWidget(icon)
        top.addStretch(1)
        chevron = QLabel(self)
        chevron.setPixmap(theme.icon("chevron-right", COLORS["text_faint"], 16).pixmap(16, 16))
        top.addWidget(chevron)
        layout.addLayout(top)

        self.name_label = QLabel(folder.get("name") or "未命名文件夹", self)
        self.name_label.setObjectName("CardTitle")
        self.name_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.name_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.name_label)
        self.meta_label = QLabel(self._meta_text(folder), self)
        self.meta_label.setObjectName("CardMeta")
        self.meta_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.meta_label)
        layout.addStretch(1)
        self._full_name = folder.get("name") or "未命名文件夹"
        for child in self.findChildren(QLabel):
            child.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    @staticmethod
    def _meta_text(folder: dict) -> str:
        folders = int(folder.get("folder_count") or 0)
        notes = int(folder.get("note_count") or 0)
        parts = []
        if folders:
            parts.append(f"{folders} 个文件夹")
        if notes:
            parts.append(f"{notes} 篇文档")
        return " · ".join(parts) if parts else "空文件夹"

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        width = max(40, self.width() - 34)
        self.name_label.setText(
            self.name_label.fontMetrics().elidedText(self._full_name, Qt.ElideRight, width))

    def clicked(self) -> None:
        self.activated.emit(self.item_id)

    def context_requested(self, global_pos: QPoint) -> None:
        self.contextRequested.emit(self.item_id, global_pos)

    def item_dropped(self, kind: str, item_id) -> None:
        self.itemDropped.emit(kind, item_id, self.item_id)


class NoteTile(_DragCard):
    activated = Signal(int)
    contextRequested = Signal(int, QPoint)

    def __init__(self, note: dict, parent=None) -> None:
        super().__init__("note", int(note["id"]), parent)
        self.note = dict(note)
        self.setObjectName("NoteTile")
        self.setFixedSize(NOTE_CARD_WIDTH, 118)
        self._title = note.get("title") or "未命名文档"
        snippet = note.get("snippet") or note.get("content_text") or ""
        self._snippet = " ".join(str(snippet).split())
        self._path = note.get("folder_path") or "我的文件"
        self._time = note.get("updated_at") or ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 11)
        layout.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(7)
        icon = QLabel(self)
        icon.setPixmap(theme.icon("doc", COLORS["accent"], 16).pixmap(16, 16))
        icon.setFixedSize(18, 18)
        top.addWidget(icon)
        self.title_label = QLabel(self)
        self.title_label.setObjectName("CardTitle")
        self.title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top.addWidget(self.title_label, 1)
        layout.addLayout(top)
        self.snippet_label = QLabel(self)
        self.snippet_label.setObjectName("CardSnippet")
        self.snippet_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.snippet_label)
        layout.addStretch(1)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.path_label = QLabel(self)
        self.path_label.setObjectName("CardMeta")
        self.path_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bottom.addWidget(self.path_label, 1)
        self.time_label = QLabel(self._time[:16], self)
        self.time_label.setObjectName("CardMeta")
        bottom.addWidget(self.time_label, 0)
        layout.addLayout(bottom)
        for child in self.findChildren(QLabel):
            child.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._refresh_elision()

    def _refresh_elision(self) -> None:
        width = max(40, self.width() - 46)
        self.title_label.setText(
            self.title_label.fontMetrics().elidedText(self._title, Qt.ElideRight, width))
        snippet_width = max(40, self.width() - 34)
        self.snippet_label.setText(
            self.snippet_label.fontMetrics().elidedText(
                self._snippet, Qt.ElideRight, snippet_width))
        path_width = max(30, self.width() - 150)
        self.path_label.setText(
            self.path_label.fontMetrics().elidedText(self._path, Qt.ElideMiddle, path_width))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._refresh_elision()

    def clicked(self) -> None:
        self.activated.emit(self.item_id)

    def context_requested(self, global_pos: QPoint) -> None:
        self.contextRequested.emit(self.item_id, global_pos)


# ------------------------------------------------------------------ 文件夹树
class FolderTree(QTreeWidget):
    folderActivated = Signal(object)
    folderContextRequested = Signal(object, QPoint)
    itemDropped = Signal(str, object, object)

    def __init__(self, db: Database, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.setObjectName("FolderTree")
        self.setHeaderHidden(True)
        self.setIndentation(14)
        self.setAnimated(True)
        self.setExpandsOnDoubleClick(False)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragDropMode(QTreeWidget.DropOnly)
        self.setDropIndicatorShown(True)
        self.setSelectionMode(QTreeWidget.SingleSelection)
        self.itemClicked.connect(self._on_item_clicked)
        self.customContextMenuRequested.connect(self._on_context_menu)

    def refresh(self, selected_folder: Optional[int]) -> None:
        expanded = set()
        for index in range(self.topLevelItemCount()):
            root = self.topLevelItem(index)
            self._collect_expanded(root, expanded)
        self.blockSignals(True)
        self.clear()
        root_item = QTreeWidgetItem(self)
        root_item.setText(0, "我的文件")
        root_item.setIcon(0, theme.icon("home", COLORS["text_muted"], 16))
        root_item.setData(0, Qt.UserRole, None)
        root_item.setExpanded(True)
        self._add_children(root_item, None, set())
        self._restore_expanded(root_item, expanded)
        self.blockSignals(False)
        self.select_folder(selected_folder)
        self._apply_indent_icons()

    def _add_children(self, parent_item: QTreeWidgetItem, parent_id: Optional[int],
                      seen: set[int]) -> None:
        for folder in self.db.list_folders(parent_id):
            folder_id = int(folder["id"])
            if folder_id in seen:
                continue
            seen.add(folder_id)
            item = QTreeWidgetItem(parent_item)
            item.setText(0, folder.get("name") or "未命名文件夹")
            item.setIcon(0, theme.icon("folder", COLORS["text_muted"], 16))
            item.setData(0, Qt.UserRole, folder_id)
            self._add_children(item, folder_id, seen)

    def _collect_expanded(self, item: QTreeWidgetItem, bucket: set[int]) -> None:
        folder_id = item.data(0, Qt.UserRole)
        if folder_id is not None and item.isExpanded():
            bucket.add(int(folder_id))
        for index in range(item.childCount()):
            self._collect_expanded(item.child(index), bucket)

    def _restore_expanded(self, item: QTreeWidgetItem, expanded: set[int]) -> None:
        folder_id = item.data(0, Qt.UserRole)
        if folder_id is not None and int(folder_id) in expanded:
            item.setExpanded(True)
        for index in range(item.childCount()):
            self._restore_expanded(item.child(index), expanded)

    def select_folder(self, folder_id: Optional[int]) -> None:
        item = self._find_item(folder_id)
        if item is None:
            return
        parent = item.parent()
        while parent is not None:
            parent.setExpanded(True)
            parent = parent.parent()
        self.blockSignals(True)
        self.setCurrentItem(item)
        self.blockSignals(False)
        self.scrollToItem(item)

    def _find_item(self, folder_id: Optional[int]) -> Optional[QTreeWidgetItem]:
        for index in range(self.topLevelItemCount()):
            found = self._find_in(self.topLevelItem(index), folder_id)
            if found is not None:
                return found
        return None

    def _find_in(self, item: QTreeWidgetItem,
                 folder_id: Optional[int]) -> Optional[QTreeWidgetItem]:
        value = item.data(0, Qt.UserRole)
        if value == folder_id:
            return item
        for index in range(item.childCount()):
            found = self._find_in(item.child(index), folder_id)
            if found is not None:
                return found
        return None

    def _apply_indent_icons(self) -> None:
        for index in range(self.topLevelItemCount()):
            root = self.topLevelItem(index)
            root.setIcon(0, theme.icon("home", COLORS["text_muted"], 16))
            root.setData(0, Qt.UserRole, None)

    def _on_item_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        folder_id = item.data(0, Qt.UserRole)
        self.folderActivated.emit(folder_id)

    def _on_context_menu(self, pos: QPoint) -> None:
        item = self.itemAt(pos)
        folder_id = item.data(0, Qt.UserRole) if item is not None else None
        self.folderContextRequested.emit(folder_id,
                                         self.viewport().mapToGlobal(pos))

    # 目录树只作为拖放目标：把文档 / 文件夹拖到某个目录节点上即可移动。
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if _drag_payload(event) is not None:
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if _drag_payload(event) is not None:
            item = self.itemAt(event.position().toPoint())
            if item is not None:
                self.setCurrentItem(item)
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        payload = _drag_payload(event)
        if payload is None:
            super().dropEvent(event)
            return
        item = self.itemAt(event.position().toPoint())
        target = item.data(0, Qt.UserRole) if item is not None else None
        self.itemDropped.emit(payload[0], payload[1], target)
        event.acceptProposedAction()


# ------------------------------------------------------------------ 文件总览页
class LibraryPage(QWidget):
    noteActivated = Signal(int)
    newFolderRequested = Signal(object)
    newNoteRequested = Signal(object)
    batchExportRequested = Signal(object)
    folderContextRequested = Signal(object, QPoint)
    noteContextRequested = Signal(int, QPoint)
    itemDropped = Signal(str, object, object)

    def __init__(self, db: Database, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.mode = "overview"
        self.folder_id: Optional[int] = None
        self._searching = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = QFrame(self)
        self.header.setObjectName("LibraryHeader")
        self.header.setFixedHeight(56)
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(18, 6, 18, 6)
        header_layout.setSpacing(8)
        self.back_btn = QToolButton(self.header)
        self.back_btn.setObjectName("NavButton")
        self.back_btn.setIcon(theme.icon("back", COLORS["text_muted"], 18))
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.setFixedSize(30, 30)
        self.back_btn.clicked.connect(self.go_up)
        header_layout.addWidget(self.back_btn)
        self.crumb_host = QWidget(self.header)
        self.crumb_layout = QHBoxLayout(self.crumb_host)
        self.crumb_layout.setContentsMargins(0, 0, 0, 0)
        self.crumb_layout.setSpacing(2)
        header_layout.addWidget(self.crumb_host, 1)
        self.header.hide()
        self.new_note_btn = QPushButton("新建文档", self.header)
        self.new_note_btn.setObjectName("Ghost")
        self.new_note_btn.setCursor(Qt.PointingHandCursor)
        self.new_note_btn.clicked.connect(self._request_new_note)
        self.new_folder_btn = QPushButton("新建子文件夹", self.header)
        self.new_folder_btn.setObjectName("Ghost")
        self.new_folder_btn.setCursor(Qt.PointingHandCursor)
        self.new_folder_btn.clicked.connect(self._request_new_folder)
        self.batch_btn = QPushButton("批量导出", self.header)
        self.batch_btn.setObjectName("Ghost")
        self.batch_btn.setCursor(Qt.PointingHandCursor)
        self.batch_btn.clicked.connect(self._request_batch)
        for button in (self.new_note_btn, self.new_folder_btn, self.batch_btn):
            button.hide()
            header_layout.addWidget(button)
        root.addWidget(self.header)

        body = QWidget(self)
        body.setObjectName("LibraryBody")
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        self.tree_frame = QFrame(body)
        self.tree_frame.setObjectName("LibraryTree")
        self.tree_frame.setFixedWidth(222)
        tree_layout = QVBoxLayout(self.tree_frame)
        tree_layout.setContentsMargins(10, 14, 8, 10)
        tree_layout.setSpacing(6)
        self.tree = FolderTree(self.db, self.tree_frame)
        tree_layout.addWidget(self.tree, 1)
        self.tree_frame.hide()
        body_layout.addWidget(self.tree_frame)

        self.pages = QStackedWidget(body)
        self.overview_scroll, self.overview_inner = self._make_scroll_page()
        self.folder_scroll, self.folder_inner = self._make_scroll_page()
        self.pages.addWidget(self.overview_scroll)
        self.pages.addWidget(self.folder_scroll)
        body_layout.addWidget(self.pages, 1)
        root.addWidget(body, 1)

        self._build_overview()
        self._build_folder_page()

        self.tree.folderActivated.connect(self._on_tree_folder)
        self.tree.folderContextRequested.connect(self.folderContextRequested.emit)
        self.tree.itemDropped.connect(self.itemDropped.emit)

    # -------------------------------------------------------------- 页面骨架
    def _make_scroll_page(self):
        scroll = QScrollArea(self)
        scroll.setObjectName("LibraryScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget(scroll)
        inner.setObjectName("LibraryContent")
        scroll.setWidget(inner)
        return scroll, inner

    def _build_overview(self) -> None:
        layout = QVBoxLayout(self.overview_inner)
        layout.setContentsMargins(24, 18, 24, 28)
        layout.setSpacing(14)

        tools = QFrame(self.overview_inner)
        tools.setObjectName("LibraryTools")
        tool_layout = QHBoxLayout(tools)
        tool_layout.setContentsMargins(16, 12, 16, 12)
        tool_layout.setSpacing(10)
        self.search_edit = QLineEdit(tools)
        self.search_edit.setObjectName("SearchBox")
        self.search_edit.setPlaceholderText("搜索全部标题和正文…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.addAction(
            theme.icon("search", COLORS["text_faint"], 17), QLineEdit.LeadingPosition)
        self.search_edit.setMinimumWidth(200)
        self.search_edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        tool_layout.addWidget(self.search_edit, 1)
        self.tools_new_note = QPushButton("新建文档", tools)
        self.tools_new_note.setObjectName("Ghost")
        self.tools_new_note.setCursor(Qt.PointingHandCursor)
        self.tools_new_note.clicked.connect(lambda: self.newNoteRequested.emit(self.folder_id))
        tool_layout.addWidget(self.tools_new_note)
        self.tools_new_folder = QPushButton("新建大文件夹", tools)
        self.tools_new_folder.setObjectName("Ghost")
        self.tools_new_folder.setCursor(Qt.PointingHandCursor)
        self.tools_new_folder.clicked.connect(
            lambda: self.newFolderRequested.emit(self.folder_id))
        tool_layout.addWidget(self.tools_new_folder)
        self.tools_batch = QPushButton("批量导出", tools)
        self.tools_batch.setObjectName("Ghost")
        self.tools_batch.setCursor(Qt.PointingHandCursor)
        self.tools_batch.clicked.connect(
            lambda: self.batchExportRequested.emit(self.folder_id))
        tool_layout.addWidget(self.tools_batch)
        layout.addWidget(tools)

        self.folder_header = self._section_header(layout, "大文件夹", "")
        self.folder_host = self._flow_host(self.overview_inner)
        layout.addWidget(self.folder_host)
        self.docs_header = self._section_header(layout, "最近文档", "")
        self.docs_host = self._flow_host(self.overview_inner)
        layout.addWidget(self.docs_host)
        self.search_header = self._section_header(layout, "搜索结果", "")
        self.search_header.hide()
        self.search_host = self._flow_host(self.overview_inner)
        self.search_host.hide()
        layout.addStretch(1)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(220)
        self._search_timer.timeout.connect(self._run_search)
        self.search_edit.textChanged.connect(lambda _text: self._search_timer.start())
        self.search_edit.returnPressed.connect(self._run_search)

    def _build_folder_page(self) -> None:
        layout = QVBoxLayout(self.folder_inner)
        layout.setContentsMargins(24, 18, 24, 28)
        layout.setSpacing(14)
        self.subfolder_header = self._section_header(layout, "子文件夹", "")
        self.subfolder_host = self._flow_host(self.folder_inner)
        layout.addWidget(self.subfolder_host)
        self.folder_docs_header = self._section_header(layout, "文档", "")
        self.folder_docs_host = self._flow_host(self.folder_inner)
        layout.addWidget(self.folder_docs_host)
        layout.addStretch(1)

    def _section_header(self, layout: QVBoxLayout, title: str, hint: str) -> QWidget:
        host = QWidget(self.overview_inner if layout.parentWidget() is None else layout.parentWidget())
        row = QHBoxLayout(host)
        row.setContentsMargins(2, 4, 2, 0)
        row.setSpacing(8)
        label = QLabel(title, host)
        label.setObjectName("SectionTitle")
        row.addWidget(label)
        hint_label = QLabel(hint, host)
        hint_label.setObjectName("SectionHint")
        row.addWidget(hint_label)
        row.addStretch(1)
        host._hint_label = hint_label
        layout.addWidget(host)
        return host

    def _flow_host(self, parent: QWidget) -> QWidget:
        host = QWidget(parent)
        flow = FlowLayout(host, 0, 12, 12)
        host.setLayout(flow)
        host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        return host

    # -------------------------------------------------------------- 导航/刷新
    def show_overview(self) -> None:
        self.mode = "overview"
        self.folder_id = None
        self.tree_frame.hide()
        self.pages.setCurrentIndex(0)
        self.header.hide()
        for button in (self.new_note_btn, self.new_folder_btn, self.batch_btn):
            button.hide()
        self._refresh_overview()

    def show_folder(self, folder_id: Optional[int], show_tree: bool = True) -> None:
        if folder_id is None:
            self.show_overview()
            return
        folder = self.db.get_folder(int(folder_id))
        if not folder:
            self.show_overview()
            return
        folder_id = int(folder_id)
        self.mode = "folder"
        self.folder_id = folder_id
        self.header.show()
        for button in (self.new_note_btn, self.new_folder_btn, self.batch_btn):
            button.show()
        self.pages.setCurrentIndex(1)
        if show_tree:
            self.tree_frame.show()
            self.tree.refresh(folder_id)
        else:
            self.tree_frame.hide()
        self._rebuild_crumbs()
        self._refresh_folder()

    def refresh(self) -> None:
        if self.mode == "overview":
            self._refresh_overview()
            if self.tree_frame.isVisible():
                self.tree.refresh(None)
        else:
            if self.tree_frame.isVisible():
                self.tree.refresh(self.folder_id)
            self._rebuild_crumbs()
            self._refresh_folder()

    def current_folder_id(self) -> Optional[int]:
        return self.folder_id if self.mode == "folder" else None

    def focus_search(self) -> None:
        self.show_overview()
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def go_up(self) -> None:
        if self.mode != "folder":
            self.show_overview()
            return
        if self.folder_id is None:
            self.show_overview()
            return
        folder = self.db.get_folder(self.folder_id)
        parent_id = folder.get("parent_id") if folder else None
        self.show_folder(parent_id, show_tree=True)

    def _on_tree_folder(self, folder_id) -> None:
        self.show_folder(folder_id, show_tree=True)

    def _rebuild_crumbs(self) -> None:
        while self.crumb_layout.count():
            item = self.crumb_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        path = self.db.folder_path(self.folder_id)
        home_btn = QPushButton("我的文件", self.crumb_host)
        home_btn.setObjectName("BreadcrumbButton")
        home_btn.setCursor(Qt.PointingHandCursor)
        home_btn.clicked.connect(lambda: self.show_folder(None, show_tree=True))
        self.crumb_layout.addWidget(home_btn)
        for entry in path:
            sep = QLabel(self.crumb_host)
            sep.setPixmap(theme.icon("chevron-right", COLORS["text_faint"], 14).pixmap(14, 14))
            self.crumb_layout.addWidget(sep)
            button = QPushButton(entry["name"], self.crumb_host)
            button.setObjectName("BreadcrumbButton")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(
                lambda _checked=False, folder_id=int(entry["id"]):
                self.show_folder(folder_id, show_tree=True))
            self.crumb_layout.addWidget(button)
        self.crumb_layout.addStretch(1)

    # -------------------------------------------------------------- 内容填充
    def _clear_flow(self, host: QWidget) -> None:
        layout = host.layout()
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _set_hint(self, host: QWidget, text: str) -> None:
        if not text:
            return
        label = QLabel(text, host)
        label.setObjectName("SectionHint")
        layout = host.layout()
        if layout is not None:
            layout.addWidget(label)

    def _decorate_note(self, note: dict) -> dict:
        item = dict(note)
        item.setdefault("folder_path", self.db.note_folder_text(item))
        text = item.get("snippet") or item.get("content_text") or ""
        item["snippet"] = " ".join(str(text).split())[:120]
        return item

    def _folder_card_data(self, folder: dict) -> dict:
        data = dict(folder)
        folder_id = int(folder["id"])
        data["note_count"] = self.db.folder_note_count(folder_id, recursive=True)
        data["folder_count"] = len(self.db.descendant_folder_ids(folder_id))
        return data

    def _make_note_tile(self, note: dict) -> NoteTile:
        tile = NoteTile(self._decorate_note(note))
        tile.activated.connect(self.noteActivated.emit)
        tile.contextRequested.connect(self.noteContextRequested.emit)
        return tile

    def _refresh_overview(self) -> None:
        self.mode = "overview"
        self.folder_id = None
        folders = self.db.list_folders(None)
        self._clear_flow(self.folder_host)
        for folder in folders:
            card = FolderCard(self._folder_card_data(folder), self.folder_host)
            card.activated.connect(lambda folder_id: self.show_folder(folder_id, show_tree=True))
            card.contextRequested.connect(self.folderContextRequested.emit)
            card.itemDropped.connect(self.itemDropped.emit)
            self.folder_host.layout().addWidget(card)
        if not folders:
            self._set_hint(self.folder_host, "还没有大文件夹。")
        self._clear_flow(self.docs_host)
        notes = self.db.list_notes()[:24]
        for note in notes:
            tile = self._make_note_tile(note)
            self.docs_host.layout().addWidget(tile)
        if not notes:
            self._set_hint(self.docs_host, "还没有文档。")
        if self._searching:
            self._apply_search_visibility(True)
            self._run_search()
        else:
            self._apply_search_visibility(False)

    def _refresh_folder(self) -> None:
        self._clear_flow(self.subfolder_host)
        self._clear_flow(self.folder_docs_host)
        subfolders = self.db.list_folders(self.folder_id)
        for folder in subfolders:
            card = FolderCard(self._folder_card_data(folder), self.subfolder_host)
            card.activated.connect(lambda folder_id: self.show_folder(folder_id, show_tree=True))
            card.contextRequested.connect(self.folderContextRequested.emit)
            card.itemDropped.connect(self.itemDropped.emit)
            self.subfolder_host.layout().addWidget(card)
        if not subfolders:
            self._set_hint(self.subfolder_host, "没有子文件夹。")
        notes = self.db.list_notes(self.folder_id)
        for note in notes:
            tile = self._make_note_tile(note)
            self.folder_docs_host.layout().addWidget(tile)
        if not notes:
            self._set_hint(self.folder_docs_host, "这个文件夹里还没有文档。")

    def _apply_search_visibility(self, searching: bool) -> None:
        self.folder_header.setVisible(not searching)
        self.folder_host.setVisible(not searching)
        self.docs_header.setVisible(not searching)
        self.docs_host.setVisible(not searching)
        self.search_header.setVisible(searching)
        self.search_host.setVisible(searching)

    def _run_search(self) -> None:
        query = self.search_edit.text().strip()
        if not query:
            self._searching = False
            self._apply_search_visibility(False)
            return
        self._searching = True
        self._apply_search_visibility(True)
        results = self.db.search(query)
        hint = getattr(self.search_header, "_hint_label", None)
        if hint is not None:
            hint.setText(f"“{query}” · {len(results)} 篇")
        self._clear_flow(self.search_host)
        for note in results:
            tile = self._make_note_tile(note)
            self.search_host.layout().addWidget(tile)
        if not results:
            self._set_hint(self.search_host, "没有找到匹配的文档。")

    # -------------------------------------------------------------- 按钮转发
    def _request_new_note(self) -> None:
        self.newNoteRequested.emit(self.current_folder_id())

    def _request_new_folder(self) -> None:
        self.newFolderRequested.emit(self.current_folder_id())

    def _request_batch(self) -> None:
        self.batchExportRequested.emit(self.current_folder_id())
