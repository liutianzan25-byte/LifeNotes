"""文字集编辑窗口：标题 + 与正文一致的富文本编辑。"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .editor import NoteEditor


class TextSetEditor(QDialog):
    """编辑文字集的标题与内容（编辑规则与正文完全相同）。"""

    def __init__(self, html: str = "", title: str = "",
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("文字集")
        self.setStyleSheet(theme.stylesheet())
        self.resize(780, 580)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(QLabel("标题", self))
        self.title_edit = QLineEdit(self)
        self.title_edit.setText(title or "")
        title_row.addWidget(self.title_edit, 1)
        layout.addLayout(title_row)

        tools = QHBoxLayout()
        tools.setSpacing(4)
        for label, _tip, slot in (
            ("B", "粗体", lambda: self.editor.toggle_bold()),
            ("U", "下划线", lambda: self.editor.toggle_underline()),
        ):
            button = QToolButton(self)
            button.setText(label)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(slot)
            tools.addWidget(button)
        for _name, color in (("黑", "#000000"), ("红", "#d0021b"),
                            ("蓝", "#1a73e8"), ("绿", "#1e8e3e")):
            button = QToolButton(self)
            button.setIcon(theme.color_icon(color, 16))
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _c=False, col=color: self.editor.set_text_color(col))
            tools.addWidget(button)
        tools.addStretch(1)
        layout.addLayout(tools)

        self.editor = NoteEditor(None, self)
        self.editor.embed_mode = True
        self.editor.setObjectName("Body")
        self.editor.load_note(None, html or "")
        frame = QWidget(self)
        frame.setObjectName("PageCard")
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(20, 14, 20, 12)
        frame_layout.addWidget(self.editor, 1)
        layout.addWidget(frame, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        ok = buttons.button(QDialogButtonBox.Ok)
        ok.setText("完成")
        ok.setObjectName("Primary")
        cancel = buttons.button(QDialogButtonBox.Cancel)
        cancel.setText("取消")
        cancel.setObjectName("Ghost")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.title_edit.setFocus()

    def result_html(self) -> str:
        return self.editor.to_canonical_html()

    def result_title(self) -> str:
        return self.title_edit.text().strip()
