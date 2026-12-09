"""新界面用到的对话框：移动位置、批量导出、快捷键说明、设置。"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .database import Database
from .theme import COLORS


# ------------------------------------------------------------------ 移动位置
class FolderPickerDialog(QDialog):
    """选择文档 / 文件夹要移动到的目标目录。"""

    def __init__(self, db: Database, title: str, current_folder_id: Optional[int] = None,
                 exclude_folder_id: Optional[int] = None, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self._excluded = (db.descendant_folder_ids(exclude_folder_id, include_self=True)
                          if exclude_folder_id is not None else set())
        self._selected: Optional[int] = current_folder_id
        self.setWindowTitle(title)
        self.setMinimumSize(460, 520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        prompt = QLabel("选择目标位置：", self)
        prompt.setObjectName("PaneTitle")
        layout.addWidget(prompt)

        self.tree = QTreeWidget(self)
        self.tree.setObjectName("FolderTree")
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setAnimated(True)
        self.tree.itemClicked.connect(self._on_clicked)
        layout.addWidget(self.tree, 1)
        self._build()
        self._select(current_folder_id)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        ok = buttons.button(QDialogButtonBox.Ok)
        ok.setText("移动到这里")
        ok.setObjectName("Primary")
        ok.setCursor(Qt.PointingHandCursor)
        cancel = buttons.button(QDialogButtonBox.Cancel)
        cancel.setText("取消")
        cancel.setObjectName("Ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _build(self) -> None:
        self.tree.clear()
        root = QTreeWidgetItem(self.tree)
        root.setText(0, "我的文件")
        root.setIcon(0, theme.icon("home", COLORS["text_muted"], 16))
        root.setData(0, Qt.UserRole, None)
        root.setExpanded(True)
        self._add_children(root, None, set())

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
            if folder_id in self._excluded:
                item.setFlags(item.flags() & ~(Qt.ItemIsEnabled | Qt.ItemIsSelectable))
            self._add_children(item, folder_id, seen)

    def _select(self, folder_id: Optional[int]) -> None:
        item = self._find_item(folder_id)
        if item is None:
            return
        parent = item.parent()
        while parent is not None:
            parent.setExpanded(True)
            parent = parent.parent()
        self.tree.setCurrentItem(item)

    def _find_item(self, folder_id: Optional[int]) -> Optional[QTreeWidgetItem]:
        for index in range(self.tree.topLevelItemCount()):
            found = self._find_in(self.tree.topLevelItem(index), folder_id)
            if found is not None:
                return found
        return None

    def _find_in(self, item: QTreeWidgetItem,
                 folder_id: Optional[int]) -> Optional[QTreeWidgetItem]:
        if item.data(0, Qt.UserRole) == folder_id:
            return item
        for index in range(item.childCount()):
            found = self._find_in(item.child(index), folder_id)
            if found is not None:
                return found
        return None

    def _on_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        if not (item.flags() & Qt.ItemIsEnabled):
            return
        self._selected = item.data(0, Qt.UserRole)

    def selected_folder_id(self) -> Optional[int]:
        item = self.tree.currentItem()
        if item is None or not (item.flags() & Qt.ItemIsEnabled):
            return self._selected
        return item.data(0, Qt.UserRole)


# ------------------------------------------------------------------ 批量导出
class BatchExportDialog(QDialog):
    FORMATS = (
        ("markdown", "Markdown（.md）"),
        ("docx", "Word（.docx）"),
        ("html", "HTML（.html）"),
    )

    def __init__(self, db: Database, folder_id: Optional[int], word_available: bool,
                 parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.folder_id = folder_id
        self.setWindowTitle("批量导出")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(11)
        title = QLabel("批量导出", self)
        title.setObjectName("PaneTitle")
        layout.addWidget(title)
        scope = "全部文件" if folder_id is None else db.folder_path_text(folder_id)
        self.scope_label = QLabel(f"范围：{scope}", self)
        self.scope_label.setObjectName("PaneHint")
        layout.addWidget(self.scope_label)

        self.include_subfolders = QCheckBox("包含子文件夹中的文档", self)
        self.include_subfolders.setChecked(True)
        self.include_subfolders.setVisible(folder_id is not None)
        self.include_subfolders.toggled.connect(self._update_count)
        layout.addWidget(self.include_subfolders)

        row = QHBoxLayout()
        row.addWidget(QLabel("导出格式", self))
        self.format_combo = QComboBox(self)
        for key, label in self.FORMATS:
            self.format_combo.addItem(label, key)
        if not word_available:
            index = self.format_combo.findData("docx")
            if index >= 0:
                self.format_combo.model().item(index).setEnabled(False)
        row.addWidget(self.format_combo, 1)
        layout.addLayout(row)

        self.count_label = QLabel("", self)
        self.count_label.setObjectName("PaneHint")
        layout.addWidget(self.count_label)
        self._update_count()

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        ok = buttons.button(QDialogButtonBox.Ok)
        ok.setText("选择目录并导出")
        ok.setObjectName("Primary")
        ok.setCursor(Qt.PointingHandCursor)
        cancel = buttons.button(QDialogButtonBox.Cancel)
        cancel.setText("取消")
        cancel.setObjectName("Ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update_count()

    def _note_count(self) -> int:
        if self.folder_id is None:
            return self.db.count_notes()
        if self.include_subfolders.isChecked():
            return self.db.folder_note_count(self.folder_id, recursive=True)
        return self.db.folder_note_count(self.folder_id, recursive=False)

    def _update_count(self) -> None:
        count = self._note_count()
        self.count_label.setText(f"将导出 {count} 篇文档")
        button = self.findChild(QDialogButtonBox)
        if button is not None:
            button.button(QDialogButtonBox.Ok).setEnabled(count > 0)

    def result_values(self) -> tuple[str, bool]:
        return str(self.format_combo.currentData()), self.include_subfolders.isChecked()


# ------------------------------------------------------------------ 快捷键说明
class ShortcutsDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("快捷键说明")
        self.resize(650, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 14)
        layout.setSpacing(10)
        title = QLabel("快捷键说明", self)
        title.setObjectName("PaneTitle")
        layout.addWidget(title)
        browser = QTextBrowser(self)
        browser.setOpenExternalLinks(False)
        browser.setHtml(self._html())
        layout.addWidget(browser, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Close, self)
        close = buttons.button(QDialogButtonBox.Close)
        close.setText("关闭")
        close.setObjectName("Ghost")
        close.setCursor(Qt.PointingHandCursor)
        buttons.rejected.connect(self.reject)
        buttons.clicked.connect(lambda _button: self.accept())
        layout.addWidget(buttons)

    @staticmethod
    def _html() -> str:
        groups = [
            ("文件与标签页", [
                ("新建文档", "Ctrl+N"),
                ("新建文件夹", "Ctrl+Shift+N"),
                ("保存", "Ctrl+S"),
                ("关闭当前标签", "Ctrl+W"),
                ("切换到下一个 / 上一个标签", "Ctrl+Tab / Ctrl+Shift+Tab"),
                ("按顺序切换标签", "Ctrl+1 … Ctrl+9"),
                ("打开“我的文件”总览", "Ctrl+Shift+O"),
                ("退出程序", "Ctrl+Q"),
            ]),
            ("编辑与格式", [
                ("撤销 / 重做", "Ctrl+Z / Ctrl+Shift+Z"),
                ("粗体 / 下划线", "Ctrl+B / Ctrl+U"),
                ("在本文中查找", "Ctrl+F"),
                ("插入表格", "Ctrl+T"),
                ("插入图片行", "Ctrl+Shift+I"),
                ("插入文字集", "Ctrl+Shift+K"),
                ("完成图片行编辑", "Esc"),
            ]),
            ("视图", [
                ("放大 / 缩小", "Ctrl+= / Ctrl+-"),
                ("恢复 100%", "Ctrl+0"),
                ("翻页滚动", "PageUp / PageDown"),
            ]),
            ("工具", [
                ("快捷键说明", "F1"),
                ("设置", "Ctrl+,"),
            ]),
        ]
        rows = []
        for title, entries in groups:
            rows.append(f"<tr><td colspan='2' style='padding-top:14px;color:{COLORS['accent_text']};"
                        f"font-weight:600'>{title}</td></tr>")
            for name, key in entries:
                rows.append(
                    f"<tr><td style='padding:5px 12px 5px 2px'>{name}</td>"
                    f"<td style='padding:5px 2px;color:{COLORS['text_muted']}'>{key}</td></tr>")
        return (
            "<style>body{font-family:'Microsoft YaHei UI';font-size:10pt;}"
            "table{border-collapse:collapse;width:100%;}</style>"
            "<table>" + "".join(rows) + "</table>"
        )


# ------------------------------------------------------------------ 设置
class SettingsDialog(QDialog):
    restoreTabsChanged = Signal(bool)
    pageWidthChanged = Signal(int)
    fitWidthChanged = Signal(bool)
    openDataDirRequested = Signal()
    changeDataDirRequested = Signal()
    backupRequested = Signal()
    exportAllRequested = Signal()
    importRequested = Signal()
    cleanupRequested = Signal()
    statsRequested = Signal()
    customPageWidthRequested = Signal()

    def __init__(self, settings: QSettings, data_dir: str, version: str,
                 current_page_width: int, fit_width: bool, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("设置")
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 16)
        layout.setSpacing(12)
        title = QLabel("设置", self)
        title.setObjectName("PaneTitle")
        layout.addWidget(title)

        layout.addWidget(self._section("启动"))
        self.restore_tabs = QCheckBox("启动时恢复上次打开的文档标签", self)
        restore = str(settings.value("restore_tabs", True)).lower() not in (
            "false", "0", "no", "")
        self.restore_tabs.setChecked(restore)
        self.restore_tabs.toggled.connect(self._on_restore_tabs)
        layout.addWidget(self.restore_tabs)

        layout.addWidget(self._section("页面"))
        width_row = QHBoxLayout()
        width_row.addWidget(QLabel("页面宽度", self))
        self.width_combo = QComboBox(self)
        for value in (720, 820, 960, 1140):
            label = {720: "窄（720 px）", 820: "标准（820 px）",
                     960: "宽（960 px）", 1140: "超宽（1140 px）"}[value]
            self.width_combo.addItem(label, value)
        if int(current_page_width) not in (720, 820, 960, 1140):
            self.width_combo.addItem(f"自定义（{int(current_page_width)} px）",
                                     int(current_page_width))
        index = self.width_combo.findData(int(current_page_width))
        if index >= 0:
            self.width_combo.setCurrentIndex(index)
        self.width_combo.currentIndexChanged.connect(self._on_width)
        width_row.addWidget(self.width_combo, 1)
        custom_btn = QPushButton("自定义…", self)
        custom_btn.setObjectName("Ghost")
        custom_btn.setCursor(Qt.PointingHandCursor)
        custom_btn.clicked.connect(self.customPageWidthRequested.emit)
        width_row.addWidget(custom_btn)
        layout.addLayout(width_row)
        self.fit_width = QCheckBox("页面宽度自动适应窗口", self)
        self.fit_width.setChecked(bool(fit_width))
        self.fit_width.toggled.connect(self._on_fit)
        layout.addWidget(self.fit_width)

        layout.addWidget(self._section("数据"))
        path = QLabel(data_dir, self)
        path.setObjectName("PaneHint")
        path.setWordWrap(True)
        path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(path)
        data_row = QHBoxLayout()
        for text, signal in (
                ("打开数据目录", self.openDataDirRequested),
                ("更改数据目录", self.changeDataDirRequested),
                ("备份数据", self.backupRequested)):
            button = QPushButton(text, self)
            button.setObjectName("Ghost")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(signal.emit)
            data_row.addWidget(button)
        data_row.addStretch(1)
        layout.addLayout(data_row)
        data_row2 = QHBoxLayout()
        for text, signal in (
                ("导出全部数据", self.exportAllRequested),
                ("导入数据", self.importRequested),
                ("清理未使用数据", self.cleanupRequested),
                ("数据统计", self.statsRequested)):
            button = QPushButton(text, self)
            button.setObjectName("Ghost")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(signal.emit)
            data_row2.addWidget(button)
        data_row2.addStretch(1)
        layout.addLayout(data_row2)

        layout.addStretch(1)
        footer = QHBoxLayout()
        version_label = QLabel(f"版本 {version}", self)
        version_label.setObjectName("PaneHint")
        footer.addWidget(version_label)
        footer.addStretch(1)
        close = QPushButton("关闭", self)
        close.setObjectName("Primary")
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        layout.addLayout(footer)

    def _section(self, text: str) -> QWidget:
        host = QWidget(self)
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 8, 0, 0)
        label = QLabel(text, host)
        label.setObjectName("SectionTitle")
        row.addWidget(label)
        row.addSpacing(12)
        line = QFrame(host)
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet(f"background: {COLORS['border']}; max-height: 1px; border: none;")
        row.addWidget(line, 1)
        return host

    def _on_restore_tabs(self, checked: bool) -> None:
        self.settings.setValue("restore_tabs", bool(checked))
        self.restoreTabsChanged.emit(bool(checked))

    def _on_width(self) -> None:
        value = int(self.width_combo.currentData())
        self.settings.setValue("page_width", value)
        self.pageWidthChanged.emit(value)

    def _on_fit(self, checked: bool) -> None:
        self.settings.setValue("fit_width", bool(checked))
        self.fitWidthChanged.emit(bool(checked))
