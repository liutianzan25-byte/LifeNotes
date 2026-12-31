"""图片行（v6）：整页宽画布，只放图片。

这一版把旧实现里互相纠缠的“说明文字排版 / 自动撑高 / 局部修补”全部拿掉，规则固定为：

* 一条图片行只有宽、高和若干图片；图片可以自由移动、八方向拉伸（四角 + 四边）；
* **行高只由用户拖动左侧上 / 下拖动条改变**：移动图片、缩放图片、拖入 / 粘贴图片、
  编辑说明都不会改变行高；
* 说明文字不再渲染到正文 / 导出图里，只存在数据中；右键图片时用对话框查看 / 编辑；
* 画布内维护自己的撤销 / 重做栈，Ctrl+Z 能回到进入编辑时的状态；
* 图片行在正文里采用 `lnrow://` 占位图；编辑时用覆盖在占位图上的 `ImageRowCanvas`，
  不弹独立窗口。
"""

from __future__ import annotations

import copy
import math
from typing import Optional

from PySide6.QtCore import (
    QBuffer,
    QIODevice,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QMenu,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .imagelib import is_image_path, prepare_image_bytes
from .metrics import BODY_POINT_SIZE, LINE_HEIGHT, MAX_ROWS, MIN_ROWS, px_to_rows, rows_to_px
from .theme import COLORS

ROW_URL_PREFIX = "lnrow://"
ROW_VERSION = 3
DEFAULT_ROW_ROWS = 12
DEFAULT_ROW_HEIGHT = DEFAULT_ROW_ROWS * LINE_HEIGHT
DEFAULT_ROW_WIDTH = 820
MIN_ITEM_SIZE = 24.0
HANDLE = 9
EDGE_HANDLE = 7
HEIGHT_HANDLE_HIT = 38
HEIGHT_HANDLE_W = 14.0
HEIGHT_HANDLE_HIT_W = 20
CAPTION_SIZE = BODY_POINT_SIZE
CAPTION_MAX_CHARS = 2000
HISTORY_LIMIT = 80

IMAGE_FILTER = "图片文件 (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff);;所有文件 (*.*)"

# 八个控制点：左上、上、右上、右、右下、下、左下、左
HANDLE_SPECS = (
    (0.0, 0.0), (0.5, 0.0), (1.0, 0.0), (1.0, 0.5),
    (1.0, 1.0), (0.5, 1.0), (0.0, 1.0), (0.0, 0.5),
)
CORNER_HANDLES = (0, 2, 4, 6)
HANDLE_CURSORS = {
    0: Qt.SizeFDiagCursor, 2: Qt.SizeBDiagCursor,
    4: Qt.SizeFDiagCursor, 6: Qt.SizeBDiagCursor,
    1: Qt.SizeVerCursor, 5: Qt.SizeVerCursor,
    3: Qt.SizeHorCursor, 7: Qt.SizeHorCursor,
}



# --------------------------------------------------------------------- 数据
def new_row(width: int = DEFAULT_ROW_WIDTH, height: int = DEFAULT_ROW_HEIGHT) -> dict:
    return {
        "version": ROW_VERSION,
        "width": max(120, int(width)),
        "height": max(rows_to_px(MIN_ROWS), int(height)),
        "background": "#ffffff",
        "items": [],
    }


def _clean_caption(raw) -> Optional[dict]:
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
    text = text[:CAPTION_MAX_CHARS].rstrip()
    if not text.strip():
        return None
    return {"text": text}


def normalize_row(data: Optional[dict], width: int = DEFAULT_ROW_WIDTH) -> dict:
    """补全数据库里读出的行数据；旧版自由文本框会被丢弃。"""
    if not isinstance(data, dict):
        return new_row(width)
    row = dict(data)
    row["version"] = ROW_VERSION
    row["width"] = max(120, int(row.get("width") or width))
    row["height"] = max(rows_to_px(MIN_ROWS), int(row.get("height") or DEFAULT_ROW_HEIGHT))
    row["background"] = str(row.get("background") or "#ffffff")
    items = []
    for raw in row.get("items") or []:
        if not isinstance(raw, dict) or raw.get("type") != "image" or not raw.get("id"):
            continue
        item = {
            "type": "image",
            "id": str(raw["id"]),
            "x": float(raw.get("x", 12.0)),
            "y": float(raw.get("y", 12.0)),
            "w": max(MIN_ITEM_SIZE, float(raw.get("w", 200.0))),
            "h": max(MIN_ITEM_SIZE, float(raw.get("h", 150.0))),
            "angle": float(raw.get("angle", 0.0)) % 360.0,
        }
        caption = _clean_caption(raw.get("caption"))
        if caption is not None:
            item["caption"] = caption
        items.append(item)
    row["items"] = items
    return row


def caption_of(item: dict) -> Optional[dict]:
    caption = item.get("caption")
    return caption if isinstance(caption, dict) else None


def caption_text(item: dict) -> str:
    caption = caption_of(item)
    return str(caption.get("text") or "") if caption else ""


def row_id_from_url(url: str) -> str:
    return (url or "").replace(ROW_URL_PREFIX, "").split("?")[0]


def display_scale(row: dict, page_width: int) -> float:
    base = float(row.get("width") or DEFAULT_ROW_WIDTH)
    return max(0.1, float(page_width) / base) if base > 0 else 1.0


def display_height(row: dict, page_width: int) -> int:
    return max(20, int(round(float(row.get("height") or DEFAULT_ROW_HEIGHT)
                             * display_scale(row, page_width))))


def minimum_row_height(row: dict) -> int:
    return rows_to_px(MIN_ROWS)


# ------------------------------------------------------------------ 几何
def rotate_point(point: QPointF, center: QPointF, angle_deg: float) -> QPointF:
    if not angle_deg:
        return QPointF(point)
    radians = math.radians(angle_deg)
    cos_a, sin_a = math.cos(radians), math.sin(radians)
    dx, dy = point.x() - center.x(), point.y() - center.y()
    return QPointF(center.x() + dx * cos_a - dy * sin_a,
                   center.y() + dx * sin_a + dy * cos_a)


def item_center(item: dict) -> QPointF:
    return QPointF(item["x"] + item["w"] / 2.0, item["y"] + item["h"] / 2.0)


def item_at(row: dict, x: float, y: float) -> Optional[dict]:
    point = QPointF(float(x), float(y))
    for item in reversed(row.get("items") or []):
        local = rotate_point(point, item_center(item), -float(item.get("angle", 0.0)))
        if QRectF(item["x"], item["y"], item["w"], item["h"]).contains(local):
            return item
    return None


def item_handle_points(item: dict) -> list[QPointF]:
    """八个控制点的显示坐标（已乘画布 scale）。"""
    center = item_center(item)
    points = []
    for fx, fy in HANDLE_SPECS:
        point = QPointF(item["x"] + item["w"] * fx, item["y"] + item["h"] * fy)
        points.append(rotate_point(point, center, float(item.get("angle", 0.0))))
    return points


def row_point_from_display(row: dict, local_x: float, local_y: float,
                           display_width: float) -> tuple[float, float]:
    base = float(row.get("width") or DEFAULT_ROW_WIDTH)
    if display_width <= 0:
        return local_x, local_y
    scale = base / float(display_width)
    return local_x * scale, local_y * scale


# ------------------------------------------------------------------ 绘制
def _load_image(db, item: dict) -> Optional[QImage]:
    got = db.get_image(str(item.get("id") or ""))
    if not got:
        return None
    image = QImage.fromData(got[1])
    return None if image.isNull() else image


def draw_row(painter: QPainter, db, row: dict) -> None:
    """只画图片；说明文字不再参与渲染。"""
    for item in row.get("items") or []:
        painter.save()
        painter.translate(item["x"] + item["w"] / 2.0, item["y"] + item["h"] / 2.0)
        if item.get("angle"):
            painter.rotate(float(item["angle"]))
        rect = QRectF(-item["w"] / 2.0, -item["h"] / 2.0, item["w"], item["h"])
        image = _load_image(db, item)
        if image is None:
            painter.setPen(QPen(QColor("#c9ced8"), 1))
            painter.setBrush(QColor("#f2f4f8"))
            painter.drawRect(rect)
            painter.drawText(rect, Qt.AlignCenter, "图片缺失")
        else:
            painter.drawImage(rect, image)
        painter.restore()


def render_row(db, row: dict, scale: float = 1.0, *, background: bool = True,
               border: bool = True, device_pixel_ratio: float = 1.0) -> QImage:
    """把整行画成一张位图。

    device_pixel_ratio 是显示这块位图的屏幕缩放比：按它超采样并打在图上，
    Qt 显示时才不用把逻辑像素拉大，高分屏（125% / 150% / 200%）下才不会发虚。
    """
    row = normalize_row(row, int(row.get("width") or DEFAULT_ROW_WIDTH))
    scale = max(0.05, float(scale))
    dpr = max(1.0, float(device_pixel_ratio))
    width = max(1, int(round(row["width"] * scale)))
    height = max(1, int(round(row["height"] * scale)))
    image = QImage(max(1, int(round(width * dpr))), max(1, int(round(height * dpr))),
                   QImage.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(dpr)
    image.fill(QColor("#ffffff") if background else Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    painter.scale(scale, scale)
    draw_row(painter, db, row)
    if border:
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor("#e3e6ec"), 1))
        painter.drawRect(QRectF(0.5, 0.5, row["width"] - 1, row["height"] - 1))
    painter.end()
    return image


# ------------------------------------------------------------- 说明对话框
def edit_caption_dialog(parent, item: dict) -> bool:
    """右键图片时打开：只编辑这张图片的说明文字。

    对话框只有输入框；关闭（X / Esc）即保存当前文字，清空即视为无说明。
    说明不参与正文 / 导出图渲染。返回是否发生了修改。
    """
    dialog = QDialog(parent)
    dialog.setWindowTitle(" ")
    blank_icon = QPixmap(16, 16)
    blank_icon.fill(Qt.transparent)
    dialog.setWindowIcon(QIcon(blank_icon))
    dialog.setModal(True)
    dialog.resize(420, 240)
    dialog.setStyleSheet(theme.stylesheet())

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(12, 8, 12, 12)
    editor = QTextEdit(dialog)
    editor.setAcceptRichText(False)
    editor.setPlaceholderText("输入这张图片的说明…")
    editor.setPlainText(caption_text(item))
    layout.addWidget(editor, 1)

    editor.setFocus()
    dialog.exec()

    text = editor.toPlainText().replace("\r\n", "\n").replace("\r", "\n")
    text = text[:CAPTION_MAX_CHARS].rstrip()
    old_text = caption_text(item)
    if text.strip():
        if text == old_text and caption_of(item) is not None:
            return False
        item["caption"] = {"text": text}
        return True
    if caption_of(item) is not None:
        item.pop("caption", None)
        return True
    return False


# ------------------------------------------------------------------ 画布
class ImageRowCanvas(QWidget):
    changed = Signal()
    selectionChanged = Signal(int)
    heightChanged = Signal(int)
    editingFinished = Signal()

    def __init__(self, db, row: dict, parent: Optional[QWidget] = None,
                 *, scale: float = 1.0, inline: bool = False) -> None:
        super().__init__(parent)
        self.db = db
        self.row = normalize_row(row, int(row.get("width") or DEFAULT_ROW_WIDTH))
        self._scale = max(0.05, float(scale))
        self.inline = bool(inline)
        self.scroll_target: Optional[QWidget] = None

        self.selected = -1
        self._mode: Optional[str] = None
        self._handle = -1
        self._drag_from = QPointF()
        self._start_item: Optional[dict] = None
        self._drop_highlight = False
        self._hover_handle: Optional[tuple[int, int]] = None
        self._hover_edge: Optional[str] = None

        self._height_mode: Optional[str] = None
        self._height_start_pos = 0.0
        self._height_start_height = 0
        self._height_moved = False

        self._undo: list[dict] = []
        self._redo: list[dict] = []
        self._gesture_snapshot: Optional[dict] = None
        self._gesture_committed = False

        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._apply_size()

    # ------------------------------------------------------------- 基本
    def _apply_size(self) -> None:
        width = max(20, int(round(float(self.row["width"]) * self._scale)))
        height = max(20, int(round(float(self.row["height"]) * self._scale)))
        self.setFixedSize(width, height)

    def scale(self) -> float:
        return self._scale

    def set_scale(self, scale: float) -> None:
        scale = max(0.05, float(scale))
        if abs(scale - self._scale) < 1e-6:
            return
        self._scale = scale
        self._apply_size()
        self.update()

    def set_row_height(self, height: int) -> None:
        height = max(rows_to_px(MIN_ROWS), min(rows_to_px(MAX_ROWS), int(height)))
        if height == int(self.row["height"]):
            return
        self.row["height"] = height
        self._apply_size()
        self.update()

    def items(self) -> list[dict]:
        return self.row.setdefault("items", [])

    def selected_item(self) -> Optional[dict]:
        return self.items()[self.selected] if 0 <= self.selected < len(self.items()) else None

    def select(self, index: int) -> None:
        index = index if 0 <= index < len(self.items()) else -1
        if index == self.selected:
            return
        self.selected = index
        self.selectionChanged.emit(index)
        self.update()

    # ------------------------------------------------------------- 撤销
    def _snapshot(self) -> dict:
        return {"height": int(self.row["height"]), "items": copy.deepcopy(self.items())}

    def _push_undo(self, snapshot: Optional[dict] = None) -> None:
        snap = snapshot if snapshot is not None else self._snapshot()
        if self._undo and self._undo[-1] == snap:
            return
        self._undo.append(snap)
        if len(self._undo) > HISTORY_LIMIT:
            del self._undo[0]
        self._redo.clear()

    def _begin_gesture(self) -> None:
        self._gesture_snapshot = self._snapshot()
        self._gesture_committed = False

    def _commit_gesture(self) -> None:
        if self._gesture_committed or self._gesture_snapshot is None:
            return
        self._push_undo(self._gesture_snapshot)
        self._gesture_snapshot = None
        self._gesture_committed = True

    def _discard_gesture(self) -> None:
        self._gesture_snapshot = None
        self._gesture_committed = False

    def _restore_snapshot(self, snapshot: dict) -> None:
        old_height = int(self.row["height"])
        self.row["height"] = max(rows_to_px(MIN_ROWS), int(snapshot["height"]))
        self.row["items"] = copy.deepcopy(snapshot["items"])
        self.selected = min(self.selected, len(self.items()) - 1)
        self._apply_size()
        if int(self.row["height"]) != old_height:
            self.heightChanged.emit(int(self.row["height"]))
        self.changed.emit()
        self.update()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        current = self._snapshot()
        snapshot = self._undo.pop()
        self._redo.append(current)
        self._restore_snapshot(snapshot)
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        current = self._snapshot()
        snapshot = self._redo.pop()
        self._undo.append(current)
        self._restore_snapshot(snapshot)
        return True

    # ------------------------------------------------------------- 坐标
    def _to_logical(self, pos) -> QPointF:
        return QPointF(float(pos.x()) / self._scale, float(pos.y()) / self._scale)

    def _display_quad(self, item: dict) -> list[QPointF]:
        points = []
        center = item_center(item)
        for fx, fy in ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)):
            point = QPointF(item["x"] + item["w"] * fx, item["y"] + item["h"] * fy)
            point = rotate_point(point, center, float(item.get("angle", 0.0)))
            points.append(QPointF(point.x() * self._scale, point.y() * self._scale))
        return points

    def _handle_rects(self, item: dict,
                      indices: Optional[tuple[int, ...]] = None) -> list[QRect]:
        indices = tuple(indices) if indices is not None else CORNER_HANDLES
        center = item_center(item)
        rects = []
        for index in indices:
            fx, fy = HANDLE_SPECS[index]
            point = QPointF(item["x"] + item["w"] * fx, item["y"] + item["h"] * fy)
            point = rotate_point(point, center, float(item.get("angle", 0.0)))
            x = max(HANDLE / 2 + 1, min(point.x() * self._scale, self.width() - HANDLE / 2 - 1))
            y = max(HANDLE / 2 + 1, min(point.y() * self._scale, self.height() - HANDLE / 2 - 1))
            size = HANDLE if index in CORNER_HANDLES else EDGE_HANDLE
            rects.append(QRect(int(x - size / 2), int(y - size / 2), size, size))
        return rects

    def _height_handle_at(self, pos: QPoint) -> Optional[str]:
        if not self.inline or pos.x() > HEIGHT_HANDLE_HIT_W:
            return None
        if pos.y() <= HEIGHT_HANDLE_HIT:
            return "top"
        if pos.y() >= self.height() - HEIGHT_HANDLE_HIT:
            return "bottom"
        return None

    def _any_handle_hit(self, pos: QPoint) -> bool:
        for index, item in enumerate(self.items()):
            indices = tuple(range(8)) if index == self.selected else CORNER_HANDLES
            for rect in self._handle_rects(item, indices):
                if rect.adjusted(-2, -2, 2, 2).contains(pos):
                    return True
        return False

    def hit_test(self, pos: QPoint) -> tuple[int, str]:
        """返回 (图片下标, 'move' / 'resize0'..'resize7')。"""
        if 0 <= self.selected < len(self.items()):
            item = self.items()[self.selected]
            for index, rect in zip(range(8), self._handle_rects(item, tuple(range(8)))):
                if rect.adjusted(-2, -2, 2, 2).contains(pos):
                    return self.selected, f"resize{index}"
        point = self._to_logical(pos)
        for index in range(len(self.items()) - 1, -1, -1):
            if index == self.selected:
                continue
            item = self.items()[index]
            for handle, rect in zip(CORNER_HANDLES, self._handle_rects(item, CORNER_HANDLES)):
                if rect.adjusted(-2, -2, 2, 2).contains(pos):
                    return index, f"resize{handle}"
        for index in range(len(self.items()) - 1, -1, -1):
            item = self.items()[index]
            local = rotate_point(point, item_center(item), -float(item.get("angle", 0.0)))
            if QRectF(item["x"], item["y"], item["w"], item["h"]).contains(local):
                return index, "move"
        return -1, ""

    # ------------------------------------------------------------- 绘制
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor(self.row.get("background") or "#ffffff"))

        painter.save()
        painter.scale(self._scale, self._scale)
        draw_row(painter, self.db, self.row)
        item = self.selected_item()
        if item is not None:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(COLORS["accent"]), 0))
            painter.drawPolygon([QPointF(point.x() / self._scale, point.y() / self._scale)
                                 for point in self._display_quad(item)])
        if self._drop_highlight:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(COLORS["accent"]), 0, Qt.DashLine))
            margin = 4.0 / self._scale
            painter.drawRect(QRectF(margin, margin,
                                    self.row["width"] - margin * 2,
                                    self.row["height"] - margin * 2))
        painter.restore()

        if not self.items():
            self._paint_empty_hint(painter)

        if self.inline or item is not None:
            for index, image_item in enumerate(self.items()):
                selected = index == self.selected
                indices = tuple(range(8)) if selected else CORNER_HANDLES
                painter.setBrush(QColor("#ffffff"))
                painter.setPen(QPen(QColor(COLORS["accent"] if selected else "#9dbcf2"), 1.2))
                for rect in self._handle_rects(image_item, indices):
                    painter.drawRect(rect)

        self._paint_height_handles(painter)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor("#cfdcf7") if self.inline else QColor("#e3e6ec"), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()

    def _paint_empty_hint(self, painter: QPainter) -> None:
        rect = QRectF(self.rect())
        compact = rect.width() < 220 or rect.height() < 96
        if not compact:
            box_w = box_h = 38.0
            box = QRectF(rect.center().x() - box_w / 2,
                         rect.center().y() - 52.0, box_w, box_h)
            painter.setPen(QPen(QColor("#c9d3e6"), 1.2))
            painter.setBrush(QColor("#f7f9fd"))
            painter.drawRoundedRect(box, 10, 10)
            painter.drawLine(QPointF(box.center().x(), box.top() + 11),
                             QPointF(box.center().x(), box.bottom() - 11))
            painter.drawLine(QPointF(box.left() + 11, box.center().y()),
                             QPointF(box.right() - 11, box.center().y()))
            text_rect = QRectF(0, box.bottom() + 12, rect.width(), 24)
        else:
            text_rect = rect
        painter.setPen(QColor(COLORS["text_faint"]))
        font = QFont("Microsoft YaHei UI", 1)
        font.setPointSizeF(10.0)
        painter.setFont(font)
        painter.drawText(text_rect, Qt.AlignCenter, "拖入图片，或按 Ctrl+V 粘贴")

    def _paint_height_handles(self, painter: QPainter) -> None:
        if not self.inline:
            return
        width, height = self.width(), self.height()
        for edge in ("top", "bottom"):
            active = self._height_mode == edge or self._hover_edge == edge
            x, y = 3.0, (4.0 if edge == "top" else height - 36.0)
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

        if self._height_mode is not None:
            rows = px_to_rows(self.row["height"])
            text = f"{rows} 行"
            font = QFont("Microsoft YaHei UI", 1)
            font.setPointSizeF(9.0)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            box_w = metrics.horizontalAdvance(text) + 22
            box_h = 24.0
            y = 44.0 if self._height_mode == "top" else height - box_h - 32.0
            badge = QRectF((width - box_w) / 2, y, box_w, box_h)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(31, 41, 55, 232))
            painter.drawRoundedRect(badge, 7, 7)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(badge, Qt.AlignCenter, text)

    # ------------------------------------------------------------- 交互
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        pos = event.position().toPoint()
        if self.inline and not self._any_handle_hit(pos):
            edge = self._height_handle_at(pos)
            if edge is not None:
                self.setFocus()
                self._height_mode = edge
                self._height_start_pos = float(pos.y())
                self._height_start_height = int(self.row["height"])
                self._height_moved = False
                self._begin_gesture()
                self.setCursor(Qt.SizeVerCursor)
                self.update()
                event.accept()
                return
        index, part = self.hit_test(pos)
        if index < 0:
            self.select(-1)
            self.setFocus()
            self.update()
            event.accept()
            return
        self.select(index)
        item = self.items()[index]
        self._mode = part
        self._drag_from = self._to_logical(pos)
        self._start_item = copy.deepcopy(item)
        self._handle = int(part.replace("resize", "")) if part.startswith("resize") else -1
        self._begin_gesture()
        self.setFocus()
        self.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if self._height_mode is not None:
            delta = (float(pos.y()) - self._height_start_pos) / self._scale
            raw = (self._height_start_height - delta if self._height_mode == "top"
                   else self._height_start_height + delta)
            height = max(rows_to_px(MIN_ROWS), rows_to_px(px_to_rows(raw)))
            height = min(height, rows_to_px(MAX_ROWS))
            if height != int(self.row["height"]):
                self._commit_gesture()
                self.row["height"] = height
                self._height_moved = True
                self._apply_size()
                self.heightChanged.emit(height)
                self.update()
            self.setCursor(Qt.SizeVerCursor)
            event.accept()
            return

        logical = self._to_logical(pos)
        if self._mode and self._start_item is not None:
            item = self.selected_item()
            if item is None:
                return
            if self._mode == "move":
                delta = logical - self._drag_from
                item["x"] = self._start_item["x"] + delta.x()
                item["y"] = self._start_item["y"] + delta.y()
                self._clamp_into_canvas(item)
            elif self._mode.startswith("resize"):
                self._resize_item(item, logical)
            self._commit_gesture()
            self.update()
            self.changed.emit()
            event.accept()
            return

        index, part = self.hit_test(pos)
        handle = (index, int(part.replace("resize", ""))) if part.startswith("resize") else None
        if handle != self._hover_handle:
            self._hover_handle = handle
            self.update()
        edge = None if self._any_handle_hit(pos) else self._height_handle_at(pos)
        if edge != self._hover_edge:
            self._hover_edge = edge
            self.update()
        if edge is not None:
            self.setCursor(Qt.SizeVerCursor)
        elif handle is not None:
            self.setCursor(HANDLE_CURSORS.get(handle[1], Qt.ArrowCursor))
        elif part == "move":
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._height_mode is not None:
            self._height_mode = None
            self.setCursor(Qt.ArrowCursor)
            self.update()
            if self._height_moved:
                self._discard_gesture()
                self.changed.emit()
            else:
                self._discard_gesture()
            self._height_moved = False
            event.accept()
            return
        if self._mode:
            self._mode = None
            self._start_item = None
            self._handle = -1
            self._discard_gesture()
            self.changed.emit()
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_handle is not None or self._hover_edge is not None:
            self._hover_handle = None
            self._hover_edge = None
            self.update()
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        index, _part = self.hit_test(pos)
        if index >= 0:
            self.select(index)
            event.accept()
            return
        self.add_images_dialog()

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self.scroll_target is not None:
            QApplication.sendEvent(self.scroll_target, event)
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.matches(QKeySequence.Undo) or (
                event.key() == Qt.Key_Z and event.modifiers() & Qt.ControlModifier
                and not event.modifiers() & Qt.ShiftModifier):
            self.undo()
            event.accept()
            return
        if event.matches(QKeySequence.Redo) or (
                event.key() == Qt.Key_Z and event.modifiers() & Qt.ControlModifier
                and event.modifiers() & Qt.ShiftModifier) or (
                event.key() == Qt.Key_Y and event.modifiers() & Qt.ControlModifier):
            self.redo()
            event.accept()
            return
        if event.matches(QKeySequence.Paste) or (
                event.key() == Qt.Key_V and event.modifiers() & Qt.ControlModifier):
            if self.paste_from_clipboard():
                event.accept()
                return
        if event.key() == Qt.Key_Escape:
            self.editingFinished.emit()
            event.accept()
            return
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_selected()
            event.accept()
            return
        item = self.selected_item()
        if item is not None and event.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            self._push_undo()
            step = 10 if event.modifiers() & Qt.ShiftModifier else 1
            if event.key() == Qt.Key_Left:
                item["x"] -= step
            elif event.key() == Qt.Key_Right:
                item["x"] += step
            elif event.key() == Qt.Key_Up:
                item["y"] -= step
            else:
                item["y"] += step
            self._clamp_into_canvas(item)
            self.update()
            self.changed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------- 拖放导入
    @staticmethod
    def _dropped_paths(mime) -> list[str]:
        if not mime.hasUrls():
            return []
        return [url.toLocalFile() for url in mime.urls()
                if url.isLocalFile() and is_image_path(url.toLocalFile())]

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._dropped_paths(event.mimeData()) or event.mimeData().hasImage():
            self._drop_highlight = True
            self.update()
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if self._dropped_paths(event.mimeData()) or event.mimeData().hasImage():
            event.acceptProposedAction()
            return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._drop_highlight = False
        self.update()

    def dropEvent(self, event) -> None:  # noqa: N802
        self._drop_highlight = False
        point = self._to_logical(event.position().toPoint()).toPoint()
        mime = event.mimeData()
        paths = self._dropped_paths(mime)
        if paths and self.add_images(paths, at=point):
            self.setFocus()
            event.acceptProposedAction()
            return
        if mime.hasImage():
            image = QImage(mime.imageData())
            if not image.isNull():
                buffer = QBuffer()
                buffer.open(QIODevice.WriteOnly)
                image.save(buffer, "PNG")
                if self.add_image_data(bytes(buffer.data()), at=point):
                    self.setFocus()
                    event.acceptProposedAction()
                    return
        self.update()
        event.ignore()

    def paste_from_clipboard(self) -> bool:
        mime = QApplication.clipboard().mimeData()
        if mime is None:
            return False
        paths = self._dropped_paths(mime)
        if paths:
            return bool(self.add_images(paths))
        if mime.hasImage():
            image = QImage(mime.imageData())
            if image.isNull():
                return False
            buffer = QBuffer()
            buffer.open(QIODevice.WriteOnly)
            image.save(buffer, "PNG")
            return self.add_image_data(bytes(buffer.data()))
        return False

    # ------------------------------------------------------------- 右键菜单
    def contextMenuEvent(self, event) -> None:  # noqa: N802
        index, _part = self.hit_test(event.pos())
        if index >= 0:
            self.select(index)
            self._image_menu(index, event.globalPos())
        else:
            self._canvas_menu(event.globalPos())

    def _menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setStyleSheet(theme.stylesheet())
        return menu

    def _image_menu(self, index: int, global_pos) -> None:
        self.build_image_menu(index).exec(global_pos)

    def build_image_menu(self, index: int) -> QMenu:
        item = self.items()[index]
        menu = self._menu()
        undo = menu.addAction("撤销", self.undo)
        undo.setEnabled(self.can_undo())
        redo = menu.addAction("重做", self.redo)
        redo.setEnabled(self.can_redo())
        menu.addSeparator()
        has_caption = caption_of(item) is not None
        menu.addAction(
            "查看/编辑说明…" if has_caption else "添加说明…",
            lambda: QTimer.singleShot(0, lambda i=index: self.edit_caption(i)))
        menu.addSeparator()
        menu.addAction("向左旋转 90°", lambda: self.rotate_selected(-90))
        menu.addAction("向右旋转 90°", lambda: self.rotate_selected(90))
        menu.addSeparator()
        menu.addAction("替换图片…", lambda: self._replace_image(index))
        menu.addAction("置顶", self.bring_to_front)
        menu.addAction("置底", self.send_to_back)
        menu.addSeparator()
        menu.addAction("删除图片", self.delete_selected)
        return menu

    def _canvas_menu(self, global_pos) -> None:
        self.build_canvas_menu().exec(global_pos)

    def build_canvas_menu(self) -> QMenu:
        menu = self._menu()
        undo = menu.addAction("撤销", self.undo)
        undo.setEnabled(self.can_undo())
        redo = menu.addAction("重做", self.redo)
        redo.setEnabled(self.can_redo())
        menu.addSeparator()
        menu.addAction("粘贴图片（Ctrl+V）", self.paste_from_clipboard)
        menu.addAction("插入图片…", self.add_images_dialog)
        menu.addSeparator()
        menu.addAction("完成编辑（Esc）", self.editingFinished.emit)
        return menu

    # ------------------------------------------------------------- 说明
    def edit_caption(self, index: int) -> bool:
        if not 0 <= index < len(self.items()):
            return False
        item = self.items()[index]
        before = self._snapshot()
        if not edit_caption_dialog(self, item):
            return False
        self._push_undo(before)
        self.update()
        self.changed.emit()
        return True

    # 兼容旧调用
    def begin_caption_edit(self, index: int, caret_pos=None) -> None:
        self.edit_caption(index)

    def add_caption(self, index: int, *, edit: bool = True) -> bool:
        if not 0 <= index < len(self.items()):
            return False
        return self.edit_caption(index)

    # ------------------------------------------------------------- 变换
    def _clamp_into_canvas(self, item: dict) -> None:
        width = float(self.row["width"])
        height = float(self.row["height"])
        item["x"] = max(-item["w"] + MIN_ITEM_SIZE, min(item["x"], width - MIN_ITEM_SIZE))
        item["y"] = max(-item["h"] + MIN_ITEM_SIZE, min(item["y"], height - MIN_ITEM_SIZE))

    def _resize_item(self, item: dict, pos: QPointF) -> None:
        start = self._start_item
        if start is None:
            return
        center = item_center(start)
        angle = float(start.get("angle", 0.0))
        fx, fy = HANDLE_SPECS[self._handle]
        if abs(angle) < 0.01:
            left, top = start["x"], start["y"]
            right, bottom = left + start["w"], top + start["h"]
            if fx == 0.0:
                left = min(pos.x(), right - MIN_ITEM_SIZE)
            elif fx == 1.0:
                right = max(pos.x(), left + MIN_ITEM_SIZE)
            if fy == 0.0:
                top = min(pos.y(), bottom - MIN_ITEM_SIZE)
            elif fy == 1.0:
                bottom = max(pos.y(), top + MIN_ITEM_SIZE)
            item["x"], item["y"] = left, top
            item["w"], item["h"] = right - left, bottom - top
            return
        local = rotate_point(pos, center, -angle)
        width, height = start["w"], start["h"]
        if fx == 0.0:
            width = max(MIN_ITEM_SIZE, (center.x() - local.x()) * 2.0)
        elif fx == 1.0:
            width = max(MIN_ITEM_SIZE, (local.x() - center.x()) * 2.0)
        if fy == 0.0:
            height = max(MIN_ITEM_SIZE, (center.y() - local.y()) * 2.0)
        elif fy == 1.0:
            height = max(MIN_ITEM_SIZE, (local.y() - center.y()) * 2.0)
        item["w"], item["h"] = width, height
        item["x"], item["y"] = center.x() - width / 2.0, center.y() - height / 2.0

    def delete_selected(self) -> bool:
        item = self.selected_item()
        if item is None:
            return False
        self._push_undo()
        del self.items()[self.selected]
        self.select(-1)
        self.changed.emit()
        self.update()
        return True

    def bring_to_front(self) -> bool:
        item = self.selected_item()
        if item is None:
            return False
        self._push_undo()
        index = self.selected
        self.items().append(self.items().pop(index))
        self.select(len(self.items()) - 1)
        self.changed.emit()
        self.update()
        return True

    def send_to_back(self) -> bool:
        item = self.selected_item()
        if item is None:
            return False
        self._push_undo()
        index = self.selected
        self.items().insert(0, self.items().pop(index))
        self.select(0)
        self.changed.emit()
        self.update()
        return True

    def _replace_image(self, index: int) -> None:
        if not 0 <= index < len(self.items()):
            return
        path, _ = QFileDialog.getOpenFileName(self, "替换图片", "", IMAGE_FILTER)
        if not path:
            return
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
        except OSError:
            return
        try:
            mime, payload = prepare_image_bytes(raw)
        except ValueError:
            return
        self._push_undo()
        self.items()[index]["id"] = self.db.add_image(mime, payload)
        self.changed.emit()
        self.update()

    def rotate_selected(self, delta: int) -> bool:
        item = self.selected_item()
        if item is None:
            return False
        self._push_undo()
        item["angle"] = (float(item.get("angle", 0.0)) + delta) % 360.0
        self.update()
        self.changed.emit()
        return True

    # ------------------------------------------------------------- 添加图片
    def add_images(self, paths: list[str], at: Optional[QPoint] = None) -> int:
        added = 0
        before = self._snapshot()
        for offset, path in enumerate(paths):
            try:
                with open(path, "rb") as fh:
                    raw = fh.read()
            except OSError:
                continue
            item = add_image_bytes_to_row(self.db, self.row, raw)
            if item is None:
                continue
            if at is not None:
                self._place_at(item, QPointF(at.x() + offset * 24, at.y() + offset * 24))
            added += 1
        if added:
            self._push_undo(before)
            self._apply_size()
            self.select(len(self.items()) - 1)
            self.changed.emit()
            self.update()
        return added

    def add_image_data(self, data: bytes, at: Optional[QPoint] = None) -> bool:
        before = self._snapshot()
        item = add_image_bytes_to_row(self.db, self.row, data)
        if item is None:
            return False
        if at is not None:
            self._place_at(item, QPointF(at))
        self._push_undo(before)
        self._apply_size()
        self.select(len(self.items()) - 1)
        self.changed.emit()
        self.update()
        return True

    def _place_at(self, item: dict, point: QPointF) -> None:
        item["x"] = point.x() - item["w"] / 2.0
        item["y"] = point.y() - item["h"] / 2.0
        self._clamp_into_canvas(item)
        self.update()

    def add_images_dialog(self) -> int:
        files, _ = QFileDialog.getOpenFileNames(self, "插入图片到图片行", "", IMAGE_FILTER)
        if not files:
            return 0
        self.setFocus()
        return self.add_images(files)


