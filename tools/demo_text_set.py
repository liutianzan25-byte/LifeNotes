"""文字集演示 + 截图（开发调试用）。

用法：
    .venv\\Scripts\\python.exe tools\\demo_text_set.py <数据目录> <输出目录>
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import Database  # noqa: E402
from app.text_set_dialog import TextSetEditor  # noqa: E402
import main as app_main  # noqa: E402


SET_ONE = (
    "<p><b>行程要点</b></p>"
    "<p>· 第一天：营地搭在背风处，傍晚拍云</p>"
    "<p>· 第二天：徒步 12 公里，<span style=\"color:#1a73e8\">蓝色记号</span>是补给点</p>"
    "<p>· 第三天：返程前收拾垃圾，<u>不留下痕迹</u></p>"
)
SET_TWO = (
    "<p><b>装备清单</b></p>"
    "<p>帐篷、睡袋、炉具、头灯</p>"
    "<p>充电宝 ×2，数据线，备用电池</p>"
    "<p>雨衣、急救包、驱蚊液</p>"
)


def main() -> None:
    data_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.getcwd(), "_demo_set")
    out_dir = sys.argv[2] if len(sys.argv) > 2 else data_dir
    os.makedirs(data_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    app = QApplication(sys.argv[:1])
    window = app_main.MainWindow(data_dir)
    window.resize(1420, 900)
    window.show()
    app.processEvents()

    db: Database = window.db
    gid = db.create_group("生活经验")
    note_id = db.create_note(gid, title="露营记录（文字集示例）")
    window.library.refresh()
    window.library.refresh()
    window.open_note(note_id, force=True)
    app.processEvents()

    db.update_note(
        note_id,
        "露营记录（文字集示例）",
        "<p>三天两夜的露营，正文只留结论，细节收进下面的文字集里。</p><p></p>",
        "三天两夜的露营，正文只留结论，细节收进下面的文字集里。",
    )
    window.open_note(note_id, force=True)
    app.processEvents()

    editor = window.editor
    editor.moveCursor(QTextCursor.End)
    editor.insertPlainText("三天两夜的露营，正文只留结论，细节收进下面的文字集里。")
    first = db.create_text_set(note_id, "行程要点", SET_ONE)
    editor.insert_text_set_placeholder(first)
    second = db.create_text_set(note_id, "装备清单", SET_TWO)
    editor.insert_text_set_placeholder(second)
    editor.moveCursor(QTextCursor.End)
    editor.insertPlainText("\n点卡片右上角的铅笔即可编辑（右键也有「编辑文字集」），两张卡片可以并排。")
    window.save_current()
    window.library.refresh()
    app.processEvents()

    def shot() -> None:
        window.grab().save(os.path.join(out_dir, "demo_text_set_document.png"))
        dialog = TextSetEditor(SET_ONE, "行程要点", window)
        dialog.resize(780, 560)
        dialog.show()
        app.processEvents()
        dialog.grab().save(os.path.join(out_dir, "demo_text_set_editor.png"))
        dialog.close()
        print("saved", os.path.join(out_dir, "demo_text_set_document.png"))
        print("saved", os.path.join(out_dir, "demo_text_set_editor.png"))
        window.close()
        app.quit()

    QTimer.singleShot(900, shot)
    app.exec()


if __name__ == "__main__":
    main()
