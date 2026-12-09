"""图片行演示 + 截图（开发调试用）。

用法：
    .venv\\Scripts\\python.exe tools\\demo_image_row.py <数据目录> <输出目录>
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QBuffer, QIODevice, QTimer, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QTextCursor
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import Database  # noqa: E402
from app.image_row import add_image_bytes_to_row, build_row_with_images, new_row  # noqa: E402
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
    font.setPointSize(max(10, width // 14))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(image.rect(), Qt.AlignCenter, label)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def main() -> None:
    data_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.getcwd(), "_demo_row")
    out_dir = sys.argv[2] if len(sys.argv) > 2 else data_dir
    os.makedirs(data_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    app = QApplication(sys.argv[:1])
    window = app_main.MainWindow(data_dir)
    window.resize(1280, 900)
    window.show()
    app.processEvents()

    db: Database = window.db
    gid = None
    for group in db.list_groups():
        if group["name"] == "生活经验":
            gid = group["id"]
    if gid is None:
        gid = db.create_group("生活经验")
    window.library.refresh()

    existing = [n for n in db.list_notes() if n["title"] == "露营记录（图片行示例）"]
    if existing:
        note_id = existing[0]["id"]
    else:
        note_id = db.create_note(gid, title="露营记录（图片行示例）")
    window.library.refresh()
    window.open_note(note_id, force=True)

    editor = window.editor
    editor.load_note(note_id, "")
    cursor = editor.textCursor()
    cursor.insertText("露营记录\n")
    cursor.insertText("下面是图片行：三张照片自由摆放，图片下方可以直接添加说明；"
                      "整条图片行就在正文里编辑，不再弹独立窗口。\n")
    editor.setTextCursor(cursor)

    page = editor.page_width()
    row = new_row(page, 300)
    built = build_row_with_images(
        db, page,
        [
            gradient_png(640, 420, "#2f6feb", "#8ab4f8", "营地"),
            gradient_png(520, 420, "#1e8e3e", "#a8e6a1", "徒步"),
            gradient_png(560, 420, "#d0021b", "#ffb3a7", "晚餐"),
        ],
        height=300,
    )
    row["items"] = built["items"] if built else []
    # 第一张图片带一条锁宽说明
    if row["items"]:
        row["items"][0]["caption"] = {
            "text": "营地选在背风的山坡上，傍晚的光线最好。",
            "color": "#1a73e8",
            "align": "center",
        }
    # 再叠一张旋转的合影
    photo = add_image_bytes_to_row(db, row, gradient_png(420, 300, "#6b4fbb", "#d5c2ff", "合影"))
    if photo:
        photo["x"], photo["y"], photo["angle"] = page - 300, 40, -12.0
        photo["w"], photo["h"] = 250.0, 178.0
    row["height"] = 300

    row_id = editor.create_image_row(row)
    editor.moveCursor(QTextCursor.End)
    editor.insert_row_placeholder(row_id, row)
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.End)
    cursor.insertText("\n下面的表格里插了一张图：默认只占单元格宽度（约 1/3 页宽）。\n")
    editor.setTextCursor(cursor)
    editor.insert_table(3, 3)
    table = editor.current_table()
    if table is not None:
        table.cellAt(0, 0).firstCursorPosition().insertText("日程")
        editor.setTextCursor(table.cellAt(1, 1).firstCursorPosition())
        editor.insert_image_bytes(gradient_png(1200, 800, "#f4b400", "#ffe082", "表格内图片"))
    editor.moveCursor(QTextCursor.Start)
    window.save_current(manual=True)
    editor.set_zoom(1.0)
    editor.set_page_width(820)
    app.processEvents()

    def shot_doc() -> None:
        path = os.path.join(out_dir, "demo_row_document.png")
        window.grab().save(path)
        print("saved", path)
        # 打开页内编辑器截图
        editor.begin_row_edit(row_id)
        app.processEvents()
        QTimer.singleShot(500, shot_inline)

    def shot_inline() -> None:
        path = os.path.join(out_dir, "demo_row_editor.png")
        window.grab().save(path)
        print("saved", path)
        editor.finish_row_edit()
        app.quit()

    QTimer.singleShot(600, shot_doc)
    app.exec()
    window.close()


if __name__ == "__main__":
    main()