# --------------------------------------------------------------- 行构建工具
def slot_for(row: dict, width: float, height: float, gap: float = 10.0,
             margin: float = 12.0) -> tuple[float, float]:
    """在**当前行高**里找空位，绝不改行高；实在放不下就居中叠放。"""
    canvas_w = float(row["width"])
    canvas_h = float(row["height"])
    right, bottom = margin, margin
    for item in row.get("items") or []:
        right = max(right, float(item["x"]) + float(item["w"]) + gap)
        bottom = max(bottom, float(item["y"]) + float(item["h"]) + gap)
    x, y = right, margin
    if x + width > canvas_w - margin:
        x, y = margin, bottom
    for _ in range(40):
        if x + width <= canvas_w - margin and y + height <= canvas_h - margin:
            return x, y
        x += max(20.0, width) + gap
        if x + width > canvas_w - margin:
            x = margin
            y += max(20.0, height) + gap
        if y + height > canvas_h - margin:
            break
    return max(margin, (canvas_w - width) / 2.0), max(margin, (canvas_h - height) / 2.0)


def add_image_bytes_to_row(db, row: dict, data: bytes) -> Optional[dict]:
    """按当前行高缩放并放入图片；不会改变 row['height']。"""
    try:
        mime, payload = prepare_image_bytes(data)
    except ValueError:
        return None
    image = QImage.fromData(payload)
    if image.isNull():
        return None
    image_id = db.add_image(mime, payload)
    width, height = float(image.width()), float(image.height())
    max_w = max(40.0, float(row["width"]) - 24.0)
    max_h = max(40.0, float(row["height"]) - 24.0)
    scale = min(1.0, max_w / max(1.0, width), max_h / max(1.0, height))
    width, height = width * scale, height * scale
    item = {
        "type": "image",
        "id": image_id,
        "w": round(width, 2),
        "h": round(height, 2),
        "angle": 0.0,
    }
    item["x"], item["y"] = slot_for(row, item["w"], item["h"])
    row.setdefault("items", []).append(item)
    return item


