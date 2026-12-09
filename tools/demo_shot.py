"""生成 v2.0.1 界面截图（开发调试用）。

用法：
    .venv\\Scripts\\python.exe tools\\demo_shot.py <数据目录> <输出目录>

会依次保存：
    screenshot.png          我的文件总览
    screenshot_notes.png    文件夹页 + 目录树
    screenshot_editor.png   文档编辑器
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

import main as app_main  # noqa: E402


def ensure_folder(db, name: str, parent_id=None) -> int:
    for folder in db.list_folders(parent_id):
        if folder["name"] == name:
            return int(folder["id"])
    return int(db.create_group(name, parent_id))


def ensure_note(db, folder_id, title: str, text: str) -> int:
    for note in db.list_notes(folder_id):
        if note["title"] == title:
            return int(note["id"])
    return int(db.create_note(folder_id, title=title, html=f"<p>{text}</p>", text=text))


def main() -> None:
    data_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.getcwd(), "_demo")
    out_dir = sys.argv[2] if len(sys.argv) > 2 else data_dir
    os.makedirs(data_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    app = QApplication(sys.argv[:1])
    window = app_main.MainWindow(data_dir)
    window.resize(1440, 900)
    window.show()
    app.processEvents()

    db = window.db
    work = ensure_folder(db, "工作资料")
    project = ensure_folder(db, "2026 项目", work)
    ensure_folder(db, "生活记录")
    ensure_folder(db, "阅读笔记")
    for index in range(1, 7):
        ensure_note(
            db, [project, work, None][index % 3],
            f"示例文档 {index}：用于观察卡片排版的较长标题",
            f"这是示例文档 {index} 的正文内容，用于观察卡片摘要与文件路径的显示效果。")
    first_note = db.list_notes()[0]["id"] if db.list_notes() else None

    window.show_home()
    app.processEvents()
    window.grab().save(os.path.join(out_dir, "screenshot.png"))

    if first_note is not None:
        window.open_note(first_note, force=True)
        app.processEvents()
        window.show_current_files()
        app.processEvents()
        window.grab().save(os.path.join(out_dir, "screenshot_notes.png"))
        window.open_note(first_note, force=True)
        app.processEvents()
        window.grab().save(os.path.join(out_dir, "screenshot_editor.png"))
    print(f"saved to {out_dir}")
    window.close()


if __name__ == "__main__":
    main()
