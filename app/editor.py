"""富文本编辑器：粗体 / 下划线 / 四色文字 / 表格 / 图片行 + 现代右键菜单。

主要能力
--------
* 图片行（image row）：整页宽的一块画布，里面可任意摆放多张图片，并给图片加“说明”；
  图片可移动 / 缩放 / 旋转；正文里以「一条占位图」的形式存在，插入后直接在同一位置
  页内编辑，不再弹独立窗口；正文里图片行的上 / 下边缘也可以直接拖动改高度。
* 正文内图片：表格单元格里可以插入图片（默认按单元格宽度自适应），
  普通图片仍可拖动四角缩放。
* 固定页宽 + 整体缩放：页宽是固定值，Ctrl+滚轮（或菜单）缩放时字体与图片按同比例变化，
  换行位置与相对排版保持不变；数据库里始终保存 100% 的规范 HTML。
"""

from __future__ import annotations

import re
from typing import Optional

from PySide6.QtCore import (
    QBuffer,
    QEasingCurve,
    QEvent,
    QIODevice,
    QMimeData,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QMouseEvent,
    QPainter,
    QPen,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFrameFormat,
    QTextImageFormat,
    QTextLength,
    QTextListFormat,
    QTextTable,
    QTextTableFormat,
)
from PySide6.QtWidgets import QApplication, QMenu, QTextEdit, QWidget

from .image_row import (
    DEFAULT_ROW_HEIGHT,
    DEFAULT_ROW_WIDTH,
    HEIGHT_HANDLE_HIT,
    HEIGHT_HANDLE_HIT_W,
    HEIGHT_HANDLE_W,
    ImageRowCanvas,
    ROW_URL_PREFIX,
    caption_of,
    display_height,
    display_scale,
    edit_caption_dialog,
    item_at,
    minimum_row_height,
    normalize_row,
    new_row,
    render_row,
    row_id_from_url,
)
from . import theme
from .imagelib import is_image_path, prepare_image_bytes
from .metrics import BODY_POINT_SIZE, px_to_rows, rows_to_px
from .scale import BODY_FONT_FAMILY, normalize_body_font, scale_html
from .text_set import (
    CARD_HEIGHT,
    CARD_WIDTH,
    TEXT_SET_RE,
    TEXT_SET_URL_PREFIX,
    card_size,
    pencil_rect,
    plain_text as text_set_plain_text,
    render_card,
)

IMAGE_URL_PREFIX = "lnimg://"
_IMAGE_RE = re.compile(r"lnimg://([A-Za-z0-9_\-]+)")
_ROW_RE = re.compile(r"lnrow://([A-Za-z0-9_\-]+)")
_SET_RE = TEXT_SET_RE
MIME_INTERNAL = "application/x-lifenotes"

# 判断“这段文字里有没有真正的内容”：空格、换行、零宽字符、&nbsp;(U+00A0) 都不算
_INVISIBLE_CHARS = "\u2029\n\r\t \u00a0\u200b\u2002\u2003\u3000"


def _visible_text(text: str) -> str:
    return (text or "").strip(_INVISIBLE_CHARS)

COLOR_BLACK = "#000000"
COLOR_RED = "#d0021b"
COLOR_BLUE = "#1a73e8"
COLOR_GREEN = "#1e8e3e"

DEFAULT_PAGE_WIDTH = 820          # 固定页宽（逻辑像素，接近 A4 在 96dpi 下的宽度）
BASE_POINT_SIZE = BODY_POINT_SIZE  # 100% 时的基准字号（缩放以它为准）
MIN_ZOOM = 0.5
MAX_ZOOM = 3.0
HANDLE_SIZE = 9                   # 图片缩放控制点尺寸
MIN_IMAGE_WIDTH = 32


class _RowOutsideClickFilter(QObject):
    """页内编辑图片行时监听应用级鼠标按下：点在画布外就结束编辑。

    单独用一个 QObject 做过滤器，避免覆盖 QTextEdit 自己的 `eventFilter()` 虚函数。
    """

    def __init__(self, editor: "NoteEditor") -> None:
        super().__init__(editor)
        self._editor = editor

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        editor = self._editor
        if editor._row_canvas is not None and event.type() == QEvent.MouseButtonPress:
            if (QApplication.activePopupWidget() is None
                    and QApplication.activeModalWidget() is None):
                # 用全局坐标判断“点是否落在画布内”，不能只看 watched：
                # Windows 上应用级过滤器收到的 watched 有时是 QWindow/其他控件，
                # 会把画布内点击误判成外部点击，导致刚进编辑就被关掉。
                inside = False
                global_pos = None
                widget = watched if isinstance(watched, QWidget) else None
                if widget is not None and editor._widget_in_row_canvas(widget):
                    inside = True
                elif isinstance(event, QMouseEvent):
                    global_pos = event.globalPosition().toPoint()
                    canvas = editor._row_canvas
                    if canvas is not None:
                        inside = canvas.rect().contains(
                            canvas.mapFromGlobal(global_pos))
                if not inside:
                    editor.finish_row_edit()
        return False