def build_row_with_images(db, page_width: int, datas: list[bytes],
                          height: int = DEFAULT_ROW_HEIGHT) -> Optional[dict]:
    """用若干张图片新建一条图片行；行高在创建时确定，之后不随图片变化。"""
    row = new_row(page_width, height)
    if not datas:
        return None
    margin, gap = 12.0, 10.0
    count = max(1, len(datas))
    available_w = float(page_width) - 2 * margin - (count - 1) * gap
    box_w = max(40.0, available_w / count)
    box_h = max(40.0, float(row["height"]) - 2 * margin)
    cursor_x = margin
    added = 0
    for data in datas:
        try:
            mime, payload = prepare_image_bytes(data)
        except ValueError:
            continue
        image = QImage.fromData(payload)
        if image.isNull():
            continue
        image_id = db.add_image(mime, payload)
        width, height_px = float(image.width()), float(image.height())
        scale = min(box_w / max(1.0, width), box_h / max(1.0, height_px), 1.0)
        width, height_px = width * scale, height_px * scale
        row["items"].append({
            "type": "image",
            "id": image_id,
            "x": round(cursor_x, 2),
            "y": round(margin + (box_h - height_px) / 2.0, 2),
            "w": round(width, 2),
            "h": round(height_px, 2),
            "angle": 0.0,
        })
        cursor_x += width + gap
        added += 1
    return row if added else None