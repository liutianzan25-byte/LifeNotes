"""生活笔记 LifeNotes —— 本地生活记录与经验笔记软件。

入口脚本：python main.py      （打包后为 LifeNotes.exe）
"""

from __future__ import annotations

import argparse
import base64
import copy
import os
import re
import sys
from datetime import datetime
from typing import Optional

from PySide6.QtCore import (
    QBuffer,
    QEvent,
    QIODevice,
    QObject,
    QPoint,
    QProcess,
    QRectF,
    QSettings,
    QSize,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import (  # noqa: E402
    QGraphicsBlurEffect,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from app import paths, theme
from app.database import (
    DuplicateNameError,
    Database,
)
from app.editor import (
    COLOR_BLACK,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_RED,
    DEFAULT_PAGE_WIDTH,
    MAX_ZOOM,
    MIN_ZOOM,
    NoteEditor,
)
from app.export_docx import export_note_to_docx, is_available as docx_available
from app.text_set import TEXT_SET_RE, plain_text as text_set_plain_text, render_card
from app.text_set_dialog import TextSetEditor
from app.theme import COLORS
from app.image_row import (
    DEFAULT_ROW_HEIGHT,
    item_at,
    new_row,
    normalize_row,
    render_row,
)
from app.widgets import (
    ALL_GROUP,
    UNGROUPED,
    GroupNameDialog,
    GroupSidebar,
    ImagePreviewDialog,
    ImageSizeDialog,
    NoteFlyout,
    PageWidthDialog,
    TableSizeDialog,
)

APP_TITLE = "生活笔记 LifeNotes"
APP_VERSION = "6.0.1"
IMAGE_RE = re.compile(r"lnimg://([A-Za-z0-9_\-]+)")
ROW_RE = re.compile(r"lnrow://([A-Za-z0-9_\-]+)")
IMAGE_FILTER = "图片文件 (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff);;所有文件 (*.*)"
NOTE_FLYOUT_WIDTH = 300          # 文档列表浮层的最大宽度
NOTE_FLYOUT_GAP = 8              # 浮层与窗口左 / 上边缘的间距
SIDEBAR_WIDTH = 210              # 分组栏固定宽度（不随窗口拖动变窄）
MIN_WINDOW_WIDTH = 920           # 显示分组栏时的最小宽度：顶部按钮全部可见
MIN_WINDOW_WIDTH_HIDDEN = 720    # 隐藏分组栏时的最小宽度（标题/logo 让位）


class _NoToolTipFilter(QObject):
    """全局吞掉 QEvent.ToolTip：用户要求不再出现黑色悬浮提示。"""

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        return event.type() == QEvent.ToolTip


class FrostedPreview(QWidget):
    """拖动窗口边框时的毛玻璃预览。

    先把纸张卡片拍成一张快照，再按新尺寸拉伸 + 模糊显示。这样缩放过程中
    页面上的文字仍然“看得见”，只是被模糊成一片柔和的影子，而不是整页变白。
    """

    def __init__(self, snapshot: QPixmap, parent=None) -> None:
        super().__init__(parent)
        self._snapshot = snapshot
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        blur = QGraphicsBlurEffect(self)
        blur.setBlurRadius(9.0)
        blur.setBlurHints(QGraphicsBlurEffect.QualityHint)
        self.setGraphicsEffect(blur)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        painter.setClipPath(path)
        painter.drawPixmap(self.rect(), self._snapshot)
        painter.fillPath(path, QColor(255, 255, 255, 20))
        painter.setClipping(False)
        painter.setPen(QColor(COLORS["border"]))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        painter.end()


class FindBar(QWidget):
    """文档内查找条。"""

    def __init__(self, editor: NoteEditor, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(6)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("在本文中查找…")
        self.edit.setClearButtonEnabled(True)
        self.edit.addAction(theme.icon("search", COLORS["text_faint"], 16), QLineEdit.LeadingPosition)
        layout.addWidget(self.edit, 1)
        self.prev_btn = QPushButton(self)
        self.prev_btn.setObjectName("Ghost")
        self.prev_btn.setIcon(theme.icon("up", COLORS["text_muted"], 16))
        self.next_btn = QPushButton(self)
        self.next_btn.setObjectName("Ghost")
        self.next_btn.setIcon(theme.icon("down", COLORS["text_muted"], 16))
        self.close_btn = QPushButton(self)
        self.close_btn.setObjectName("Ghost")
        self.close_btn.setIcon(theme.icon("close", COLORS["text_muted"], 16))
        for button in (self.prev_btn, self.next_btn, self.close_btn):
            button.setCursor(Qt.PointingHandCursor)
            layout.addWidget(button)
        self.editor = editor
        self.edit.returnPressed.connect(lambda: self.find(False))
        self.next_btn.clicked.connect(lambda: self.find(False))
        self.prev_btn.clicked.connect(lambda: self.find(True))
        self.close_btn.clicked.connect(self.hide)

    def find(self, backward: bool) -> None:
        text = self.edit.text()
        if not text:
            return
        if not self.editor.find_text(text, backward):
            self.edit.setStyleSheet(f"border: 1px solid {COLORS['danger']};")
            return
        self.edit.setStyleSheet("")

    def activate(self) -> None:
        self.show()
        self.edit.setFocus()
        self.edit.selectAll()


class MainWindow(QMainWindow):
    def __init__(self, data_dir: str) -> None:
        super().__init__()
        self.data_dir = data_dir
        self.db = Database(paths.db_path(data_dir))
        self._no_tooltip_filter = _NoToolTipFilter(self)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self._no_tooltip_filter)
        self.current_note_id: Optional[int] = None
        self.current_group_key = ALL_GROUP
        self._loading = False
        self._dirty = False
        self.settings = QSettings(paths.settings_file(), QSettings.IniFormat)
        self._flyout_mode = "group"
        self._flyout_filter_installed = False

        self.db.bootstrap_welcome()

        self._build_ui()
        self._build_actions()
        self._build_menus()

        self.reload_groups()
        self.reload_notes()
        self._restore_view_settings()
        self._restore_geometry()
        self._open_initial_note()
        self.update_status()

    def _restore_view_settings(self) -> None:
        """恢复上次的缩放比例、页宽与分组栏显隐。"""
        try:
            zoom = float(self.settings.value("zoom", 1.0))
        except (TypeError, ValueError):
            zoom = 1.0
        try:
            page_width = int(self.settings.value("page_width", DEFAULT_PAGE_WIDTH))
        except (TypeError, ValueError):
            page_width = DEFAULT_PAGE_WIDTH
        fit_value = self.settings.value("fit_width", True)
        fit = str(fit_value).lower() not in ("false", "0", "no", "")
        show_groups = str(self.settings.value("show_groups", True)).lower() not in (
            "false", "0", "no", "")
        self.editor.set_fit_to_window(fit)
        self.act_fit_width.setChecked(fit)
        self.editor.set_page_width(page_width, reflow=False)
        self.editor.set_zoom(max(MIN_ZOOM, min(MAX_ZOOM, zoom)), reflow=False)
        self.set_sidebar_visible(show_groups)
        self.update_zoom_status()
        self._update_page_width()

    # ------------------------------------------------------------ 界面搭建
    def _build_ui(self) -> None:
        self.setWindowTitle(APP_TITLE)
        self.setStyleSheet(theme.stylesheet())
        icon_path = paths.resource_path(os.path.join("assets", "app.ico"))
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- 顶部栏
        header = QWidget(central)
        header.setObjectName("Header")
        header.setFixedHeight(60)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 0, 18, 0)
        header_layout.setSpacing(12)

        # 折叠 / 展开分组栏（专注模式）
        from PySide6.QtWidgets import QToolButton

        self.pane_toggle_btn = QToolButton(header)
        self.pane_toggle_btn.setIcon(theme.icon("panes", COLORS["text_muted"], 18))
        self.pane_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.pane_toggle_btn.clicked.connect(lambda: self.toggle_focus_mode())
        header_layout.addWidget(self.pane_toggle_btn)
        header_layout.addSpacing(-6)

        logo = QLabel(header)
        logo.setPixmap(theme.icon("doc", COLORS["accent"], 22).pixmap(22, 22))
        header_layout.addWidget(logo)
        title = QLabel("生活笔记", header)
        title.setObjectName("AppTitle")
        header_layout.addWidget(title)
        header_layout.addSpacing(18)
        self.title_label = title
        self.logo_label = logo

        self.search_edit = QLineEdit(header)
        self.search_edit.setObjectName("SearchBox")
        self.search_edit.setPlaceholderText("搜索标题 / 正文…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(420)
        self.search_edit.addAction(
            theme.icon("search", COLORS["text_faint"], 17), QLineEdit.LeadingPosition
        )
        self.search_edit.setMinimumWidth(150)
        header_layout.addWidget(self.search_edit)
        header_layout.addStretch(1)

        self.export_btn = QPushButton("导出 Word", header)
        self.export_btn.setObjectName("Ghost")
        self.export_btn.setIcon(theme.icon("word", COLORS["text_muted"], 16))
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.clicked.connect(lambda: self.export_current_docx())
        header_layout.addWidget(self.export_btn)

        self.new_note_btn = QPushButton("＋ 新建文档", header)
        self.new_note_btn.setObjectName("Primary")
        self.new_note_btn.setCursor(Qt.PointingHandCursor)
        self.new_note_btn.clicked.connect(lambda: self.new_note())
        header_layout.addWidget(self.new_note_btn)
        root.addWidget(header)

        # ---------------- 两栏主体：分组栏 + 编辑区（文档列表改为按需浮层）
        splitter = QSplitter(Qt.Horizontal, central)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(1)
        self.splitter = splitter

        self.sidebar = GroupSidebar(splitter)
        # 分组栏固定宽度：拖动窗口时不再被 QSplitter 挤窄，布局更稳定
        self.sidebar.setFixedWidth(SIDEBAR_WIDTH)
        splitter.addWidget(self.sidebar)

        editor_pane = QWidget(splitter)
        editor_pane.setObjectName("EditorPane")
        editor_layout = QVBoxLayout(editor_pane)
        editor_layout.setContentsMargins(14, 12, 14, 12)
        editor_layout.setSpacing(10)

        self.toolbar = QToolBar(editor_pane)
        self.toolbar.setObjectName("EditorToolbar")
        self.toolbar.setMovable(False)
        self.toolbar.setIconSize(QSize(18, 18))
        self.toolbar.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.toolbar.setStyleSheet(
            "QToolBar { background: transparent; border: none; spacing: 2px; }"
        )
        self.toolbar.setFixedHeight(38)
        editor_layout.addWidget(self.toolbar)

        self.page_card = QFrame(editor_pane)
        self.page_card.setObjectName("PageCard")
        page_layout = QVBoxLayout(self.page_card)
        page_layout.setContentsMargins(24, 18, 24, 16)
        page_layout.setSpacing(8)

        self.title_edit = QLineEdit(self.page_card)
        self.title_edit.setObjectName("TitleEdit")
        self.title_edit.setPlaceholderText("文档标题")
        page_layout.addWidget(self.title_edit)

        separator = QFrame(self.page_card)
        separator.setFrameShape(QFrame.HLine)
        separator.setStyleSheet(f"background: {COLORS['border']}; max-height: 1px; border: none;")
        page_layout.addWidget(separator)

        self.editor = NoteEditor(self.db, self.page_card)
        self.find_bar = FindBar(self.editor, self.page_card)
        self.find_bar.hide()
        page_layout.addWidget(self.find_bar)
        page_layout.addWidget(self.editor, 1)

        # 纸张卡片居中显示，宽度随页宽/缩放变化；专注模式下铺满
        page_row = QHBoxLayout()
        page_row.setContentsMargins(0, 0, 0, 0)
        page_row.setSpacing(0)
        page_row.addStretch(1)
        page_row.addWidget(self.page_card, 0)
        page_row.addStretch(1)
        editor_layout.addLayout(page_row, 1)
        self._page_row = page_row
        self.editor_pane = editor_pane
        self.editor_pane.installEventFilter(self)

        self.placeholder = QWidget(editor_pane)
        self.placeholder.setObjectName("Placeholder")
        placeholder_layout = QVBoxLayout(self.placeholder)
        placeholder_layout.setAlignment(Qt.AlignCenter)
        empty_icon = QLabel(self.placeholder)
        empty_icon.setPixmap(theme.icon("doc", COLORS["border_strong"], 56).pixmap(56, 56))
        empty_icon.setAlignment(Qt.AlignCenter)
        placeholder_layout.addWidget(empty_icon)
        empty_text = QLabel("点击左侧分组选择文档，或点击右上角“新建文档”", self.placeholder)
        empty_text.setObjectName("Empty")
        empty_text.setAlignment(Qt.AlignCenter)
        placeholder_layout.addWidget(empty_text)
        editor_layout.addWidget(self.placeholder, 1)
        self.placeholder.hide()

        splitter.addWidget(editor_pane)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([210, 1000])
        splitter.splitterMoved.connect(lambda _pos, _index: self._on_splitter_moved())
        root.addWidget(splitter, 1)
        self.setCentralWidget(central)
        self._central = central

        # 文档列表浮层：不占布局宽度，点分组时像抽屉一样盖住分组栏
        self.note_flyout = NoteFlyout(central)
        self.note_pane = self.note_flyout.note_pane
        self.note_flyout.closed.connect(self.hide_note_list)
        self.note_flyout.hide()

        # ---------------- 状态栏
        bar = self.statusBar()
        self.status_msg = QLabel("就绪", self)
        self.status_saved = QLabel("", self)
        self.status_saved.setStyleSheet(f"color: {COLORS['text_muted']}; padding-left: 12px;")
        self.status_zoom = QLabel("", self)
        self.status_zoom.setStyleSheet(f"color: {COLORS['text_muted']}; padding-left: 12px;")
        self.status_path = QLabel(self._elided_path(), self)
        self.status_path.setStyleSheet(f"color: {COLORS['text_faint']}; padding-left: 12px;")
        self.status_open_btn = QPushButton("打开数据目录", self)
        self.status_open_btn.setObjectName("Ghost")
        self.status_open_btn.setCursor(Qt.PointingHandCursor)
        bar.addWidget(self.status_msg, 1)
        bar.addPermanentWidget(self.status_saved)
        bar.addPermanentWidget(self.status_zoom)
        bar.addPermanentWidget(self.status_path)
        bar.addPermanentWidget(self.status_open_btn)

        # ---------------- 信号
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(220)
        self._search_timer.timeout.connect(self.run_search)
        self.search_edit.textChanged.connect(lambda _t: self._search_timer.start())
        self.search_edit.returnPressed.connect(self.run_search)

        self.sidebar.groupSelected.connect(self._on_group_selected)
        self.sidebar.groupClicked.connect(self._on_group_clicked)
        self.sidebar.addGroupRequested.connect(lambda: self.new_group())
        self.sidebar.list.customContextMenuRequested.connect(self._on_group_context_menu)

        self.note_pane.noteActivated.connect(self.open_note)
        self.note_pane.noteContextMenuRequested.connect(self._on_note_context_menu)
        self.note_pane.clearSearchRequested.connect(self.clear_search)
        self.note_pane.newNoteRequested.connect(lambda: self.new_note())

        self.title_edit.textEdited.connect(self._on_meta_changed)
        self.status_open_btn.clicked.connect(lambda: self.open_data_dir())

        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.cursorPositionChanged.connect(self._sync_format_actions)
        self.editor.currentCharFormatChanged.connect(lambda _f: self._sync_format_actions())
        self.editor.insertTableRequested.connect(lambda: self.insert_table())
        self.editor.insertImageRowRequested.connect(lambda: self.insert_image_row())
        self.editor.insertCellImageRequested.connect(lambda: self.insert_cell_image())
        self.editor.imageRowActivated.connect(lambda row_id: self.edit_image_row(row_id))
        self.editor.imageRowPreviewRequested.connect(
            lambda row_id, lx, ly: self.on_row_double_click(row_id, lx, ly))
        self.editor.imageRowEdited.connect(self._on_inline_row_edited)
        self.editor.imageRowEditFinished.connect(self._on_inline_row_finished)
        self.editor.rowEditingChanged.connect(self._on_row_editing_changed)
        self.editor.textSetActivated.connect(
            lambda set_id: QTimer.singleShot(0, lambda: self.edit_text_set(set_id)))
        self.editor.insertTextSetRequested.connect(lambda: self.insert_text_set())
        self.editor.imageSizeRequested.connect(lambda: self.adjust_image_size())
        self.editor.zoomRequested.connect(lambda z: self.apply_zoom(z))
        self.editor.zoomChanged.connect(self._on_zoom_changed)
        self.editor.pageWidthChanged.connect(self._on_page_width_changed)
        self.editor.layoutWidthChanged.connect(lambda _w: self._on_layout_changed())
        self.editor.imageSelectionChanged.connect(self._on_image_selection_changed)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(1200)
        self._autosave_timer.timeout.connect(self.save_current)

        self._syncing_zoom = False
        self._scale_overlay = None
        self._scale_timer = None
        self._pending_zoom = None

    # ------------------------------------------------------------ 动作/菜单
    def _icon_action(self, icon_name: str, text: str, slot, shortcut: str = "",
                     checkable: bool = False, tooltip: str = "") -> QAction:
        action = QAction(theme.icon(icon_name, COLORS["text"], 18), text, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.setCheckable(checkable)
        action.triggered.connect(slot)
        return action

    def _build_actions(self) -> None:
        self.act_new_note = self._icon_action("doc", "新建文档", lambda: self.new_note(), "Ctrl+N")
        self.act_new_group = self._icon_action("folder", "新建分组…", lambda: self.new_group(),
                                               "Ctrl+Shift+N")
        self.act_save = self._icon_action("save", "保存", lambda: self.save_current(manual=True),
                                          "Ctrl+S")
        self.act_quit = QAction("退出", self)
        self.act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        self.act_quit.triggered.connect(lambda: self.close())

        self.act_bold = self._icon_action("bold", "粗体", lambda: self._toggle_bold(True),
                                          checkable=True, tooltip="粗体")
        self.act_underline = self._icon_action("underline", "下划线",
                                               lambda: self._toggle_underline(True),
                                               checkable=True, tooltip="下划线")
        self.act_clear_format = self._icon_action("clear-format", "清除格式",
                                                  lambda: self.editor.clear_format())

        self.color_actions = []
        for label, color in (("黑色", COLOR_BLACK), ("红色", COLOR_RED),
                             ("蓝色", COLOR_BLUE), ("绿色", COLOR_GREEN)):
            action = QAction(theme.color_icon(color, 18), f"{label}文字", self)
            action.triggered.connect(lambda _checked=False, c=color: self._apply_color(c))
            self.color_actions.append(action)

        self.act_insert_table = self._icon_action("table", "插入表格…",
                                                  lambda: self.insert_table(), "Ctrl+T",
                                                  tooltip="插入表格 (Ctrl+T)")
        self.act_insert_image_row = self._icon_action(
            "image-row", "插入图片行…", lambda: self.insert_image_row(), "Ctrl+Shift+I",
            tooltip="插入图片行：整页宽画布，可摆放图片、拖四角/四边拉伸并为图片添加说明（Ctrl+Shift+I）")
        self.act_insert_text_set = self._icon_action(
            "text-set", "插入文字集…", lambda: self.insert_text_set(), "Ctrl+Shift+K",
            tooltip="插入文字集：把不想显示在正文里的文字折叠成一张卡片（Ctrl+Shift+K）")
        self.act_insert_cell_image = self._icon_action(
            "image", "在单元格插入图片…", lambda: self.insert_cell_image(),
            tooltip="在表格单元格里插入图片（按单元格宽度自适应）")
        self.act_image_size = self._icon_action("resize", "图片尺寸…",
                                                lambda: self.adjust_image_size(),
                                                tooltip="设置选中图片的尺寸")
        self.act_zoom_in = self._icon_action("zoom-in", "放大", lambda: self.zoom_by(1.1),
                                             tooltip="放大（Ctrl+滚轮 / Ctrl+=）")
        self.act_zoom_in.setShortcuts([QKeySequence("Ctrl+="), QKeySequence("Ctrl++")])
        self.act_zoom_out = self._icon_action("zoom-out", "缩小", lambda: self.zoom_by(1 / 1.1),
                                              "Ctrl+-", tooltip="缩小（Ctrl+滚轮 / Ctrl+-）")
        self.act_zoom_reset = self._icon_action("page-width", "实际大小（100%）",
                                                lambda: self.zoom_reset(), "Ctrl+0",
                                                tooltip="恢复 100% 显示")
        self.act_page_width = self._icon_action("page-width", "页面宽度…",
                                                lambda: self.choose_page_width(),
                                                tooltip="设置页面宽度（窗口更窄时会自动缩小）")
        self.act_focus_mode = QAction("专注模式（隐藏分组栏）", self)
        self.act_focus_mode.setCheckable(True)
        self.act_focus_mode.setShortcut(QKeySequence("Ctrl+Shift+H"))
        self.act_focus_mode.triggered.connect(lambda checked: self.set_focus_mode(checked))
        self.act_show_groups = QAction("显示分组栏", self)
        self.act_show_groups.setCheckable(True)
        self.act_show_groups.setChecked(True)
        self.act_show_groups.triggered.connect(
            lambda checked: self.set_sidebar_visible(checked))
        self.act_fit_width = QAction("页面宽度自动适应窗口", self)
        self.act_fit_width.setCheckable(True)
        self.act_fit_width.setChecked(True)
        self.act_fit_width.triggered.connect(lambda checked: self.set_fit_width(checked))
        self.act_bullets = self._icon_action("bullets", "项目符号",
                                             lambda: self.editor.insert_bullet_list())
        self.act_undo = self._icon_action("undo", "撤销", lambda: self.editor.undo())
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_redo = self._icon_action("redo", "重做", lambda: self.editor.redo())
        self.act_redo.setShortcut(QKeySequence.StandardKey.Redo)
        self.act_find = self._icon_action("search", "查找…",
                                          lambda: self.find_bar.activate())

        self.act_cut = QAction("剪切", self)
        self.act_cut.setShortcut(QKeySequence.StandardKey.Cut)
        self.act_cut.triggered.connect(lambda: self.editor.cut())
        self.act_copy = QAction("复制", self)
        self.act_copy.setShortcut(QKeySequence.StandardKey.Copy)
        self.act_copy.triggered.connect(lambda: self.editor.copy())
        self.act_paste = QAction("粘贴", self)
        self.act_paste.setShortcut(QKeySequence.StandardKey.Paste)
        self.act_paste.triggered.connect(lambda: self.editor.paste())
        self.act_select_all = QAction("全选", self)
        self.act_select_all.setShortcut(QKeySequence.StandardKey.SelectAll)
        self.act_select_all.triggered.connect(lambda: self.editor.selectAll())

        self.act_export_docx = self._icon_action("word", "导出为 Word（.docx）…",
                                                 lambda: self.export_current_docx())
        self.act_export_note = self._icon_action("file-html", "导出为 HTML…",
                                                 lambda: self.export_current_note())

        self.act_open_dir = QAction("打开数据目录", self)
        self.act_open_dir.triggered.connect(lambda: self.open_data_dir())
        self.act_change_dir = QAction("更改数据目录…", self)
        self.act_change_dir.triggered.connect(lambda: self.change_data_dir())
        self.act_export_json = QAction("导出全部数据（JSON）…", self)
        self.act_export_json.triggered.connect(lambda: self.export_json())
        self.act_import_json = QAction("导入数据（JSON）…", self)
        self.act_import_json.triggered.connect(lambda: self.import_json())
        self.act_backup_zip = QAction("备份数据（ZIP）…", self)
        self.act_backup_zip.triggered.connect(lambda: self.backup_zip())
        self.act_gc = QAction("清理未使用的数据", self)
        self.act_gc.triggered.connect(lambda: self.cleanup_images())
        self.act_stats = QAction("数据统计", self)
        self.act_stats.triggered.connect(lambda: self.show_stats())
        self.act_help = QAction("使用说明", self)
        self.act_help.triggered.connect(lambda: self.show_help())
        self.act_migrate_help = QAction("数据迁移说明", self)
        self.act_migrate_help.triggered.connect(lambda: self.show_migration_help())
        self.act_about = QAction("关于", self)
        self.act_about.triggered.connect(lambda: self.show_about())

        for action in (self.act_bold, self.act_underline, self.act_insert_table,
                       self.act_insert_image_row, self.act_insert_cell_image,
                       self.act_bullets, self.act_undo, self.act_redo,
                       self.act_save, self.act_find, self.act_export_docx):
            self.addAction(action)

        self.toolbar.addAction(self.act_bold)
        self.toolbar.addAction(self.act_underline)
        self.toolbar.addSeparator()
        for action in self.color_actions:
            self.toolbar.addAction(action)
        self.toolbar.addAction(self.act_clear_format)
        self.toolbar.addSeparator()
        self.toolbar.addAction(self.act_bullets)
        self.toolbar.addAction(self.act_insert_table)
        self.toolbar.addAction(self.act_insert_image_row)
        self.toolbar.addSeparator()
        self.toolbar.addAction(self.act_undo)
        self.toolbar.addAction(self.act_redo)
        self.toolbar.addSeparator()
        self.toolbar.addAction(self.act_find)

    def _build_menus(self) -> None:
        menu = self.menuBar()

        file_menu = menu.addMenu("文件(&F)")
        file_menu.addAction(self.act_new_note)
        file_menu.addAction(self.act_new_group)
        file_menu.addSeparator()
        file_menu.addAction(self.act_save)
        file_menu.addAction(self.act_export_docx)
        file_menu.addAction(self.act_export_note)
        file_menu.addSeparator()
        file_menu.addAction(self.act_open_dir)
        file_menu.addSeparator()
        file_menu.addAction(self.act_quit)

        edit_menu = menu.addMenu("编辑(&E)")
        edit_menu.addAction(self.act_undo)
        edit_menu.addAction(self.act_redo)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_cut)
        edit_menu.addAction(self.act_copy)
        edit_menu.addAction(self.act_paste)
        edit_menu.addAction(self.act_select_all)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_find)

        format_menu = menu.addMenu("格式(&O)")
        format_menu.addAction(self.act_bold)
        format_menu.addAction(self.act_underline)
        color_menu = format_menu.addMenu("文字颜色")
        for action in self.color_actions:
            color_menu.addAction(action)
        format_menu.addSeparator()
        format_menu.addAction(self.act_bullets)
        format_menu.addAction(self.act_clear_format)

        insert_menu = menu.addMenu("插入(&I)")
        insert_menu.addAction(self.act_insert_image_row)
        insert_menu.addAction(self.act_insert_text_set)
        insert_menu.addAction(self.act_insert_table)
        insert_menu.addAction(self.act_insert_cell_image)
        insert_menu.addSeparator()
        insert_menu.addAction(self.act_image_size)
        insert_menu.addSeparator()
        table_menu = insert_menu.addMenu("表格操作")
        table_menu.addAction(self._make_action("上方插入行", lambda: self.editor.table_insert_row(False)))
        table_menu.addAction(self._make_action("下方插入行", lambda: self.editor.table_insert_row(True)))
        table_menu.addAction(self._make_action("左侧插入列", lambda: self.editor.table_insert_column(False)))
        table_menu.addAction(self._make_action("右侧插入列", lambda: self.editor.table_insert_column(True)))
        table_menu.addSeparator()
        table_menu.addAction(self._make_action("删除当前行", lambda: self.editor.table_delete_row()))
        table_menu.addAction(self._make_action("删除当前列", lambda: self.editor.table_delete_column()))
        table_menu.addAction(self._make_action("删除整个表格", lambda: self.editor.table_delete()))

        view_menu = menu.addMenu("视图(&V)")
        view_menu.addAction(self.act_zoom_in)
        view_menu.addAction(self.act_zoom_out)
        view_menu.addAction(self.act_zoom_reset)
        view_menu.addSeparator()
        width_menu = view_menu.addMenu(theme.icon("page-width", COLORS["text_muted"], 18), "页面宽度")
        for preset in (720, 820, 960, 1140):
            label = {720: "窄（720 px）", 820: "A4 宽度（820 px，默认）",
                     960: "宽（960 px）", 1140: "超宽（1140 px）"}[preset]
            width_menu.addAction(self._make_action(
                label, lambda value=preset: self.set_page_width(value)))
        width_menu.addSeparator()
        width_menu.addAction(self.act_page_width)
        view_menu.addSeparator()
        view_menu.addAction(self.act_fit_width)
        view_menu.addSeparator()
        view_menu.addAction(self.act_show_groups)
        view_menu.addAction(self.act_focus_mode)
        view_menu.addSeparator()
        view_menu.addAction(self._make_action("在浏览器中预览当前文档", lambda: self.preview_current_note()))

        data_menu = menu.addMenu("数据(&D)")
        data_menu.addAction(self.act_open_dir)
        data_menu.addAction(self.act_change_dir)
        data_menu.addSeparator()
        data_menu.addAction(self.act_backup_zip)
        data_menu.addAction(self.act_export_json)
        data_menu.addAction(self.act_import_json)
        data_menu.addSeparator()
        data_menu.addAction(self.act_gc)
        data_menu.addAction(self.act_stats)

        help_menu = menu.addMenu("帮助(&H)")
        help_menu.addAction(self.act_help)
        help_menu.addAction(self.act_migrate_help)
        help_menu.addSeparator()
        help_menu.addAction(self.act_about)

    def _make_action(self, text: str, slot) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(lambda _checked=False: slot())
        return action

    # ------------------------------------------------------------ 分组/文档
    def reload_groups(self) -> None:
        groups = self.db.list_groups()
        self.sidebar.set_groups(groups, self.db.count_notes(), self.db.count_ungrouped())
        self.sidebar.select_key(self.current_group_key)

    def reload_notes(self) -> None:
        query = self.search_edit.text().strip()
        if query:
            self.run_search()
            return
        key = self.current_group_key
        if key == ALL_GROUP or key is None:
            notes = self.db.list_notes()
            title = "全部文档"
        elif key == UNGROUPED:
            notes = self.db.list_notes(ungrouped=True)
            title = "未分组"
        else:
            notes = self.db.list_notes(group_id=int(key))
            title = self.sidebar.current_name()
        self.note_pane.set_notes([self._decorate(note) for note in notes], title)

    def _decorate(self, note: dict) -> dict:
        text = (note.get("content_text") or "").strip()
        text = re.sub(r"\s+", " ", text)
        note = dict(note)
        note["snippet"] = text[:120]
        note["meta"] = note.get("updated_at") or ""
        return note

    def _on_group_selected(self, key) -> None:
        self.current_group_key = key
        if self.search_edit.text().strip():
            self.search_edit.clear()
        self.reload_notes()
        self.status_msg.setText(f"当前分组：{self.sidebar.current_name()}")

    def _on_group_clicked(self, key) -> None:
        """点任意分组（含当前分组）→ 从最左侧浮出该分组的文档列表（盖住分组栏）。"""
        self.current_group_key = key
        if self.search_edit.text().strip():
            self._search_timer.stop()
            self.search_edit.blockSignals(True)
            self.search_edit.clear()
            self.search_edit.blockSignals(False)
            self.reload_notes()
        self.show_note_list("group")

    # ------------------------------------------------------------ 文档列表浮层
    def show_note_list(self, mode: str = "group") -> None:
        self._flyout_mode = mode
        self._position_note_flyout()
        self.note_flyout.show()
        self.note_flyout.raise_()
        if not self._flyout_filter_installed:
            app = QApplication.instance()
            if app is not None:
                app.installEventFilter(self)
                self._flyout_filter_installed = True

    def hide_note_list(self) -> None:
        if self._flyout_filter_installed:
            app = QApplication.instance()
            if app is not None:
                app.removeEventFilter(self)
            self._flyout_filter_installed = False
        self.note_flyout.hide()

    def _position_note_flyout(self) -> None:
        """浮层是「分组栏 → 文档列表」的抽屉：从最左侧浮出，盖住分组栏，不挡正文。"""
        area = self.splitter.geometry()
        panel_left = area.x() + NOTE_FLYOUT_GAP
        available = area.x() + area.width() - panel_left - NOTE_FLYOUT_GAP
        panel_width = max(200, min(NOTE_FLYOUT_WIDTH, available))
        panel_top = area.y() + NOTE_FLYOUT_GAP
        panel_height = max(200, area.height() - NOTE_FLYOUT_GAP * 2)
        shadow = self.note_flyout.SHADOW
        self.note_flyout.setGeometry(
            panel_left - shadow,
            panel_top - shadow,
            panel_width + shadow * 2,
            panel_height + shadow * 2,
        )

    def _on_splitter_moved(self) -> None:
        self._update_page_width()
        if self.note_flyout.isVisible():
            self._position_note_flyout()

    @staticmethod
    def _is_inside(widget, container) -> bool:
        while widget is not None:
            if widget is container:
                return True
            widget = widget.parentWidget()
        return False

    def _on_group_context_menu(self, pos) -> None:
        item = self.sidebar.list.itemAt(pos)
        menu = QMenu(self)
        if item is not None:
            key = item.data(Qt.UserRole)
            if key not in (ALL_GROUP, UNGROUPED):
                menu.addAction(self._make_action("在此分组新建文档", lambda: self.new_note(int(key))))
                menu.addAction(self._make_action("重命名分组…", lambda: self.rename_group(int(key))))
                menu.addAction(self._make_action("删除分组", lambda: self.delete_group(int(key))))
                menu.addSeparator()
        menu.addAction(self._make_action("新建分组…", lambda: self.new_group()))
        menu.exec(self.sidebar.list.viewport().mapToGlobal(pos))

    def _on_note_context_menu(self, note_id: int, global_pos) -> None:
        note = self.db.get_note(note_id)
        if not note:
            return
        menu = QMenu(self)
        menu.addAction(self._make_action("打开", lambda: self.open_note(note_id)))
        menu.addAction(self._make_action("重命名…", lambda: self.rename_note(note_id)))
        move_menu = menu.addMenu("移动到分组")
        move_menu.addAction(self._make_action("未分组", lambda: self.move_note(note_id, None)))
        for group in self.db.list_groups():
            move_menu.addAction(
                self._make_action(group["name"], lambda gid=group["id"]: self.move_note(note_id, gid))
            )
        menu.addSeparator()
        menu.addAction(self._icon_action(
            "word", "导出为 Word（.docx）…", lambda: self.export_note_docx(note_id)))
        menu.addAction(self._icon_action(
            "file-html", "导出为 HTML…", lambda: self.export_note_html(note_id)))
        menu.addSeparator()
        menu.addAction(self._icon_action("trash", "删除文档", lambda: self.delete_note(note_id)))
        menu.exec(global_pos)

    def _open_initial_note(self) -> None:
        last = self.settings.value("last_note_id")
        note_id: Optional[int] = None
        if last is not None:
            try:
                candidate = int(last)
                if self.db.get_note(candidate):
                    note_id = candidate
            except (TypeError, ValueError):
                note_id = None
        if note_id is None:
            notes = self.db.list_notes()
            note_id = notes[0]["id"] if notes else None
        if note_id is None:
            note_id = self.db.create_note(None, title="我的第一篇笔记")
            self.reload_groups()
            self.reload_notes()
        self.open_note(note_id, force=True)

    def open_note(self, note_id: int, force: bool = False) -> None:
        if note_id == self.current_note_id and not force:
            return
        if self.editor.active_row_id() is not None:
            self.editor.finish_row_edit()
        self.save_current()
        note = self.db.get_note(note_id)
        if note is None:
            return
        self._loading = True
        try:
            self.current_note_id = note_id
            self.title_edit.setText(note["title"])
            self.editor.load_note(note_id, note["content_html"])
            self._dirty = False
        finally:
            self._loading = False
        self._sync_format_actions()
        self.settings.setValue("last_note_id", note_id)
        self.note_pane.select_note(note_id)
        self.setWindowTitle(f"{APP_TITLE} — {note['title']}")
        self._show_editor(True)
        self.update_status()
        self.status_saved.setText("已打开")

    def _show_editor(self, visible: bool) -> None:
        self.page_card.setVisible(visible)
        self.placeholder.setVisible(not visible)
        self.toolbar.setVisible(visible)

    def save_current(self, manual: bool = False) -> None:
        if self._loading or self.current_note_id is None:
            return
        note_id = self.current_note_id
        # 页内编辑图片行时，说明 / 位置可能还在 160ms 的防抖里；保存前先落库
        self.editor.flush_row_edit_changes()
        title = self.title_edit.text().strip() or "未命名文档"
        html = self.editor.to_canonical_html()
        text = self.editor.toPlainText()
        self.db.update_note(note_id, title, html, text)
        self._dirty = False
        self.setWindowTitle(f"{APP_TITLE} — {title}")
        stamp = datetime.now().strftime("%H:%M:%S")
        self.status_saved.setText(f"已保存 {stamp}")
        if manual:
            self.status_msg.setText(f"已保存：{title}")
        note = self.db.get_note(note_id)
        if note is not None:
            self.note_pane.update_note(note_id, self._decorate(note))
        self.update_status()

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        self._dirty = True
        self.status_saved.setText("编辑中…")
        self._autosave_timer.start()

    def _on_meta_changed(self, _text: str) -> None:
        if self._loading:
            return
        self._dirty = True
        self.status_saved.setText("编辑中…")
        self._autosave_timer.start()

    def new_note(self, group_id: Optional[int] = None) -> None:
        if self.editor.active_row_id() is not None:
            self.editor.finish_row_edit()
        self.save_current()
        if group_id is None:
            key = self.current_group_key
            if key not in (ALL_GROUP, UNGROUPED, None):
                group_id = int(key)
            elif self.current_note_id is not None:
                note = self.db.get_note(self.current_note_id)
                if note:
                    group_id = note["group_id"]
        note_id = self.db.create_note(group_id, title="未命名文档")
        self.current_note_id = None
        if self.search_edit.text().strip():
            self.search_edit.clear()
        self.hide_note_list()
        self.reload_groups()
        self.reload_notes()
        self.note_pane.select_note(note_id)
        self.open_note(note_id, force=True)
        self.title_edit.setFocus()
        self.title_edit.selectAll()
        self.status_msg.setText("已新建文档，请填写标题。")

    def new_group(self) -> None:
        dialog = GroupNameDialog(self, "新建分组")
        while dialog.exec() == QDialog.Accepted:
            try:
                group_id = self.db.create_group(dialog.name())
            except DuplicateNameError as exc:
                QMessageBox.warning(self, "新建分组", str(exc))
                dialog.edit.selectAll()
                dialog.edit.setFocus()
                continue
            self.current_group_key = group_id
            self.reload_groups()
            self.reload_notes()
            self.status_msg.setText(f"已创建分组：{dialog.name()}")
            return

    def rename_group(self, group_id: int) -> None:
        group = self.db.get_group(group_id)
        if not group:
            return
        dialog = GroupNameDialog(self, "重命名分组", group["name"])
        while dialog.exec() == QDialog.Accepted:
            try:
                self.db.rename_group(group_id, dialog.name())
            except DuplicateNameError as exc:
                QMessageBox.warning(self, "重命名分组", str(exc))
                dialog.edit.selectAll()
                dialog.edit.setFocus()
                continue
            self.reload_groups()
            self.reload_notes()
            self.status_msg.setText(f"分组已重命名为：{dialog.name()}")
            return

    def delete_group(self, group_id: int) -> None:
        group = self.db.get_group(group_id)
        if not group:
            return
        answer = QMessageBox.question(
            self, "删除分组",
            f"确定删除分组“{group['name']}”吗？\n组内文档不会被删除，会移动到“未分组”。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.db.delete_group(group_id)
        if self.current_group_key == group_id:
            self.current_group_key = ALL_GROUP
        self.reload_groups()
        self.reload_notes()
        self.status_msg.setText(f"已删除分组：{group['name']}")

    def rename_note(self, note_id: int) -> None:
        note = self.db.get_note(note_id)
        if not note:
            return
        text, ok = QInputDialog.getText(self, "重命名文档", "文档标题：",
                                        QLineEdit.Normal, note["title"])
        if not ok:
            return
        title = text.strip() or "未命名文档"
        self.db.update_note(note_id, title, note["content_html"], note["content_text"])
        if note_id == self.current_note_id:
            self.title_edit.setText(title)
            self.setWindowTitle(f"{APP_TITLE} — {title}")
        self.reload_notes()
        self.note_pane.select_note(note_id)
        self.status_msg.setText(f"已重命名为：{title}")

    def delete_note(self, note_id: int) -> None:
        note = self.db.get_note(note_id)
        if not note:
            return
        answer = QMessageBox.question(
            self, "删除文档", f"确定删除文档“{note['title']}”吗？此操作不可撤销。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        if self.editor.active_row_id() is not None:
            self.editor.finish_row_edit()
        self.db.delete_note(note_id)
        if note_id == self.current_note_id:
            self.current_note_id = None
            self._loading = True
            try:
                self.title_edit.clear()
                self.editor.load_note(None, "")
            finally:
                self._loading = False
            self._show_editor(False)
        self.reload_groups()
        self.reload_notes()
        if self.current_note_id is None:
            self._open_initial_note()
        self.status_msg.setText(f"已删除文档：{note['title']}")

    def move_note(self, note_id: int, group_id: Optional[int]) -> None:
        self.db.move_note(note_id, group_id)
        self.reload_groups()
        self.reload_notes()
        self.note_pane.select_note(note_id)
        self.status_msg.setText("已移动文档。")

    # ------------------------------------------------------------ 搜索
    def run_search(self) -> None:
        text = self.search_edit.text().strip()
        if not text:
            self.reload_notes()
            if self._flyout_mode == "search" and self.note_flyout.isVisible():
                self.hide_note_list()
            return
        results = self.db.search(text)
        decorated = [self._decorate(row) for row in results]
        for row, source in zip(decorated, results):
            row["snippet"] = source.get("snippet") or row.get("snippet", "")
        self.note_pane.set_notes(decorated, f"搜索：{text}", searching=True, search_text=text)
        self.show_note_list("search")
        self.status_msg.setText(f"搜索“{text}”，找到 {len(results)} 篇文档")
        if self.current_note_id is not None:
            self.note_pane.select_note(self.current_note_id)

    def clear_search(self) -> None:
        self._search_timer.stop()
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        self.reload_notes()
        if self.note_flyout.isVisible():
            self._flyout_mode = "group"
            self.show_note_list("group")

    # ------------------------------------------------------------ 编辑功能
    def _toggle_bold(self, _checked: bool) -> None:
        self.editor.toggle_bold()
        self._sync_format_actions()

    def _toggle_underline(self, _checked: bool) -> None:
        self.editor.toggle_underline()
        self._sync_format_actions()

    def _apply_color(self, color: str) -> None:
        self.editor.set_text_color(color)
        self._sync_format_actions()

    def _sync_format_actions(self) -> None:
        if self._loading:
            return
        self.act_bold.setChecked(self.editor.is_bold())
        self.act_underline.setChecked(self.editor.is_underlined())

    def insert_table(self) -> None:
        dialog = TableSizeDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        self.editor.insert_table(dialog.rows.value(), dialog.cols.value())
        self.editor.setFocus()
        self._on_text_changed()

    def insert_text_set(self) -> None:
        """新建一个文字集：标题 + 富文本 → 折叠成一张卡片插到正文。"""
        if self.current_note_id is None:
            QMessageBox.information(self, "文字集", "请先打开或新建一篇文档。")
            return
        dialog = TextSetEditor("", "", self)
        if dialog.exec() != QDialog.Accepted:
            return
        title = dialog.result_title()
        html = dialog.result_html()
        set_id = self.db.create_text_set(self.current_note_id, title, html)
        self.editor.insert_text_set_placeholder(set_id)
        self.editor.setFocus()
        self._on_text_changed()
        self.save_current()

    def edit_text_set(self, set_id: str) -> None:
        entry = self.db.get_text_set(set_id)
        if not entry:
            QMessageBox.warning(self, "文字集", "这个文字集的数据已不存在。")
            return
        dialog = TextSetEditor(entry.get("html") or "", entry.get("title") or "", self)
        if dialog.exec() != QDialog.Accepted:
            return
        self.db.update_text_set(set_id, dialog.result_title(), dialog.result_html(),
                                self.current_note_id)
        self.editor.refresh_text_set(set_id)
        self.editor.viewport().update()
        self._on_text_changed()
        self.save_current()

    def delete_text_set(self, position: int) -> None:
        if self.editor.delete_text_set_at(position):
            self._on_text_changed()
            self.save_current()

    def insert_image_row(self) -> None:
        """新建一条图片行：插入占位图后立刻在正文里就地编辑。"""
        if self.current_note_id is None:
            QMessageBox.information(self, "图片行", "请先打开或新建一篇文档。")
            return
        if self.editor.active_row_id() is not None:
            self.editor.finish_row_edit()
        page_width = self.editor.page_width()
        row = new_row(page_width, DEFAULT_ROW_HEIGHT)
        row["width"] = page_width
        row_id = self.db.create_image_row(self.current_note_id, row)
        if not self.editor.insert_row_placeholder(row_id, row):
            self.db.delete_image_row(row_id)
            return
        self._on_text_changed()
        # 等正文完成一次布局后再盖画布，否则拿不到占位图矩形
        QTimer.singleShot(0, lambda rid=row_id: self.editor.begin_row_edit(rid))

    def edit_image_row(self, row_id: str,
                       focus_caption_index: Optional[int] = None) -> None:
        row = self.db.get_image_row(row_id)
        if not row:
            QMessageBox.warning(self, "图片行", "这条图片行的数据已不存在。")
            return
        if not self.editor.begin_row_edit(row_id,
                                          focus_caption_index=focus_caption_index):
            QMessageBox.warning(self, "图片行", "暂时无法在正文里定位这条图片行。")

    def _row_position(self, row_id: str) -> Optional[int]:
        return self.editor.row_position(row_id)

    @staticmethod
    def _clean_row_data(row: dict) -> dict:
        data = copy.deepcopy(row)
        data.pop("id", None)
        data.pop("note_id", None)
        return data

    def _on_inline_row_edited(self, row_id: str, row: dict) -> None:
        """页内编辑中的实时数据：先写数据库，等主窗口的自动保存再保存正文。"""
        if self.current_note_id is None:
            return
        self.db.update_image_row(row_id, self._clean_row_data(row), self.current_note_id)
        self._on_text_changed()

    def _on_inline_row_finished(self, row_id: str, row: dict) -> None:
        if self.current_note_id is not None:
            self.db.update_image_row(row_id, self._clean_row_data(row),
                                     self.current_note_id)
        self._on_text_changed()
        self.save_current()

    def _on_row_editing_changed(self, active: bool) -> None:
        if active:
            self.status_msg.setText(
                "编辑图片行：拖左侧上/下条调高度；拖图/缩放不改行高；右键图片查看/编辑说明；点击画布外或按 Esc 完成")
        else:
            self.update_status()

    @staticmethod
    def row_double_click_kind(row: dict, x: float, y: float) -> tuple[str, int]:
        """双击图片行只做两件事：点中图片 → 看图；点空白 → 看整行。"""
        item = item_at(row, x, y)
        if item is None:
            return "none", -1
        try:
            return "image", (row.get("items") or []).index(item)
        except ValueError:
            return "none", -1

    def on_row_double_click(self, row_id: str, local_x: float, local_y: float) -> None:
        """双击图片行只查看图片 / 整行；不进入编辑。"""
        row = self.db.get_image_row(row_id)
        if not row:
            return
        row = normalize_row(row, self.editor.page_width())
        kind, index = self.row_double_click_kind(row, local_x, local_y)
        if kind == "image":
            self.preview_row_image(row_id, local_x, local_y)
            return
        # 双击空白也只是看整行，不进入编辑
        self.preview_row_image(row_id, local_x, local_y)

    def preview_row_image(self, row_id: str, local_x: float, local_y: float) -> None:
        """双击已完成的图片行：放大查看点中的那张图片；点在空白处就充当整条行预览。"""
        row = self.db.get_image_row(row_id)
        if not row:
            return
        row = normalize_row(row, self.editor.page_width())
        image = None
        title = "图片行"
        item = item_at(row, local_x, local_y)
        if item is not None and item.get("type") == "image":
            got = self.db.get_image(str(item.get("id") or ""))
            if got:
                image = QImage.fromData(got[1])
                title = "图片"
        if image is None or image.isNull():
            image = render_row(self.db, row, 1.0)
            title = "图片行"
        if image is None or image.isNull():
            return
        dialog = ImagePreviewDialog(image, title, self)
        dialog.exec()

    def insert_cell_image(self) -> None:
        """在表格单元格里插入图片（默认按单元格宽度自适应，不会撑大表格）。"""
        if self.editor.current_table() is None:
            QMessageBox.information(
                self, "在单元格插入图片",
                "请先把光标放到表格的某个单元格里，再执行这个操作；\n"
                "要放“可自由排版的图片”，请用「插入图片行」。")
            return
        files, _ = QFileDialog.getOpenFileNames(self, "在单元格插入图片", "", IMAGE_FILTER)
        if not files:
            return
        inserted = sum(1 for path in files if self.editor.insert_image_file(path))
        if inserted:
            self.editor.setFocus()
            self._on_text_changed()
            self.status_msg.setText(f"已在单元格插入 {inserted} 张图片（按单元格宽度自适应）。")
        else:
            QMessageBox.warning(self, "插入图片", "图片读取失败，请确认文件格式。")

    def adjust_image_size(self) -> None:
        position = self.editor.selected_image_position()
        if position is None:
            QMessageBox.information(
                self, "图片尺寸",
                "请先在正文中点击选中一张图片（选中后图片四角会显示控制点，可直接拖动缩放）。")
            return
        current_width, current_height = self.editor.image_current_size(position)
        original_width, original_height = self.editor.image_original_size(position)
        dialog = ImageSizeDialog(
            current_width=current_width,
            current_height=current_height,
            original_width=original_width,
            original_height=original_height,
            page_width=self.editor.effective_page_width(),
            parent=self,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        mode, value = dialog.result_values()
        if mode == "px":
            ok = self.editor.set_image_width(position, value)
        elif mode == "percent":
            ok = self.editor.fit_image_to_page(position, max(0.05, value / 100))
        elif mode == "fit":
            ok = self.editor.fit_image_to_page(position, 1.0)
        else:
            ok = self.editor.reset_image_size(position)
        if ok:
            self._on_text_changed()
            new_width, new_height = self.editor.image_current_size(position)
            self.status_msg.setText(f"图片尺寸已设为 {new_width} × {new_height} 像素")

    # ------------------------------------------------------------ 缩放/页宽
    def zoom_by(self, factor: float) -> None:
        self.apply_zoom(self.editor.zoom() * factor)

    def zoom_reset(self) -> None:
        self.apply_zoom(1.0)

    def apply_zoom(self, new_zoom: float) -> None:
        """缩放 = 改窗口宽度 + 改正文字号，两者一次性同步完成（不做逐帧动画，避免抖）。"""
        new_zoom = max(MIN_ZOOM, min(MAX_ZOOM, float(new_zoom)))
        if abs(new_zoom - self.editor.zoom()) < 1e-6:
            return
        self._syncing_zoom = True
        try:
            if not self.isMaximized() and not self.isFullScreen():
                target = self._target_window_width_for_zoom(new_zoom)
                target = max(target, self.minimumWidth())
                geo = self.geometry()
                if target != geo.width():
                    sidebar = self._sidebar_width()
                    page_center = self.page_card.mapToGlobal(self.page_card.rect().center()).x()
                    end_x = int(round(page_center - (target + sidebar) / 2.0))
                    screen = self.screen() or QApplication.primaryScreen()
                    if screen is not None:
                        avail = screen.availableGeometry()
                        end_x = max(avail.left(), min(end_x, avail.right() - target))
                    self.setGeometry(end_x, geo.y(), target, geo.height())
            self.editor.set_zoom(new_zoom)
        finally:
            self._syncing_zoom = False
        self._update_page_width()

    def _preview_scaling(self, zoom: float) -> None:
        """拖动窗口时的毛玻璃预览：整页拍成快照，按新尺寸拉伸 + 模糊。

        拖动过程中正文控件暂停重绘/重排，但覆盖层里显示的是整页的模糊快照，
        所以文字仍然“看得见”，只是变成一片柔和的影子，而不会整页变白。
        """
        self._pending_zoom = max(MIN_ZOOM, min(MAX_ZOOM, float(zoom)))
        if self._scale_overlay is None:
            overlay = FrostedPreview(self.page_card.grab(), self._central)
            self._scale_overlay = overlay
            self.editor.setUpdatesEnabled(False)
        overlay = self._scale_overlay
        card = self.page_card
        pos = card.mapTo(self._central, QPoint(0, 0))
        overlay.setGeometry(pos.x(), pos.y(), card.width(), card.height())
        overlay.show()
        overlay.raise_()
        if self.note_flyout.isVisible():
            self.note_flyout.raise_()
        if self._scale_timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(140)
            timer.timeout.connect(self._finish_scaling)
            self._scale_timer = timer
        self._scale_timer.start()

    def _finish_scaling(self) -> None:
        """停手后按最终宽度重算字号，并撤掉毛玻璃快照。"""
        overlay = self._scale_overlay
        self._scale_overlay = None
        if overlay is not None:
            overlay.hide()
            overlay.deleteLater()
        self.editor.setUpdatesEnabled(True)
        self.page_card.update()
        zoom = self._pending_zoom
        self._pending_zoom = None
        if zoom is not None and abs(self._zoom_for_width(self.width()) - zoom) <= 0.02:
            self._syncing_zoom = True
            try:
                self.editor.set_zoom(zoom)
            finally:
                self._syncing_zoom = False
        self.update_zoom_status()
        self._update_page_width()

    def _zoom_for_width(self, width: int) -> float:
        """窗口宽度 → 应有的缩放：页面宽度固定，窗口多宽就有多大比例（排版不变）。"""
        avail = width - self._sidebar_width() - self._page_chrome() - self._pane_margins()
        zoom = avail / float(max(1, self.editor.page_width()))
        return max(MIN_ZOOM, min(MAX_ZOOM, zoom))

    def _target_window_width_for_zoom(self, zoom: float) -> int:
        page = int(round(self.editor.page_width() * zoom))
        target = page + self._page_chrome() + self._pane_margins() + self._sidebar_width()
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            target = min(target, screen.availableGeometry().width() - 30)
        return max(520, target)

    def set_page_width(self, width: int) -> None:
        self.editor.set_page_width(width)

    def set_fit_width(self, enabled: bool) -> None:
        """页面是否自动适应窗口宽度（关闭后严格固定页宽，可能出现横向滚动条）。"""
        self.settings.setValue("fit_width", bool(enabled))
        self.act_fit_width.setChecked(bool(enabled))
        self.editor.set_fit_to_window(bool(enabled))
        self.update_zoom_status()
        self._update_page_width()
        self.status_msg.setText(
            "页面宽度已改为随窗口自适应" if enabled else "页面宽度已固定（窗口不够宽时可横向滚动）")

    # ------------------------------------------------------------ 分组栏显隐
    def set_sidebar_visible(self, visible: bool) -> None:
        """显示 / 隐藏分组栏（专注模式）。

        显隐只改变“窗口里少了一栏”，编辑区的宽度用窗口宽度补偿回来，
        所以字号、换行位置都不会变。
        """
        visible = bool(visible)
        panes_before = self._sidebar_width()
        self.sidebar.setVisible(visible)
        self.act_show_groups.setChecked(visible)
        self.act_focus_mode.setChecked(not visible)
        self.settings.setValue("show_groups", visible)
        if not visible:
            self.hide_note_list()
            self.title_label.setVisible(False)
            self.logo_label.setVisible(False)
            # 先降最小宽度，再按“少了一栏”的差值缩窗口
            QTimer.singleShot(0, self._apply_min_width)
            QTimer.singleShot(0, lambda: self._compensate_sidebar(panes_before))
        else:
            # 先补回分组栏宽度，再抬高最小宽度，避免窗口先被最小宽度撑大、
            # 再补偿一次导致编辑区跳宽
            QTimer.singleShot(0, lambda: self._compensate_sidebar(panes_before))
            QTimer.singleShot(0, self._apply_min_width)
            QTimer.singleShot(0, self._sync_header_decorations)
        self.update_zoom_status()

    def _sync_header_decorations(self) -> None:
        """分组栏隐藏时收起标题与 logo，给搜索/模式/导出/新建让出宽度。"""
        show = self.sidebar.isVisible()
        self.title_label.setVisible(show)
        self.logo_label.setVisible(show)

    def _compensate_sidebar(self, panes_before: int) -> None:
        """分组栏显隐后用窗口宽度补偿，让编辑区宽度不变（排版/字号都不变）。"""
        if self.isMaximized() or self.isFullScreen():
            self._update_page_width()
            if self.note_flyout.isVisible():
                self._position_note_flyout()
            return
        delta = self._sidebar_width() - panes_before
        geo = self.geometry()
        target = max(self.minimumWidth(), geo.width() + delta)
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            target = min(target, screen.availableGeometry().width() - 30)
        if target != geo.width():
            self._syncing_zoom = True
            try:
                self.setGeometry(geo.x(), geo.y(), target, geo.height())
            finally:
                self._syncing_zoom = False
        self._update_page_width()
        if self.note_flyout.isVisible():
            self._position_note_flyout()

    def _ensure_readable_zoom(self) -> None:
        """刚打开时若窗口太窄导致字号偏小，就把窗口撑到 100% 所需的宽度。"""
        if self.isMaximized() or self.isFullScreen():
            return
        if 0.95 <= self._zoom_for_width(self.width()) <= 1.05:
            return
        target = self._target_window_width_for_zoom(1.0)
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            target = min(target, screen.availableGeometry().width() - 30)
        target = max(self.minimumWidth(), target)
        geo = self.geometry()
        self._syncing_zoom = True
        try:
            if target != geo.width():
                self.setGeometry(geo.x(), geo.y(), target, geo.height())
            self.editor.set_zoom(1.0)
        finally:
            self._syncing_zoom = False
        self.update_zoom_status()
        self._update_page_width()

    def toggle_focus_mode(self) -> None:
        self.set_sidebar_visible(not self.sidebar.isVisible())

    def set_focus_mode(self, enabled: bool) -> None:
        self.set_sidebar_visible(not enabled)

    def choose_page_width(self) -> None:
        dialog = PageWidthDialog(self.editor.page_width(), self)
        if dialog.exec() == QDialog.Accepted:
            self.editor.set_page_width(dialog.value())

    def _on_zoom_changed(self, zoom: float) -> None:
        self.settings.setValue("zoom", float(zoom))
        self.update_zoom_status()
        self._scale_title_font(zoom)
        self._update_page_width()

    def _scale_title_font(self, zoom: float) -> None:
        """文档标题也要跟着缩放，不然缩小后标题巨大、正文很小，看着像排版坏了。"""
        font = self.title_edit.font()
        base = getattr(self, "_title_font_base", None)
        if base is None:
            base = font.pointSizeF() if font.pointSizeF() > 0 else 20.0
            self._title_font_base = base
        size = max(8.0, base * float(zoom))
        if abs(size - font.pointSizeF()) > 0.05:
            font.setPointSizeF(size)
            self.title_edit.setFont(font)

    def _on_page_width_changed(self, width: int) -> None:
        self.settings.setValue("page_width", int(width))
        self.update_zoom_status()
        self._apply_min_width()
        self._update_page_width()

    def _on_layout_changed(self) -> None:
        """窗口/侧栏尺寸变化导致版面宽度变化：刷新页宽显示与纸张宽度。"""
        self.update_zoom_status()
        self._update_page_width()

    def _on_image_selection_changed(self, selected: bool) -> None:
        if selected:
            self.status_msg.setText("已选中图片：拖动四角控制点缩放，或右键选择“图片尺寸…”精确设置")

    def update_zoom_status(self) -> None:
        zoom = int(round(self.editor.zoom() * 100))
        fitted = (self.editor.fit_to_window()
                  and self.editor.layout_page_width() + 0.5 < self.editor.page_width())
        if fitted:
            page = int(round(self.editor.layout_page_width()))
            self.status_zoom.setText(f"缩放 {zoom}%　·　页宽 {page} px（适应窗口）")
        else:
            self.status_zoom.setText(f"缩放 {zoom}%　·　页宽 {self.editor.page_width()} px")

    def _text_min_width(self) -> int:
        """正文栏的最小宽度：允许窗口收窄到「页面按最小缩放刚好放得下」的宽度。

        以前是 85% 页宽，窗口最小只能到 1000+，标题栏会留下大块空白；
        现在按 MIN_ZOOM 计算，820 px 页宽时窗口最小约 730 px。
        """
        page_display = int(round(self.editor.page_width() * MIN_ZOOM))
        return self._page_chrome() + self._pane_margins() + page_display

    def _apply_min_width(self) -> None:
        """窗口最小宽度：保证顶部功能按钮全部可见，同时正文不被压扁。

        - 显示分组栏时：最小 920 px，标题 / logo 也在，顶部一排完整；
        - 隐藏分组栏时：最小 720 px，标题 / logo 让位，但搜索、模式、导出、新建仍然全部显示。
        顶部不再做“按宽度逐级隐藏按钮”的响应式处理。
        """
        base = MIN_WINDOW_WIDTH if self.sidebar.isVisible() else MIN_WINDOW_WIDTH_HIDDEN
        needed = max(base, self._text_min_width() + self._sidebar_width())
        self.setMinimumWidth(max(520, int(needed)))

    def _sidebar_width(self) -> int:
        """分组栏占的总宽度（含分隔条）。"""
        return self.sidebar.width() + 1 if self.sidebar.isVisible() else 0

    def _pane_margins(self) -> int:
        """编辑区左右内边距之和（纸张居中时两侧的留白）。"""
        layout = self.editor_pane.layout()
        if layout is None:
            return 0
        margins = layout.contentsMargins()
        return margins.left() + margins.right()

    def _page_chrome(self) -> int:
        """纸张卡片除正文以外占的宽度（卡片内边距 + 编辑器内边距 + 滚动条 + 文档边距）。"""
        scrollbar = max(12, self.editor.verticalScrollBar().sizeHint().width())
        margin = int(self.editor.document().documentMargin()) * 2
        return 48 + 4 + scrollbar + margin + 8

    def _update_page_width(self) -> None:
        """纸张卡片宽度 = 页面显示宽度 + 内边距 + 竖向滚动条宽度 + 文档边距。

        可用宽度要扣掉编辑区左右内边距，否则卡片会顶到右边、两边不对称。
        """
        pane_width = max(320, self.editor_pane.width())
        chrome = self._page_chrome()
        usable = pane_width - self._pane_margins() - 2
        wanted = int(round(self.editor.page_width() * self.editor.zoom()))
        page_display = max(240, min(wanted, usable - chrome))
        target = max(300, min(page_display + chrome, usable))
        if getattr(self, "_page_card_width", None) != target:
            self._page_card_width = target
            self.page_card.setFixedWidth(target)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is getattr(self, "editor_pane", None) and event.type() == QEvent.Resize:
            self._update_page_width()
        flyout = getattr(self, "note_flyout", None)
        if (flyout is not None and flyout.isVisible()
                and QApplication.activeModalWidget() is None):
            if (QApplication.activePopupWidget() is None
                    and event.type() == QEvent.KeyPress
                    and event.key() == Qt.Key_Escape):
                self.hide_note_list()
                return True
            if (QApplication.activePopupWidget() is None
                    and event.type() == QEvent.MouseButtonPress):
                widget = QApplication.widgetAt(event.globalPosition().toPoint())
                keep_open = (
                    self._is_inside(widget, flyout)
                    or self._is_inside(widget, self.sidebar)
                    or self._is_inside(widget, self.search_edit)
                )
                if not keep_open:
                    self.hide_note_list()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_page_width()
        flyout = getattr(self, "note_flyout", None)
        if flyout is not None and flyout.isVisible():
            self._position_note_flyout()
        # 拖动窗口边框 = 整页等比缩放；但**拖动过程中不重排文字**，
        # 只显示一张毛玻璃模糊快照，停手后再按最终宽度重算字号并显示。
        if (not getattr(self, "_syncing_zoom", False)
                and not self.isMaximized() and not self.isFullScreen()):
            zoom = self._zoom_for_width(self.width())
            if abs(zoom - self.editor.zoom()) > 0.02:
                self._preview_scaling(zoom)

    def preview_current_note(self) -> None:
        if self.current_note_id is None:
            QMessageBox.information(self, "预览", "请先打开一篇文档。")
            return
        self.save_current()
        path = os.path.join(self.data_dir, "_预览.html")
        try:
            self.write_note_html(self.current_note_id, path)
        except OSError as exc:
            QMessageBox.critical(self, "预览", f"生成预览失败：{exc}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    # ------------------------------------------------------------ 数据管理
    def open_data_dir(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.data_dir))

    def change_data_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择数据目录", self.data_dir)
        if not path:
            return
        path = os.path.abspath(path)
        if path == os.path.abspath(self.data_dir):
            return
        existing = os.path.exists(paths.db_path(path))
        message = f"数据目录将设置为：\n{path}\n\n"
        if existing:
            message += "该目录中已存在 lifenotes.db，程序会直接使用其中的数据。\n\n"
        else:
            message += ("该目录中还没有数据，程序会在其中新建数据库。\n"
                        "如需迁移旧数据，请先把旧的 lifenotes.db 复制到该目录。\n\n")
        message += "设置需要重启程序才能生效，是否立即重启？"
        answer = QMessageBox.question(self, "更改数据目录", message,
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        paths.set_data_dir(path)
        if answer == QMessageBox.Yes:
            self.restart()
        else:
            QMessageBox.information(self, "更改数据目录", "已保存设置，请手动重启程序生效。")

    def restart(self) -> None:
        self.save_current()
        self.db.close()
        program, args = paths.launch_command()
        QProcess.startDetached(program, args, paths.app_dir())
        QApplication.quit()

    def export_json(self) -> None:
        default = os.path.join(self.data_dir, "lifenotes_export.json")
        path, _ = QFileDialog.getSaveFileName(self, "导出全部数据", default, "JSON 文件 (*.json)")
        if not path:
            return
        self.save_current()
        self.db.export_json(path)
        QMessageBox.information(self, "导出数据",
                                f"已导出到：\n{path}\n\n"
                                "该文件包含全部分组、文档与图片，可用于迁移或备份。")

    def import_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入数据", self.data_dir, "JSON 文件 (*.json)")
        if not path:
            return
        mode, ok = QInputDialog.getItem(
            self, "导入方式", "请选择导入方式：",
            ["合并到现有数据（推荐）", "清空后覆盖导入"], 0, False,
        )
        if not ok:
            return
        import json
        try:
            with open(path, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "导入数据", f"读取失败：{exc}")
            return
        replace = mode.startswith("清空")
        try:
            result = self.db.import_data(payload, "replace" if replace else "merge")
        except (ValueError, KeyError) as exc:
            QMessageBox.critical(self, "导入数据", f"导入失败：{exc}")
            return
        self.current_note_id = None
        self.reload_groups()
        self.reload_notes()
        self._open_initial_note()
        QMessageBox.information(
            self, "导入数据",
            f"导入完成：新增 {result['notes']} 篇文档、{result['groups']} 个分组。",
        )

    def backup_zip(self) -> None:
        default = os.path.join(self.data_dir, "LifeNotes备份.zip")
        path, _ = QFileDialog.getSaveFileName(self, "备份数据", default, "ZIP 压缩包 (*.zip)")
        if not path:
            return
        self.save_current()
        try:
            self.db.backup_zip(path)
        except OSError as exc:
            QMessageBox.critical(self, "备份数据", f"备份失败：{exc}")
            return
        QMessageBox.information(self, "备份数据", f"已生成备份：\n{path}")

    def export_note_docx(self, note_id: Optional[int] = None) -> None:
        note_id = note_id or self.current_note_id
        if note_id is None:
            QMessageBox.information(self, "导出 Word", "请先打开一篇文档。")
            return
        if not docx_available():
            QMessageBox.warning(self, "导出 Word", "当前环境缺少 python-docx 组件，无法导出。")
            return
        self.save_current()
        note = self.db.get_note(note_id)
        if not note:
            return
        safe_title = re.sub(r'[\\/:*?"<>|]', "_", note["title"]) or "note"
        default = os.path.join(self.data_dir, f"{safe_title}.docx")
        path, _ = QFileDialog.getSaveFileName(self, "导出为 Word", default, "Word 文档 (*.docx)")
        if not path:
            return
        try:
            export_note_to_docx(self.db, note_id, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "导出 Word", f"导出失败：{exc}")
            return
        QMessageBox.information(self, "导出 Word",
                                f"已导出为 Word 文档：\n{path}\n\n图片、表格与文字颜色都会保留。")

    def export_current_docx(self) -> None:
        self.export_note_docx(self.current_note_id)

    def write_note_html(self, note_id: int, path: str) -> str:
        """把一篇文档导出为独立 HTML（图片与图片行都以 base64 内嵌）。"""
        note = self.db.get_note(note_id)
        if not note:
            raise ValueError("文档不存在")
        html = note["content_html"] or ""
        for image_id in set(IMAGE_RE.findall(html)):
            got = self.db.get_image(image_id)
            if not got:
                continue
            mime, data = got
            encoded = base64.b64encode(data).decode("ascii")
            html = html.replace(f"lnimg://{image_id}", f"data:{mime};base64,{encoded}")
        # 图片行：整条画布渲染成一张图片内嵌进去
        for row_id in set(ROW_RE.findall(html)):
            row = self.db.get_image_row(row_id)
            if not row:
                continue
            image = render_row(self.db, row, 1.0)
            buffer = QBuffer()
            buffer.open(QIODevice.WriteOnly)
            image.save(buffer, "PNG")
            encoded = base64.b64encode(bytes(buffer.data())).decode("ascii")
            html = html.replace(f"lnrow://{row_id}", f"data:image/png;base64,{encoded}")
        # 文字集：卡片同样内嵌成图片
        for set_id in set(TEXT_SET_RE.findall(html)):
            entry = self.db.get_text_set(set_id)
            if not entry:
                continue
            image = render_card(entry.get("title") or "",
                                text_set_plain_text(entry.get("html") or ""), scale=2.0)
            buffer = QBuffer()
            buffer.open(QIODevice.WriteOnly)
            image.save(buffer, "PNG")
            encoded = base64.b64encode(bytes(buffer.data())).decode("ascii")
            html = html.replace(f"lnset://{set_id}", f"data:image/png;base64,{encoded}")
        document = (
            "<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"utf-8\">\n"
            f"<title>{note['title']}</title>\n</head>\n<body>\n"
            f"<h1>{note['title']}</h1>\n"
            f"<p>更新时间：{note['updated_at']}</p>\n"
            f"{html}\n</body>\n</html>\n"
        )
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(document)
        return path

    def export_note_html(self, note_id: Optional[int] = None) -> None:
        note_id = note_id or self.current_note_id
        if note_id is None:
            QMessageBox.information(self, "导出文档", "请先打开一篇文档。")
            return
        self.save_current()
        note = self.db.get_note(note_id)
        if not note:
            return
        safe_title = re.sub(r'[\\/:*?"<>|]', "_", note["title"]) or "note"
        default = os.path.join(self.data_dir, f"{safe_title}.html")
        path, _ = QFileDialog.getSaveFileName(self, "导出当前文档", default, "HTML 文件 (*.html)")
        if not path:
            return
        self.write_note_html(note_id, path)
        QMessageBox.information(self, "导出文档", f"已导出到：\n{path}\n\n图片已内嵌，可直接分享。")

    def export_current_note(self) -> None:
        self.export_note_html(self.current_note_id)

    def cleanup_images(self) -> None:
        removed = self.db.gc_images()
        removed_rows = self.db.gc_rows()
        removed_sets = self.db.gc_text_sets()
        QMessageBox.information(self, "清理未使用的数据",
                                f"已清理 {removed} 张未被引用的图片、{removed_rows} 条未引用的图片行、"
                                f"{removed_sets} 个未引用的文字集。\n"
                                f"当前数据库中共有 {self.db.image_count()} 张图片、"
                                f"{self.db.row_count()} 条图片行。")

    def show_stats(self) -> None:
        stats = self.db.stats()
        size_mb = stats["db_size"] / 1024 / 1024
        QMessageBox.information(
            self, "数据统计",
            f"文档数量：{stats['notes']}\n"
            f"分组数量：{stats['groups']}\n"
            f"图片数量：{stats['images']}\n"
            f"图片行数量：{stats.get('rows', 0)}\n"
            f"文字集数量：{stats.get('sets', 0)}\n"
            f"数据库大小：{size_mb:.2f} MB\n"
            f"数据目录：{self.data_dir}\n"
            f"数据库文件：{stats['db_path']}",
        )

    def show_help(self) -> None:
        QMessageBox.information(
            self, "使用说明",
            "<b>生活笔记 · 使用说明</b><br><br>"
            "1. <b>分组与文档列表</b>：左侧“分组”栏点 ＋ 新建分组并填写名称；右键分组可重命名、删除。"
            "<b>点任意分组</b>，左侧会浮出该分组的文档列表（盖住分组栏、不挡正文），点文档即可打开；"
            "点列表右上角的 ＋ 在当前分组新建文档，点 ‹ 或按 Esc 返回分组列表。<br>"
            "2. <b>文字格式</b>：选中文字后用工具栏 / 「格式」菜单设置<b>粗体</b>、<u>下划线</u>、"
            "黑 / 红 / 蓝 / 绿四种颜色（撤销 / 重做 / 文字颜色 / 清除格式不在右键菜单里）。<br>"
            "3. <b>图片行（主要插图方式）</b>：点「插入图片行」（Ctrl+Shift+I）会插入一条"
            "<b>整页宽的画布行</b>，并直接在正文里进入编辑：画布里能放<b>任意多张图片</b>，"
            "各自拖动摆位置、拖四角 / 四边自由拉伸、左右旋转 90°、调整层级；"
            "行高只由左侧上 / 下拖动条改变，<b>拖图 / 缩放 / 拖入图片都不会改变行高</b>；"
            "右键图片可「查看/编辑图片说明…」，说明<b>不显示在正文或导出图里</b>；"
            "Ctrl+Z 可撤销画布内的移动、缩放、添加、删除和说明修改。"
            "正文里每条图片行的左侧也有上 / 下拖动条，<b>不用先进入编辑</b>就能改高度（最短 3 行）。"
            "右键图片行 →「编辑图片行…」或点行右上角「编辑」进入；单击图片行不进入编辑，"
            "双击图片只查看大图；点击画布外或按 Esc 退出编辑。<br>"
            "4. <b>表格内插图</b>：光标放在单元格里时用「在单元格插入图片」，"
            "图片会按<b>单元格宽度</b>自适应（3×3 的表格里默认约占页宽的 1/3），不会撑大表格；"
            "插入后仍可拖动四角缩放或右键「图片尺寸…」。<br>"
            "5. <b>粘贴 / 拖入</b>：在正文里粘贴截图或拖入图片文件会<b>自动生成一条图片行</b>；"
            "在表格单元格里粘贴则按单元格大小插入。<br>"
            "6. <b>页面宽度与缩放</b>：页宽默认 820 px（“视图 → 页面宽度”可改），"
            "用 <b>Ctrl+滚轮</b> 缩放时，<b>字体与图片一起等比变化</b>，换行位置和整体排版保持不变；"
            "拖动窗口边框也会整页等比缩放（拖动时文字显示为毛玻璃虚影，停手后恢复清晰）。"
            "页面宽度会自动适应窗口，所以底部不会出现横向滚动条。<br>"
            "7. <b>搜索</b>：顶部搜索框会同时查找标题、正文和文字集内容，"
            "结果会显示在文档列表浮层里。<br>"
            "8. <b>导出</b>：文件菜单可导出为 <b>Word（.docx）</b> 或 HTML；图片行会渲染成图片嵌入，"
            "文字、表格与颜色都会保留。<br>"
            "9. <b>保存</b>：编辑后自动保存，也可按 Ctrl+S。<br>"
            "10. <b>专注模式</b>：Ctrl+Shift+H 或顶部左侧的分栏按钮可隐藏分组栏，只留编辑区。",
        )

    def show_migration_help(self) -> None:
        QMessageBox.information(
            self, "数据迁移说明",
            "<b>数据全部保存在本地，迁移非常简单</b><br><br>"
            f"当前数据目录：<br>{self.data_dir}<br><br>"
            "1. <b>整库迁移（推荐）</b>：关闭程序后，把数据目录中的 "
            "<code>lifenotes.db</code> 复制到新电脑的任意目录；在新电脑上运行 LifeNotes，"
            "选择“数据 → 更改数据目录…”指向该目录，重启即可。<br>"
            "2. <b>导出 / 导入</b>：用“数据 → 导出全部数据（JSON）”得到单个 JSON 文件，"
            "在新电脑上“数据 → 导入数据（JSON）”即可恢复（含图片）。<br>"
            "3. <b>ZIP 备份</b>：用“数据 → 备份数据（ZIP）”得到数据库 + JSON 双份备份。<br>"
            "4. <b>便携模式</b>：把 LifeNotes.exe 与 lifenotes.db 放在同一目录，"
            "并在该目录放一个空的 <code>portable.txt</code>，程序就会直接使用同目录下的 "
            "<code>LifeNotesData\\lifenotes.db</code>。<br>"
            "5. 单篇文档可用“文件 → 导出为 Word（.docx）”或“导出为 HTML”。",
        )

    def show_about(self) -> None:
        QMessageBox.about(
            self, "关于",
            f"<b>{APP_TITLE}</b><br>版本 {APP_VERSION}<br><br>"
            "一个完全本地运行的生活点滴 / 经验笔记软件。<br>"
            "现代两栏界面：点分组弹出文档列表浮层，编辑区始终拥有最大空间；"
            "<b>图片行</b>是一整页宽的画布，可任意摆放多张图片"
            "（移动 / 拖四角或四边自由拉伸 / 旋转 / 调层级）；行高只由左侧上下拖动条改变，"
            "图片说明只在右键时查看和编辑；图片行直接在正文里就地编辑；表格内插图按单元格宽度自适应；"
            "支持粗体、下划线、四色文字、表格、固定页宽与整体缩放、自定义分组、"
            "全文搜索，以及导出 Word / HTML。<br><br>"
            f"数据目录：<br>{self.data_dir}",
        )

    # ------------------------------------------------------------ 状态/几何
    def _elided_path(self) -> str:
        return self.fontMetrics().elidedText(self.data_dir, Qt.ElideMiddle, 170)

    def update_status(self) -> None:
        if self.current_note_id is None:
            self.status_msg.setText("没有打开的文档")
            return
        note = self.db.get_note(self.current_note_id)
        if note:
            group = note.get("group_name") or "未分组"
            self.status_msg.setText(
                f"分组：{group}　·　更新：{note['updated_at']}"
            )

    def _restore_geometry(self) -> None:
        # 允许窗口收窄到“只有一页正文”那么宽（专注模式要用到），
        # 否则布局的 minimumSizeHint 会把窗口卡在 1100+，专注模式两边仍会留白。
        screen = QApplication.primaryScreen()
        min_w = 520
        if screen is not None:
            min_w = max(520, screen.availableGeometry().width() // 3)
        self.setMinimumSize(min_w, 400)
        self.setMinimumWidth(min_w)
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            screen = QApplication.primaryScreen()
            width, height = 1400, 880
            if screen is not None:
                available = screen.availableGeometry()
                width = max(940, min(width, available.width() - 60))
                height = max(620, min(height, available.height() - 60))
            self.resize(width, height)
        QTimer.singleShot(0, self._apply_min_width)
        QTimer.singleShot(0, self._ensure_readable_zoom)

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            self.hide_note_list()
            if self.editor.active_row_id() is not None:
                self.editor.finish_row_edit()
            if self._scale_timer is not None:
                self._scale_timer.stop()
            self.save_current()
        finally:
            self.settings.setValue("geometry", self.saveGeometry())
            self.settings.sync()
            self.db.close()
        super().closeEvent(event)


# ============================================================================ 入口
def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生活笔记 LifeNotes")
    parser.add_argument("--data-dir", help="指定数据目录（优先级最高）")
    parser.add_argument("--selftest", action="store_true", help="运行自检后退出")
    parser.add_argument("--screenshot", help="启动后截图保存到指定路径并退出")
    args, _unknown = parser.parse_known_args(argv)

    # 先把已知的数据目录告诉 paths（命令行 / 环境变量 / 便携目录），
    # 系统 TEMP/TMP 不可写时可以退到数据目录下的 tmp。
    preliminary = (args.data_dir or os.environ.get("LIFENOTES_DATA_DIR")
                   or paths.portable_data_dir())
    if preliminary:
        paths.set_data_dir_hint(preliminary)
    # 系统 TEMP/TMP 被权限或策略挡住时，先把 tempfile 的目录指到可写位置，
    # 否则 paths.config_dir()/tempfile.mkdtemp() 会在启动阶段直接抛 Errno 2。
    paths.prepare_temp_dir()

    if args.selftest:
        from selftest import run_selftest
        code = run_selftest(data_dir=args.data_dir)
        # 打包成无控制台 exe 后，Qt 的清理偶尔会让进程在报告写完后不退出；
        # 自检已经跑完并落盘，这里直接结束进程，保证脚本能拿到退出码。
        if getattr(sys, "frozen", False):
            os._exit(code)
        return code

    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LifeNotes.App.2")
        except Exception:  # pragma: no cover
            pass

    QApplication.setApplicationName("LifeNotes")
    QApplication.setOrganizationName("LifeNotes")
    QApplication.setApplicationVersion(APP_VERSION)
    app = QApplication(sys.argv[:1])

    try:
        data_dir = paths.resolve_data_dir(args.data_dir)
        os.makedirs(data_dir, exist_ok=True)
        paths.set_data_dir_hint(data_dir)
        paths.prepare_temp_dir()  # 首次没找到可写 tmp 时，数据目录已知后再试一次
        window = MainWindow(data_dir)
    except OSError as exc:
        QMessageBox.critical(
            None,
            "生活笔记 · 无法启动",
            f"无法创建或写入数据目录：\n{exc}\n\n"
            "解决办法（任选其一）：\n"
            "1. 把程序放到“文档 / 桌面 / D 盘普通文件夹”这类当前用户可写的位置；\n"
            "2. 不要用管理员身份运行（管理员创建过的目录，普通用户可能写不进去）；\n"
            "3. 检查系统环境变量 TEMP / TMP 是否指向一个存在且可写的目录；\n"
            "4. 使用免解压的「文件夹版」而不是单文件版（单文件版还需要写临时目录）。",
        )
        return 1
    window.show()

    if args.screenshot:
        def capture() -> None:
            window.grab().save(args.screenshot)
            app.quit()
        QTimer.singleShot(1200, capture)

    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