class NoteEditor(QTextEdit):
    """带图片缩放、并排插图、固定页宽整体缩放的富文本编辑器。"""

    insertTableRequested = Signal()
    insertImageRowRequested = Signal()
    insertCellImageRequested = Signal()
    imageRowActivated = Signal(str)          # 需要编辑图片行（空行 / 菜单里选择编辑）
    imageRowPreviewRequested = Signal(str, float, float)   # 双击图片行：预览(row_id, 行内 x, 行内 y)
    imageRowEdited = Signal(str, object)     # 页内编辑中：图片行数据变化（可延迟写库）
    imageRowEditFinished = Signal(str, object)   # 页内编辑结束：最终数据
    rowEditingChanged = Signal(bool)         # 进入 / 退出图片行页内编辑
    textSetActivated = Signal(str)           # 双击文字集：编辑
    insertTextSetRequested = Signal()        # 右键菜单：插入文字集
    imageSizeRequested = Signal()
    zoomChanged = Signal(float)
    zoomRequested = Signal(float)      # Ctrl+滚轮：把“想缩放”交给主窗口安排节奏（先撑外框/先缩内容）
    pageWidthChanged = Signal(int)
    layoutWidthChanged = Signal(int)
    imageSelectionChanged = Signal(bool)

    def __init__(self, db, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.db = db
        self.note_id: Optional[int] = None
        self._updating = False
        self._canonical_html = ""
        self._dirty_since_render = False
        self._zoom = 1.0
        self._page_width = DEFAULT_PAGE_WIDTH
        self._image_pos: Optional[int] = None
        self._resizing = False
        self._resize_start_pos = QPoint()
        self._resize_start_size = QSize()
        self._hover_handle = -1

        self.setObjectName("Body")
        self.setAcceptRichText(True)
        self.setAcceptDrops(True)
        self.setTabChangesFocus(False)
        self.setAutoFormatting(QTextEdit.AutoNone)
        self.setFrameShape(QTextEdit.NoFrame)
        self._base_point_size = BASE_POINT_SIZE
        font = QFont(BODY_FONT_FAMILY, 1)
        font.setPointSizeF(self._base_point_size)
        self.setFont(font)
        self.document().setDefaultFont(font)
        self.document().setDocumentMargin(4)
        self.document().setDefaultStyleSheet(
            "table { border-collapse: collapse; }"
            "td, th { padding: 5px; }"
        )
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self._normal_cursor_width = max(1, self.cursorWidth())
        self.embed_mode = False
        self._image_cache: set[str] = set()
        self._row_cache: dict[tuple, bool] = {}
        self._row_dpr = self.devicePixelRatioF()
        self._text_set_cache: dict[tuple[str, float], bool] = {}
        self._scroll_anim: Optional[QPropertyAnimation] = None
        self._fit_to_window = True
        self._render_factor = 1.0
        self._resize_render_timer = QTimer(self)
        self._resize_render_timer.setSingleShot(True)
        self._resize_render_timer.setInterval(160)
        self._resize_render_timer.timeout.connect(self._render_canonical)
        self.textChanged.connect(self._on_content_changed)
        self.cursorPositionChanged.connect(self._update_row_caret)
        # 图片行页内编辑：画布覆盖在占位图上方，滚动时跟着走
        self._row_canvas: Optional[ImageRowCanvas] = None
        self._row_canvas_id: Optional[str] = None
        self._row_canvas_row: Optional[dict] = None
        self._row_canvas_filter_installed = False
        self._row_click_filter: Optional[_RowOutsideClickFilter] = None
        # 正文里直接拖图片行上下边缘调高（不必先打开页内编辑器）
        self._row_resize_id: Optional[str] = None
        self._row_resize_edge: Optional[str] = None
        self._row_resize_row: Optional[dict] = None
        self._row_resize_hit: Optional[dict] = None
        self._row_resize_start_y = 0
        self._row_resize_start_height = 0
        self._row_resize_scale = 1.0
        self._row_resize_moved = False
        self._row_edge_hover: Optional[dict] = None
        self._row_marker_positions: list[int] = []
        self._row_marker_timer = QTimer(self)
        self._row_marker_timer.setSingleShot(True)
        self._row_marker_timer.setInterval(120)
        self._row_marker_timer.timeout.connect(self._rebuild_row_marker_positions)
        self._row_change_timer = QTimer(self)
        self._row_change_timer.setSingleShot(True)
        self._row_change_timer.setInterval(160)
        self._row_change_timer.timeout.connect(self._flush_row_canvas_changes)
        self.verticalScrollBar().valueChanged.connect(
            lambda _value: self._sync_row_canvas_geometry())
        self.horizontalScrollBar().valueChanged.connect(
            lambda _value: self._sync_row_canvas_geometry())
        self._apply_wrap()

    def _on_content_changed(self) -> None:
        """任何编辑（包括直接 insertText）都标记为「未保存」，重渲染前会先保存成规范 HTML。"""
        if not self._updating:
            self._dirty_since_render = True
            self._update_row_caret()
            if hasattr(self, "_row_marker_timer"):
                self._row_marker_timer.start()

    def _update_row_caret(self) -> None:
        """光标停在图片行 / 文字集卡片上时不显示闪烁光标（那里不能输入文字）。"""
        try:
            position = self.textCursor().position()
            on_object = any(
                self.is_row_image(pos) or self.is_text_set_image(pos)
                for pos in (position, position - 1)
            )
        except Exception:  # noqa: BLE001
            on_object = False
        width = 0 if on_object else self._normal_cursor_width
        if self.cursorWidth() != width:
            self.setCursorWidth(width)

    # ------------------------------------------------------------ 页面/缩放
    def page_width(self) -> int:
        return self._page_width

    def zoom(self) -> float:
        return self._zoom

    def fit_to_window(self) -> bool:
        return self._fit_to_window

    def set_fit_to_window(self, enabled: bool) -> None:
        """页面宽度是否「不超过窗口」：开启后永远不会出现横向滚动条。"""
        enabled = bool(enabled)
        if enabled == self._fit_to_window:
            return
        self._fit_to_window = enabled
        self._apply_wrap()
        self._render_canonical()

    def available_width(self) -> float:
        """正文可视宽度（扣掉文档边距）。"""
        width = float(self.viewport().width())
        return max(240.0, width - 2 * self.document().documentMargin())

    def layout_page_width(self) -> float:
        """实际用于排版的“页面宽度”（100% 基准，已考虑适应窗口）。"""
        if not self._fit_to_window:
            return float(self._page_width)
        target = self.available_width() / max(0.1, self._zoom)
        return max(240.0, min(float(self._page_width), target))

    def display_factor(self) -> float:
        """显示缩放系数：规范 HTML → 屏幕像素，用（页宽比例 × 缩放）统一换算。"""
        page = max(1.0, float(self._page_width))
        return (self.layout_page_width() / page) * self._zoom

    def effective_page_width(self) -> int:
        """当前显示状态下的页宽（已乘缩放比例，并考虑适应窗口）。"""
        return max(200, int(round(self.layout_page_width() * self._zoom)))

    def set_page_width(self, width: int, *, reflow: bool = True) -> None:
        width = max(320, min(2400, int(width)))
        if width == self._page_width:
            return
        self._page_width = width
        self._apply_wrap()
        if reflow:
            self._render_canonical()
        self.pageWidthChanged.emit(width)

    def set_zoom(self, zoom: float, *, reflow: bool = True) -> None:
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, float(zoom)))
        if abs(zoom - self._zoom) < 1e-6:
            return
        self._zoom = zoom
        self._apply_wrap()
        if reflow:
            self._render_canonical()
        self.zoomChanged.emit(zoom)

    def _apply_wrap(self) -> None:
        self.setLineWrapMode(QTextEdit.FixedPixelWidth)
        self.setLineWrapColumnOrWidth(self.effective_page_width())
        self._sync_scrollbars()

    def _sync_scrollbars(self) -> None:
        """页面已经按视口宽度收缩，正常情况下不该出现横向滚动条；只有强制固定页宽
        且窗口不够宽时才允许出现。"""
        wrap = int(self.lineWrapColumnOrWidth())
        margin = int(self.document().documentMargin()) * 2
        needed = wrap + margin + 4
        policy = Qt.ScrollBarAlwaysOff if self.viewport().width() >= needed \
            else Qt.ScrollBarAsNeeded
        if self.horizontalScrollBarPolicy() != policy:
            self.setHorizontalScrollBarPolicy(policy)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        before = self.lineWrapColumnOrWidth()
        self._apply_wrap()
        if self.lineWrapColumnOrWidth() != before:
            # 版面宽度变了：稍后再按新宽度重渲染（图片行等资源才会跟着缩放）
            self._resize_render_timer.start()
            self.layoutWidthChanged.emit(int(self.lineWrapColumnOrWidth()))

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.ScreenChangeInternal:
            dpr = self.devicePixelRatioF()
            if abs(dpr - self._row_dpr) > 1e-3:
                # 拖到缩放比不同的显示器：图片行位图得按新的设备像素比重画
                self._row_dpr = dpr
                self._row_cache.clear()
                self._resize_render_timer.start()

    def _apply_document_font(self) -> None:
        """把文档默认字号设为 基准字号 × 缩放。

        Qt 中「未显式设置字号」的文字（绝大多数正文、标题的 x-large 等相对字号）
        都跟随文档默认字体，因此改这里就能让整篇文字与图片同步缩放。
        """
        size = self._base_point_size * self._zoom
        # 全局样式表的 `* { font-size: 10pt }` 会在每次重新 polish 时把控件字体
        # 压回 10pt，并连带改写文档默认字体；控件级样式表优先级更高，钉住它。
        self.setStyleSheet(
            f'QTextEdit#Body {{ font-family: "{BODY_FONT_FAMILY}";'
            f" font-size: {size:g}pt; }}"
        )
        font = QFont(BODY_FONT_FAMILY, 1)
        font.setPointSizeF(size)
        self.setFont(font)
        self.document().setDefaultFont(font)

    def to_canonical_html(self) -> str:
        """把当前显示内容换算回 100% 比例的规范 HTML（用于保存/导出）。

        用「上次渲染时用的系数」来还原：窗口宽度变化会让显示系数改变，
        若用当前系数还原，已经渲染出来的内容就会越缩越偏。
        """
        factor = self._render_factor or 1.0
        if abs(factor - 1.0) < 1e-9:
            return normalize_body_font(self.toHtml())
        return normalize_body_font(scale_html(self.toHtml(), 1.0 / factor))

    def _render_canonical(self) -> None:
        """按当前缩放/页宽重新渲染。

        重新渲染前，如果用户在当前视图里改过内容，先把它换算回规范 HTML 再渲染，
        否则会把未保存的修改丢掉（窗口拖动、缩放都会触发重渲染）。
        """
        if self._row_canvas is not None:
            # 整篇要重排时，页内画布的几何位置会失效：先提交并退出编辑
            self.finish_row_edit()
        if self._dirty_since_render and (self.note_id is not None or self.embed_mode):
            self._canonical_html = self.to_canonical_html()
        cursor0 = self.textCursor()
        position = cursor0.position()
        had_selection = cursor0.hasSelection()
        sel_start, sel_end = cursor0.selectionStart(), cursor0.selectionEnd()
        scroll = self.verticalScrollBar().value()
        factor = self.display_factor()
        # 文档内容会被清空，资源缓存跟着作废
        self._image_cache.clear()
        self._row_cache.clear()
        self._text_set_cache.clear()
        self._updating = True
        try:
            self.clear()
            html = self._canonical_html or ""
            for image_id in set(_IMAGE_RE.findall(html)):
                self.register_image(image_id)
            self.register_row_resources(html)
            self.register_text_set_resources(html)
            self.setHtml(scale_html(html, factor))
            self._render_factor = factor
            self._apply_document_font()
            self.register_missing_images()
            self._normalize_text_set_heights()
            limit = max(0, self.document().characterCount() - 1)
            cursor = self.textCursor()
            if had_selection:
                # 重渲染不能把用户的选区弄没（否则紧接着的加粗/变色会落空）
                start = max(0, min(sel_start, limit))
                end = max(0, min(sel_end, limit))
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.KeepAnchor)
            else:
                cursor.setPosition(min(position, limit))
            self.setTextCursor(cursor)
            self.verticalScrollBar().setValue(scroll)
        finally:
            self._updating = False
        self._dirty_since_render = False
        self._clear_image_selection()
        self._sync_scrollbars()
        self._update_row_caret()
        self._rebuild_row_marker_positions()

    def _rebuild_row_marker_positions(self) -> None:
        """缓存图片行占位图下标，供 paintEvent 画上下拖动条时使用（避免每帧全文档扫描）。"""
        positions = []
        for position in self.image_positions(include_rows=True):
            if self.row_id_at(position):
                positions.append(position)
        self._row_marker_positions = positions
        self.viewport().update()

    def load_note(self, note_id: Optional[int], html: str) -> None:
        if self._row_canvas is not None:
            self.finish_row_edit()
        self.note_id = note_id
        self._canonical_html = normalize_body_font(html or "")
        self._dirty_since_render = False
        self._render_canonical()

    # ------------------------------------------------------------ 图片资源
    def register_image(self, image_id: str) -> bool:
        got = self.db.get_image(image_id)
        if not got:
            return False
        _mime, data = got
        image = QImage.fromData(data)
        if image.isNull():
            return False
        self.document().addResource(
            QTextDocument.ImageResource, QUrl(f"{IMAGE_URL_PREFIX}{image_id}"), image
        )
        return True

    def register_missing_images(self) -> int:
        count = 0
        for image_id in set(_IMAGE_RE.findall(self.toHtml())):
            if image_id in self._image_cache:
                continue
            if self.register_image(image_id):
                self._image_cache.add(image_id)
                count += 1
        if count:
            document = self.document()
            document.markContentsDirty(0, max(1, document.characterCount()))
        return count

    def image_by_id(self, image_id: str) -> Optional[QImage]:
        got = self.db.get_image(image_id)
        if not got:
            return None
        return QImage.fromData(got[1])

    def _store_image(self, mime: str, payload: bytes, image: QImage) -> QUrl:
        image_id = self.db.add_image(mime, payload)
        url = QUrl(f"{IMAGE_URL_PREFIX}{image_id}")
        self.document().addResource(QTextDocument.ImageResource, url, image)
        self._image_cache.add(image_id)
        return url

    def _fit_size(self, image: QImage, max_width: int) -> tuple[int, int]:
        width, height = image.width(), image.height()
        if width > max_width and width > 0:
            height = max(1, int(round(height * max_width / width)))
            width = max_width
        return width, height

    def _available_image_width(self) -> int:
        """插入正文图片时可用的最大宽度。

        在表格单元格里时按「单元格宽度」计算（3×3 的表格里就是页宽的 1/3 左右），
        避免一张图塞满整格把表格撑变形；不在表格里就按页宽算。
        """
        table = self.current_table()
        if table is not None:
            columns = max(1, table.columns())
            try:
                rect = self.document().documentLayout().frameBoundingRect(table)
                table_width = rect.width()
            except Exception:  # noqa: BLE001
                table_width = 0.0
            if table_width <= 0:
                table_width = float(self.lineWrapColumnOrWidth())
            padding = 5
            try:
                padding = max(0, table.format().cellPadding())
            except Exception:  # noqa: BLE001
                pass
            cell_width = table_width / columns
            return max(48, int(cell_width - 2 * padding - 10))
        return max(240, self.lineWrapColumnOrWidth() - 64)

    def insert_image_bytes(self, data: bytes, echo: bool = False) -> bool:
        if self._row_canvas is not None:
            self.finish_row_edit()
        try:
            mime, payload = prepare_image_bytes(data)
        except ValueError:
            return False
        image = QImage.fromData(payload)
        if image.isNull():
            return False
        url = self._store_image(mime, payload, image)
        fmt = QTextImageFormat()
        fmt.setName(url.toString())
        width, height = self._fit_size(image, self._available_image_width())
        fmt.setWidth(width)
        fmt.setHeight(height)
        cursor = self.textCursor()
        cursor.insertImage(fmt)
        self.setTextCursor(cursor)
        self._mark_dirty()
        if echo:
            print(f"[LifeNotes] 已插入图片 ({width}x{height})")
        return True

    def insert_image_file(self, path: str) -> bool:
        try:
            with open(path, "rb") as fh:
                return self.insert_image_bytes(fh.read())
        except OSError:
            return False

    # ---------------------------------------------------------------- 图片行
    def _row_resource_scale(self, row: dict) -> float:
        """把图片行渲染成位图时用的比例：行宽 → 当前页宽（含缩放）。"""
        return display_scale(row, self.layout_page_width()) * self._zoom

    def _row_placeholder_size(self, row: dict) -> tuple[int, int]:
        """占位图在文档里的显示尺寸（显示像素）。"""
        width = int(round(self.layout_page_width() * self._zoom))
        height = int(round(display_height(row, self.layout_page_width()) * self._zoom))
        return width, height

    def _register_row_resource(self, row_id: str, row: dict, force: bool = False) -> bool:
        if not row:
            return False
        dpr = self.devicePixelRatioF()
        key = (row_id, round(self._row_resource_scale(row), 2), round(dpr, 2))
        if not force and key in self._row_cache:
            return True
        image = render_row(self.db, row, self._row_resource_scale(row),
                           device_pixel_ratio=dpr)
        if image.isNull():
            return False
        self.document().addResource(
            QTextDocument.ImageResource, QUrl(f"{ROW_URL_PREFIX}{row_id}"), image
        )
        self._row_cache[key] = True
        return True

    def register_row_resources(self, html: str) -> int:
        count = 0
        for row_id in set(_ROW_RE.findall(html or "")):
            row = self.db.get_image_row(row_id)
            if row and self._register_row_resource(row_id, row):
                count += 1
        return count

    def create_image_row(self, row: dict) -> Optional[str]:
        """在数据库里登记一条图片行，返回 row_id（不插入正文）。"""
        if self.note_id is None:
            return None
        data = normalize_row(row, self._page_width)
        data.pop("id", None)
        data.pop("note_id", None)
        return self.db.create_image_row(self.note_id, data)

    def insert_row_placeholder(self, row_id: str, row: dict) -> bool:
        """把一条图片行的占位图插到光标处（显示尺寸 = 页宽 × 行高）。

        图片行是整页宽的一条，让它独占一行，别和文字 / 卡片挤在一起。
        """
        if self._row_canvas is not None:
            self.finish_row_edit()
        self._register_row_resource(row_id, row)
        cursor = self.textCursor()
        if not cursor.atBlockStart() or cursor.block().length() > 1:
            cursor.movePosition(QTextCursor.EndOfBlock)
            cursor.insertBlock()
            self.setTextCursor(cursor)
        width, height = self._row_placeholder_size(row)
        fmt = QTextImageFormat()
        fmt.setName(f"{ROW_URL_PREFIX}{row_id}")
        fmt.setWidth(width)
        fmt.setHeight(height)
        cursor.insertImage(fmt)
        self.setTextCursor(cursor)
        self._mark_dirty()
        return True

    def insert_image_row(self, row: Optional[dict] = None) -> Optional[str]:
        """一步到位：登记 + 插入占位图，返回 row_id。"""
        if self._row_canvas is not None:
            self.finish_row_edit()
        data = normalize_row(row or new_row(self._page_width, DEFAULT_ROW_HEIGHT),
                             self._page_width)
        data["width"] = int(self._page_width)
        row_id = self.create_image_row(data)
        if row_id is None:
            return None
        self.insert_row_placeholder(row_id, data)
        return row_id

    def edit_row_caption(self, row_id: str, index: int) -> bool:
        """正文里右键图片：查看 / 编辑该图片的说明（说明不参与正文渲染）。"""
        row = self.db.get_image_row(row_id)
        if not row:
            return False
        row = normalize_row(row, self._page_width)
        items = row.get("items") or []
        if not 0 <= index < len(items):
            return False
        if not edit_caption_dialog(self, items[index]):
            return False
        self.db.update_image_row(row_id, row)
        self._register_row_resource(row_id, row, force=True)
        position = self.row_position(row_id)
        if position is not None:
            self._apply_row_placeholder_size(row_id, row)
        self.viewport().update()
        self._mark_dirty()
        return True

    def refresh_image_row(self, row_id: str) -> bool:
        """图片行内容被编辑后：重渲染资源并更新占位图尺寸。"""
        if self._row_canvas is not None and self._row_canvas_id == row_id:
            # 正在页内编辑：画布自己实时绘制，结束时统一重渲染
            return True
        row = self.db.get_image_row(row_id)
        if not row:
            return False
        self._register_row_resource(row_id, row, force=True)
        width, height = self._row_placeholder_size(row)
        for position in self.image_positions(include_rows=True):
            fmt = self._image_format(position)
            if fmt is None or fmt.name() != f"{ROW_URL_PREFIX}{row_id}":
                continue
            cursor = QTextCursor(self.document())
            cursor.setPosition(position)
            cursor.movePosition(QTextCursor.NextCharacter, QTextCursor.KeepAnchor)
            new_fmt = fmt
            new_fmt.setWidth(width)
            new_fmt.setHeight(height)
            cursor.setCharFormat(new_fmt)
            self._mark_dirty()
            return True
        return False

    def row_id_at(self, position: Optional[int]) -> Optional[str]:
        fmt = self._image_format(position)
        if fmt is None or not fmt.name().startswith(ROW_URL_PREFIX):
            return None
        return row_id_from_url(fmt.name())

    def is_row_image(self, position: Optional[int]) -> bool:
        return self.row_id_at(position) is not None

    def delete_image_row_at(self, position: Optional[int]) -> bool:
        row_id = self.row_id_at(position)
        if not row_id:
            return False
        if self._row_canvas is not None:
            self.finish_row_edit()
        cursor = QTextCursor(self.document())
        cursor.setPosition(position)
        cursor.movePosition(QTextCursor.NextCharacter, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        self.db.delete_image_row(row_id)
        self._mark_dirty()
        return True

    # ------------------------------------------------------- 图片行页内编辑
    def row_position(self, row_id: str) -> Optional[int]:
        """图片行占位图在文档里的字符下标。"""
        for position in self.image_positions(include_rows=True):
            if self.row_id_at(position) == row_id:
                return position
        return None

    def active_row_id(self) -> Optional[str]:
        return self._row_canvas_id or self._row_resize_id

    def begin_row_edit(self, row_id: str, *, select_index: Optional[int] = None,
                       focus_caption_index: Optional[int] = None,
                       add_caption_index: Optional[int] = None,
                       _attempt: int = 0) -> bool:
        """在正文原来的位置就地编辑一条图片行。

        画布是 `viewport()` 的子控件，几何位置和正文里的占位图完全重合；滚动 / 缩放时
        按占位图矩形重新贴合。编辑过程中直接改内存里的行数据，结束时再重渲染占位图。
        """
        if self._row_resize_id is not None:
            self._finish_row_height_drag()
        if not row_id:
            return False
        if self._row_canvas is not None:
            if self._row_canvas_id != row_id:
                self.finish_row_edit()
            else:
                canvas = self._row_canvas
                canvas.setFocus()
                if add_caption_index is not None:
                    QTimer.singleShot(0, lambda c=canvas, i=add_caption_index:
                                      c.add_caption(i) if self._row_canvas is c else None)
                elif focus_caption_index is not None:
                    QTimer.singleShot(0, lambda c=canvas, i=focus_caption_index:
                                      c.begin_caption_edit(i) if self._row_canvas is c else None)
                elif select_index is not None:
                    canvas.select(select_index)
                return True

        row = self.db.get_image_row(row_id)
        if not row:
            return False
        row = normalize_row(row, self._page_width)
        # 打开编辑时尊重用户手动设置的高度，不自动撑高；内容超出就按当前高度裁切，
        # 需要放大时用户继续拖左侧拖动条即可。
        # 画布高度始终是整行：打开时把历史数据的零头抹平
        row["height"] = rows_to_px(px_to_rows(row["height"]))
        position = self.row_position(row_id)
        if position is None:
            return False
        self._apply_row_placeholder_size(row_id, row)
        rect = self.image_rect_at(position)
        if rect is None or rect.width() <= 0 or rect.height() <= 0:
            if _attempt < 3:
                QTimer.singleShot(
                    0, lambda: self.begin_row_edit(
                        row_id, select_index=select_index,
                        focus_caption_index=focus_caption_index,
                        add_caption_index=add_caption_index,
                        _attempt=_attempt + 1))
                return True
            return False

        scale = rect.width() / max(1.0, float(row.get("width") or DEFAULT_ROW_WIDTH))
        canvas = ImageRowCanvas(self.db, row, self.viewport(), scale=scale, inline=True)
        canvas.scroll_target = self
        canvas.setGeometry(rect)
        canvas.changed.connect(lambda c=canvas: self._on_row_canvas_changed(c))
        canvas.heightChanged.connect(
            lambda height, rid=row_id: self._on_row_canvas_height(rid, height))
        canvas.editingFinished.connect(lambda: self.finish_row_edit(restore_focus=True))
        canvas.show()
        canvas.raise_()
        canvas.setFocus()

        self._row_canvas = canvas
        self._row_canvas_id = row_id
        self._row_canvas_row = row
        self._row_change_timer.stop()
        self._install_row_canvas_filter()
        self.rowEditingChanged.emit(True)

        if add_caption_index is not None:
            QTimer.singleShot(0, lambda c=canvas, i=add_caption_index:
                              c.add_caption(i) if self._row_canvas is c else None)
        elif focus_caption_index is not None:
            QTimer.singleShot(0, lambda c=canvas, i=focus_caption_index:
                              c.begin_caption_edit(i) if self._row_canvas is c else None)
        elif select_index is not None:
            canvas.select(select_index)
        return True

    def _apply_row_placeholder_size(self, row_id: str, row: dict) -> bool:
        """只改占位图的 width/height（不重渲染位图），用于拖动高度时实时回流。"""
        position = self.row_position(row_id)
        if position is None:
            return False
        fmt = self._image_format(position)
        if fmt is None or fmt.name() != f"{ROW_URL_PREFIX}{row_id}":
            return False
        width, height = self._row_placeholder_size(row)
        if int(fmt.width() or 0) == width and int(fmt.height() or 0) == height:
            return False
        new_fmt = QTextImageFormat(fmt)
        new_fmt.setWidth(width)
        new_fmt.setHeight(height)
        cursor = QTextCursor(self.document())
        cursor.setPosition(position)
        cursor.movePosition(QTextCursor.NextCharacter, QTextCursor.KeepAnchor)
        cursor.setCharFormat(new_fmt)
        self._mark_dirty()
        return True

    def _sync_row_canvas_geometry(self) -> None:
        canvas = self._row_canvas
        if canvas is None:
            return
        position = self.row_position(self._row_canvas_id or "")
        if position is None:
            self.finish_row_edit()
            return
        rect = self.image_rect_at(position)
        if rect is None or rect.width() <= 0 or rect.height() <= 0:
            return
        row = canvas.row
        scale = rect.width() / max(1.0, float(row.get("width") or DEFAULT_ROW_WIDTH))
        canvas.set_scale(scale)
        if canvas.geometry() != rect:
            canvas.setGeometry(rect)
        canvas.show()
        canvas.raise_()

    def _on_row_canvas_changed(self, canvas: ImageRowCanvas) -> None:
        if canvas is not self._row_canvas:
            return
        self._row_canvas_row = canvas.row
        self._row_change_timer.start()

    def _on_row_canvas_height(self, row_id: str, height: int) -> None:
        if self._row_canvas is None or self._row_canvas_id != row_id:
            return
        row = self._row_canvas.row
        row["height"] = int(height)
        self._row_canvas_row = row
        self._apply_row_placeholder_size(row_id, row)
        QTimer.singleShot(0, self._sync_row_canvas_geometry)
        self._row_change_timer.start()

    def _flush_row_canvas_changes(self) -> None:
        if self._row_canvas is None or self._row_canvas_id is None:
            return
        row = normalize_row(self._row_canvas.row,
                            int(self._row_canvas.row.get("width") or self._page_width))
        self.imageRowEdited.emit(self._row_canvas_id, row)

    def flush_row_edit_changes(self) -> None:
        """把页内编辑 / 行高拖动中尚未写库的数据立刻交出去（Ctrl+S / 自动保存前调用）。"""
        if self._row_canvas is not None:
            self._row_change_timer.stop()
            self._flush_row_canvas_changes()
            return
        if self._row_resize_id is not None and self._row_resize_row is not None \
                and self._row_resize_moved:
            row = normalize_row(self._row_resize_row, self._page_width)
            self.imageRowEdited.emit(self._row_resize_id, row)

    def finish_row_edit(self, *, restore_focus: bool = False) -> None:
        """结束页内编辑 / 行高拖动：重渲染占位图、把最终数据交给主窗口保存。"""
        if self._row_resize_id is not None:
            self._finish_row_height_drag()
        canvas = self._row_canvas
        if canvas is None:
            return
        self._row_change_timer.stop()
        row = normalize_row(canvas.row,
                            int(canvas.row.get("width") or self._page_width))
        row["height"] = rows_to_px(px_to_rows(row["height"]))
        row_id = self._row_canvas_id or ""

        canvas.hide()
        canvas.setParent(None)
        canvas.deleteLater()
        self._row_canvas = None
        self._row_canvas_id = None
        self._row_canvas_row = None
        self._remove_row_canvas_filter()

        position = self.row_position(row_id) if row_id else None
        if position is not None:
            self._register_row_resource(row_id, row, force=True)
            self._apply_row_placeholder_size(row_id, row)
            self.viewport().update()
        self._mark_dirty()
        self.rowEditingChanged.emit(False)
        self.imageRowEditFinished.emit(row_id, row)
        if restore_focus:
            self.setFocus()

    def _install_row_canvas_filter(self) -> None:
        if self._row_canvas_filter_installed:
            return
        app = QApplication.instance()
        if app is not None:
            self._row_click_filter = _RowOutsideClickFilter(self)
            app.installEventFilter(self._row_click_filter)
            self._row_canvas_filter_installed = True

    def _remove_row_canvas_filter(self) -> None:
        if not self._row_canvas_filter_installed:
            return
        app = QApplication.instance()
        if app is not None and self._row_click_filter is not None:
            app.removeEventFilter(self._row_click_filter)
            self._row_click_filter.deleteLater()
        self._row_click_filter = None
        self._row_canvas_filter_installed = False

    def _widget_in_row_canvas(self, widget: Optional[QWidget]) -> bool:
        while widget is not None:
            if widget is self._row_canvas:
                return True
            widget = widget.parentWidget()
        return False

    # ------------------------------------------------ 正文里直接拖行高
    def _row_edit_button_rect(self, row_rect: QRect) -> QRect:
        """图片行右上角的「编辑」小按钮；跟着行一起滚动，不在视口边缘悬浮。"""
        return QRect(row_rect.right() - 54, row_rect.top() + 6, 48, 22)

    def _row_edit_button_visible(self, row_rect: QRect) -> bool:
        button = self._row_edit_button_rect(row_rect)
        return row_rect.contains(button) and self.viewport().rect().contains(button)

    def _row_edit_button_hit(self, pos: QPoint) -> Optional[str]:
        if self._row_canvas is not None:
            return None
        for position in self._row_marker_positions:
            row_id = self.row_id_at(position)
            if not row_id:
                continue
            rect = self.image_rect_at(position)
            if rect is None or not self._row_edit_button_visible(rect):
                continue
            if self._row_edit_button_rect(rect).adjusted(-2, -2, 2, 2).contains(pos):
                return row_id
        return None

    def _row_edge_hit(self, pos: QPoint) -> Optional[dict]:
        """光标是否落在某条图片行的上 / 下边缘（用于直接拖动改高度）。"""
        if self._row_canvas is not None:
            return None
        position = self.image_position_at(pos)
        if position is None:
            return None
        row_id = self.row_id_at(position)
        if not row_id:
            return None
        rect = self.image_rect_at(position)
        if rect is None or rect.width() <= 0 or rect.height() <= 0:
            return None
        # 只在行的左侧上 / 下两条专用拖动条上响应，避免抢走图片四角/正文点击
        if pos.x() < rect.left() - 2 or pos.x() > rect.left() + HEIGHT_HANDLE_HIT_W:
            return None
        if pos.y() <= rect.top() + HEIGHT_HANDLE_HIT:
            edge = "top"
        elif pos.y() >= rect.bottom() - HEIGHT_HANDLE_HIT:
            edge = "bottom"
        else:
            return None
        return {"row_id": row_id, "position": position, "rect": rect, "edge": edge}

    def _begin_row_height_drag(self, hit: dict, display_y: int) -> None:
        row = self.db.get_image_row(str(hit["row_id"]))
        if not row:
            return
        row = normalize_row(row, self._page_width)
        self._clear_image_selection()
        self._row_resize_id = str(hit["row_id"])
        self._row_resize_edge = str(hit["edge"])
        self._row_resize_row = row
        self._row_resize_hit = hit
        self._row_resize_start_y = int(display_y)
        self._row_resize_start_height = int(row.get("height") or DEFAULT_ROW_HEIGHT)
        self._row_resize_scale = float(row.get("width") or self._page_width) / max(
            1.0, float(hit["rect"].width()))
        self._row_resize_moved = False
        self._row_edge_hover = hit
        self.viewport().setCursor(Qt.SizeVerCursor)
        self.viewport().update()

    def _drag_row_height(self, pos: QPoint) -> None:
        row = self._row_resize_row
        if row is None or self._row_resize_id is None:
            return
        delta = (float(pos.y()) - float(self._row_resize_start_y)) * self._row_resize_scale
        if self._row_resize_edge == "top":
            raw = float(self._row_resize_start_height) - delta
        else:
            raw = float(self._row_resize_start_height) + delta
        height = rows_to_px(px_to_rows(raw))
        height = max(height, minimum_row_height(row))
        if height == int(row.get("height") or 0):
            return
        row["height"] = height
        self._row_resize_moved = True
        self._apply_row_placeholder_size(self._row_resize_id, row)
        # 拖动行高时立刻重渲染位图，正文里能看到图片被实时裁切 / 展开，
        # 而不是先看到一块空白或上一次的旧图。
        self._register_row_resource(self._row_resize_id, row, force=True)
        position = self.row_position(self._row_resize_id)
        if position is not None:
            self.document().markContentsDirty(position, position + 1)
        self.viewport().update()
        self._mark_dirty()

    def _finish_row_height_drag(self) -> None:
        row_id = self._row_resize_id
        row = self._row_resize_row
        moved = self._row_resize_moved
        self._row_resize_id = None
        self._row_resize_edge = None
        self._row_resize_row = None
        self._row_resize_hit = None
        self._row_resize_moved = False
        self._row_edge_hover = None
        self.viewport().unsetCursor()
        if row_id is None or row is None or not moved:
            self.viewport().update()
            return
        row = normalize_row(row, self._page_width)
        row["height"] = rows_to_px(px_to_rows(row["height"]))
        position = self.row_position(row_id)
        if position is not None:
            self._register_row_resource(row_id, row, force=True)
            self._apply_row_placeholder_size(row_id, row)
            self.viewport().update()
            self._mark_dirty()
            self.imageRowEditFinished.emit(row_id, row)
        else:
            self.viewport().update()

    def is_row_resizing(self) -> bool:
        return self._row_resize_id is not None

    # ---------------------------------------------------------------- 文字集
    def _text_set_resource_scale(self) -> float:
        """卡片位图分辨率：按当前显示比例 2 倍绘制，缩小显示时依然清晰。"""
        return max(0.6, self.display_factor() * 2.0)

    def _register_text_set_resource(self, set_id: str, force: bool = False) -> bool:
        if self.db is None:
            return False
        key = (set_id, round(self._text_set_resource_scale(), 2))
        if not force and key in self._text_set_cache:
            return True
        entry = self.db.get_text_set(set_id)
        if not entry:
            return False
        size = card_size()
        image = render_card(entry.get("title") or "",
                            text_set_plain_text(entry.get("html") or ""),
                            size.width(), size.height(), self._text_set_resource_scale())
        if image.isNull():
            return False
        self.document().addResource(
            QTextDocument.ImageResource, QUrl(f"{TEXT_SET_URL_PREFIX}{set_id}"), image
        )
        self._text_set_cache[key] = True
        return True

    def register_text_set_resources(self, html: str) -> int:
        count = 0
        for set_id in set(_SET_RE.findall(html or "")):
            if self._register_text_set_resource(set_id):
                count += 1
        return count

    def _normalize_text_set_heights(self) -> None:
        """把旧卡片（90px）的显示高度规整为固定 4 行。

        卡片宽度允许不同，高度按 120:80 的比例跟随宽度；只改当前显示文档，
        下次保存时自然写回规范 HTML。
        """
        for position in self.image_positions():
            fmt = self._image_format(position)
            if fmt is None or not fmt.name().startswith(TEXT_SET_URL_PREFIX):
                continue
            width = int(fmt.width() or 0)
            if width <= 0:
                continue
            height = max(20, int(round(width * CARD_HEIGHT / float(CARD_WIDTH))))
            if abs(int(fmt.height() or 0) - height) <= 1:
                continue
            new_fmt = QTextImageFormat(fmt)
            new_fmt.setHeight(height)
            cursor = QTextCursor(self.document())
            cursor.setPosition(position)
            cursor.setCharFormat(new_fmt)

    def _block_is_card_only(self, block) -> bool:
        """这个段落里是不是只有文字集卡片（没有其它文字）。

        注意：卡片之间的分隔空格存盘后会变成 `&nbsp;`（U+00A0），
        所以判断前要把它一起当空白处理，否则重新打开文档后这条规则就失效了。
        """
        has_card = False
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            if fragment.isValid():
                fmt = fragment.charFormat()
                if fmt.isImageFormat():
                    image_fmt = fmt.toImageFormat()
                    if image_fmt.name().startswith(TEXT_SET_URL_PREFIX):
                        has_card = True
                    else:
                        return False
                elif _visible_text(fragment.text()):
                    return False
            iterator += 1
        return has_card

    def insert_text_set_placeholder(self, set_id: str, card_width: int = 0) -> bool:
        """把文字集卡片插到光标处：卡片独占一行，连续插入可以并排。"""
        if self._row_canvas is not None:
            self.finish_row_edit()
        self._register_text_set_resource(set_id)
        cursor = self.textCursor()
        same_line = self._block_is_card_only(cursor.block())
        if not same_line:
            # 当前行还有别的文字：先另起一行再放卡片
            if not cursor.atBlockStart() or cursor.block().length() > 1:
                cursor.movePosition(QTextCursor.EndOfBlock)
                cursor.insertBlock()
            self.setTextCursor(cursor)
        else:
            # 同一行继续放卡片：留一个空格当间距，卡片不会粘在一起
            cursor.insertText(" ")
        size = card_size()
        base_w = int(card_width or size.width())
        display_w = max(80, int(round(base_w * self._zoom)))
        display_h = max(50, int(round(size.height() * display_w / float(max(1, base_w)))))
        fmt = QTextImageFormat()
        fmt.setName(f"{TEXT_SET_URL_PREFIX}{set_id}")
        fmt.setWidth(display_w)
        fmt.setHeight(display_h)
        cursor.insertImage(fmt)
        self.setTextCursor(cursor)
        self._mark_dirty()
        return True

    def refresh_text_set(self, set_id: str) -> bool:
        """文字集内容/标题改动后重画卡片。"""
        return self._register_text_set_resource(set_id, force=True)

    def text_set_id_at(self, position: Optional[int]) -> Optional[str]:
        fmt = self._image_format(position)
        if fmt is None:
            return None
        name = fmt.name()
        if not name.startswith(TEXT_SET_URL_PREFIX):
            return None
        return name[len(TEXT_SET_URL_PREFIX):]

    def is_text_set_image(self, position: Optional[int]) -> bool:
        return self.text_set_id_at(position) is not None

    def delete_text_set_at(self, position: Optional[int]) -> bool:
        set_id = self.text_set_id_at(position)
        if not set_id:
            return False
        if self._row_canvas is not None:
            self.finish_row_edit()
        cursor = QTextCursor(self.document())
        cursor.setPosition(position)
        cursor.movePosition(QTextCursor.NextCharacter, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        self.db.delete_text_set(set_id)
        self._mark_dirty()
        return True

    def insert_images_as_row(self, files: list[str], echo: bool = False) -> bool:
        """把多张图片做成一条图片行插入（旧脚本兼容：`insert_image_grid` 也走这里）。"""
        datas: list[bytes] = []
        for path in files:
            try:
                with open(path, "rb") as fh:
                    datas.append(fh.read())
            except OSError:
                continue
        return self.insert_image_datas_as_row(datas, echo=echo)

    def insert_image_datas_as_row(self, datas: list[bytes], echo: bool = False) -> bool:
        from .image_row import build_row_with_images

        if not datas or self.note_id is None:
            return False
        row = build_row_with_images(self.db, self._page_width, datas)
        if row is None:
            return False
        row_id = self.insert_image_row(row)
        if not row_id:
            return False
        if echo:
            print(f"[LifeNotes] 已创建图片行（{len(datas)} 张图片）")
        return True

    def insert_image_grid(self, items: list, per_row: int = 3, echo: bool = False) -> int:
        """兼容旧接口：现在等价于「把图片做成一条图片行」。"""
        files = [item for item in items if isinstance(item, str)]
        datas = [bytes(item) for item in items if not isinstance(item, str)]
        for path in files:
            with open(path, "rb") as fh:
                datas.append(fh.read())
        ok = self.insert_image_datas_as_row(datas, echo=echo)
        return (len(files) or len(datas)) if ok else 0

    # -------------------------------------------------------- 图片选择/缩放
    def _mark_dirty(self) -> None:
        self._dirty_since_render = True

    def image_position_at(self, pos: QPoint) -> Optional[int]:
        """返回视口坐标 pos 处图片的字符下标（图片本身占一个字符）。"""
        cursor = self.cursorForPosition(pos)
        candidate = cursor.position()
        for index in (candidate - 1, candidate):
            if self._is_image_index(index):
                return index
        return None

    def image_rect_at(self, position: Optional[int]) -> Optional[QRect]:
        if position is None or position < 0:
            return None
        fmt = self._image_format(position)
        if fmt is None:
            return None
        start_cursor = QTextCursor(self.document())
        start_cursor.setPosition(position)
        start_rect = self.cursorRect(start_cursor)
        end_cursor = QTextCursor(self.document())
        end_cursor.setPosition(position + 1)
        end_rect = self.cursorRect(end_cursor)
        width = end_rect.left() - start_rect.left()
        if width <= 0:
            width = int(fmt.width()) or 120
        height = int(fmt.height()) or int(fmt.width()) or 90
        return QRect(start_rect.left(), start_rect.top(), int(width), int(height))

    def _handle_rects(self, rect: QRect) -> list[QRect]:
        half = HANDLE_SIZE // 2
        points = [
            QPoint(rect.left(), rect.top()),
            QPoint(rect.right(), rect.top()),
            QPoint(rect.left(), rect.bottom()),
            QPoint(rect.right(), rect.bottom()),
        ]
        return [QRect(p.x() - half, p.y() - half, HANDLE_SIZE, HANDLE_SIZE) for p in points]

    def _handle_at(self, rect: QRect, pos: QPoint) -> int:
        for index, handle in enumerate(self._handle_rects(rect)):
            if handle.adjusted(-3, -3, 3, 3).contains(pos):
                return index
        return -1

    def selected_image_position(self) -> Optional[int]:
        if self._image_pos is None:
            return None
        return self._image_pos if self._is_scalable_image(self._image_pos) else None

    def image_positions(self, include_rows: bool = False) -> list[int]:
        """文档中所有图片的字符下标（按出现顺序；默认不含图片行占位图）。

        用「文本片段」遍历，而不是 cursor.charFormat() 扫描 —— 表格单元格边界上的
        换行符会继承相邻图片的格式，用 charFormat() 扫描会产生假阳性。
        """
        positions: list[int] = []
        block = self.document().begin()
        while block.isValid():
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid():
                    fmt = fragment.charFormat()
                    if fmt.isImageFormat():
                        for offset in range(max(1, fragment.length())):
                            index = fragment.position() + offset
                            if include_rows or not self.is_row_image(index):
                                positions.append(index)
                iterator += 1
            block = block.next()
        return positions

    def select_image_at(self, position: Optional[int]) -> bool:
        """选中指定下标的普通图片（用于菜单/测试）。"""
        if not self._is_scalable_image(position):
            return False
        self._select_image(position)
        return True

    def _clear_image_selection(self) -> None:
        if self._image_pos is not None:
            self._image_pos = None
            self.imageSelectionChanged.emit(False)
            self.viewport().update()

    def _select_image(self, position: int) -> None:
        self._image_pos = position
        cursor = QTextCursor(self.document())
        cursor.setPosition(position)
        self.setTextCursor(cursor)
        self.imageSelectionChanged.emit(True)
        self.viewport().update()

    def _set_image_size(self, position: Optional[int], width: int, height: int) -> bool:
        if not self._is_image_index(position):
            return False
        cursor = QTextCursor(self.document())
        cursor.setPosition(position)
        cursor.movePosition(QTextCursor.NextCharacter, QTextCursor.KeepAnchor)
        fmt = self._image_format(position)
        fmt.setWidth(int(width))
        fmt.setHeight(int(height))
        cursor.setCharFormat(fmt)
        self._mark_dirty()
        self.viewport().update()
        return True

    def _image_format(self, position: Optional[int]) -> Optional[QTextImageFormat]:
        """按下标读取图片格式。

        注意：QTextCursor.charFormat() 在「有选区」时返回的是选区起点前一个字符的格式，
        因此这里直接遍历文本片段，按下标精确判断，避免 Qt 的这套语义陷阱。
        """
        if position is None or position < 0:
            return None
        document = self.document()
        block = document.findBlock(position)
        if not block.isValid():
            return None
        if position >= block.position() + max(0, block.length() - 1):
            return None
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            if fragment.isValid() and fragment.position() <= position < (
                    fragment.position() + fragment.length()):
                fmt = fragment.charFormat()
                return fmt.toImageFormat() if fmt.isImageFormat() else None
            iterator += 1
        return None

    def _is_image_index(self, position: Optional[int]) -> bool:
        return self._image_format(position) is not None

    def _is_scalable_image(self, position: Optional[int]) -> bool:
        """可拖动四角缩放的普通图片。

        图片行占位图与文字集卡片由各自的编辑器管理，不参与普通图片缩放。
        """
        fmt = self._image_format(position)
        if fmt is None:
            return False
        name = fmt.name()
        return not (name.startswith(ROW_URL_PREFIX) or name.startswith(TEXT_SET_URL_PREFIX))

    def _image_id_of(self, fmt: QTextImageFormat) -> str:
        return fmt.name().replace(IMAGE_URL_PREFIX, "")

    def _height_for(self, fmt: QTextImageFormat, width: int) -> int:
        """按原始宽高比计算高度。"""
        image = self.image_by_id(self._image_id_of(fmt))
        if image is not None and image.width() > 0:
            return max(1, int(round(image.height() * width / image.width())))
        old_width = fmt.width() or width
        old_height = fmt.height() or width
        if old_width <= 0:
            return int(old_height)
        return max(1, int(round(old_height * width / old_width)))

    def scale_image_at(self, position: Optional[int], factor: float) -> bool:
        fmt = self._image_format(position)
        if fmt is None:
            return False
        width = max(MIN_IMAGE_WIDTH, int(round((fmt.width() or 120) * factor)))
        width = min(width, self.effective_page_width())
        return self._set_image_size(position, width, self._height_for(fmt, width))

    def fit_image_to_page(self, position: Optional[int], ratio: float = 1.0) -> bool:
        fmt = self._image_format(position)
        if fmt is None:
            return False
        width = max(MIN_IMAGE_WIDTH, int(self.effective_page_width() * ratio) - 24)
        return self._set_image_size(position, width, self._height_for(fmt, width))

    def set_image_width(self, position: Optional[int], width: int) -> bool:
        fmt = self._image_format(position)
        if fmt is None:
            return False
        width = max(MIN_IMAGE_WIDTH, min(int(width), self.effective_page_width() * 2))
        return self._set_image_size(position, width, self._height_for(fmt, width))

    def reset_image_size(self, position: Optional[int]) -> bool:
        fmt = self._image_format(position)
        if fmt is None:
            return False
        image = self.image_by_id(self._image_id_of(fmt))
        if image is None:
            return False
        width, height = self._fit_size(image, self.effective_page_width() - 24)
        return self._set_image_size(position, width, height)

    def image_current_size(self, position: Optional[int]) -> tuple[int, int]:
        fmt = self._image_format(position)
        if fmt is None:
            return (0, 0)
        return (int(fmt.width() or 0), int(fmt.height() or 0))

    def image_original_size(self, position: Optional[int]) -> tuple[int, int]:
        fmt = self._image_format(position)
        if fmt is None:
            return (0, 0)
        image = self.image_by_id(self._image_id_of(fmt))
        if image is None:
            return (int(fmt.width() or 0), int(fmt.height() or 0))
        return (image.width(), image.height())

    def delete_image_at(self, position: Optional[int]) -> bool:
        if not self._is_image_index(position):
            return False
        if self._row_canvas is not None:
            self.finish_row_edit()
        cursor = QTextCursor(self.document())
        cursor.setPosition(position)
        cursor.movePosition(QTextCursor.NextCharacter, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        self._mark_dirty()
        self._clear_image_selection()
        return True

    # -------------------------------------------------------- 鼠标交互/绘制
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._row_resize_id is not None:
            self._finish_row_height_drag()
        if event.button() == Qt.LeftButton:
            pos = event.position().toPoint()
            edit_button_row = self._row_edit_button_hit(pos)
            if edit_button_row:
                self.begin_row_edit(edit_button_row, select_index=0)
                event.accept()
                return
            edge_hit = self._row_edge_hit(pos)
            if edge_hit is not None:
                self._begin_row_height_drag(edge_hit, pos.y())
                event.accept()
                return
        if self._row_canvas is not None:
            # 只有点在画布矩形之外才结束编辑；画布内的点击即使被 QTextEdit
            # 收到，也不能误关掉编辑（否则一进去点图片就退出）。
            canvas = self._row_canvas
            global_pos = event.globalPosition().toPoint()
            if canvas.rect().contains(canvas.mapFromGlobal(global_pos)):
                event.accept()
                return
            self.finish_row_edit()
        if event.button() == Qt.LeftButton:
            pos = event.position().toPoint()
            position = self.image_position_at(pos)
            set_id = self.text_set_id_at(position) if position is not None else None
            if set_id:
                rect = self.image_rect_at(position)
                if rect is not None and self.pencil_hit(rect, pos):
                    # 点右上角的铅笔 = 进入文字集编辑
                    self.textSetActivated.emit(set_id)
                    event.accept()
                    return
            elif self.ensure_caret_below_object(pos):
                # 点在图片行 / 文字集下方：补一个新段落，直接开始写
                event.accept()
                return
            if position is not None and (self.is_row_image(position)
                                         or self.is_text_set_image(position)):
                # 图片行 / 文字集卡片：单击只做普通点击，不进入对象编辑；
                # 图片行通过右键「编辑图片行…」进入，双击图片行只查看图片。
                self._clear_image_selection()
                super().mousePressEvent(event)
                return
            if position is not None:
                self._select_image(position)
                rect = self.image_rect_at(position)
                if rect is not None and self._handle_at(rect, pos) >= 0:
                    self._resizing = True
                    self._resize_start_pos = pos
                    self._resize_start_size = QSize(rect.width(), rect.height())
                    event.accept()
                    return
            elif self._image_pos is not None:
                self._clear_image_selection()
        super().mousePressEvent(event)

    def _cursor_adjacent_to_card(self) -> bool:
        """光标是否紧挨着某张文字集卡片（卡片占一个字符位）。"""
        cursor = self.textCursor()
        if cursor.hasSelection():
            return False
        position = cursor.position()
        return self.is_text_set_image(position) or self.is_text_set_image(position - 1)

    def block_accepts_typing(self) -> bool:
        """当前光标位置能不能写文字（文字集那一行 / 卡片两侧都不行）。"""
        cursor = self.textCursor()
        if cursor.hasSelection():
            return True
        return not (self._block_is_card_only(cursor.block())
                    or self._cursor_adjacent_to_card())

    def inputMethodEvent(self, event) -> None:  # noqa: N802
        """中文输入法提交的文字也要挡住（它不经过 keyPressEvent）。"""
        if not self.block_accepts_typing():
            event.accept()
            return
        super().inputMethodEvent(event)

    def insertPlainText(self, text: str) -> None:  # noqa: N802
        """粘贴 / 程序插入的纯文本同样受“卡片行不写字”的限制。"""
        if (text or "").strip() and not self.block_accepts_typing():
            return
        super().insertPlainText(text)

    def insertFromMimeData(self, source: QMimeData) -> None:  # noqa: N802
        """往卡片行里粘贴：直接忽略（图片/文件的粘贴另有分支）。"""
        if not self.block_accepts_typing() and not source.hasImage():
            return
        self._insert_from_mime(source)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        """文字集那一行不接受文字编辑（卡片旁边打不进字），但可以另起一行。"""
        cursor = self.textCursor()
        blocks_space = (
            bool(event.text().strip())
            or event.key() in (Qt.Key_Backspace, Qt.Key_Delete)
        )
        plain_key = not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier))
        if blocks_space and plain_key and not cursor.hasSelection() \
                and not self.block_accepts_typing():
            event.accept()
            return
        # 光标停在图片行末尾就打字：先另起一行，文字不会挤在图片行里
        if (event.text() and event.text().strip() and not cursor.hasSelection()
                and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier))
                and self._block_ends_with_object(cursor.block())
                and cursor.position() >= cursor.block().position() + cursor.block().length() - 1):
            cursor.movePosition(QTextCursor.EndOfBlock)
            cursor.insertBlock()
            self.setTextCursor(cursor)
        super().keyPressEvent(event)

    def pencil_hit(self, rect: QRect, pos: QPoint) -> bool:
        """点是否落在卡片右上角的铅笔按钮上。"""
        if rect is None or rect.width() <= 0:
            return False
        scale = rect.width() / float(max(1, CARD_WIDTH))
        area = pencil_rect(CARD_WIDTH, CARD_HEIGHT)
        target = QRect(
            int(rect.left() + area.left() * scale),
            int(rect.top() + area.top() * scale),
            max(8, int(area.width() * scale)),
            max(8, int(area.height() * scale)),
        )
        return target.adjusted(-2, -2, 2, 2).contains(pos)

    def _block_ends_with_object(self, block) -> bool:
        """段落最后一个有效内容是不是图片行 / 文字集这类“对象”。"""
        last_is_object = False
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            if fragment.isValid():
                fmt = fragment.charFormat()
                if fmt.isImageFormat():
                    name = fmt.toImageFormat().name()
                    last_is_object = (name.startswith(ROW_URL_PREFIX)
                                      or name.startswith(TEXT_SET_URL_PREFIX))
                elif _visible_text(fragment.text()):
                    last_is_object = False
            iterator += 1
        return last_is_object

    def ensure_caret_below_object(self, pos: QPoint) -> bool:
        """点到图片行 / 文字集下方时把光标放到下一段，而不是贴到对象上。

        只有以下情况才补新段落：
        * 对象是文档最后一段，且点击位置在对象**下方**（不是点在对象本身上）；
        * 下面已经有一个空段落，则直接把光标放进空段落（不重复新建）。

        如果对象下面已经有正文，点击对象只做选择，绝不自动插新行，避免误触。
        """
        cursor = self.cursorForPosition(pos)
        block = cursor.block()
        if not block.isValid():
            return False
        if not (self._block_ends_with_object(block) or self._block_is_card_only(block)):
            return False

        # 点在对象本身（图片 / 卡片）上：不自动建行，交给正常选择逻辑
        position = self.image_position_at(pos)
        rect = self.image_rect_at(position) if position is not None else None
        if rect is not None and rect.adjusted(0, 0, 0, 1).contains(pos):
            return False

        next_block = block.next()
        if next_block.isValid():
            if next_block.length() <= 1:
                # 下面已有空段落：直接复用，不再多插一行
                target = QTextCursor(next_block)
                target.movePosition(QTextCursor.StartOfBlock)
                self.setTextCursor(target)
                return True
            # 下面已有内容：点击对象/下方都不自动建行
            return False

        # 对象是最后一段，且点在对象下方：补一个新段落
        target = QTextCursor(block)
        target.movePosition(QTextCursor.EndOfBlock)
        target.insertBlock()
        self.setTextCursor(target)
        return True

    def insert_block_below(self, position: Optional[int] = None) -> bool:
        """明确在某个对象的下方插入一行（右键菜单用，不受“下面已有文字”限制）。"""
        if position is None:
            position = self.textCursor().position()
        cursor = QTextCursor(self.document())
        cursor.setPosition(max(0, int(position)))
        block = cursor.block()
        if not block.isValid():
            return False
        target = QTextCursor(block)
        target.movePosition(QTextCursor.EndOfBlock)
        target.insertBlock()
        self.setTextCursor(target)
        return True

    def request_text_set_in_line(self, position: Optional[int] = None) -> bool:
        """在指定文字集所在的行尾再放一张卡片（该行不允许写文字，但可以加卡片）。"""
        if position is None:
            position = self.textCursor().position()
        cursor = QTextCursor(self.document())
        cursor.setPosition(max(0, int(position)))
        cursor.movePosition(QTextCursor.EndOfBlock)
        self.setTextCursor(cursor)
        self.insertTextSetRequested.emit()
        return True

    def row_hit_at(self, pos: QPoint) -> Optional[tuple[str, float, float]]:
        """视口坐标 → (row_id, 行内 x, 行内 y)；只有点在图片行上才有返回值。"""
        position = self.image_position_at(pos)
        row_id = self.row_id_at(position) if position is not None else None
        if not row_id:
            return None
        row = self.db.get_image_row(row_id)
        if not row:
            return None
        rect = self.image_rect_at(position)
        if rect is None or rect.width() <= 0:
            return None
        local_x = float(pos.x() - rect.left())
        local_y = float(pos.y() - rect.top())
        base = float(row.get("width") or 1)
        scale = base / float(rect.width())
        return row_id, local_x * scale, local_y * scale

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        """双击：图片行按其内容分流；文字集卡片只是卡片，别被 Qt 当成词选中（否则打字会把卡片替换掉）。"""
        point = event.position().toPoint()
        position = self.image_position_at(point)
        if position is not None and self.is_text_set_image(position):
            # 卡片本身不可编辑：双击卡片 = 编辑文字集（不再自动新建一行）
            cursor = self.textCursor()
            if cursor.hasSelection():
                cursor.clearSelection()
                self.setTextCursor(cursor)
            set_id = self.text_set_id_at(position)
            if set_id:
                self.textSetActivated.emit(set_id)
            event.accept()
            return
        if position is None and self.ensure_caret_below_object(point):
            event.accept()
            return
        hit = self.row_hit_at(point)
        if hit:
            row_id, local_x, local_y = hit
            row = self.db.get_image_row(row_id)
            if row is not None:
                row = normalize_row(row, self._page_width)
            if row is None:
                event.accept()
                return
            if not row.get("items"):
                # 空行双击不进入编辑（编辑走右键 / 右上角按钮）
                event.accept()
                return
            # 有图片时双击只查看大图；说明走右键菜单，不参与正文渲染
            self.imageRowPreviewRequested.emit(row_id, local_x, local_y)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if self._row_resize_id is not None:
            self._drag_row_height(pos)
            event.accept()
            return
        if self._row_canvas is None:
            edit_button_row = self._row_edit_button_hit(pos)
            if edit_button_row:
                self.viewport().setCursor(Qt.PointingHandCursor)
                event.accept()
                return
            edge_hit = self._row_edge_hit(pos)
            if edge_hit is not None:
                if self._row_edge_hover != edge_hit:
                    self._row_edge_hover = edge_hit
                    self.viewport().update()
                self.viewport().setCursor(Qt.SizeVerCursor)
                event.accept()
                return
            if self._row_edge_hover is not None:
                self._row_edge_hover = None
                self.viewport().unsetCursor()
                self.viewport().update()
        if self._resizing and (event.buttons() & Qt.LeftButton):
            delta = pos - self._resize_start_pos
            start_width = max(MIN_IMAGE_WIDTH, self._resize_start_size.width())
            start_height = max(1, self._resize_start_size.height())
            # 以水平拖动为主，同时兼顾竖直方向，保持原始宽高比
            delta_width = delta.x() + int(delta.y() * start_width / start_height)
            width = max(MIN_IMAGE_WIDTH, min(start_width + delta_width, self.effective_page_width()))
            height = max(1, int(round(start_height * width / start_width)))
            position = self.selected_image_position()
            if position is not None:
                self._set_image_size(position, width, height)
            event.accept()
            return

        if self._image_pos is not None:
            rect = self.image_rect_at(self._image_pos)
            if rect is not None:
                handle = self._handle_at(rect, pos)
                if handle != self._hover_handle:
                    self._hover_handle = handle
                    self.viewport().update()
                if handle in (0, 3):
                    self.viewport().setCursor(Qt.SizeFDiagCursor)
                elif handle in (1, 2):
                    self.viewport().setCursor(Qt.SizeBDiagCursor)
                elif rect.contains(pos):
                    self.viewport().setCursor(Qt.OpenHandCursor)
                else:
                    self.viewport().unsetCursor()
        elif self._hover_handle != -1:
            self._hover_handle = -1
            self.viewport().unsetCursor()
            self.viewport().update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._row_resize_id is not None:
            self._finish_row_height_drag()
            event.accept()
            return
        if self._resizing:
            self._resizing = False
            self._mark_dirty()
            self.imageSelectionChanged.emit(True)
            self.viewport().unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._row_resize_id is None and self._row_edge_hover is not None:
            self._row_edge_hover = None
            self.viewport().unsetCursor()
            self.viewport().update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        from app.theme import COLORS

        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.Antialiasing, True)
        self._paint_row_edges(painter)
        position = self.selected_image_position()
        if position is not None:
            rect = self.image_rect_at(position)
            if rect is not None and rect.width() > 0:
                painter.setPen(QPen(QColor(COLORS["accent"]), 1.6))
                painter.setBrush(Qt.NoBrush)
                painter.drawRect(rect.adjusted(0, 0, -1, -1))
                painter.setBrush(QColor("#ffffff"))
                for handle in self._handle_rects(rect):
                    painter.drawRect(handle)
        painter.end()

    def _paint_row_edges(self, painter: QPainter) -> None:
        """在文档里给每条图片行的上下边画一个很轻的拖动条（不参与导出）。"""
        if self._row_canvas is not None:
            return
        from app.theme import COLORS

        viewport_rect = self.viewport().rect()
        for position in self._row_marker_positions:
            row_id = self.row_id_at(position)
            if not row_id:
                continue
            rect = self.image_rect_at(position)
            if rect is None or rect.width() <= 0:
                continue
            if not rect.intersects(viewport_rect):
                continue
            hover_edge = None
            if self._row_edge_hover is not None \
                    and self._row_edge_hover.get("row_id") == row_id:
                hover_edge = self._row_edge_hover.get("edge")
            for edge in ("top", "bottom"):
                active = (hover_edge == edge
                          or (self._row_resize_id == row_id
                              and self._row_resize_edge == edge))
                x = float(rect.left() + 3)
                y = float(rect.top() + 4) if edge == "top" else float(rect.bottom() - 36)
                box = QRectF(x, y, HEIGHT_HANDLE_W, 32.0)
                if active:
                    painter.setPen(QPen(QColor(COLORS["accent"]), 1.0))
                    painter.setBrush(QColor(COLORS["accent"]))
                    line_color = QColor("#ffffff")
                else:
                    painter.setPen(QPen(QColor("#c9d3e6"), 1.0))
                    painter.setBrush(QColor(255, 255, 255, 218))
                    line_color = QColor("#7a8494")
                painter.drawRoundedRect(box, 7.0, 7.0)
                painter.setPen(QPen(line_color, 1.4))
                painter.setBrush(Qt.NoBrush)
                if edge == "top":
                    painter.drawLine(QPointF(box.center().x() - 3.0, box.top() + 7.0),
                                     QPointF(box.center().x(), box.top() + 4.0))
                    painter.drawLine(QPointF(box.center().x(), box.top() + 4.0),
                                     QPointF(box.center().x() + 3.0, box.top() + 7.0))
                    for offset in (15.0, 21.0):
                        painter.drawLine(QPointF(box.left() + 4.0, box.top() + offset),
                                         QPointF(box.right() - 4.0, box.top() + offset))
                else:
                    for offset in (11.0, 17.0):
                        painter.drawLine(QPointF(box.left() + 4.0, box.top() + offset),
                                         QPointF(box.right() - 4.0, box.top() + offset))
                    painter.drawLine(QPointF(box.center().x() - 3.0, box.bottom() - 7.0),
                                     QPointF(box.center().x(), box.bottom() - 4.0))
                    painter.drawLine(QPointF(box.center().x(), box.bottom() - 4.0),
                                     QPointF(box.center().x() + 3.0, box.bottom() - 7.0))
            if self._row_edit_button_visible(rect):
                button = self._row_edit_button_rect(rect)
                painter.setPen(QPen(QColor("#c9d9f6"), 1.0))
                painter.setBrush(QColor(234, 242, 255, 236))
                painter.drawRoundedRect(QRectF(button), 7.0, 7.0)
                painter.setPen(QColor(COLORS["accent"]))
                font = QFont("Microsoft YaHei UI", 1)
                font.setPointSizeF(9.0)
                painter.setFont(font)
                painter.drawText(button, Qt.AlignCenter, "编辑")

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            if delta:
                factor = 1.1 if delta > 0 else 1 / 1.1
                self.zoomRequested.emit(self._zoom * factor)
                event.accept()
                return
        delta = event.angleDelta().y()
        if delta:
            # 平滑滚动：把一格的滚动量摊成 ~140ms 的动画，避免“一卡一卡”地跳
            bar = self.verticalScrollBar()
            if bar.maximum() > bar.minimum():
                pixels = -delta / 120.0 * max(56.0, self.fontMetrics().lineSpacing() * 3.2)
                self._smooth_scroll_to(bar.value() + pixels)
                event.accept()
                return
        super().wheelEvent(event)

    def _smooth_scroll_to(self, target: float) -> None:
        bar = self.verticalScrollBar()
        target = int(max(bar.minimum(), min(bar.maximum(), round(target))))
        if target == bar.value() and not (self._scroll_anim and self._scroll_anim.state()):
            return
        if self._scroll_anim is None:
            self._scroll_anim = QPropertyAnimation(bar, b"value", self)
            self._scroll_anim.setDuration(150)
            self._scroll_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._scroll_anim.stop()
        self._scroll_anim.setStartValue(bar.value())
        self._scroll_anim.setEndValue(target)
        self._scroll_anim.start()

    # -------------------------------------------------------- 剪贴板 / 拖放
    def canInsertFromMimeData(self, source: QMimeData) -> bool:  # noqa: N802
        if source.hasImage():
            return True
        if source.hasUrls() and any(
            u.isLocalFile() and is_image_path(u.toLocalFile()) for u in source.urls()
        ):
            return True
        return super().canInsertFromMimeData(source)

    def _insert_from_mime(self, source: QMimeData) -> None:
        if self._row_canvas is not None:
            self.finish_row_edit()
        in_table = self.current_table() is not None
        if source.hasUrls():
            files = [
                u.toLocalFile()
                for u in source.urls()
                if u.isLocalFile() and is_image_path(u.toLocalFile())
            ]
            if files and not source.hasHtml():
                if in_table or self.note_id is None:
                    # 表格单元格内：按单元格宽度依次插入
                    for path in files:
                        self.insert_image_file(path)
                else:
                    # 表格之外：拖入的图片做成一条图片行
                    self.insert_images_as_row(files, echo=True)
                return
        if source.hasImage():
            image = QImage(source.imageData())
            if not image.isNull():
                buffer = QBuffer()
                buffer.open(QIODevice.WriteOnly)
                image.save(buffer, "PNG")
                payload = bytes(buffer.data())
                if in_table or self.note_id is None:
                    if self.insert_image_bytes(payload):
                        return
                else:
                    if self.insert_image_datas_as_row([payload], echo=True):
                        return
                    if self.insert_image_bytes(payload):
                        return
        # 其余情况：只取纯文本，避免把外部网页 / PDF 的黑底、字体、缩进样式带进来
        text = source.text()
        if text and not source.hasFormat(MIME_INTERNAL):
            self.insertPlainText(text.replace("\r\n", "\n").replace("\r", "\n"))
            return
        super().insertFromMimeData(source)
        self.register_missing_images()

    def createMimeDataFromSelection(self):  # noqa: N802
        """复制时打一个本软件自己的标记：站内复制粘贴保留格式，站外进来只取纯文本。"""
        data = super().createMimeDataFromSelection()
        if isinstance(data, QMimeData):
            data.setData(MIME_INTERNAL, b"1")
        return data

    # ------------------------------------------------------------- 字符格式
    def merge_char_format(self, fmt: QTextCharFormat) -> None:
        cursor = self.textCursor()
        cursor.mergeCharFormat(fmt)
        self.mergeCurrentCharFormat(fmt)
        self._mark_dirty()

    def current_weight(self) -> int:
        return int(self.currentCharFormat().fontWeight())

    def is_bold(self) -> bool:
        return self.current_weight() >= int(QFont.Bold)

    def is_underlined(self) -> bool:
        return bool(self.currentCharFormat().fontUnderline())

    def current_color(self) -> QColor:
        color = self.currentCharFormat().foreground().color()
        return color if color.isValid() else QColor(COLOR_BLACK)

    def toggle_bold(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Normal if self.is_bold() else QFont.Bold)
        self.merge_char_format(fmt)

    def toggle_underline(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontUnderline(not self.is_underlined())
        self.merge_char_format(fmt)

    def set_text_color(self, color: str) -> None:
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        self.merge_char_format(fmt)

    def clear_format(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Normal)
        fmt.setFontUnderline(False)
        fmt.setForeground(QColor(COLOR_BLACK))
        fmt.setFontItalic(False)
        fmt.setFontStrikeOut(False)
        self.merge_char_format(fmt)

    # --------------------------------------------------------------- 表格
    def insert_table(self, rows: int, cols: int) -> None:
        if self._row_canvas is not None:
            self.finish_row_edit()
        cursor = self.textCursor()
        table_format = QTextTableFormat()
        table_format.setBorder(1)
        table_format.setBorderStyle(QTextFrameFormat.BorderStyle_Solid)
        table_format.setBorderBrush(QColor("#cfd6e3"))
        table_format.setCellPadding(5)
        table_format.setCellSpacing(0)
        table_format.setWidth(QTextLength(QTextLength.PercentageLength, 100))
        cursor.insertTable(max(1, rows), max(1, cols), table_format)
        self.setTextCursor(cursor)
        self._mark_dirty()

    def insert_bullet_list(self) -> None:
        if self._row_canvas is not None:
            self.finish_row_edit()
        cursor = self.textCursor()
        list_format = QTextListFormat()
        list_format.setStyle(QTextListFormat.ListDisc)
        list_format.setIndent(1)
        cursor.createList(list_format)
        self._mark_dirty()

    def current_table(self) -> Optional[QTextTable]:
        return self.textCursor().currentTable()

    def table_insert_row(self, after: bool = True) -> bool:
        table = self.current_table()
        if table is None:
            return False
        cell = table.cellAt(self.textCursor())
        table.insertRows(cell.row() + (1 if after else 0), 1)
        self._mark_dirty()
        return True

    def table_insert_column(self, after: bool = True) -> bool:
        table = self.current_table()
        if table is None:
            return False
        cell = table.cellAt(self.textCursor())
        table.insertColumns(cell.column() + (1 if after else 0), 1)
        self._mark_dirty()
        return True

    def table_delete_row(self) -> bool:
        table = self.current_table()
        if table is None or table.rows() <= 1:
            return False
        cell = table.cellAt(self.textCursor())
        table.removeRows(cell.row(), 1)
        self._mark_dirty()
        return True

    def table_delete_column(self) -> bool:
        table = self.current_table()
        if table is None or table.columns() <= 1:
            return False
        cell = table.cellAt(self.textCursor())
        table.removeColumns(cell.column(), 1)
        self._mark_dirty()
        return True

    def table_delete(self) -> bool:
        table = self.current_table()
        if table is None:
            return False
        cursor = QTextCursor(self.document())
        cursor.setPosition(table.firstPosition())
        cursor.setPosition(table.lastPosition(), QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        self._mark_dirty()
        return True

    # ------------------------------------------------------------- 查找辅助
    def find_text(self, text: str, backward: bool = False) -> bool:
        if not text:
            return False
        flags = QTextDocument.FindBackward if backward else QTextDocument.FindFlags()
        if self.find(text, flags):
            return True
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.End if backward else QTextCursor.Start)
        self.setTextCursor(cursor)
        return bool(self.find(text, flags))

    # ------------------------------------------------------------- 右键菜单
    def build_context_menu(self) -> QMenu:
        """构造编辑器右键菜单。

        文字集卡片 / 图片行是“对象”，不支持正文那些编辑动作，
        所以只给它们各自适用的少数几项。
        """
        from app.theme import COLORS

        menu = QMenu(self)
        menu.setStyleSheet(theme.stylesheet())
        image_position = self.selected_image_position()

        click_position = (self.image_position_at(self._context_pos)
                          if getattr(self, "_context_pos", None) is not None else None)
        click_row_id = self.row_id_at(click_position) if click_position is not None else None
        click_set_id = self.text_set_id_at(click_position) if click_position is not None else None
        if click_set_id:
            menu.addAction(theme.icon("text-set", COLORS["text"], 18), "编辑文字集…").triggered.connect(
                lambda: self.textSetActivated.emit(click_set_id))
            menu.addAction(theme.icon("text-set", COLORS["text_muted"], 18), "增加文字集…").triggered.connect(
                lambda: self.request_text_set_in_line(click_position))
            menu.addAction(theme.icon("plus", COLORS["text_muted"], 18), "在下方新起一行").triggered.connect(
                lambda: self.insert_block_below(click_position))
            menu.addSeparator()
            menu.addAction(theme.icon("trash", COLORS["danger"], 18), "删除文字集").triggered.connect(
                lambda: self.delete_text_set_at(click_position))
            return menu
        if click_row_id:
            row_data = self.db.get_image_row(click_row_id)
            if row_data is not None:
                row_data = normalize_row(row_data, self._page_width)
            image_index = -1
            local_x = 0.0
            local_y = 0.0
            if row_data is not None and getattr(self, "_context_pos", None) is not None:
                hit = self.row_hit_at(self._context_pos)
                if hit is not None and hit[0] == click_row_id:
                    local_x, local_y = hit[1], hit[2]
                    hit_item = item_at(row_data, local_x, local_y)
                    if hit_item is not None:
                        try:
                            image_index = row_data.get("items", []).index(hit_item)
                        except ValueError:
                            image_index = -1
            menu.addAction(theme.icon("image-row", COLORS["text"], 18), "编辑图片行…").triggered.connect(
                lambda: QTimer.singleShot(
                    0, lambda: self.begin_row_edit(
                        click_row_id,
                        select_index=(image_index if image_index >= 0
                                      else (0 if row_data and row_data.get("items") else None)))))
            if image_index >= 0:
                menu.addAction(theme.icon("image", COLORS["text"], 18), "查看大图").triggered.connect(
                    lambda: self.imageRowPreviewRequested.emit(
                        click_row_id, local_x, local_y))
                has_caption = bool(caption_of(row_data["items"][image_index]))
                label = "查看/编辑图片说明…" if has_caption else "添加图片说明…"
                menu.addAction(theme.icon("caption", COLORS["text"], 18), label).triggered.connect(
                    lambda: QTimer.singleShot(
                        0, lambda: self.edit_row_caption(click_row_id, image_index)))
            menu.addAction(theme.icon("plus", COLORS["text_muted"], 18), "在下方新起一行").triggered.connect(
                lambda: self.insert_block_below(click_position))
            menu.addSeparator()
            menu.addAction(theme.icon("trash", COLORS["danger"], 18), "删除图片行").triggered.connect(
                lambda: self.delete_image_row_at(click_position))
            return menu

        table_action = menu.addAction(theme.icon("table", COLORS["text_muted"], 18), "插入表格…")
        table_action.triggered.connect(self.insertTableRequested.emit)
        if not self.embed_mode:
            row_action = menu.addAction(theme.icon("image-row", COLORS["text_muted"], 18),
                                        "插入图片行…")
            row_action.triggered.connect(self.insertImageRowRequested.emit)
            set_action = menu.addAction(theme.icon("text-set", COLORS["text_muted"], 18),
                                        "插入文字集…")
            set_action.triggered.connect(self.insertTextSetRequested.emit)
        if self.current_table() is not None:
            cell_image_action = menu.addAction(
                theme.icon("image", COLORS["text_muted"], 18), "在单元格插入图片…")
            cell_image_action.triggered.connect(self.insertCellImageRequested.emit)

        if image_position is not None:
            menu.addSeparator()
            size_action = menu.addAction(theme.icon("resize", COLORS["text"], 18), "图片尺寸…")
            size_action.triggered.connect(self.imageSizeRequested.emit)
            menu.addAction("图片放大 10%").triggered.connect(
                lambda: self.scale_image_at(image_position, 1.1))
            menu.addAction("图片缩小 10%").triggered.connect(
                lambda: self.scale_image_at(image_position, 1 / 1.1))
            menu.addAction("适应页宽").triggered.connect(
                lambda: self.fit_image_to_page(image_position, 1.0))
            menu.addAction("按页宽 50% 显示").triggered.connect(
                lambda: self.fit_image_to_page(image_position, 0.5))
            menu.addAction("恢复原始大小").triggered.connect(
                lambda: self.reset_image_size(image_position))
            menu.addAction(theme.icon("trash", COLORS["danger"], 18), "删除图片").triggered.connect(
                lambda: self.delete_image_at(image_position))

        table = self.current_table()
        if table is not None:
            menu.addSeparator()
            menu.addAction(theme.icon("up", COLORS["text_muted"], 18), "上方插入行",
                           lambda: self.table_insert_row(False))
            menu.addAction(theme.icon("down", COLORS["text_muted"], 18), "下方插入行",
                           lambda: self.table_insert_row(True))
            menu.addAction(theme.icon("table", COLORS["text_muted"], 18), "左侧插入列",
                           lambda: self.table_insert_column(False))
            menu.addAction(theme.icon("table", COLORS["text_muted"], 18), "右侧插入列",
                           lambda: self.table_insert_column(True))
            menu.addSeparator()
            menu.addAction(theme.icon("trash", COLORS["text_muted"], 18), "删除当前行",
                           self.table_delete_row)
            menu.addAction(theme.icon("trash", COLORS["text_muted"], 18), "删除当前列",
                           self.table_delete_column)
            menu.addAction(theme.icon("trash", COLORS["danger"], 18), "删除整个表格",
                           self.table_delete)

        return menu

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self._row_canvas is not None:
            self.finish_row_edit()
        # 记住右键位置，供菜单判断“是否点在图片行上”
        self._context_pos = event.pos()
        position = self.image_position_at(event.pos())
        if position is not None and self._is_scalable_image(position):
            self._select_image(position)
        menu = self.build_context_menu()
        menu.exec(event.globalPos())
        self._context_pos = None
        event.accept()
