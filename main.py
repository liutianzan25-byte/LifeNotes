"""生活笔记 LifeNotes —— 本地生活记录与经验笔记软件。

入口脚本：python main.py      （打包后为 LifeNotes.exe）
"""

from __future__ import annotations

import argparse
import base64
import copy
import json
import os
import re
import sys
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
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsBlurEffect,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QStackedWidget,
    QTabBar,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import paths, theme
from app.database import (
    DuplicateNameError,
    FolderMoveError,
    Database,
)
from app.dialogs import (
    BatchExportDialog,
    FolderPickerDialog,
    SettingsDialog,
    ShortcutsDialog,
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
from app.export_markdown import export_note_to_markdown
from app.library import LibraryPage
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
    GroupNameDialog,
    ImagePreviewDialog,
    ImageSizeDialog,
    PageWidthDialog,
    TableSizeDialog,
)

APP_TITLE = "生活笔记 LifeNotes"
APP_VERSION = "2.0.1"
IMAGE_RE = re.compile(r"lnimg://([A-Za-z0-9_\-]+)")
ROW_RE = re.compile(r"lnrow://([A-Za-z0-9_\-]+)")
IMAGE_FILTER = "图片文件 (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff);;所有文件 (*.*)"
RAIL_WIDTH = 64                   # 最左侧五个功能图标栏
TAB_STRIP_HEIGHT = 48             # “我的文件” + 文档标签栏
MIN_WINDOW_WIDTH = 860
_DEFAULT_CONTEXT = object()       # 新建文档 / 文件夹时按当前页面推断位置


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
        self._loading = False
        self._dirty = False
        self.settings = QSettings(paths.settings_file(), QSettings.IniFormat)
        self._current_view = "home"
        self._switching_tabs = False
        self._tab_state: dict[int, tuple[int, int]] = {}
        self._settings_dialog = None
        self._toast_timer = None

        self.db.bootstrap_welcome()

        self._build_ui()
        self._build_actions()
        self._restore_view_settings()
        self._restore_geometry()
        self._restore_session()
        self.update_status()

    def _restore_view_settings(self) -> None:
        """恢复缩放与页宽；旧版本留下的“整页缩小”设置只迁移一次。"""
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
        try:
            layout_revision = int(self.settings.value("text_layout_revision", 0) or 0)
        except (TypeError, ValueError):
            layout_revision = 0
        if layout_revision < 1:
            # 旧版会随着窗口拖动把整页缩到 85% 左右，正文只有 9pt 多。
            # 这里一次性回到标准页宽 + 100%，之后窗口大小不再改变字号。
            page_width = DEFAULT_PAGE_WIDTH
            zoom = 1.0
            fit = True
            self.settings.setValue("page_width", page_width)
            self.settings.setValue("zoom", zoom)
            self.settings.setValue("fit_width", fit)
            self.settings.setValue("text_layout_revision", 1)
        self.editor.set_fit_to_window(fit)
        self.act_fit_width.setChecked(fit)
        self.editor.set_page_width(page_width, reflow=False)
        self.editor.set_zoom(max(MIN_ZOOM, min(MAX_ZOOM, zoom)), reflow=False)
        self.update_zoom_status()
        self._update_page_width()

    # ------------------------------------------------------------ 界面搭建
    def _rail_button(self, icon_name: str, text: str, slot) -> QToolButton:
        button = QToolButton(self.rail)
        button.setObjectName("NavButton")
        button.setText(text)
        icon = theme.icon(icon_name, COLORS["text_muted"], 21)
        normal = icon.pixmap(QSize(42, 42))
        if not normal.isNull():
            faded = QPixmap(normal.size())
            faded.setDevicePixelRatio(normal.devicePixelRatio())
            faded.fill(Qt.transparent)
            painter = QPainter(faded)
            painter.setOpacity(0.35)
            painter.drawPixmap(0, 0, normal)
            painter.end()
            icon.addPixmap(faded, QIcon.Disabled, QIcon.Off)
        button.setIcon(icon)
        button.setIconSize(QSize(21, 21))
        button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        button.setCursor(Qt.PointingHandCursor)
        button.setFixedSize(52, 56)
        button.clicked.connect(slot)
        return button

    def _build_ui(self) -> None:
        self.setWindowTitle(APP_TITLE)
        self.setStyleSheet(theme.stylesheet())
        icon_path = paths.resource_path(os.path.join("assets", "app.ico"))
        app_icon = QIcon(icon_path) if os.path.exists(icon_path) else theme.icon(
            "doc", COLORS["accent"], 24)
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)

        central = QWidget(self)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- 最左侧：五个固定功能块
        self.rail = QFrame(central)
        self.rail.setObjectName("NavRail")
        self.rail.setFixedWidth(RAIL_WIDTH)
        rail_layout = QVBoxLayout(self.rail)
        rail_layout.setContentsMargins(6, 12, 6, 12)
        rail_layout.setSpacing(6)

        self.logo_btn = QToolButton(self.rail)
        self.logo_btn.setObjectName("NavButton")
        self.logo_btn.setIcon(app_icon)
        self.logo_btn.setIconSize(QSize(28, 28))
        self.logo_btn.setFixedSize(52, 48)
        self.logo_btn.setCursor(Qt.PointingHandCursor)
        self.logo_btn.clicked.connect(self.show_home)
        rail_layout.addWidget(self.logo_btn, 0, Qt.AlignHCenter)
        rail_layout.addSpacing(8)

        self.file_btn = self._rail_button("doc", "文件", self.show_current_files)
        self.file_btn.setCheckable(True)
        self.search_btn = self._rail_button("search", "搜索", self.find_current_document)
        self.export_btn = self._rail_button("export", "导出", self.show_export_menu)
        self.shortcuts_btn = self._rail_button("keyboard", "快捷键", self.show_shortcuts)
        self.settings_btn = self._rail_button("settings", "设置", self.show_settings)
        for button in (self.file_btn, self.search_btn, self.export_btn,
                       self.shortcuts_btn, self.settings_btn):
            rail_layout.addWidget(button, 0, Qt.AlignHCenter)
        rail_layout.addStretch(1)
        root.addWidget(self.rail)

        # ---------------- 右侧：标签栏 + 内容区
        right = QWidget(central)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        tab_strip = QWidget(right)
        tab_strip.setObjectName("TabStrip")
        tab_strip.setFixedHeight(TAB_STRIP_HEIGHT)
        tab_layout = QHBoxLayout(tab_strip)
        tab_layout.setContentsMargins(12, 0, 10, 0)
        tab_layout.setSpacing(6)

        self.tabs = QTabBar(tab_strip)
        self.tabs.setObjectName("OpenTabs")
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setMovable(False)
        self.tabs.setTabsClosable(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.ElideRight)
        self.tabs.setIconSize(QSize(16, 16))
        self.tabs.setDocumentMode(True)
        self.tabs.setFocusPolicy(Qt.NoFocus)
        self.tabs.addTab(theme.icon("home", COLORS["accent_text"], 16), "我的文件")
        self.tabs.setTabData(0, None)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.tabBarClicked.connect(self._on_tab_clicked)
        tab_layout.addWidget(self.tabs, 1)

        self.new_tab_btn = QToolButton(tab_strip)
        self.new_tab_btn.setObjectName("NavButton")
        self.new_tab_btn.setIcon(theme.icon("plus", COLORS["text_muted"], 18))
        self.new_tab_btn.setIconSize(QSize(18, 18))
        self.new_tab_btn.setFixedSize(30, 30)
        self.new_tab_btn.setCursor(Qt.PointingHandCursor)
        self.new_tab_btn.clicked.connect(lambda: self.new_note())
        tab_layout.addWidget(self.new_tab_btn)
        right_layout.addWidget(tab_strip)

        self.stack = QStackedWidget(right)
        self.library = LibraryPage(self.db, self.stack)
        self.stack.addWidget(self.library)

        editor_pane = QWidget(self.stack)
        editor_pane.setObjectName("EditorPane")
        editor_layout = QVBoxLayout(editor_pane)
        editor_layout.setContentsMargins(14, 10, 14, 12)
        editor_layout.setSpacing(8)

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
        self.stack.addWidget(editor_pane)
        self.stack.setCurrentWidget(self.library)
        right_layout.addWidget(self.stack, 1)
        root.addWidget(right, 1)

        self.setCentralWidget(central)
        self._central = central

        # ---------------- 悬浮提示条（不占布局，操作后短暂出现）
        self.toast = QLabel(central)
        self.toast.setObjectName("Toast")
        self.toast.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.toast.setAlignment(Qt.AlignCenter)
        self.toast.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(2400)
        self._toast_timer.timeout.connect(self.toast.hide)

        # ---------------- 信号
        self.library.noteActivated.connect(self.open_note)
        self.library.newFolderRequested.connect(self.new_group)
        self.library.newNoteRequested.connect(self.new_note)
        self.library.batchExportRequested.connect(self.batch_export)
        self.library.folderContextRequested.connect(self._on_folder_context_menu)
        self.library.noteContextRequested.connect(self._on_note_context_menu)
        self.library.itemDropped.connect(self._on_item_dropped)

        self.title_edit.textEdited.connect(self._on_meta_changed)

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
        self._refresh_nav_state()

    # ------------------------------------------------------------ 动作
    def _icon_action(self, icon_name: str, text: str, slot, shortcut: str = "",
                     checkable: bool = False, tooltip: str = "") -> QAction:
        action = QAction(theme.icon(icon_name, COLORS["text"], 18), text, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.setCheckable(checkable)
        if tooltip:
            action.setToolTip(tooltip)
        action.triggered.connect(slot)
        return action

    def _build_actions(self) -> None:
        self.act_new_note = self._icon_action(
            "doc", "新建文档", lambda: self.new_note(), "Ctrl+N")
        self.act_new_group = self._icon_action(
            "folder", "新建文件夹…", lambda: self.new_group(), "Ctrl+Shift+N")
        self.act_save = self._icon_action(
            "save", "保存", lambda: self.save_current(manual=True), "Ctrl+S")
        self.act_close_tab = QAction("关闭当前标签", self)
        self.act_close_tab.setShortcut(QKeySequence("Ctrl+W"))
        self.act_close_tab.triggered.connect(self.close_current_tab)
        self.act_home = QAction("我的文件", self)
        self.act_home.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.act_home.triggered.connect(self.show_home)
        self.act_quit = QAction("退出", self)
        self.act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        self.act_quit.triggered.connect(lambda: self.close())
        self.act_shortcuts = QAction("快捷键说明", self)
        self.act_shortcuts.setShortcut(QKeySequence("F1"))
        self.act_shortcuts.triggered.connect(self.show_shortcuts)
        self.act_settings = QAction("设置", self)
        self.act_settings.setShortcut(QKeySequence("Ctrl+,"))
        self.act_settings.triggered.connect(self.show_settings)
        self.act_next_tab = QAction("下一个标签", self)
        self.act_next_tab.setShortcut(QKeySequence("Ctrl+Tab"))
        self.act_next_tab.triggered.connect(lambda: self.cycle_tab(1))
        self.act_prev_tab = QAction("上一个标签", self)
        self.act_prev_tab.setShortcut(QKeySequence("Ctrl+Shift+Tab"))
        self.act_prev_tab.triggered.connect(lambda: self.cycle_tab(-1))
        self._tab_actions = []
        for index in range(9):
            action = QAction(f"切换到第 {index + 1} 个标签", self)
            action.setShortcut(QKeySequence(f"Ctrl+{index + 1}"))
            action.triggered.connect(lambda _checked=False, i=index: self.activate_tab(i))
            self._tab_actions.append(action)

        self.act_bold = self._icon_action(
            "bold", "粗体", lambda: self._toggle_bold(True), checkable=True)
        self.act_underline = self._icon_action(
            "underline", "下划线", lambda: self._toggle_underline(True), checkable=True)
        self.act_clear_format = self._icon_action(
            "clear-format", "清除格式", lambda: self.editor.clear_format())

        self.color_actions = []
        for label, color in (("黑色", COLOR_BLACK), ("红色", COLOR_RED),
                             ("蓝色", COLOR_BLUE), ("绿色", COLOR_GREEN)):
            action = QAction(theme.color_icon(color, 18), f"{label}文字", self)
            action.triggered.connect(lambda _checked=False, c=color: self._apply_color(c))
            self.color_actions.append(action)

        self.act_insert_table = self._icon_action(
            "table", "插入表格…", lambda: self.insert_table(), "Ctrl+T")
        self.act_insert_image_row = self._icon_action(
            "image-row", "插入图片行…", lambda: self.insert_image_row(), "Ctrl+Shift+I")
        self.act_insert_text_set = self._icon_action(
            "text-set", "插入文字集…", lambda: self.insert_text_set(), "Ctrl+Shift+K")
        self.act_insert_cell_image = self._icon_action(
            "image", "在单元格插入图片…", lambda: self.insert_cell_image())
        self.act_image_size = self._icon_action(
            "resize", "图片尺寸…", lambda: self.adjust_image_size())
        self.act_zoom_in = self._icon_action(
            "zoom-in", "放大", lambda: self.zoom_by(1.1))
        self.act_zoom_in.setShortcuts([QKeySequence("Ctrl+="), QKeySequence("Ctrl++")])
        self.act_zoom_out = self._icon_action(
            "zoom-out", "缩小", lambda: self.zoom_by(1 / 1.1), "Ctrl+-")
        self.act_zoom_reset = self._icon_action(
            "page-width", "实际大小（100%）", lambda: self.zoom_reset(), "Ctrl+0")
        self.act_page_width = self._icon_action(
            "page-width", "页面宽度…", lambda: self.choose_page_width())
        self.act_fit_width = QAction("页面宽度自动适应窗口", self)
        self.act_fit_width.setCheckable(True)
        self.act_fit_width.setChecked(True)
        self.act_fit_width.triggered.connect(lambda checked: self.set_fit_width(checked))
        self.act_bullets = self._icon_action(
            "bullets", "项目符号", lambda: self.editor.insert_bullet_list())
        self.act_undo = self._icon_action("undo", "撤销", lambda: self.editor.undo())
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_redo = self._icon_action("redo", "重做", lambda: self.editor.redo())
        self.act_redo.setShortcut(QKeySequence.StandardKey.Redo)
        self.act_find = self._icon_action(
            "search", "在本文中查找…", lambda: self.find_current_document(), "Ctrl+F")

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

        self.act_export_markdown = self._icon_action(
            "markdown", "导出为 Markdown（.md）…", lambda: self.export_current_markdown())
        self.act_export_docx = self._icon_action(
            "word", "导出为 Word（.docx）…", lambda: self.export_current_docx())
        self.act_export_note = self._icon_action(
            "file-html", "导出为 HTML…", lambda: self.export_current_note())
        self.act_batch_export = self._icon_action(
            "batch", "批量导出…", lambda: self.batch_export(None))

        self.act_preview = QAction("在浏览器中预览", self)
        self.act_preview.triggered.connect(self.preview_current_note)

        for action in (
                self.act_new_note, self.act_new_group, self.act_save,
                self.act_close_tab, self.act_home, self.act_quit,
                self.act_shortcuts, self.act_settings, self.act_next_tab,
                self.act_prev_tab, self.act_bold, self.act_underline,
                self.act_insert_table, self.act_insert_image_row,
                self.act_insert_text_set, self.act_insert_cell_image,
                self.act_bullets, self.act_undo, self.act_redo, self.act_find,
                self.act_zoom_in, self.act_zoom_out, self.act_zoom_reset,
                self.act_page_width, self.act_fit_width,
                self.act_export_markdown, self.act_export_docx,
                self.act_export_note, self.act_batch_export, self.act_preview,
                self.act_cut, self.act_copy, self.act_paste, self.act_select_all):
            self.addAction(action)
        for action in self._tab_actions:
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
        self.toolbar.addAction(self.act_insert_text_set)
        self.toolbar.addAction(self.act_insert_cell_image)
        self.toolbar.addSeparator()
        self.toolbar.addAction(self.act_undo)
        self.toolbar.addAction(self.act_redo)

    def _make_action(self, text: str, slot) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(lambda _checked=False: slot())
        return action

    # ------------------------------------------------------------ 视图 / 标签
    def show_toast(self, text: str) -> None:
        if not text:
            return
        self.toast.setText(text)
        self.toast.adjustSize()
        self._position_toast()
        self.toast.show()
        self.toast.raise_()
        self._toast_timer.start()

    def _position_toast(self) -> None:
        if not hasattr(self, "toast") or self._central is None:
            return
        width = min(self.toast.width(), max(160, self._central.width() - 80))
        self.toast.resize(width, self.toast.heightForWidth(width) or 34)
        x = max(0, (self._central.width() - self.toast.width()) // 2)
        y = max(0, self._central.height() - self.toast.height() - 26)
        self.toast.move(x, y)

    def _refresh_nav_state(self) -> None:
        if not hasattr(self, "file_btn"):
            return
        self.file_btn.setChecked(self._current_view == "library")
        has_document = (self._current_view == "editor"
                        and self.current_note_id is not None)
        self.search_btn.setEnabled(has_document)
        self.export_btn.setEnabled(has_document)
        self._update_window_title()

    def _update_window_title(self) -> None:
        if self._current_view == "editor" and self.current_note_id is not None:
            title = self.title_edit.text().strip() or "未命名文档"
            self.setWindowTitle(f"{APP_TITLE} — {title}")
        else:
            self.setWindowTitle(f"{APP_TITLE} — 我的文件")

    def _select_home_tab(self) -> None:
        self._switching_tabs = True
        try:
            self.tabs.setCurrentIndex(0)
        finally:
            self._switching_tabs = False

    def _select_note_tab(self, note_id: int) -> None:
        index = self._find_tab(note_id)
        if index < 0:
            return
        self._switching_tabs = True
        try:
            self.tabs.setCurrentIndex(index)
        finally:
            self._switching_tabs = False

    def _find_tab(self, note_id: int) -> int:
        for index in range(1, self.tabs.count()):
            try:
                value = int(self.tabs.tabData(index))
            except (TypeError, ValueError):
                continue
            if value == int(note_id):
                return index
        return -1

    def _attach_tab_close(self, index: int, note_id: int) -> None:
        button = QToolButton(self.tabs)
        button.setObjectName("TabClose")
        button.setIcon(theme.icon("close", COLORS["text_faint"], 12))
        button.setIconSize(QSize(12, 12))
        button.setFixedSize(18, 18)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(lambda _checked=False, nid=note_id: self.close_note_tab(nid))
        self.tabs.setTabButton(index, QTabBar.RightSide, button)

    def _add_note_tab(self, note_id: int, title: str) -> int:
        existing = self._find_tab(note_id)
        if existing >= 0:
            self.tabs.setTabText(existing, title or "未命名文档")
            return existing
        index = self.tabs.addTab(title or "未命名文档")
        self.tabs.setTabData(index, int(note_id))
        self._attach_tab_close(index, int(note_id))
        return index

    def _sync_tab_title(self, note_id: int, title: str) -> None:
        index = self._find_tab(note_id)
        if index >= 0:
            self.tabs.setTabText(index, title or "未命名文档")

    def _on_tab_changed(self, index: int) -> None:
        if self._switching_tabs:
            return
        if index <= 0:
            self.show_home()
            return
        try:
            note_id = int(self.tabs.tabData(index))
        except (TypeError, ValueError):
            return
        self.open_note(note_id, from_tab=True)

    def _on_tab_clicked(self, index: int) -> None:
        if index == 0 and self._current_view == "library" and self.library.mode == "folder":
            self.show_home()

    def activate_tab(self, index: int) -> None:
        if self.tabs.count() == 0:
            return
        index = max(0, min(index, self.tabs.count() - 1))
        self.tabs.setCurrentIndex(index)
        if index == 0:
            self.show_home()

    def cycle_tab(self, delta: int) -> None:
        count = self.tabs.count()
        if count <= 1:
            return
        index = (self.tabs.currentIndex() + delta) % count
        self.tabs.setCurrentIndex(index)
        if index == 0:
            self.show_home()

    def _remember_tab_state(self) -> None:
        if self.current_note_id is None:
            return
        try:
            cursor_pos = self.editor.textCursor().position()
            scroll = self.editor.verticalScrollBar().value()
        except RuntimeError:
            return
        self._tab_state[int(self.current_note_id)] = (int(cursor_pos), int(scroll))

    def _restore_tab_state(self, note_id: int) -> None:
        state = self._tab_state.get(int(note_id))
        if not state:
            return
        position, scroll = state
        limit = max(0, self.editor.document().characterCount() - 1)
        cursor = self.editor.textCursor()
        cursor.setPosition(max(0, min(position, limit)))
        self.editor.setTextCursor(cursor)
        self.editor.verticalScrollBar().setValue(scroll)
        QTimer.singleShot(0, lambda nid=note_id, value=scroll:
                          self._apply_tab_scroll(nid, value))

    def _apply_tab_scroll(self, note_id: int, value: int) -> None:
        if self.current_note_id == note_id and self._current_view == "editor":
            self.editor.verticalScrollBar().setValue(value)

    def _clear_editor(self) -> None:
        self.current_note_id = None
        self._loading = True
        try:
            self.title_edit.clear()
            self.editor.load_note(None, "")
        finally:
            self._loading = False
        self._dirty = False
        self._refresh_nav_state()

    def _remove_tab_widget(self, index: int) -> None:
        button = self.tabs.tabButton(index, QTabBar.RightSide)
        if button is not None:
            button.deleteLater()
        self.tabs.blockSignals(True)
        self.tabs.removeTab(index)
        self.tabs.blockSignals(False)

    def close_current_tab(self) -> None:
        index = self.tabs.currentIndex()
        if index <= 0:
            self.show_toast("当前没有可关闭的文档标签")
            return
        try:
            note_id = int(self.tabs.tabData(index))
        except (TypeError, ValueError):
            return
        self.close_note_tab(note_id)

    def close_note_tab(self, note_id: int, save: bool = True) -> None:
        index = self._find_tab(note_id)
        if index < 0:
            return
        was_home = self.tabs.currentIndex() == 0
        is_current = self.current_note_id == int(note_id)
        if is_current and save:
            if self.editor.active_row_id() is not None:
                self.editor.finish_row_edit()
            self._remember_tab_state()
            self.save_current()
        self._remove_tab_widget(index)
        if is_current:
            self._clear_editor()
            if was_home:
                if self.tabs.count():
                    self.tabs.blockSignals(True)
                    self.tabs.setCurrentIndex(0)
                    self.tabs.blockSignals(False)
                self.show_home()
            elif self.tabs.count() > 1:
                target = min(index, self.tabs.count() - 1)
                self.tabs.blockSignals(True)
                self.tabs.setCurrentIndex(target)
                self.tabs.blockSignals(False)
                self._on_tab_changed(target)
            else:
                if self.tabs.count():
                    self.tabs.blockSignals(True)
                    self.tabs.setCurrentIndex(0)
                    self.tabs.blockSignals(False)
                self.show_home()
        if self.tabs.count() == 1:
            self._select_home_tab()
        self._refresh_nav_state()

    # ------------------------------------------------------------ 会话恢复
    @staticmethod
    def _bool_setting(value, default: bool = True) -> bool:
        if value is None:
            return default
        return str(value).lower() not in ("false", "0", "no", "")

    def _initial_note_id(self) -> Optional[int]:
        last = self.settings.value("last_note_id")
        if last is not None:
            try:
                candidate = int(last)
                if self.db.get_note(candidate):
                    return candidate
            except (TypeError, ValueError):
                pass
        notes = self.db.list_notes()
        if notes:
            return int(notes[0]["id"])
        return None

    def _restore_session(self) -> None:
        restore = self._bool_setting(self.settings.value("restore_tabs", True), True)
        tab_ids: list[int] = []
        if restore:
            raw = self.settings.value("open_tabs", "")
            try:
                parsed = json.loads(raw) if isinstance(raw, str) and raw else raw
                if isinstance(parsed, list):
                    for value in parsed[:20]:
                        note_id = int(value)
                        if self.db.get_note(note_id) and note_id not in tab_ids:
                            tab_ids.append(note_id)
            except (TypeError, ValueError, json.JSONDecodeError):
                tab_ids = []
        for note_id in tab_ids:
            note = self.db.get_note(note_id)
            if note:
                self._add_note_tab(note_id, note["title"])
        active_id = 0
        if restore:
            try:
                active_id = int(self.settings.value("active_note_id", 0) or 0)
            except (TypeError, ValueError):
                active_id = 0
        if tab_ids and active_id == 0:
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(0)
            self.tabs.blockSignals(False)
            self._current_view = "home"
            self.stack.setCurrentWidget(self.library)
            self.library.show_overview()
            self._refresh_nav_state()
        elif tab_ids:
            if active_id not in tab_ids:
                active_id = tab_ids[0]
            self.open_note(active_id, force=True)
        else:
            note_id = self._initial_note_id()
            if note_id is not None:
                self.open_note(note_id, force=True)
            else:
                self.show_home()
        self.library.refresh()
        QTimer.singleShot(0, self._ensure_readable_zoom)

    # ------------------------------------------------------------ 打开 / 保存
    def open_note(self, note_id: int, force: bool = False,
                  from_tab: bool = False) -> None:
        try:
            note_id = int(note_id)
        except (TypeError, ValueError):
            return
        if note_id == self.current_note_id and not force:
            self._select_note_tab(note_id)
            if self._current_view != "editor":
                self.stack.setCurrentWidget(self.editor_pane)
                self._current_view = "editor"
                self._restore_tab_state(note_id)
            self._refresh_nav_state()
            self.update_status()
            return
        if self.editor.active_row_id() is not None:
            self.editor.finish_row_edit()
        self._remember_tab_state()
        self.save_current()
        note = self.db.get_note(note_id)
        if note is None:
            self.close_note_tab(note_id, save=False)
            self.show_toast("这个文档已经不存在")
            return
        self._loading = True
        try:
            self.current_note_id = note_id
            self.title_edit.setText(note["title"])
            self.editor.load_note(note_id, note["content_html"])
            self._dirty = False
        finally:
            self._loading = False
        self._add_note_tab(note_id, note["title"])
        self._select_note_tab(note_id)
        self.stack.setCurrentWidget(self.editor_pane)
        self._current_view = "editor"
        self._restore_tab_state(note_id)
        self._sync_format_actions()
        self.settings.setValue("last_note_id", note_id)
        self._refresh_nav_state()
        self.update_status()

    def _show_editor(self, visible: bool) -> None:
        if visible:
            self.stack.setCurrentWidget(self.editor_pane)
            self._current_view = "editor"
        else:
            self.stack.setCurrentWidget(self.library)
            self._current_view = "library"
        self._refresh_nav_state()

    def show_home(self) -> None:
        if self.editor.active_row_id() is not None:
            self.editor.finish_row_edit()
        self._remember_tab_state()
        self.save_current()
        self._select_home_tab()
        self._current_view = "home"
        self.stack.setCurrentWidget(self.library)
        self.library.show_overview()
        self._refresh_nav_state()
        self.update_status()

    def show_current_files(self) -> None:
        if self.editor.active_row_id() is not None:
            self.editor.finish_row_edit()
        folder_id = None
        if self._current_view == "editor" and self.current_note_id is not None:
            note = self.db.get_note(self.current_note_id)
            if note is not None:
                folder_id = note["group_id"]
        elif self._current_view == "library":
            folder_id = self.library.current_folder_id()
        self._remember_tab_state()
        self.save_current()
        self._select_home_tab()
        self._current_view = "library"
        self.stack.setCurrentWidget(self.library)
        self.library.show_folder(folder_id, show_tree=True)
        self._refresh_nav_state()
        self.update_status()

    def find_current_document(self) -> None:
        if self._current_view != "editor" or self.current_note_id is None:
            self.show_home()
            self.library.focus_search()
            return
        index = self._find_tab(self.current_note_id)
        if index < 0:
            self.show_toast("请先打开一篇文档")
            return
        self._select_note_tab(self.current_note_id)
        self.stack.setCurrentWidget(self.editor_pane)
        self._current_view = "editor"
        self._refresh_nav_state()
        QTimer.singleShot(0, self.find_bar.activate)

    def save_current(self, manual: bool = False) -> None:
        if self._loading or self.current_note_id is None:
            return
        note_id = self.current_note_id
        self.editor.flush_row_edit_changes()
        title = self.title_edit.text().strip() or "未命名文档"
        html = self.editor.to_canonical_html()
        text = self.editor.toPlainText()
        self.db.update_note(note_id, title, html, text)
        self._dirty = False
        self._sync_tab_title(note_id, title)
        self._update_window_title()
        self.settings.setValue("last_note_id", note_id)
        if manual:
            self.show_toast("已保存")

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        self._dirty = True
        self._autosave_timer.start()

    def _on_meta_changed(self, _text: str) -> None:
        if self._loading:
            return
        self._dirty = True
        self._autosave_timer.start()
        if self.current_note_id is not None:
            title = self.title_edit.text().strip() or "未命名文档"
            self._sync_tab_title(self.current_note_id, title)
            self._update_window_title()

    # ------------------------------------------------------------ 新建 / 文件夹
    def _default_folder(self) -> Optional[int]:
        if self._current_view == "library" and self.library.mode == "folder":
            return self.library.current_folder_id()
        if self._current_view == "editor" and self.current_note_id is not None:
            note = self.db.get_note(self.current_note_id)
            if note is not None:
                return note["group_id"]
        return None

    def new_note(self, folder_id=_DEFAULT_CONTEXT) -> None:
        if folder_id is _DEFAULT_CONTEXT:
            folder_id = self._default_folder()
        if folder_id is not None and not self.db.get_folder(int(folder_id)):
            folder_id = None
        if self.editor.active_row_id() is not None:
            self.editor.finish_row_edit()
        self.save_current()
        note_id = self.db.create_note(folder_id, title="未命名文档")
        self.open_note(note_id, force=True)
        self.title_edit.setFocus()
        self.title_edit.selectAll()
        self.library.refresh()
        self.show_toast("已新建文档")

    def new_group(self, parent_id=_DEFAULT_CONTEXT) -> None:
        if parent_id is _DEFAULT_CONTEXT:
            parent_id = self._default_folder()
        title = "新建大文件夹" if parent_id is None else "新建子文件夹"
        dialog = GroupNameDialog(self, title)
        while dialog.exec() == QDialog.Accepted:
            try:
                folder_id = self.db.create_group(dialog.name(), parent_id)
            except DuplicateNameError as exc:
                QMessageBox.warning(self, title, str(exc))
                dialog.edit.selectAll()
                dialog.edit.setFocus()
                continue
            self.library.refresh()
            self.show_toast(f"已新建文件夹：{dialog.name()}")
            return

    def rename_group(self, folder_id: int) -> None:
        folder = self.db.get_folder(folder_id)
        if not folder:
            return
        dialog = GroupNameDialog(self, "重命名文件夹", folder["name"])
        while dialog.exec() == QDialog.Accepted:
            try:
                self.db.rename_group(folder_id, dialog.name())
            except DuplicateNameError as exc:
                QMessageBox.warning(self, "重命名文件夹", str(exc))
                dialog.edit.selectAll()
                dialog.edit.setFocus()
                continue
            self.library.refresh()
            self._update_window_title()
            self.show_toast("文件夹已重命名")
            return

    def delete_group(self, folder_id: int) -> None:
        folder = self.db.get_folder(folder_id)
        if not folder:
            return
        answer = QMessageBox.question(
            self, "删除文件夹",
            f"确定删除文件夹“{folder['name']}”吗？\n"
            "里面的文档和子文件夹不会删除，会移动到上一级。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        current_folder = self.library.current_folder_id()
        self.db.delete_group(folder_id)
        if self.library.mode == "folder" and current_folder == folder_id:
            self.library.show_folder(folder.get("parent_id"), show_tree=True)
        else:
            self.library.refresh()
        self._update_window_title()
        self.show_toast("文件夹已删除，里面的内容已移到上一级")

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
            self._sync_tab_title(note_id, title)
            self._update_window_title()
        self.library.refresh()
        self.show_toast("文档已重命名")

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
        if self._find_tab(note_id) >= 0:
            self.close_note_tab(note_id, save=False)
        self.db.delete_note(note_id)
        self.library.refresh()
        self.show_toast(f"已删除文档：{note['title']}")

    def move_note(self, note_id: int, folder_id: Optional[int]) -> None:
        note = self.db.get_note(note_id)
        if not note or note["group_id"] == folder_id:
            return
        try:
            self.db.move_note(note_id, folder_id)
        except FolderMoveError as exc:
            QMessageBox.warning(self, "移动文档", str(exc))
            return
        self.library.refresh()
        self.show_toast("文档已移动")

    def move_folder(self, folder_id: int, parent_id: Optional[int]) -> None:
        folder = self.db.get_folder(folder_id)
        if not folder or folder.get("parent_id") == parent_id:
            return
        try:
            self.db.move_folder(folder_id, parent_id)
        except (FolderMoveError, DuplicateNameError) as exc:
            QMessageBox.warning(self, "移动文件夹", str(exc))
            return
        self.library.refresh()
        self.show_toast("文件夹已移动")

    def _pick_move_target(self, note_id: Optional[int] = None,
                          folder_id: Optional[int] = None) -> None:
        if note_id is not None:
            note = self.db.get_note(note_id)
            if not note:
                return
            current = note["group_id"]
            dialog = FolderPickerDialog(self.db, "移动文档", current, parent=self)
            if dialog.exec() != QDialog.Accepted:
                return
            target = dialog.selected_folder_id()
            if target != current:
                self.move_note(note_id, target)
            return
        if folder_id is not None:
            folder = self.db.get_folder(folder_id)
            if not folder:
                return
            current = folder.get("parent_id")
            dialog = FolderPickerDialog(
                self.db, "移动文件夹", current, exclude_folder_id=folder_id, parent=self)
            if dialog.exec() != QDialog.Accepted:
                return
            target = dialog.selected_folder_id()
            if target != current:
                self.move_folder(folder_id, target)

    def _on_item_dropped(self, kind: str, item_id, target_id) -> None:
        try:
            target_id = int(target_id) if target_id is not None else None
        except (TypeError, ValueError):
            target_id = None
        if kind == "note":
            self.move_note(int(item_id), target_id)
        elif kind == "folder":
            self.move_folder(int(item_id), target_id)

    def _on_note_context_menu(self, note_id: int, global_pos) -> None:
        note = self.db.get_note(note_id)
        if not note:
            return
        menu = QMenu(self)
        menu.addAction(self._make_action("打开", lambda: self.open_note(note_id)))
        menu.addAction(self._make_action(
            "在文件夹中显示", lambda: self._show_folder_for_note(note)))
        menu.addAction(self._make_action("重命名…", lambda: self.rename_note(note_id)))
        menu.addAction(self._make_action(
            "移动到文件夹…", lambda: self._pick_move_target(note_id=note_id)))
        export_menu = menu.addMenu(theme.icon("export", COLORS["text_muted"], 16), "导出")
        export_menu.addAction(self._make_action(
            "Markdown（.md）…", lambda: self.export_note_markdown(note_id)))
        export_menu.addAction(self._make_action(
            "Word（.docx）…", lambda: self.export_note_docx(note_id)))
        export_menu.addAction(self._make_action(
            "HTML（.html）…", lambda: self.export_note_html(note_id)))
        menu.addSeparator()
        menu.addAction(self._icon_action(
            "trash", "删除文档", lambda: self.delete_note(note_id)))
        menu.exec(global_pos)

    def _show_folder_for_note(self, note: dict) -> None:
        self._remember_tab_state()
        self.save_current()
        self._select_home_tab()
        self._current_view = "library"
        self.stack.setCurrentWidget(self.library)
        self.library.show_folder(note.get("group_id"), show_tree=True)
        self._refresh_nav_state()

    def _on_folder_context_menu(self, folder_id, global_pos) -> None:
        folder = self.db.get_folder(folder_id) if folder_id is not None else None
        menu = QMenu(self)
        if folder is not None:
            menu.addAction(self._make_action(
                "打开文件夹", lambda: self.library.show_folder(int(folder["id"]), True)))
            menu.addAction(self._make_action(
                "在这里新建文档", lambda: self.new_note(int(folder["id"]))))
            menu.addAction(self._make_action(
                "新建子文件夹…", lambda: self.new_group(int(folder["id"]))))
            menu.addSeparator()
            menu.addAction(self._make_action(
                "重命名…", lambda: self.rename_group(int(folder["id"]))))
            menu.addAction(self._make_action(
                "移动到文件夹…", lambda: self._pick_move_target(
                    folder_id=int(folder["id"]))))
            menu.addSeparator()
            menu.addAction(self._icon_action(
                "trash", "删除文件夹", lambda: self.delete_group(int(folder["id"]))))
        else:
            menu.addAction(self._make_action(
                "新建文档", lambda: self.new_note(None)))
            menu.addAction(self._make_action(
                "新建大文件夹…", lambda: self.new_group(None)))
            menu.addSeparator()
            menu.addAction(self._make_action(
                "批量导出全部文件…", lambda: self.batch_export(None)))
        menu.exec(global_pos)

    # ------------------------------------------------------------ 侧栏入口
    def show_export_menu(self) -> None:
        if self._current_view != "editor" or self.current_note_id is None:
            self.show_toast("请先打开一篇文档")
            return
        menu = QMenu(self)
        menu.addAction(self.act_export_markdown)
        menu.addAction(self.act_export_docx)
        menu.addAction(self.act_export_note)
        menu.addSeparator()
        menu.addAction(self.act_batch_export)
        point = self.export_btn.mapToGlobal(QPoint(0, self.export_btn.height()))
        menu.exec(point)

    def show_shortcuts(self) -> None:
        ShortcutsDialog(self).exec()

    def show_settings(self) -> None:
        if self._settings_dialog is not None:
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dialog = SettingsDialog(
            self.settings, self.data_dir, APP_VERSION,
            self.editor.page_width(), self.editor.fit_to_window(), self)
        dialog.pageWidthChanged.connect(self.set_page_width)
        dialog.fitWidthChanged.connect(self.set_fit_width)
        dialog.openDataDirRequested.connect(self.open_data_dir)
        dialog.changeDataDirRequested.connect(self.change_data_dir)
        dialog.backupRequested.connect(self.backup_zip)
        dialog.exportAllRequested.connect(self.export_json)
        dialog.importRequested.connect(self.import_json)
        dialog.cleanupRequested.connect(self.cleanup_images)
        dialog.statsRequested.connect(self.show_stats)
        dialog.customPageWidthRequested.connect(self.choose_page_width)
        self._settings_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._settings_dialog = None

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
        self._update_window_title()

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
            self.show_toast(f"已在单元格插入 {inserted} 张图片")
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
            self.show_toast(f"图片尺寸已设为 {new_width} × {new_height} 像素")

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
        self.show_toast("页面宽度已随窗口自适应" if enabled else "页面宽度已固定")

    def _ensure_readable_zoom(self) -> None:
        """启动时若窗口太窄导致字号偏小，就把窗口撑到 100% 所需的宽度。

        窗口本身已经足够宽时只保留用户上次的窗口宽度，不再为了“刚好 100%”把窗口缩窄；
        新界面的大文件夹总览需要完整的横向空间。
        """
        if self.isMaximized() or self.isFullScreen():
            return
        if self._zoom_for_width(self.width()) >= 0.95:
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

    def choose_page_width(self) -> None:
        dialog = PageWidthDialog(self.editor.page_width(),
                                 self._settings_dialog or self)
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
            self.show_toast("已选中图片：可拖动四角缩放，或右键精确设置尺寸")

    def update_zoom_status(self) -> None:
        """界面不再保留状态栏；缩放信息由“设置”和实际显示体现。"""

    def _text_min_width(self) -> int:
        page_display = int(round(self.editor.page_width() * MIN_ZOOM))
        return self._page_chrome() + self._pane_margins() + page_display

    def _apply_min_width(self) -> None:
        needed = max(MIN_WINDOW_WIDTH, self._text_min_width() + RAIL_WIDTH + 20)
        self.setMinimumWidth(max(720, int(needed)))

    def _sidebar_width(self) -> int:
        """左侧功能栏占的总宽度。"""
        return RAIL_WIDTH + 1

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
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_page_width()
        if hasattr(self, "toast") and self.toast.isVisible():
            self._position_toast()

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
        self._reset_workspace_after_import()
        notes = self.db.list_notes()
        if notes:
            self.open_note(int(notes[0]["id"]), force=True)
        else:
            self.show_home()
        QMessageBox.information(
            self, "导入数据",
            f"导入完成：新增 {result['notes']} 篇文档、{result.get('folders', result['groups'])} 个文件夹。",
        )

    def _reset_workspace_after_import(self) -> None:
        """导入（尤其是覆盖导入）后，旧标签指向的文档可能已经不存在。"""
        if self.editor.active_row_id() is not None:
            self.editor.finish_row_edit()
        self._loading = True
        try:
            self.current_note_id = None
            self.title_edit.clear()
            self.editor.load_note(None, "")
        finally:
            self._loading = False
        while self.tabs.count() > 1:
            self._remove_tab_widget(self.tabs.count() - 1)
        self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(0)
        self.tabs.blockSignals(False)
        self._current_view = "home"
        self.stack.setCurrentWidget(self.library)
        self.library.show_overview()
        self._refresh_nav_state()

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

    @staticmethod
    def _safe_filename(title: str, extension: str) -> str:
        stem = re.sub(r'[\\/:*?"<>|]+', "_", (title or "").strip()) or "note"
        return f"{stem}.{extension}"

    @staticmethod
    def _unique_export_path(directory: str, filename: str) -> str:
        base, extension = os.path.splitext(filename)
        candidate = os.path.join(directory, filename)
        index = 2
        while os.path.exists(candidate):
            candidate = os.path.join(directory, f"{base}_{index}{extension}")
            index += 1
        return candidate

    def export_note_markdown(self, note_id: Optional[int] = None) -> None:
        note_id = note_id or self.current_note_id
        if note_id is None:
            self.show_toast("请先打开一篇文档")
            return
        self.save_current()
        note = self.db.get_note(note_id)
        if not note:
            return
        default = os.path.join(self.data_dir, self._safe_filename(note["title"], "md"))
        path, _ = QFileDialog.getSaveFileName(
            self, "导出为 Markdown", default, "Markdown 文件 (*.md)")
        if not path:
            return
        try:
            export_note_to_markdown(self.db, note_id, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "导出 Markdown", f"导出失败：{exc}")
            return
        QMessageBox.information(
            self, "导出 Markdown",
            f"已导出为 Markdown：\n{path}\n\n图片会放在同级的 “_assets” 文件夹里。")

    def export_current_markdown(self) -> None:
        self.export_note_markdown(self.current_note_id)

    def batch_export(self, folder_id: Optional[int] = None) -> None:
        self.save_current()
        dialog = BatchExportDialog(self.db, folder_id, docx_available(), self)
        if dialog.exec() != QDialog.Accepted:
            return
        export_format, include_subfolders = dialog.result_values()
        if folder_id is None:
            notes = self.db.list_notes()
        elif include_subfolders:
            notes = self.db.list_notes_in_tree(folder_id)
        else:
            notes = self.db.list_notes(folder_id)
        if not notes:
            QMessageBox.information(self, "批量导出", "这个范围内没有文档。")
            return
        if export_format == "docx" and not docx_available():
            QMessageBox.warning(self, "批量导出", "当前环境缺少 python-docx，无法导出 Word。")
            return
        directory = QFileDialog.getExistingDirectory(self, "选择导出目录", self.data_dir)
        if not directory:
            return
        progress = QProgressDialog(
            "正在导出…", "取消", 0, len(notes), self)
        progress.setWindowTitle("批量导出")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setValue(0)
        exported = 0
        errors: list[str] = []
        canceled = False
        for index, note in enumerate(notes, start=1):
            if progress.wasCanceled():
                canceled = True
                break
            progress.setLabelText(f"正在导出：{note.get('title') or '未命名文档'}")
            progress.setValue(index - 1)
            QApplication.processEvents()
            try:
                if export_format == "markdown":
                    filename = self._safe_filename(note.get("title") or "", "md")
                    target = self._unique_export_path(directory, filename)
                    export_note_to_markdown(self.db, int(note["id"]), target)
                elif export_format == "docx":
                    filename = self._safe_filename(note.get("title") or "", "docx")
                    target = self._unique_export_path(directory, filename)
                    export_note_to_docx(self.db, int(note["id"]), target)
                else:
                    filename = self._safe_filename(note.get("title") or "", "html")
                    target = self._unique_export_path(directory, filename)
                    self.write_note_html(int(note["id"]), target)
                exported += 1
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{note.get('title') or '未命名文档'}：{exc}")
        progress.setValue(len(notes))
        progress.close()
        if canceled:
            QMessageBox.information(
                self, "批量导出", f"已取消。已导出 {exported} 篇文档。")
            return
        message = f"批量导出完成：{exported} 篇文档。\n目录：{directory}"
        if errors:
            message += "\n\n以下文档导出失败：\n" + "\n".join(errors[:6])
            if len(errors) > 6:
                message += f"\n…另有 {len(errors) - 6} 篇失败"
        QMessageBox.information(self, "批量导出", message)

    def export_note_docx(self, note_id: Optional[int] = None) -> None:
        note_id = note_id or self.current_note_id
        if note_id is None:
            self.show_toast("请先打开一篇文档")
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
            f"文件夹数量：{stats.get('folders', stats['groups'])}\n"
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
            "五个固定功能块 + 多文档标签 + “我的文件”总览 + 无限层级文件夹；"
            "<b>图片行</b>是一整页宽的画布，可任意摆放多张图片"
            "（移动 / 拖四角或四边自由拉伸 / 旋转 / 调层级）；行高只由左侧上下拖动条改变，"
            "图片说明只在右键时查看和编辑；图片行直接在正文里就地编辑；表格内插图按单元格宽度自适应；"
            "支持粗体、下划线、四色文字、表格、固定页宽与整体缩放、"
            "Markdown / Word / HTML 导出、批量导出和全文搜索。<br><br>"
            f"数据目录：<br>{self.data_dir}",
        )

    # ------------------------------------------------------------ 状态/几何
    def update_status(self) -> None:
        self._update_window_title()
        self._refresh_nav_state()

    def _restore_geometry(self) -> None:
        screen = QApplication.primaryScreen()
        min_w = MIN_WINDOW_WIDTH
        if screen is not None:
            min_w = max(MIN_WINDOW_WIDTH, min(960, screen.availableGeometry().width() // 2))
        self.setMinimumSize(min_w, 420)
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            width, height = 1440, 900
            if screen is not None:
                available = screen.availableGeometry()
                width = max(MIN_WINDOW_WIDTH, min(width, available.width() - 60))
                height = max(640, min(height, available.height() - 60))
            self.resize(width, height)
        QTimer.singleShot(0, self._apply_min_width)

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            if self.editor.active_row_id() is not None:
                self.editor.finish_row_edit()
            if self._scale_timer is not None:
                self._scale_timer.stop()
            self._remember_tab_state()
            self.save_current()
            tab_ids = []
            for index in range(1, self.tabs.count()):
                try:
                    tab_ids.append(int(self.tabs.tabData(index)))
                except (TypeError, ValueError):
                    continue
            self.settings.setValue("open_tabs", json.dumps(tab_ids))
            active = 0
            if self.tabs.currentIndex() > 0:
                try:
                    active = int(self.tabs.tabData(self.tabs.currentIndex()))
                except (TypeError, ValueError):
                    active = 0
            self.settings.setValue("active_note_id", active)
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
