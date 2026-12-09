"""生成演示数据并截图（仅开发调试用）。

用法：
    .venv\\Scripts\\python.exe tools\\demo_shot.py <数据目录> <输出目录>
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QBuffer, QIODevice, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QTextCursor
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import Database  # noqa: E402
import main as app_main  # noqa: E402


def gradient_png(width: int, height: int, c1: str, c2: str, label: str) -> bytes:
    image = QImage(width, height, QImage.Format_ARGB32)
    painter = QPainter(image)
    grad = QLinearGradient(0, 0, width, height)
    grad.setColorAt(0, QColor(c1))
    grad.setColorAt(1, QColor(c2))
    painter.fillRect(0, 0, width, height, grad)
    painter.setPen(QColor("#ffffff"))
    font = painter.font()
    font.setPointSize(max(10, width // 12))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(image.rect(), Qt.AlignCenter, label)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def main() -> None:
    data_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.getcwd(), "_demo")
    out_dir = sys.argv[2] if len(sys.argv) > 2 else data_dir
    os.makedirs(data_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    app = QApplication(sys.argv[:1])
    window = app_main.MainWindow(data_dir)
    window.resize(1280, 840)
    window.show()
    app.processEvents()

    db: Database = window.db
    gid = None
    for group in db.list_groups():
        if group["name"] == "生活经验":
            gid = group["id"]
    if gid is None:
        gid = db.create_group("生活经验")
    window.reload_groups()

    existing = [n for n in db.list_notes() if n["title"] == "周末露营记录"]
    if existing:
        note_id = existing[0]["id"]
    else:
        note_id = db.create_note(gid, title="周末露营记录")
    window.reload_notes()
    window.open_note(note_id, force=True)

    editor = window.editor
    editor.load_note(note_id, "")
    cursor = editor.textCursor()
    cursor.insertText("周末露营记录\n")
    cursor.insertText("这次露营总结了三条经验：帐篷要背风、炉具要备燃料、夜里注意保暖。\n")
    editor.setTextCursor(cursor)
    editor.selectAll()
    editor.clear_format()
    editor.toggle_bold()
    editor.set_text_color("#1a73e8")
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.End)
    cursor.insertText("\n")
    editor.setTextCursor(cursor)

    # 三张并排的图片
    editor.insert_image_grid(
        [
            gradient_png(600, 400, "#2f6feb", "#8ab4f8", "营地"),
            gradient_png(600, 400, "#1e8e3e", "#a8e6a1", "徒步"),
            gradient_png(600, 400, "#d0021b", "#ffb3a7", "晚餐"),
        ],
        per_row=3,
    )
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.End)
    cursor.insertText("\n")
    cursor.insertText("最后是一张全景照片，可以拖动四角控制点自由缩放：\n")
    editor.setTextCursor(cursor)
    editor.insert_image_bytes(gradient_png(900, 420, "#6b4fbb", "#d5c2ff", "全景照片"), echo=True)
    positions = editor.image_positions()
    if positions:
        editor.select_image_at(positions[0])
    editor.moveCursor(QTextCursor.Start)
    window.save_current(manual=True)
    # 从 100% / 默认页宽开始演示
    editor.set_page_width(820)
    editor.set_zoom(1.0)
    app.processEvents()

    def shoot(name: str) -> None:
        app.processEvents()
        path = os.path.join(out_dir, name)
        window.grab().save(path)
        print(f"saved {path}  zoom={editor.zoom():.2f} page={editor.page_width()} "
              f"wrap={editor.lineWrapColumnOrWidth()} card={window.page_card.width()}")

    def step1() -> None:
        shoot("demo_100.png")
        editor.set_zoom(1.25)
        app.processEvents()
        QTimer.singleShot(400, step2)

    def step2() -> None:
        shoot("demo_125.png")
        editor.set_page_width(1140)
        app.processEvents()
        QTimer.singleShot(400, step3)

    def step3() -> None:
        shoot("demo_page1140.png")
        app.quit()

    QTimer.singleShot(600, step1)
    app.exec()
    window.close()


if __name__ == "__main__":
    main()
