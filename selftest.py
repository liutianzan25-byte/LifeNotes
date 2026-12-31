"""LifeNotes 自检脚本。

用法（开发环境）：
    .venv\\Scripts\\python.exe main.py --selftest
或者：
    .venv\\Scripts\\python.exe selftest.py [数据目录]

脚本会在离屏（offscreen）模式下启动完整界面，逐项验证：
分组 / 富文本格式（粗体、下划线、四色）/ 表格 / 表格内插图 / 粘贴与拖放图片 /
图片缩放 / 多图并排 / 固定页宽与整体缩放 / 全局搜索 /
SQLite 持久化 / 重新载入 / 图片资源恢复 / 导出 Word 与 HTML / ZIP 备份，并输出界面截图。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import traceback
import zipfile
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import (  # noqa: E402
    QAbstractAnimation,
    QBuffer,
    QEvent,
    QIODevice,
    QMimeData,
    QPoint,
    QPointF,
    QRect,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (  # noqa: E402
    QImage,
    QInputMethodEvent,
    QKeyEvent,
    QMouseEvent,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QComboBox,
    QDialog,
    QLabel,
    QPushButton,
    QTabBar,
    QTextEdit,
)

from app.database import Database, DuplicateNameError  # noqa: E402
from app.editor import (  # noqa: E402
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_RED,
    DEFAULT_PAGE_WIDTH,
)
from app.export_docx import export_note_to_docx  # noqa: E402
from app.export_markdown import export_note_to_markdown  # noqa: E402
from app.dialogs import (  # noqa: E402
    BatchExportDialog,
    FolderPickerDialog,
    SettingsDialog,
    ShortcutsDialog,
)
from app.image_row import (  # noqa: E402
    CAPTION_SIZE,
    ImageRowCanvas,
    caption_of,
    edit_caption_dialog,
    item_at,
    new_row,
    normalize_row,
    render_row,
    row_point_from_display,
)
from app.theme import COLORS, stylesheet  # noqa: E402
from app.metrics import LINE_HEIGHT, rows_to_px  # noqa: E402
from app.text_set import render_card  # noqa: E402
from app.scale import normalize_body_font, scale_html, unscale_html  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []
LOG_LINES: list[str] = []


def log(line: str) -> None:
    LOG_LINES.append(line)
    try:
        print(line)
    except Exception:  # noqa: BLE001  （打包为无控制台程序时 stdout 可能不可用）
        pass


def check(name: str, ok: bool, extra: str = "") -> bool:
    RESULTS.append((name, bool(ok), extra))
    log(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" -> {extra}" if extra and not ok else ""))
    return bool(ok)


def make_png(width: int = 80, height: int = 60, color: str = "#1a73e8") -> bytes:
    image = QImage(width, height, QImage.Format_ARGB32)
    image.fill(Qt.red if color == "red" else Qt.blue)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def run_selftest(data_dir: str | None = None) -> int:
    temp_dir = None
    if not data_dir:
        temp_dir = tempfile.mkdtemp(prefix="lifenotes_selftest_")
        data_dir = temp_dir
    else:
        # 每次运行使用独立的子目录，避免上次运行的数据影响结果
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        data_dir = os.path.join(os.path.abspath(data_dir), f"run_{stamp}")
    os.makedirs(data_dir, exist_ok=True)
    # 自检不能读写用户真实的 AppData 设置（否则会恢复真实窗口位置 / 标签）。
    os.environ["LIFENOTES_CONFIG_DIR"] = os.path.join(data_dir, "_selftest_config")
    log(f"[selftest] 数据目录：{data_dir}")

    import main as app_main

    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = None
    window2 = None
    exit_code = 1
    try:
        # ---------------------------------------------------------- 1. 数据库
        db = Database(os.path.join(data_dir, "db_only_test.db"))
        check("数据库创建成功", os.path.exists(db.db_path), db.db_path)
        gid = db.create_group("工作")
        check("新建分组", db.get_group(gid)["name"] == "工作")
        try:
            db.create_group("工作")
            check("分组重名被拒绝", False, "重复名称竟然创建成功")
        except DuplicateNameError:
            check("分组重名被拒绝", True)
        note_id = db.create_note(gid, title="数据库笔记")
        db.update_note(note_id, "数据库笔记", "<p>hello 世界</p>", "hello 世界")
        check("全局搜索：正文", len(db.search("世界")) == 1)
        check("全局搜索：标题", len(db.search("数据库")) == 1)
        check("全局搜索：无结果", len(db.search("绝不存在的内容")) == 0)
        img_id = db.add_image("image/png", make_png())
        check("图片写入", db.get_image(img_id) is not None)
        orphan = db.add_image("image/png", make_png())
        db.update_note(note_id, "数据库笔记", f'<img src="lnimg://{img_id}">', "x")
        removed = db.gc_images()
        check("图片回收（删除未引用图片）", removed == 1 and db.get_image(orphan) is None,
              f"removed={removed}")
        json_path = os.path.join(data_dir, "db_export.json")
        db.export_json(json_path)
        check("导出 JSON", os.path.getsize(json_path) > 0)
        db3 = Database(os.path.join(data_dir, "db_import_target.db"))
        result = db3.import_data(json.load(open(json_path, encoding="utf-8")), "merge")
        check("导入 JSON", result["notes"] >= 1 and db3.image_count() == 1, str(result))
        db3.close()

        # 层级文件夹：不同父级可重名，同一父级不可重名
        parent_folder = db.create_group("层级父")
        child_folder = db.create_group("层级子", parent_folder)
        other_parent = db.create_group("另一个父级")
        same_name_elsewhere = db.create_group("层级子", other_parent)
        check("文件夹：允许在不同父级使用同名",
              same_name_elsewhere != child_folder
              and db.get_folder(same_name_elsewhere)["parent_id"] == other_parent)
        try:
            db.create_group("层级子", parent_folder)
            sibling_duplicate = False
        except DuplicateNameError:
            sibling_duplicate = True
        check("文件夹：同一父级重名被拒绝", sibling_duplicate)
        check("文件夹：路径可读",
              db.folder_path_text(child_folder) == "层级父 / 层级子")
        nested_note = db.create_note(child_folder, title="嵌套文档")
        check("文件夹：递归列出文档",
              any(n["id"] == nested_note for n in db.list_notes_in_tree(parent_folder)))
        check("文件夹：禁止移动到自己的子级",
              not db.can_move_folder(parent_folder, child_folder))
        move_parent = db.create_group("移动目标")
        db.move_folder(child_folder, move_parent)
        check("文件夹：可移动到另一个文件夹",
              db.get_folder(child_folder)["parent_id"] == move_parent)
        db.move_folder(child_folder, parent_folder)
        # 旧版扁平分组表自动迁移为可嵌套文件夹
        old_db_path = os.path.join(data_dir, "old_schema.db")
        old_conn = sqlite3.connect(old_db_path)
        old_conn.executescript(
            """
            CREATE TABLE groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER REFERENCES groups(id) ON DELETE SET NULL,
                title TEXT NOT NULL DEFAULT '',
                content_html TEXT NOT NULL DEFAULT '',
                content_text TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO groups(id, name, sort_order, created_at)
                VALUES(7, '旧分组', 1, '2025-01-01 00:00:00');
            INSERT INTO notes(group_id, title, content_html, content_text,
                              created_at, updated_at)
                VALUES(7, '旧文档', '<p>旧</p>', '旧',
                       '2025-01-01 00:00:00', '2025-01-01 00:00:00');
            """
        )
        old_conn.commit()
        old_conn.close()
        migrated = Database(old_db_path)
        migrated_columns = [row["name"] for row in
                            migrated.conn.execute("PRAGMA table_info(groups)").fetchall()]
        migrated_note = migrated.get_note(1)
        check("旧库迁移：groups 增加 parent_id",
              "parent_id" in migrated_columns and migrated.get_group(7) is not None,
              str(migrated_columns))
        check("旧库迁移：文档归属保留",
              migrated_note is not None and migrated_note["group_id"] == 7)
        check("旧库迁移：外键完整",
              not migrated.conn.execute("PRAGMA foreign_key_check").fetchall())
        check("旧库迁移：升级前自动备份",
              os.path.exists(old_db_path + ".before-v2"))
        migrated.close()

        # 嵌套文件夹随 JSON 导出 / 导入
        nested_payload = db.export_data()
        db_nested = Database(os.path.join(data_dir, "nested_import.db"))
        nested_result = db_nested.import_data(nested_payload, "replace")
        imported_parent = next(g for g in db_nested.list_folders(None)
                               if g["name"] == "层级父")
        imported_child = next(g for g in db_nested.list_folders(imported_parent["id"])
                              if g["name"] == "层级子")
        imported_notes = db_nested.list_notes(imported_child["id"])
        check("文件夹：JSON 导入保留层级",
              nested_result["notes"] >= 1
              and any(n["title"] == "嵌套文档" for n in imported_notes),
              str(nested_result))
        db_nested.close()
        db.close()

        # ---------------------------------------------------------- 2. 界面
        window = app_main.MainWindow(data_dir)
        window.resize(1280, 820)
        window.show()
        app.processEvents()
        check("主窗口创建（含欢迎文档）", window.db.count_notes() >= 1)
        check("默认阅读字号：100% / 820 px / 11pt 基准",
              abs(window.editor.zoom() - 1.0) < 1e-6
              and window.editor.page_width() == DEFAULT_PAGE_WIDTH
              and abs(window.editor._base_point_size - 11.0) < 0.01,
              f"zoom={window.editor.zoom():.3f} page={window.editor.page_width()} "
              f"base={window.editor._base_point_size:.2f}")
        window.settings.setValue("text_layout_revision", 0)
        window.settings.setValue("page_width", 1140)
        window.settings.setValue("zoom", 0.847)
        window.settings.setValue("fit_width", False)
        window._restore_view_settings()
        check("旧版整页缩小设置迁移为 100% / 820 px",
              abs(window.editor.zoom() - 1.0) < 1e-6
              and window.editor.page_width() == DEFAULT_PAGE_WIDTH
              and int(window.settings.value("text_layout_revision")) == 1,
              f"zoom={window.editor.zoom():.3f} page={window.editor.page_width()}")
        check("所有原深灰背景改为 #f4f6f8",
              COLORS["window"].lower() == "#f4f6f8"
              and COLORS["hover"].lower() == "#f4f6f8")
        check("全局样式表不再包含 #eef1f6", "#eef1f6" not in stylesheet().lower())
        check("界面：默认显示“我的文件” + 多文档标签栏",
              window.file_btn is not None
              and window.tabs.count() >= 2
              and window.tabs.tabText(0) == "我的文件"
              and window.rail.width() == 43,
              f"tabs={window.tabs.count()} rail={window.rail.width()}")
        check("界面：左上角图标按钮已移除", not hasattr(window, "logo_btn"))
        check("快捷键：粗体 / 下划线不再绑定 Control，Ctrl+F 是文档内搜索",
              window.act_bold.shortcut().isEmpty()
              and window.act_underline.shortcut().isEmpty()
              and window.act_find.shortcut().toString() == "Ctrl+F",
              f"{window.act_bold.shortcut().toString()}|"
              f"{window.act_underline.shortcut().toString()}|"
              f"{window.act_find.shortcut().toString()}")
        check("提示：粗体 / 下划线不再显示快捷键提示",
              "Ctrl+B" not in window.act_bold.toolTip()
              and "Ctrl+U" not in window.act_underline.toolTip(),
              f"{window.act_bold.toolTip()} / {window.act_underline.toolTip()}")
        note_columns = [row["name"] for row in
                        window.db.conn.execute("PRAGMA table_info(notes)").fetchall()]
        check("旧库标签列与标签数据已移除", "tags" not in note_columns, str(note_columns))
        check("标签 UI 已全部移除",
              not hasattr(window, "tags_edit")
              and not hasattr(window, "tag_list")
              and not hasattr(window, "search_mode"))
        check("黑色悬浮提示已禁用",
              window._no_tooltip_filter is not None
              and window.library.tree.toolTip() == "")
        check("工具栏：放大 / 缩小按钮已移除",
              window.act_zoom_in not in window.toolbar.actions()
              and window.act_zoom_out not in window.toolbar.actions())

        # 缩放换算（纯函数）先做单元级验证
        sample = ('<p style="font-size:11pt;">文字</p>'
                  '<p><img src="lnimg://abc" width="300" height="200" /></p>')
        scaled = scale_html(sample, 1.25)
        check("缩放换算：字号按比例", "font-size:13.75pt" in scaled, scaled[:90])
        check("缩放换算：图片尺寸按比例",
              'width="375"' in scaled and 'height="250"' in scaled, scaled[:120])
        check("缩放换算：往返一致", unscale_html(scaled, 1.25) == sample)
        check("缩放换算：1.0 时内容不变", scale_html(sample, 1.0) == sample)

        legacy_sizes = (
            '<p><span style=" font-family:\'Microsoft YaHei UI\'; font-size:10pt;">旧版</span>'
            '<span style=" font-size:10.99pt;">缩放零头</span>'
            '<span style=" font-size:16px;">网页粘贴</span></p>'
        )
        unified = normalize_body_font(legacy_sizes)
        check("正文字号统一：10pt / 10.99pt / 16px 全部收敛到 11pt",
              unified.count("font-size:11pt") == 3
              and "10pt" not in unified and "16px" not in unified
              and "Microsoft YaHei UI" not in unified, unified)

        from app.editor import NoteEditor  # noqa: PLC0415
        probe = NoteEditor(window.db, window)
        probe.hide()
        probe.embed_mode = True
        probe.load_note(None, legacy_sizes)
        probe_doc = probe.document()
        probe_sizes = set()
        for i in range(probe_doc.blockCount()):
            it = probe_doc.findBlockByNumber(i).begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid() and frag.text().strip():
                    fmt = frag.charFormat()
                    probe_sizes.add(round(fmt.fontPointSize()
                                          or probe_doc.defaultFont().pointSizeF(), 2))
                it += 1
        check("载入旧文档后正文只有一种字号", len(probe_sizes) == 1, str(sorted(probe_sizes)))
        window.setStyleSheet(stylesheet())
        app.processEvents()
        expected_pt = probe._base_point_size * probe.zoom()
        check("重新应用样式表不会把正文字号压回 10pt",
              abs(probe_doc.defaultFont().pointSizeF() - expected_pt) < 0.01,
              f"doc={probe_doc.defaultFont().pointSizeF()} 期望={expected_pt}")
        probe.deleteLater()
        app.processEvents()

        # 固定页宽 + 整体缩放（先复位：关掉「适应窗口」、显示分组栏，测严格固定页宽）
        window.set_fit_width(False)
        window.editor.set_zoom(1.0)
        window.editor.set_page_width(DEFAULT_PAGE_WIDTH)
        window.editor.set_page_width(960)
        check("固定页宽生效", window.editor.lineWrapColumnOrWidth() == 960,
              str(window.editor.lineWrapColumnOrWidth()))
        window.editor.set_zoom(1.5)
        check("缩放后排版宽度按比例（排版不变）",
              window.editor.lineWrapColumnOrWidth() == 1440,
              str(window.editor.lineWrapColumnOrWidth()))
        check("缩放后默认字号同步放大（字体随缩放变化）",
              abs(window.editor.document().defaultFont().pointSizeF() - 16.5) < 0.01,
              str(window.editor.document().defaultFont().pointSizeF()))
        check("缩放比例写入设置", abs(float(window.settings.value("zoom")) - 1.5) < 1e-6,
              str(window.settings.value("zoom")))
        geo_before_zoom = window.geometry()
        window.apply_zoom(1.2)
        for _ in range(3):
            app.processEvents()
        check("缩放不动外层界面：窗口位置与大小保持不变",
              window.geometry() == geo_before_zoom,
              f"{geo_before_zoom.getRect()} -> {window.geometry().getRect()}")
        window.editor.set_zoom(1.0)
        window.editor.set_page_width(DEFAULT_PAGE_WIDTH)
        check("恢复 100% 与默认页宽",
              abs(window.editor.zoom() - 1.0) < 1e-6
              and window.editor.lineWrapColumnOrWidth() == DEFAULT_PAGE_WIDTH
              and abs(window.editor.document().defaultFont().pointSizeF() - 11.0) < 0.01)

        # 适应窗口：页面不超出可视区，底部没有横向滚动条
        window.resize(1000, 820)
        window.set_fit_width(True)
        for _ in range(4):
            app.processEvents()
        check("适应窗口：页宽不超过可视宽度",
              window.editor.lineWrapColumnOrWidth() <= window.editor.viewport().width(),
              f"wrap={window.editor.lineWrapColumnOrWidth()} view={window.editor.viewport().width()}")
        check("适应窗口：没有横向滚动条",
              not window.editor.horizontalScrollBar().isVisible())
        check("适应窗口：页宽被收缩到设定值以内",
              window.editor.layout_page_width() <= window.editor.page_width() + 0.5)
        zoom_before_resize = window.editor.zoom()
        window.resize(1400, 860)
        for _ in range(4):
            app.processEvents()
        check("窗口变宽后页宽恢复设定值",
              window.editor.layout_page_width() >= window.editor.page_width() - 1.5,
              f"layout={window.editor.layout_page_width():.0f} page={window.editor.page_width()}")
        check("拖动窗口不再改变正文字号",
              abs(window.editor.zoom() - zoom_before_resize) < 1e-6,
              f"{zoom_before_resize:.3f} -> {window.editor.zoom():.3f}")
        # 后面的断言按严格固定页宽（显示像素 = 规范像素）来验证，先关掉适应窗口
        window.set_fit_width(False)
        window.resize(1400, 860)
        for _ in range(4):
            app.processEvents()
        window.editor.set_zoom(1.0)
        window.editor.set_page_width(DEFAULT_PAGE_WIDTH)
        for _ in range(2):
            app.processEvents()

        group_id = window.db.create_group("生活经验")
        window.library.refresh()
        check("界面新建分组", any(g["name"] == "生活经验" for g in window.db.list_groups()))

        window.new_note(group_id)
        app.processEvents()
        target_id = window.current_note_id
        check("新建文档并打开", target_id is not None and window.db.get_note(target_id) is not None)

        window.title_edit.setText("生活经验测试文档")
        window.editor.setFocus()
        cursor = window.editor.textCursor()
        cursor.insertText("这是一段测试正文 ABC")
        window.editor.setTextCursor(cursor)
        window.editor.selectAll()
        app.processEvents()

        # 通过工具栏动作设置格式
        window.act_bold.setChecked(False)
        window._toggle_bold(True)
        window._toggle_underline(True)
        window._apply_color(COLOR_RED)
        app.processEvents()
        html = window.editor.toHtml().replace(" ", "")
        check("粗体格式写入 HTML", "font-weight:700" in html)
        check("下划线格式写入 HTML", "text-decoration:underline" in html)
        check("红色格式写入 HTML", "color:#d0021b" in html)

        # 清除格式 + 蓝/绿颜色按钮
        window.editor.clear_format()
        html = window.editor.toHtml().replace(" ", "")
        check("清除格式", "font-weight:700" not in html)
        window._apply_color(COLOR_BLUE)
        window._apply_color(COLOR_GREEN)
        html = window.editor.toHtml().replace(" ", "")
        check("蓝色/绿色颜色按钮可用", "color:#1e8e3e" in html or "color:#1a73e8" in html)

        # 重新应用粗体/下划线，保证保存的内容带格式
        window.editor.clear_format()
        window._toggle_bold(True)
        window._toggle_underline(True)
        window._apply_color(COLOR_RED)

        # ---------------------------------------------------------- 3. 表格
        window.editor.moveCursor(QTextCursor.End)
        window.editor.insert_table(2, 3)
        table = window.editor.current_table()
        check("插入表格", table is not None and table.rows() == 2 and table.columns() == 3)
        if table is not None:
            cell = table.cellAt(0, 0)
            cell_cursor = cell.firstCursorPosition()
            cell_cursor.insertText("表格内文字")
            window.editor.setTextCursor(cell_cursor)
            check("表格内可输入文字", "表格内文字" in window.editor.toPlainText())
            # 表格单元格内插入图片
            check("表格单元格内插入图片",
                  window.editor.insert_image_bytes(make_png(120, 90, "red"), echo=False))
            cell2 = table.cellAt(1, 2)
            window.editor.setTextCursor(cell2.firstCursorPosition())
            check("第二个单元格插入图片",
                  window.editor.insert_image_bytes(make_png(60, 60), echo=False))

        window.editor.table_insert_row(True)
        window.editor.table_insert_column(True)
        table = window.editor.current_table()
        check("表格增行/增列", table is not None and table.rows() == 3 and table.columns() == 4)

        # 表格菜单操作：插入行/列、删除行/列
        if table is not None:
            window.editor.table_insert_row(True)
            window.editor.table_delete_row()
            window.editor.table_insert_column(True)
            window.editor.table_delete_column()
            table = window.editor.current_table()
            check("表格菜单：增删行列",
                  table is not None and table.rows() == 3 and table.columns() == 4)
            menu_texts = [a.text() for a in window.editor.build_context_menu().actions()]
            check("右键菜单：表格操作已平铺，无二级子菜单",
                  "删除整个表格" in menu_texts
                  and all(a.menu() is None
                          for a in window.editor.build_context_menu().actions()),
                  str(menu_texts))

        # ------------------------------------------------- 3.1 粘贴 / 拖放图片
        clip = QMimeData()
        clip_image = QImage.fromData(make_png(50, 40))
        check("测试用图片可解析", not clip_image.isNull())
        clip.setImageData(clip_image)
        before = window.db.image_count()
        rows_before = window.db.row_count()
        window.editor.moveCursor(QTextCursor.End)
        window.editor.insertFromMimeData(clip)
        check("粘贴剪贴板图片（表格外自动生成图片行）",
              window.db.image_count() == before + 1 and window.db.row_count() == rows_before + 1,
              f"images {before}->{window.db.image_count()} rows {rows_before}->{window.db.row_count()}")

        drop_path = os.path.join(data_dir, "drop_test.png")
        with open(drop_path, "wb") as fh:
            fh.write(make_png(70, 50))
        drop = QMimeData()
        drop.setUrls([QUrl.fromLocalFile(drop_path)])
        check("拖放图片文件被接受", window.editor.canInsertFromMimeData(drop))
        before = window.db.image_count()
        rows_before = window.db.row_count()
        window.editor.moveCursor(QTextCursor.End)
        window.editor.insertFromMimeData(drop)
        check("拖放图片文件插入成功（自动生成图片行）",
              window.db.image_count() == before + 1 and window.db.row_count() == rows_before + 1)

        # ------------------------------------------------- 3.1b 图片缩放
        window.editor.moveCursor(QTextCursor.End)
        check("插入可缩放图片（400×300）",
              window.editor.insert_image_bytes(make_png(400, 300, "red"), echo=False))
        positions = window.editor.image_positions()
        check("可以枚举文档中的图片位置", len(positions) >= 3, str(len(positions)))
        image_pos = positions[-1]
        check("选中图片", window.editor.select_image_at(image_pos))
        rect = window.editor.image_rect_at(image_pos)
        check("图片可定位到显示区域", rect is not None and rect.width() > 0, str(rect))
        check("图片原始尺寸可读", window.editor.image_original_size(image_pos) == (400, 300),
              str(window.editor.image_original_size(image_pos)))

        check("按像素设置图片宽度", window.editor.set_image_width(image_pos, 200))
        size = window.editor.image_current_size(image_pos)
        check("图片按原比例缩放（200×150）", size == (200, 150), str(size))
        window.editor.scale_image_at(image_pos, 1.1)
        check("图片放大 10%", window.editor.image_current_size(image_pos) == (220, 165),
              str(window.editor.image_current_size(image_pos)))
        page = window.editor.effective_page_width()
        window.editor.fit_image_to_page(image_pos, 0.5)
        half = window.editor.image_current_size(image_pos)[0]
        check("按页宽 50% 缩放", half == int(page * 0.5) - 24, f"{half} vs {int(page * 0.5) - 24}")
        check("恢复原始大小", window.editor.reset_image_size(image_pos)
              and window.editor.image_current_size(image_pos) == (400, 300),
              str(window.editor.image_current_size(image_pos)))
        # 留一个已知尺寸，稍后验证保存 / 重新打开后依然保留
        window.editor.set_image_width(image_pos, 320)
        check("图片尺寸已设为 320", window.editor.image_current_size(image_pos)[0] == 320)

        # ------------------------------------------------- 3.1c 图片行（画布）
        window.editor.moveCursor(QTextCursor.End)
        row_images = [make_png(300, 200, "red"), make_png(240, 180)]
        row_id = window.editor.insert_image_datas_as_row(row_images) and \
            window.editor.row_id_at(window.editor.image_positions(include_rows=True)[-1])
        check("创建图片行并插入占位图", bool(row_id), str(row_id))
        check("数据库里存在图片行记录", window.db.row_count() >= 1,
              str(window.db.row_count()))
        row_html = window.editor.toHtml()
        check("正文 HTML 含图片行占位", "lnrow://" in row_html)
        row_positions = window.editor.image_positions(include_rows=True)
        row_position = row_positions[-1]
        check("图片行可被精确定位", window.editor.row_id_at(row_position) == row_id,
              str(window.editor.row_id_at(row_position)))
        check("图片行不参与普通图片缩放", not window.editor.select_image_at(row_position))
        row_data = window.db.get_image_row(row_id)
        check("图片行含 2 张图片", len(row_data.get("items") or []) == 2,
              str(len(row_data.get("items") or [])))
        check("图片行渲染成功",
              not render_row(window.db, row_data, 1.0).isNull())
        resource = window.editor.document().resource(
            QTextDocument.ImageResource, QUrl(f"lnrow://{row_id}"))
        check("图片行资源可渲染",
              resource is not None and hasattr(resource, "isNull") and not resource.isNull())
        row_dpr = window.editor.devicePixelRatioF()
        check("图片行位图按屏幕设备像素比超采样（高分屏不发虚）",
              abs(resource.devicePixelRatio() - row_dpr) < 1e-6
              and resource.width() >= round(
                  resource.deviceIndependentSize().width() * row_dpr) - 2,
              f"physical={resource.width()}x{resource.height()} "
              f"logical={resource.deviceIndependentSize()} dpr={resource.devicePixelRatio()}")

        # 图片说明只存文字，不参与渲染
        row_data = window.db.get_image_row(row_id)
        row_data["items"][0]["caption"] = {"text": "第一张图片的说明文字"}
        # 旧版本的任意文本框不应再参与数据模型
        legacy_row = {
            **row_data,
            "items": row_data["items"] + [{
                "type": "text", "x": 560.0, "y": 20.0, "w": 220.0, "h": 90.0,
                "angle": 0.0, "html": "<p>旧文本框</p>", "size": 12.0,
            }],
        }
        check("旧版自由文本框已被数据模型移除",
              all(item.get("type") == "image" for item in normalize_row(legacy_row)["items"]))
        window.db.update_image_row(row_id, row_data, target_id)
        check("图片行可再编辑并刷新", window.editor.refresh_image_row(row_id))
        refreshed = window.db.get_image_row(row_id)
        check("图片行含说明文字",
              (refreshed["items"][0].get("caption") or {}).get("text") == "第一张图片的说明文字")
        with_caption = render_row(window.db, refreshed, 1.0)
        without_caption_row = {
            **refreshed,
            "items": [
                {k: v for k, v in item.items() if not (i == 0 and k == "caption")}
                for i, item in enumerate(refreshed["items"])
            ],
        }
        without_caption = render_row(window.db, without_caption_row, 1.0)
        check("说明不在正常渲染 / 导出图里显示",
              not with_caption.isNull() and not without_caption.isNull()
              and with_caption.size() == without_caption.size()
              and bytes(with_caption.constBits()) == bytes(without_caption.constBits()))
        check("说明字号仍与正文默认字号一致", CAPTION_SIZE == 11.0, str(CAPTION_SIZE))

        # 说明对话框：只有一个输入框；关闭即保存；清空 = 无说明
        def exercise_caption_dialog(item: dict, text: str, *, accept: bool):
            seen: dict = {}

            def interact(attempt: int = 0) -> None:
                dialog = QApplication.activeModalWidget()
                if not isinstance(dialog, QDialog):
                    dialog = next((w for w in QApplication.topLevelWidgets()
                                   if isinstance(w, QDialog) and w.isVisible()), None)
                if dialog is None:
                    if attempt < 20:
                        QTimer.singleShot(20, lambda: interact(attempt + 1))
                    return
                seen["title"] = dialog.windowTitle()
                seen["labels"] = [w.text() for w in dialog.findChildren(QLabel) if w.text()]
                seen["buttons"] = [w.text() for w in dialog.findChildren(QPushButton) if w.text()]
                seen["combos"] = len(dialog.findChildren(QComboBox))
                editors = dialog.findChildren(QTextEdit)
                seen["editors"] = len(editors)
                if editors:
                    seen["placeholder"] = editors[0].placeholderText()
                    seen["top"] = editors[0].mapTo(dialog, QPoint(0, 0)).y()
                    seen["background"] = dialog.grab().toImage().pixelColor(3, 3).name()
                    editors[0].setPlainText(text)
                icon = dialog.windowIcon().pixmap(16, 16).toImage()
                seen["icon_blank"] = icon.isNull() or all(
                    icon.pixelColor(x, y).alpha() == 0
                    for x in range(icon.width()) for y in range(icon.height()))
                if accept:
                    dialog.accept()
                else:
                    dialog.reject()

            QTimer.singleShot(30, interact)
            changed = edit_caption_dialog(None, item)
            return changed, seen

        caption_item = {}
        changed, seen = exercise_caption_dialog(caption_item, "右键说明", accept=False)
        check("说明对话框只剩一张输入框（无颜色 / 对齐 / 删除 / 取消 / 保存）",
              seen.get("editors") == 1 and not seen.get("labels")
              and not seen.get("buttons") and seen.get("combos") == 0,
              str(seen))
        check("说明对话框只保留输入框，不再有标题文字，顶部留白已收紧",
              not str(seen.get("title", "")).strip()
              and seen.get("placeholder") == "输入这张图片的说明…"
              and int(seen.get("top", 99)) <= 12,
              str(seen))
        check("说明对话框使用浅色底且标题栏无图标",
              str(seen.get("background", "")).lower() == "#f4f6f8"
              and bool(seen.get("icon_blank")),
              str(seen))
        check("关闭说明对话框自动保存最新文字",
              changed and (caption_of(caption_item) or {}).get("text") == "右键说明",
              str(caption_item))
        changed, _ = exercise_caption_dialog(caption_item, "", accept=True)
        check("说明文字清空即视为无说明",
              changed and caption_of(caption_item) is None, str(caption_item))
        changed, _ = exercise_caption_dialog(caption_item, "右键说明", accept=True)
        check("重新输入说明可以正常保存",
              changed and (caption_of(caption_item) or {}).get("text") == "右键说明",
              str(caption_item))
        changed, _ = exercise_caption_dialog(caption_item, "右键说明", accept=False)
        check("说明未改动时关闭不产生修改", not changed, str(caption_item))

        # 旋转与自由摆放
        refreshed["items"][0]["angle"] = 15.0
        refreshed["items"][0]["x"] = 40.0
        window.db.update_image_row(row_id, refreshed, target_id)
        rotated = render_row(window.db, refreshed, 1.0)
        check("图片可旋转/自由摆放后仍可渲染", not rotated.isNull())

        # 未被引用的图片行可以被回收
        orphan_row = window.db.create_image_row(target_id, {"items": [], "width": 800,
                                                           "height": 200})
        check("未引用的图片行被回收", window.db.gc_rows() >= 1
              and window.db.get_image_row(orphan_row) is None)

        # ------------------------------------------------- 3.1d 表格单元格插图尺寸
        window.editor.moveCursor(QTextCursor.End)
        window.editor.insert_table(3, 3)
        table = window.editor.current_table()
        cell_before = window.editor.image_positions()
        window.editor.setTextCursor(table.cellAt(1, 1).firstCursorPosition())
        check("在 3×3 单元格里插入大图", window.editor.insert_image_bytes(make_png(1200, 800)))
        cell_positions = window.editor.image_positions()
        check("单元格里出现了新图片", len(cell_positions) == len(cell_before) + 1,
              f"{len(cell_before)} -> {len(cell_positions)}")
        cell_image_width = window.editor.image_current_size(cell_positions[-1])[0]
        page_now = window.editor.effective_page_width()
        check("单元格插图默认约页宽 1/3（不会撑大表格）",
              abs(cell_image_width - page_now / 3) <= 30,
              f"width={cell_image_width} page/3={int(page_now / 3)}")
        check("单元格插图小于页宽一半", cell_image_width < page_now / 2,
              str(cell_image_width))
        # 清理：删掉这个 3×3 表格，保持后面对表格数量的断言稳定
        window.editor.table_delete()

        window.editor.select_image_at(image_pos)
        menu = window.editor.build_context_menu()
        image_texts = [action.text() for action in menu.actions()]
        check("右键菜单：图片缩放项齐全",
              all(t in image_texts for t in ("图片尺寸…", "图片放大 10%", "图片缩小 10%",
                                             "适应页宽", "恢复原始大小", "删除图片")),
              str(image_texts))

        # ------------------------------------------------- 3.1e 图片行交互细节
        on_row_cursor = window.editor.textCursor()
        on_row_cursor.setPosition(row_position)
        window.editor.setTextCursor(on_row_cursor)
        for _ in range(3):
            app.processEvents()
        check("光标停在图片行上时不显示光标", window.editor.cursorWidth() == 0,
              str(window.editor.cursorWidth()))
        on_text_cursor = window.editor.textCursor()
        on_text_cursor.setPosition(1)
        window.editor.setTextCursor(on_text_cursor)
        for _ in range(3):
            app.processEvents()
        check("普通文字处恢复光标显示", window.editor.cursorWidth() == 1,
              str(window.editor.cursorWidth()))

        first_item = (refreshed.get("items") or [{}])[0]
        item_cx = float(first_item.get("x", 0)) + float(first_item.get("w", 0)) / 2
        item_cy = float(first_item.get("y", 0)) + float(first_item.get("h", 0)) / 2
        check("按行坐标可命中行内图片", item_at(refreshed, item_cx, item_cy) is first_item)
        px, py = row_point_from_display(refreshed, 410.0, 120.0, 820.0)
        check("双击坐标换算（显示坐标 → 行坐标）",
              abs(px - 410.0) < 0.01 and abs(py - 120.0) < 0.01, f"{px},{py}")

        # 用独立编辑器验证「视口坐标 → 图片行」的识别（不受主窗口滚动位置影响）
        from app.editor import NoteEditor
        from app.image_row import add_image_bytes_to_row

        probe = NoteEditor(window.db)
        probe.note_id = target_id
        probe.resize(900, 600)
        probe.show()
        for _ in range(3):
            app.processEvents()
        probe_row = new_row(820, 200)
        if add_image_bytes_to_row(window.db, probe_row, make_png(240, 160)) is not None:
            probe_id = probe.insert_image_row(probe_row)
            for _ in range(4):
                app.processEvents()
            probe_positions = [p for p in probe.image_positions(include_rows=True)
                               if probe.row_id_at(p)]
            probe_rect = probe.image_rect_at(probe_positions[0]) if probe_positions else None
            probe_hit = probe.row_hit_at(probe_rect.center()) if probe_rect else None
            check("视口里能识别出图片行",
                  probe_hit is not None and probe_hit[0] == probe_id, str(probe_hit))
            if probe_positions:
                check("图片行可以整体删除", probe.delete_image_row_at(probe_positions[0]))
        else:
            check("视口里能识别出图片行", False, "无法把图片放进图片行")
        probe.close()

        # 图片行画布：Ctrl+V 粘贴剪贴板图片
        paste_row = new_row(820, 160)
        paste_canvas = ImageRowCanvas(window.db, paste_row)
        paste_canvas.show()
        app.processEvents()
        QApplication.clipboard().setImage(QImage.fromData(make_png(64, 48)))
        QApplication.sendEvent(
            paste_canvas, QKeyEvent(QEvent.KeyPress, Qt.Key_V, Qt.ControlModifier, "v"))
        app.processEvents()
        check("图片行画布支持 Ctrl+V 粘贴图片", len(paste_canvas.items()) == 1,
              str(len(paste_canvas.items())))
        paste_canvas.close()

        # 图片行/文字集点击：点到对象本身不再误建行；只有末尾点对象下方才补行
        click_editor = NoteEditor(window.db)
        click_editor.note_id = target_id
        click_editor.resize(900, 650)
        click_editor.show()
        for _ in range(3):
            app.processEvents()
        click_editor.load_note(target_id, "")
        click_editor.insert_image_row(new_row(820, 160))
        for _ in range(4):
            app.processEvents()
        click_positions = [p for p in click_editor.image_positions(include_rows=True)
                           if click_editor.row_id_at(p)]
        click_rect = click_editor.image_rect_at(click_positions[0]) if click_positions else None
        blocks_before_center = click_editor.document().blockCount()
        if click_rect is not None:
            click_editor.ensure_caret_below_object(click_rect.center())
        center_no_new = click_editor.document().blockCount() == blocks_before_center
        cursor = click_editor.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertBlock()
        cursor.insertText("下面已经有正文")
        click_editor.setTextCursor(cursor)
        app.processEvents()
        blocks_before_below = click_editor.document().blockCount()
        if click_rect is not None:
            below_point = QPoint(click_rect.center().x(), click_rect.bottom() + 4)
            click_editor.ensure_caret_below_object(below_point)
        text_below_no_new = click_editor.document().blockCount() == blocks_before_below
        click_editor.load_note(target_id, "")
        click_editor.insert_image_row(new_row(820, 160))
        for _ in range(4):
            app.processEvents()
        last_positions = [p for p in click_editor.image_positions(include_rows=True)
                          if click_editor.row_id_at(p)]
        last_rect = click_editor.image_rect_at(last_positions[0]) if last_positions else None
        last_below_ok = False
        if last_rect is not None:
            last_below_ok = click_editor.ensure_caret_below_object(
                QPoint(last_rect.center().x(), last_rect.bottom() + 4))
        check("点击图片行本身不误建行；有正文时也不建；末尾点下方才补行",
              center_no_new and text_below_no_new and last_below_ok,
              f"center={center_no_new} below={text_below_no_new} last={last_below_ok}")
        click_editor.close()

        # 图片行改为“正文里就地编辑”：没有弹窗、没有文字大小、没有自由文本框
        check("图片行弹窗编辑器已移除", not hasattr(app_main, "ImageRowEditor"))
        ui_canvas = ImageRowCanvas(window.db, new_row(820, 160))
        check("图片行画布不再提供文本框 / 字号接口",
              not hasattr(ui_canvas, "add_text_box")
              and not hasattr(ui_canvas, "set_text_size")
              and not hasattr(ui_canvas, "commit_text_edit"))
        check("固定行高单位：4 行 = 80px", LINE_HEIGHT == 20 and rows_to_px(4) == 80)
        check("图片行最短高度限制为 3 行", rows_to_px(0) == 3 * LINE_HEIGHT
              and rows_to_px(2) == 3 * LINE_HEIGHT,
              str(rows_to_px(0)))
        ui_canvas.deleteLater()

        window.insert_image_row()
        for _ in range(8):
            app.processEvents()
        active_row_id = window.editor.active_row_id()
        active_canvas = window.editor._row_canvas
        check("插入图片行后直接在正文原来的位置编辑（无弹窗）",
              active_row_id is not None and active_canvas is not None
              and active_canvas.inline
              and active_canvas.parent() is window.editor.viewport(),
              f"{active_row_id} / {active_canvas}")
        if active_canvas is not None:
            inside_filter = getattr(window.editor, "_row_click_filter", None)
            if inside_filter is not None:
                center_global = active_canvas.mapToGlobal(active_canvas.rect().center())
                inside_click = QMouseEvent(
                    QEvent.MouseButtonPress, QPointF(1, 1), QPointF(center_global),
                    Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
                inside_filter.eventFilter(window.editor.viewport(), inside_click)
                app.processEvents()
                check("画布内点击不会被应用级过滤器误判为外部点击",
                      window.editor.active_row_id() == active_row_id,
                      str(window.editor.active_row_id()))
            before_height = active_canvas.row["height"]
            edge_x = 8.0
            edge_y = active_canvas.height() - 8
            press = QMouseEvent(QEvent.MouseButtonPress, QPointF(edge_x, edge_y),
                                Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
            move = QMouseEvent(QEvent.MouseMove, QPointF(edge_x, edge_y + 42),
                               Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
            release = QMouseEvent(QEvent.MouseButtonRelease,
                                  QPointF(edge_x, edge_y + 42),
                                  Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
            for event in (press, move, release):
                QApplication.sendEvent(active_canvas, event)
            app.processEvents()
            check("拖动左侧下拖动条按“行”调整画布高度",
                  active_canvas.row["height"] != before_height
                  and active_canvas.row["height"] % LINE_HEIGHT == 0,
                  f"{before_height} -> {active_canvas.row['height']}")
            height_before_image = active_canvas.row["height"]
            check("页内画布可以插入图片", active_canvas.add_image_data(make_png(240, 160)))
            for _ in range(3):
                app.processEvents()
            check("往图片行里插入图片不会改变行高",
                  active_canvas.row["height"] == height_before_image,
                  f"{height_before_image} -> {active_canvas.row['height']}")
            drag_item = active_canvas.items()[0]
            canvas_scale = active_canvas.scale()
            drag_start = (drag_item["x"], drag_item["y"])
            drag_cx = (drag_item["x"] + drag_item["w"] / 2) * canvas_scale
            drag_cy = (drag_item["y"] + drag_item["h"] / 2) * canvas_scale
            drag_press = QMouseEvent(QEvent.MouseButtonPress, QPointF(drag_cx, drag_cy),
                                     Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
            drag_move = QMouseEvent(QEvent.MouseMove, QPointF(drag_cx + 36, drag_cy + 24),
                                    Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
            drag_release = QMouseEvent(QEvent.MouseButtonRelease,
                                       QPointF(drag_cx + 36, drag_cy + 24),
                                       Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
            for event in (drag_press, drag_move, drag_release):
                QApplication.sendEvent(active_canvas, event)
            app.processEvents()
            moved = (abs(drag_item["x"] - drag_start[0]) > 1
                     and abs(drag_item["y"] - drag_start[1]) > 1)
            corner_x = (drag_item["x"] + drag_item["w"]) * canvas_scale
            corner_y = (drag_item["y"] + drag_item["h"]) * canvas_scale
            size_before = (drag_item["w"], drag_item["h"])
            resize_press = QMouseEvent(QEvent.MouseButtonPress, QPointF(corner_x, corner_y),
                                       Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
            resize_move = QMouseEvent(QEvent.MouseMove, QPointF(corner_x + 30, corner_y + 20),
                                      Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
            resize_release = QMouseEvent(QEvent.MouseButtonRelease,
                                         QPointF(corner_x + 30, corner_y + 20),
                                         Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
            for event in (resize_press, resize_move, resize_release):
                QApplication.sendEvent(active_canvas, event)
            app.processEvents()
            resized = (abs(drag_item["w"] - size_before[0]) > 1
                       and abs(drag_item["h"] - size_before[1]) > 1)
            check("页内图片可以拖动、可以拖四角自由缩放", moved and resized,
                  f"moved={moved} resized={resized} size={size_before}->"
                  f"{drag_item['w']},{drag_item['h']}")
            check("拖动 / 缩放图片不会改变行高",
                  active_canvas.row["height"] == height_before_image,
                  f"{height_before_image} -> {active_canvas.row['height']}")
            active_canvas.select(0)
            handles = active_canvas._handle_rects(active_canvas.items()[0], tuple(range(8)))
            check("选中图片有八个控制点（四角 + 四边）", len(handles) == 8, str(len(handles)))
            # 右边框只能横向拉伸：高度不变、宽度改变
            edge_rect = handles[3]
            edge_before_h = drag_item["h"]
            edge_before_w = drag_item["w"]
            for kind, point in (
                    ("press", edge_rect.center()),
                    ("move", QPointF(edge_rect.center().x() + 28, edge_rect.center().y())),
                    ("release", QPointF(edge_rect.center().x() + 28, edge_rect.center().y()))):
                QApplication.sendEvent(active_canvas, QMouseEvent(
                    QEvent.MouseButtonPress if kind == "press" else
                    QEvent.MouseMove if kind == "move" else QEvent.MouseButtonRelease,
                    point, Qt.LeftButton,
                    Qt.LeftButton if kind in ("press", "move") else Qt.NoButton,
                    Qt.NoModifier))
            app.processEvents()
            check("拖右边框可以只拉宽、不改变高度",
                  drag_item["w"] > edge_before_w + 1
                  and abs(drag_item["h"] - edge_before_h) < 0.01,
                  f"{edge_before_w}x{edge_before_h} -> {drag_item['w']}x{drag_item['h']}")
            # 撤销三次：回到拖动前的尺寸 / 位置（走真实 Ctrl+Z 按键）
            for _ in range(3):
                QApplication.sendEvent(active_canvas, QKeyEvent(
                    QEvent.KeyPress, Qt.Key_Z, Qt.ControlModifier, "z"))
            app.processEvents()
            restored = active_canvas.items()[0]
            check("Ctrl+Z / 撤销可以回到图片最初的位置和大小",
                  abs(restored["x"] - drag_start[0]) < 0.01
                  and abs(restored["y"] - drag_start[1]) < 0.01
                  and abs(restored["w"] - size_before[0]) < 0.01
                  and abs(restored["h"] - size_before[1]) < 0.01,
                  f"{restored['x']},{restored['y']} {restored['w']}x{restored['h']}")
            QApplication.sendEvent(active_canvas, QKeyEvent(
                QEvent.KeyPress, Qt.Key_Z, Qt.ControlModifier, "z"))
            app.processEvents()
            check("撤销可以一直回到“还没插入图片”的状态",
                  not active_canvas.items(), str(len(active_canvas.items())))
            active_canvas.redo()
            app.processEvents()
            check("重做可以恢复被撤销的图片", len(active_canvas.items()) == 1)
            active_canvas.items()[0]["caption"] = {"text": "页内说明"}
            check("说明只存数据，不再显示在画布上",
                  (active_canvas.items()[0].get("caption") or {}).get("text") == "页内说明")
        window.editor.finish_row_edit()
        for _ in range(4):
            app.processEvents()
        check("结束页内编辑后画布移除并重渲染占位图",
              window.editor.active_row_id() is None
              and active_canvas is not None and not active_canvas.isVisible())
        if active_row_id is not None:
            saved_row = window.db.get_image_row(active_row_id)
            check("页内编辑的数据已写入数据库",
                  saved_row is not None and saved_row.get("items")
                  and (saved_row["items"][0].get("caption") or {}).get("text")
                  == "页内说明", str(saved_row)[:160])
            saved_pos = window._row_position(active_row_id)
            if saved_pos is not None:
                window.editor.delete_image_row_at(saved_pos)
        check("双击空白处不会命中图元",
              item_at(refreshed, float(refreshed["width"]) - 6, 6.0) is None)

        # 正文里直接拖图片行下边缘（不需要先打开页内编辑器）
        direct_row = new_row(820, 240)
        if add_image_bytes_to_row(window.db, direct_row, make_png(240, 160)) is not None:
            direct_id = window.editor.insert_image_row(direct_row)
            for _ in range(4):
                app.processEvents()
            direct_pos = window.editor.row_position(direct_id) if direct_id else None
            direct_rect = (window.editor.image_rect_at(direct_pos)
                           if direct_pos is not None else None)
            if direct_rect is not None:
                direct_x = float(direct_rect.left() + 8)
                direct_y = float(direct_rect.bottom() - 8)
                direct_press = QMouseEvent(
                    QEvent.MouseButtonPress, QPointF(direct_x, direct_y),
                    Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
                direct_move = QMouseEvent(
                    QEvent.MouseMove, QPointF(direct_x, direct_y + 42),
                    Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
                direct_release = QMouseEvent(
                    QEvent.MouseButtonRelease, QPointF(direct_x, direct_y + 42),
                    Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
                QApplication.sendEvent(window.editor.viewport(), direct_press)
                QApplication.sendEvent(window.editor.viewport(), direct_move)
                for _ in range(3):
                    app.processEvents()
                live_row = window.editor._row_resize_row
                live_resource = window.editor.document().resource(
                    QTextDocument.ImageResource, QUrl(f"lnrow://{direct_id}"))
                live_ok = False
                if live_row is not None and live_resource is not None:
                    expected_h = window.editor._row_placeholder_size(live_row)[1]
                    live_ok = abs(int(live_resource.height()) - int(expected_h)) <= 2
                QApplication.sendEvent(window.editor.viewport(), direct_release)
                for _ in range(3):
                    app.processEvents()
                check("拖行高过程中占位图已实时重渲染",
                      live_ok, f"live_row={live_row and live_row['height']}")
                direct_saved = window.db.get_image_row(direct_id)
                check("正文里直接拖动图片行左侧下拖动条按行调高",
                      direct_saved is not None and direct_saved["height"] > 240
                      and direct_saved["height"] % LINE_HEIGHT == 0
                      and window.editor.active_row_id() is None,
                      str(direct_saved and direct_saved["height"]))
                # 继续往上拖：能缩到最小 3 行（即使图片本身比 3 行高）
                direct_rect2 = window.editor.image_rect_at(direct_pos)
                if direct_rect2 is not None:
                    shrink_x = float(direct_rect2.left() + 8)
                    shrink_y = float(direct_rect2.bottom() - 8)
                    shrink_press = QMouseEvent(
                        QEvent.MouseButtonPress, QPointF(shrink_x, shrink_y),
                        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
                    shrink_move = QMouseEvent(
                        QEvent.MouseMove, QPointF(shrink_x, shrink_y - 500),
                        Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
                    shrink_release = QMouseEvent(
                        QEvent.MouseButtonRelease, QPointF(shrink_x, shrink_y - 500),
                        Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
                    for shrink_event in (shrink_press, shrink_move, shrink_release):
                        QApplication.sendEvent(window.editor.viewport(), shrink_event)
                    for _ in range(3):
                        app.processEvents()
                    shrunk = window.db.get_image_row(direct_id)
                    check("图片行可以缩到最短 3 行（老数据也能收回）",
                          shrunk is not None and shrunk["height"] == 3 * LINE_HEIGHT,
                          str(shrunk and shrunk["height"]))
                    reopened = window.editor.begin_row_edit(direct_id)
                    for _ in range(4):
                        app.processEvents()
                    reopened_canvas = window.editor._row_canvas
                    check("重新打开已缩小的图片行不会自动撑高",
                          reopened and reopened_canvas is not None
                          and reopened_canvas.row["height"] == 3 * LINE_HEIGHT,
                          str(reopened_canvas and reopened_canvas.row["height"]))
                    window.editor.finish_row_edit()
                    for _ in range(3):
                        app.processEvents()
                direct_now = window.editor.row_position(direct_id)
                if direct_now is not None:
                    window.editor.delete_image_row_at(direct_now)

        # 单击图片行只查看，不进入编辑；右键「编辑图片行…」才进入，且所有图片都显示四角
        click_row = new_row(820, 300)
        click_image = add_image_bytes_to_row(window.db, click_row, make_png(240, 160))
        second_image = add_image_bytes_to_row(window.db, click_row, make_png(200, 140))
        if click_image is not None and second_image is not None:
            click_id = window.editor.insert_image_row(click_row)
            for _ in range(4):
                app.processEvents()
            click_pos = window.editor.row_position(click_id) if click_id else None
            click_rect = (window.editor.image_rect_at(click_pos)
                          if click_pos is not None else None)
            if click_rect is not None and click_id:
                row_scale = click_rect.width() / float(click_row["width"])
                click_x = click_rect.left() + (click_image["x"] + click_image["w"] / 2) * row_scale
                click_y = click_rect.top() + (click_image["y"] + click_image["h"] / 2) * row_scale
                click_press = QMouseEvent(
                    QEvent.MouseButtonPress, QPointF(click_x, click_y),
                    Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
                click_release = QMouseEvent(
                    QEvent.MouseButtonRelease, QPointF(click_x, click_y),
                    Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
                QApplication.sendEvent(window.editor.viewport(), click_press)
                QApplication.sendEvent(window.editor.viewport(), click_release)
                for _ in range(3):
                    app.processEvents()
                check("单击图片行不会进入编辑", window.editor.active_row_id() is None)
                window.editor._rebuild_row_marker_positions()
                button_rect = window.editor._row_edit_button_rect(click_rect)
                button_press = QMouseEvent(
                    QEvent.MouseButtonPress, QPointF(button_rect.center()),
                    Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
                button_release = QMouseEvent(
                    QEvent.MouseButtonRelease, QPointF(button_rect.center()),
                    Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
                QApplication.sendEvent(window.editor.viewport(), button_press)
                QApplication.sendEvent(window.editor.viewport(), button_release)
                for _ in range(4):
                    app.processEvents()
                check("图片行右上角「编辑」按钮可进入编辑",
                      window.editor.active_row_id() == click_id,
                      str(window.editor.active_row_id()))
                window.editor.finish_row_edit()
                vp = window.editor.viewport().rect()
                full_row = QRect(vp.left() + 20, vp.top() + 20, 600, 200)
                check("编辑按钮固定在图片行右上角内侧",
                      full_row.contains(window.editor._row_edit_button_rect(full_row)))
                check("图片行完整可见时才显示编辑按钮",
                      window.editor._row_edit_button_visible(full_row))
                off_top = QRect(vp.left() + 20, vp.top() - 120, 600, 200)
                check("图片行顶边滚出视口后编辑按钮随行消失",
                      not window.editor._row_edit_button_visible(off_top)
                      and window.editor._row_edit_button_rect(off_top).top() < vp.top())
                off_bottom = QRect(vp.left() + 20, vp.bottom() - 8, 600, 200)
                check("图片行只露出底边时不显示编辑按钮",
                      not window.editor._row_edit_button_visible(off_bottom))
                for _ in range(3):
                    app.processEvents()
                window.editor._context_pos = QPoint(int(click_x), int(click_y))
                row_menu = window.editor.build_context_menu()
                window.editor._context_pos = None
                edit_action = next((action for action in row_menu.actions()
                                    if action.text() == "编辑图片行…"), None)
                if edit_action is not None:
                    edit_action.trigger()
                for _ in range(6):
                    app.processEvents()
                active_canvas2 = window.editor._row_canvas
                corners_ok = False
                if active_canvas2 is not None and len(active_canvas2.items()) >= 2:
                    target = active_canvas2.items()[1]
                    cscale = active_canvas2.scale()
                    corner_x = (target["x"] + target["w"]) * cscale
                    corner_y = (target["y"] + target["h"]) * cscale
                    hit_index, hit_part = active_canvas2.hit_test(
                        QPoint(int(corner_x), int(corner_y)))
                    corners_ok = hit_index == 1 and hit_part == "resize4"
                check("右键“编辑图片行”进入后所有图片都显示四角控制点",
                      window.editor.active_row_id() == click_id
                      and active_canvas2 is not None
                      and active_canvas2.selected == 0
                      and corners_ok,
                      str(active_canvas2 and active_canvas2.selected))
                window.editor.finish_row_edit()
                for _ in range(3):
                    app.processEvents()
                click_now = window.editor.row_position(click_id)
                if click_now is not None:
                    window.editor.delete_image_row_at(click_now)

        # ------------------------------------------------- 3.2 文档内查找
        window.editor.moveCursor(QTextCursor.Start)
        check("文档内查找（工具栏 / 编辑菜单入口）", window.editor.find_text("ABC"))

        # ------------------------------------------------- 3.2b 右键菜单
        window.editor.moveCursor(QTextCursor.Start)
        window.editor._context_pos = window.editor.cursorRect().center()
        menu = window.editor.build_context_menu()
        texts = [action.text() for action in menu.actions()]
        window.editor._context_pos = None
        check("右键菜单：插入项保留",
              all(t in texts for t in ("插入表格…", "插入图片行…")),
              str(texts))
        check("右键菜单：剪切 / 复制 / 粘贴 / 粗体 / 下划线已移除",
              all(t not in texts for t in ("剪切", "复制", "粘贴", "粗体", "下划线")),
              str(texts))
        check("右键菜单：撤销 / 重做 / 文字颜色 / 清除格式已移除",
              all(t not in texts for t in ("撤销", "重做", "文字颜色", "清除格式")),
              str(texts))
        check("右键菜单：不再包含“查找”与“全选”",
              "查找…" not in texts and "全选" not in texts, str(texts))
        check("右键菜单：没有二级子菜单",
              all(action.menu() is None for action in menu.actions()), str(texts))

        # ------------------------------------------------- 3.3 分组/文档管理
        tmp_gid = window.db.create_group("临时分组")
        tmp_nid = window.db.create_note(tmp_gid, title="临时文档")
        window.db.delete_group(tmp_gid)
        moved_note = window.db.get_note(tmp_nid)
        check("删除分组后文档保留（转为未分组）",
              moved_note is not None and moved_note["group_id"] is None)
        window.db.move_note(tmp_nid, group_id)
        check("移动文档到指定分组", window.db.get_note(tmp_nid)["group_id"] == group_id)
        window.db.delete_note(tmp_nid)
        check("删除文档", window.db.get_note(tmp_nid) is None)

        # ---------------------------------------------------------- 4. 保存
        # 前面的窗口高度 / 分组栏测试可能触发了缩放预览的定时器，先收尾并归一到 100%
        if window._scale_timer is not None:
            window._scale_timer.stop()
        window._finish_scaling()
        window.set_fit_width(False)
        window.editor.set_page_width(DEFAULT_PAGE_WIDTH)
        window.editor.set_zoom(1.0)
        for _ in range(2):
            app.processEvents()
        window.save_current(manual=True)
        note = window.db.get_note(target_id)
        check("保存标题", note["title"] == "生活经验测试文档", note["title"])
        saved_html = note["content_html"]
        check("保存的 HTML 含表格", "<table" in saved_html)
        check("保存的 HTML 含图片引用", "lnimg://" in saved_html)
        check("数据库中存在图片", window.db.image_count() >= 2, str(window.db.image_count()))
        check("正文文本已保存", "ABC" in note["content_text"])
        check("保存：图片缩放尺寸写入规范 HTML", 'width="320"' in saved_html,
              str(re.findall(r'width="(\d+)"', saved_html)[:8]))
        check("保存：并排图片表格已保存", saved_html.count("<table") >= 2,
              str(saved_html.count("<table")))
        check("保存：规范 HTML 未被缩放污染",
              abs(window.editor.zoom() - 1.0) < 1e-6
              and "font-size:16.5pt" not in saved_html.replace(" ", ""),
              f"zoom={window.editor.zoom():.3f}")

        # ---------------------------------------------------------- 5. 搜索与“我的文件”
        check("全局搜索：标题", len(window.db.search("生活经验测试")) >= 1)
        check("全局搜索：正文", len(window.db.search("ABC")) >= 1)

        window.show_home()
        for _ in range(3):
            app.processEvents()
        check("界面：固定“我的文件”标签 + 文档标签",
              window.tabs.currentIndex() == 0
              and window.tabs.tabText(0) == "我的文件"
              and window.tabs.tabButton(0, QTabBar.RightSide) is None
              and window.tabs.count() >= 2,
              f"tabs={window.tabs.count()} index={window.tabs.currentIndex()}")
        check("界面：左侧五个功能块",
              all(btn.isVisible() for btn in (
                  window.file_btn, window.search_btn, window.export_btn,
                  window.shortcuts_btn, window.settings_btn))
              and window.rail.width() == 43)
        check("界面：我的文件总览显示",
              window.stack.currentWidget() is window.library
              and window.library.mode == "overview"
              and window.library.search_edit is not None)
        check("界面：我的文件顶部没有多余标题栏",
              not window.library.header.isVisible())

        window.library.search_edit.setText("ABC")
        window.library._search_timer.stop()
        window.library._run_search()
        for _ in range(3):
            app.processEvents()
        result_count = window.library.search_host.layout().count() if (
            window.library.search_host.layout() is not None) else 0
        check("界面：全局搜索结果卡片", result_count >= 1, str(result_count))
        check("界面：搜索时隐藏大文件夹 / 最近文档",
              window.library._searching
              and not window.library.folder_host.isVisible()
              and window.library.search_host.isVisible())

        window.library.search_edit.setText("完全不存在的内容xyz")
        window.library._search_timer.stop()
        window.library._run_search()
        for _ in range(3):
            app.processEvents()
        empty_hint = window.library.search_host.layout().itemAt(0).widget() if (
            window.library.search_host.layout() is not None
            and window.library.search_host.layout().count()) else None
        check("界面：搜索无结果提示",
              empty_hint is not None and hasattr(empty_hint, "text")
              and "没有找到" in empty_hint.text())
        window.library.search_edit.clear()
        window.library._run_search()

        # 层级文件夹：大文件夹 -> 子文件夹 -> 文档
        big_folder = window.db.create_group("大文件夹A", None)
        sub_folder = window.db.create_group("子文件夹", big_folder)
        deep_note = window.db.create_note(sub_folder, title="深层文档",
                                          html="<p>深层内容</p>", text="深层内容")
        window.library.show_folder(None)
        for _ in range(2):
            app.processEvents()
        check("文件夹：根目录直接回到总览，没有空标题栏",
              window.library.mode == "overview"
              and not window.library.header.isVisible())
        window.library.show_folder(big_folder, show_tree=True)
        for _ in range(3):
            app.processEvents()
        check("文件夹：树形浏览与面包屑",
              window.library.mode == "folder"
              and window.library.tree_frame.isVisible()
              and window.library.header.isVisible()
              and not hasattr(window.library, "title_label")
              and not hasattr(window.library, "summary_label")
              and window.library.folder_id == big_folder
              and window.library.subfolder_host.layout().count() >= 1)
        window.library.show_folder(sub_folder, show_tree=True)
        for _ in range(3):
            app.processEvents()
        tile = None
        layout = window.library.folder_docs_host.layout()
        if layout is not None and layout.count():
            tile = layout.itemAt(0).widget()
        if tile is not None:
            tile.clicked()
            for _ in range(3):
                app.processEvents()
        check("文件夹：点击文档卡片打开标签",
              window.current_note_id == deep_note
              and window._find_tab(deep_note) >= 0)
        window.close_note_tab(deep_note)
        for _ in range(2):
            app.processEvents()
        check("标签：关闭后文档标签移除",
              window._find_tab(deep_note) < 0 and window.current_note_id != deep_note)

        # 侧栏“文件”进入当前文档所属文件夹
        window.open_note(target_id, force=True)
        for _ in range(2):
            app.processEvents()
        current_group = window.db.get_note(target_id)["group_id"]
        window.show_current_files()
        for _ in range(3):
            app.processEvents()
        check("侧栏文件：进入当前文档所在文件夹",
              window.stack.currentWidget() is window.library
              and window.tabs.currentIndex() == 0
              and window.library.folder_id == current_group,
              f"folder={window.library.folder_id} expected={current_group}")
        check("侧栏文件：目录树显示",
              window.library.tree_frame.isVisible()
              and window.library.tree.topLevelItemCount() >= 1)

        # 文档内搜索（从左侧“搜索”入口）
        window.open_note(target_id, force=True)
        window.find_current_document()
        for _ in range(2):
            app.processEvents()
        check("侧栏搜索：打开当前文档的查找条", window.find_bar.isVisible())
        window.find_bar.hide()

        # 文件夹移动：不能移动到自己的子文件夹；移动到根目录
        check("文件夹：禁止移动到自己的子文件夹",
              not window.db.can_move_folder(big_folder, sub_folder))
        window.move_folder(sub_folder, None)
        check("文件夹：移动到根目录",
              window.db.get_folder(sub_folder)["parent_id"] is None)
        window.move_folder(sub_folder, big_folder)

        # 删除文件夹只上移内容，不删除文档
        temp_parent = window.db.create_group("临时父级", None)
        temp_child = window.db.create_group("临时子级", temp_parent)
        temp_note = window.db.create_note(temp_child, title="不应被删除")
        window.db.delete_group(temp_child)
        moved = window.db.get_note(temp_note)
        check("文件夹：删除后文档上移到上一级",
              moved is not None and moved["group_id"] == temp_parent)
        window.db.delete_group(temp_parent)

        window.resize(900, 820)
        for _ in range(3):
            app.processEvents()
        check("界面：窗口变窄仍保留五个功能块",
              window.minimumWidth() <= 960
              and all(btn.isVisible() for btn in (
                  window.file_btn, window.search_btn, window.export_btn,
                  window.shortcuts_btn, window.settings_btn)))
        window.resize(1400, 860)
        for _ in range(3):
            app.processEvents()

        # ---------------------------------------------------------- 6. 重新载入
        window.open_note(target_id)
        window2 = app_main.MainWindow(data_dir)
        window2.resize(1400, 860)
        window2.show()
        app.processEvents()
        # 断言按 100% 缩放比较规范像素，先把窗口联动缩放归一
        window2.editor.set_fit_to_window(False)
        window2.resize(1400, 860)
        window2.editor.set_zoom(1.0)
        app.processEvents()
        window2.open_note(target_id)
        app.processEvents()
        html2 = window2.editor.toHtml()
        check("重新打开文档：表格恢复", "<table" in html2)
        check("重新打开文档：正文恢复", "ABC" in window2.editor.toPlainText())
        check("重新打开文档：标题恢复", window2.title_edit.text() == "生活经验测试文档")
        urls = set(re.findall(r"lnimg://([A-Za-z0-9_\-]+)", html2))
        check("重新打开文档：含图片引用", len(urls) >= 1)
        renderable = 0
        for img in urls:
            res = window2.editor.document().resource(
                QTextDocument.ImageResource, QUrl(f"lnimg://{img}"))
            if res is not None and hasattr(res, "isNull") and not res.isNull():
                renderable += 1
        check("重新打开文档：图片资源可渲染", renderable == len(urls) and renderable >= 1,
              f"renderable={renderable}/{len(urls)}")
        check("重新打开文档：图片缩放保留", 'width="320"' in html2,
              str(re.findall(r'width="(\d+)"', html2)[:8]))
        check("重新打开文档：并排图片表格保留", html2.count("<table") >= 2,
              str(html2.count("<table")))
        check("重新打开文档：图片可枚举并再次缩放",
              window2.editor.select_image_at(window2.editor.image_positions()[-1]))

        # ---------------------------------------------------------- 7. 导出
        html_path = os.path.join(data_dir, "exported_note.html")
        window2.write_note_html(target_id, html_path)
        content = open(html_path, encoding="utf-8").read()
        check("导出单篇 HTML",
              os.path.getsize(html_path) > 0 and "data:image/png;base64," in content)
        check("导出 HTML 不再含内部图片链接", "lnimg://" not in content)

        zip_path = os.path.join(data_dir, "backup_test.zip")
        window2.db.backup_zip(zip_path)
        check("ZIP 备份", os.path.getsize(zip_path) > 0)

        # ------------------------------------------------- 7.1 导出 Word(.docx)
        docx_path = os.path.join(data_dir, "exported_note.docx")
        try:
            export_note_to_docx(window2.db, target_id, docx_path)
            docx_ok = os.path.getsize(docx_path) > 0
        except Exception as exc:  # noqa: BLE001
            docx_ok = False
            LOG_LINES.append(f"docx error: {exc}")
        check("导出 Word 文档", docx_ok)
        if docx_ok:
            from docx import Document as DocxDocument
            docx_doc = DocxDocument(docx_path)
            all_text = "\n".join(p.text for p in docx_doc.paragraphs)
            check("Word 含标题", "生活经验测试文档" in all_text)
            check("Word 含正文", "ABC" in all_text)
            cell_texts = [c.text for t in docx_doc.tables for r in t.rows for c in r.cells]
            check("Word 含表格及其内容",
                  len(docx_doc.tables) >= 1 and any("表格内文字" in t for t in cell_texts),
                  f"tables={len(docx_doc.tables)}")
            names = zipfile.ZipFile(docx_path).namelist()
            media = [n for n in names if n.startswith("word/media/")]
            check("Word 内嵌图片", len(media) >= 2, str(media))
            bold_runs = [r for p in docx_doc.paragraphs for r in p.runs if r.bold]
            check("Word 保留粗体", len(bold_runs) >= 1)
            red_runs = [r for p in docx_doc.paragraphs for r in p.runs
                        if r.font.color is not None and r.font.color.rgb is not None
                        and str(r.font.color.rgb).upper() == "D0021B"]
            check("Word 保留红色文字", len(red_runs) >= 1)

        # ------------------------------------------------- 7.1b 导出 Markdown(.md)
        md_path = os.path.join(data_dir, "exported_note.md")
        export_note_to_markdown(window2.db, target_id, md_path)
        md_text = open(md_path, encoding="utf-8").read()
        md_assets = os.path.join(data_dir, "exported_note_assets")
        md_images = os.listdir(md_assets) if os.path.isdir(md_assets) else []
        check("Markdown：文件与标题",
              os.path.getsize(md_path) > 0
              and md_text.startswith("# 生活经验测试文档"), md_text[:60])
        check("Markdown：保留粗体 / 下划线",
              "**" in md_text and "<u>" in md_text)
        check("Markdown：保留表格",
              "|" in md_text and "---" in md_text)
        check("Markdown：图片落盘并引用",
              len([name for name in md_images if name.endswith(".png")]) >= 2
              and "![图片]" in md_text
              and "lnimg://" not in md_text and "lnrow://" not in md_text,
              str(md_images))

        # ------------------------------------------------- 7.1c 新界面对话框
        batch_dialog = BatchExportDialog(window2.db, None, True, window2)
        check("批量导出：默认格式与数量",
              batch_dialog.result_values()[0] == "markdown"
              and batch_dialog.count_label.text().startswith("将导出"),
              batch_dialog.count_label.text())
        batch_dialog.close()
        settings_dialog = SettingsDialog(
            window2.settings, data_dir, app_main.APP_VERSION,
            DEFAULT_PAGE_WIDTH, True, window2)
        check("设置：包含启动 / 页面 / 数据三类选项",
              settings_dialog.restore_tabs is not None
              and settings_dialog.width_combo.count() >= 4
              and settings_dialog.findChildren(type(settings_dialog.width_combo)))
        settings_dialog.close()
        shortcut_dialog = ShortcutsDialog(window2)
        shortcut_html = shortcut_dialog._html()
        check("快捷键说明：覆盖保存 / 标签 / 搜索",
              all(key in shortcut_html for key in ("Ctrl+S", "Ctrl+W", "Ctrl+F")))
        shortcut_dialog.close()
        picker = FolderPickerDialog(
            window2.db, "移动文件夹", None,
            exclude_folder_id=big_folder, parent=window2)
        check("移动对话框：可继续选择其他目录",
              picker.tree.topLevelItemCount() >= 1)
        picker.close()

        # ------------------------------------------------- 7.2 文字集 / 纯文本粘贴
        set_group = window.db.create_group("文字集测试")
        set_note = window.db.create_note(set_group, title="文字集测试文档")
        window.open_note(set_note, force=True)
        for _ in range(3):
            app.processEvents()
        editor = window.editor
        editor.moveCursor(QTextCursor.End)
        set_html = "<p>文字集里的<b>重点</b>内容</p>"
        first_set = window.db.create_text_set(set_note, "资料卡片", set_html)
        check("新建文字集", window.db.get_text_set(first_set) is not None)
        check("文字集卡片可渲染（120×80，固定 4 行）",
              render_card("资料卡片").size().width() == 120
              and render_card("资料卡片").size().height() == 80,
              str(render_card("资料卡片").size()))
        check("在正文里插入文字集卡片", editor.insert_text_set_placeholder(first_set))
        editor.moveCursor(QTextCursor.End)
        second_set = window.db.create_text_set(set_note, "另一张卡片", "<p>第二份内容</p>")
        check("可以并排放置多个文字集",
              editor.insert_text_set_placeholder(second_set) and window.db.text_set_count() >= 2)
        blocks_with_cards = 0
        block = editor.document().begin()
        while block.isValid():
            iterator = block.begin()
            has_card = False
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.charFormat().isImageFormat():
                    name = fragment.charFormat().toImageFormat().name()
                    if name.startswith("lnset://"):
                        has_card = True
                    elif fragment.text().strip():
                        has_card = False
                iterator += 1
            if has_card:
                blocks_with_cards += 1
            block = block.next()
        check("文字集卡片独占一行且可并排", blocks_with_cards == 1, str(blocks_with_cards))
        set_positions = [p for p in editor.image_positions(include_rows=True)
                         if editor.text_set_id_at(p)]
        check("正文里能定位到两个文字集卡片", len(set_positions) >= 2, str(set_positions))
        check("文字集卡片不参与普通图片缩放",
              all(not editor._is_scalable_image(p) for p in set_positions))
        if set_positions:
            card_rect = editor.image_rect_at(set_positions[0])
            if card_rect is not None:
                cursor_card = editor.textCursor()
                cursor_card.setPosition(set_positions[0] + 1)
                editor.setTextCursor(cursor_card)
                before_text = editor.toPlainText()
                editor.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_A, Qt.NoModifier, "A"))
                app.processEvents()
                check("文字集那一行不接受文字输入",
                      editor.toPlainText() == before_text)
                check("铅笔在卡片右上角且可命中",
                      editor.pencil_hit(card_rect, QPoint(card_rect.right() - 10,
                                                          card_rect.top() + 10))
                      and not editor.pencil_hit(card_rect, card_rect.center()))
                editor._context_pos = card_rect.center()
                set_menu = editor.build_context_menu()
                set_texts = [a.text() for a in set_menu.actions() if a.text()]
                editor._context_pos = None
                check("文字集右键显示编辑/增加/新起一行/删除",
                      set_texts == ["编辑文字集…", "增加文字集…", "在下方新起一行", "删除文字集"],
                      str(set_texts))
                # 卡片左右两侧都打不进字（该行不允许基础文字编辑）
                for delta, label in ((1, "右侧"), (0, "左侧")):
                    neighbor = editor.textCursor()
                    neighbor.setPosition(set_positions[-1] + delta)
                    editor.setTextCursor(neighbor)
                    before = editor.toPlainText()
                    editor.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_X, Qt.NoModifier, "X"))
                    check(f"文字集{label}紧邻处不接受文字输入", editor.toPlainText() == before)
                # 中文输入法提交也要挡住（inputMethodEvent 不经过 keyPressEvent）
                ime_cursor = editor.textCursor()
                ime_cursor.setPosition(set_positions[-1] + 1)
                editor.setTextCursor(ime_cursor)
                ime_before = editor.toPlainText()
                ime_event = QInputMethodEvent()
                ime_event.setCommitString("还具有")
                editor.inputMethodEvent(ime_event)
                check("输入法中文也写不进文字集那一行",
                      editor.toPlainText() == ime_before)
                # 行内“增加文字集”：光标移到行尾并发出插入请求（同一行继续加卡片）
                try:
                    editor.insertTextSetRequested.disconnect()
                except (RuntimeError, TypeError):
                    pass
                fired = {"count": 0}
                editor.insertTextSetRequested.connect(
                    lambda: fired.__setitem__("count", fired["count"] + 1))
                editor.request_text_set_in_line(set_positions[0])
                check("右键“增加文字集”会在同一行继续添加",
                      fired["count"] == 1 and editor.textCursor().atBlockEnd(),
                      str(fired))
                try:
                    editor.insertTextSetRequested.disconnect()
                except (RuntimeError, TypeError):
                    pass
                # 双击卡片 = 编辑文字集（不自动新建行，也不会把卡片整块选中）
                fired = {"count": 0}
                # 主窗口把 textSetActivated 接到了“打开编辑窗口”，这里断开以免自检卡在模态框
                try:
                    editor.textSetActivated.disconnect()
                except (RuntimeError, TypeError):
                    pass
                editor.textSetActivated.connect(lambda _sid: fired.__setitem__("count", fired["count"] + 1))
                blocks_before_dbl = editor.document().blockCount()
                dbl = QMouseEvent(QEvent.MouseButtonDblClick, QPointF(card_rect.center()),
                                  QPointF(card_rect.center()), Qt.LeftButton, Qt.LeftButton,
                                  Qt.NoModifier)
                editor.mouseDoubleClickEvent(dbl)
                app.processEvents()
                check("双击文字集：进入编辑，不误建行",
                      fired["count"] == 1
                      and editor.document().blockCount() == blocks_before_dbl
                      and not editor.textCursor().hasSelection(),
                      f"fired={fired['count']} blocks={editor.document().blockCount()}")
        check("文字集内容不会被当成正文显示",
              "文字集里的重点内容" not in editor.toPlainText())
        window.save_current()
        saved_html = window.db.get_note(set_note)["content_html"] or ""
        check("保存后正文含文字集占位", f"lnset://{first_set}" in saved_html)
        check("全局搜索能找到文字集里的内容",
              any(n["id"] == set_note for n in window.db.search("重点")))
        window.db.update_text_set(first_set, "改过的标题", set_html, set_note)
        check("文字集标题可修改", window.db.get_text_set(first_set)["title"] == "改过的标题")
        # 打开编辑窗口（不实际执行模态循环，只校验内容互通）
        from app.text_set_dialog import TextSetEditor

        set_dialog = TextSetEditor(set_html, "改过的标题", window)
        check("文字集编辑窗口能带出标题与内容",
              set_dialog.result_title() == "改过的标题"
              and "重点" in set_dialog.result_html())
        big_paste = QMimeData()
        big_paste.setText("大段文字粘贴测试\n" * 250)
        set_dialog.editor.insertFromMimeData(big_paste)
        before_paste = len(set_dialog.editor.toPlainText())
        set_dialog.editor._render_canonical()
        after_paste = len(set_dialog.editor.toPlainText())
        check("文字集大段粘贴后重渲染不丢字",
              before_paste > 1000 and after_paste == before_paste,
              f"{before_paste} -> {after_paste}")
        set_dialog.close()
        # 导出：HTML 与 Word 里都应出现卡片图
        set_html_path = os.path.join(data_dir, "exported_sets.html")
        window.write_note_html(set_note, set_html_path)
        exported = open(set_html_path, encoding="utf-8").read()
        check("导出 HTML 里文字集替换成图片",
              "lnset://" not in exported and "data:image/png;base64," in exported)
        # 删除
        if set_positions:
            check("删除文字集卡片", editor.delete_text_set_at(set_positions[0]))
            check("删除后数据库里不再存在", window.db.get_text_set(first_set) is None)
        # 纯文本粘贴：带黑底样式的 HTML 不会带进来（粘到普通段落里，卡片行是不收文字的）
        clip = QMimeData()
        clip.setHtml('<pre style="background:#000000;color:#ffffff">章节目录</pre>')
        clip.setText("章节目录")
        paste_cursor = QTextCursor(editor.document())
        paste_cursor.movePosition(QTextCursor.End)
        paste_cursor.insertBlock()
        paste_cursor.insertText("普通段落：")
        editor.setTextCursor(paste_cursor)
        editor.insertFromMimeData(clip)
        for _ in range(2):
            app.processEvents()
        pasted_html = editor.toHtml()
        check("粘贴外部内容不会带入背景样式",
              "background" not in pasted_html.lower())
        check("粘贴的纯文本内容仍在", "章节目录" in editor.toPlainText())
        window.db.delete_note(set_note)

        # ------------------------------------------------- 7.3 双击图片行 / 右键菜单 / 平滑滚动
        probe_row = new_row(820, 240)
        if add_image_bytes_to_row(window.db, probe_row, make_png(300, 200, "green")) is not None:
            img_item = probe_row["items"][0]
            img_item["caption"] = {"text": "图片下方说明"}
            img_point = (img_item["x"] + img_item["w"] / 2, img_item["y"] + img_item["h"] / 2)
            kind_img, idx_img = app_main.MainWindow.row_double_click_kind(
                probe_row, *img_point)
            kind_none, _ = app_main.MainWindow.row_double_click_kind(probe_row, 5.0, 235.0)
            check("双击图片行里的图片 → 只看图", kind_img == "image" and idx_img == 0, kind_img)
            check("说明不参与双击 / 渲染，空白处不命中",
                  kind_none == "none", f"{kind_none}")
            # 图片行右键：编辑图片行 / 编辑说明 / 在下方新起一行 / 删除图片行
            row_probe_id = editor.insert_image_row(probe_row)
            for _ in range(3):
                app.processEvents()
            row_probe_positions = [p for p in editor.image_positions(include_rows=True)
                                   if editor.row_id_at(p) == row_probe_id]
            if row_probe_positions:
                row_rect = editor.image_rect_at(row_probe_positions[0])
                if row_rect is not None:
                    row_scale = row_rect.width() / float(probe_row["width"])
                    editor._context_pos = QPoint(
                        int(row_rect.left() + img_point[0] * row_scale),
                        int(row_rect.top() + img_point[1] * row_scale))
                    row_menu = editor.build_context_menu()
                    row_texts = [a.text() for a in row_menu.actions() if a.text()]
                    editor._context_pos = None
                    check("图片行右键：编辑 / 查看说明 / 新起一行 / 删除",
                          row_texts[0] == "编辑图片行…"
                          and "查看/编辑图片说明…" in row_texts
                          and "在下方新起一行" in row_texts
                          and "删除图片行" in row_texts
                          and all(t not in row_texts for t in
                                  ("粗体", "下划线", "插入表格…", "文字颜色", "清除格式")),
                          str(row_texts))
                    # 在图片行下面点一下：应该新建一行并把光标放进去
                    blocks_before = editor.document().blockCount()
                    below = QPoint(row_rect.center().x(), row_rect.bottom() + 4)
                    created = editor.ensure_caret_below_object(below)
                    check("在图片行下方可以新建一行并进入编辑",
                          created and editor.document().blockCount() == blocks_before + 1
                          and editor.textCursor().block().text() == "",
                          f"created={created} blocks={editor.document().blockCount()}")
                editor.delete_image_row_at(row_probe_positions[0])

        # 平滑滚动：滚动条要由动画驱动
        fill = window.editor.textCursor()
        fill.movePosition(QTextCursor.End)
        fill.insertText("\n" + "\n".join(["滚动测试"] * 120))
        for _ in range(2):
            app.processEvents()
        bar = window.editor.verticalScrollBar()
        bar.setValue(bar.minimum())
        window.editor._smooth_scroll_to(bar.value() + 200)
        check("滚轮滚动使用平滑动画（有动画对象且正在运行）",
              window.editor._scroll_anim is not None
              and window.editor._scroll_anim.state() == QAbstractAnimation.Running,
              str(window.editor._scroll_anim.state()) if window.editor._scroll_anim else "无动画")
        if window.editor._scroll_anim is not None:
            window.editor._scroll_anim.stop()

        # 拖动窗口边框的毛玻璃预览：整页快照 + 模糊，不是一块白色遮罩
        zoom_before_preview = window.editor.zoom()
        window._preview_scaling(zoom_before_preview)
        app.processEvents()
        overlay = window._scale_overlay
        check("毛玻璃预览：使用整页快照覆盖层",
              isinstance(overlay, app_main.FrostedPreview)
              and overlay.isVisible()
              and not window.editor.updatesEnabled(),
              str(type(overlay)))
        effect = overlay.graphicsEffect() if overlay is not None else None
        check("毛玻璃预览：带模糊效果（文字模糊而不是消失）",
              effect is not None and effect.blurRadius() >= 5,
              str(effect.blurRadius()) if effect is not None else "无模糊效果")
        if window._scale_timer is not None:
            window._scale_timer.stop()
        window._finish_scaling()
        app.processEvents()
        check("毛玻璃预览：松手后恢复清晰并继续重绘",
              window._scale_overlay is None and window.editor.updatesEnabled())
        window.editor.set_zoom(zoom_before_preview)
        app.processEvents()

        # ---------------------------------------------------------- 8. 截图
        window.raise_()
        app.processEvents()
        shot_path = os.path.join(data_dir, "selftest_shot.png")
        shot = window.grab()
        check("界面截图", not shot.isNull() and shot.save(shot_path)
              and os.path.getsize(shot_path) > 1000, shot_path)

        window2.close()
        window2 = None
        window.close()
        window = None

        failed = [r for r in RESULTS if not r[1]]
        log("-" * 60)
        log(f"[selftest] 共 {len(RESULTS)} 项检查，失败 {len(failed)} 项")
        for name, _ok, extra in failed:
            log(f"   FAILED: {name} {extra}")
        exit_code = 1 if failed else 0
    except Exception:  # noqa: BLE001
        LOG_LINES.append(traceback.format_exc())
        try:
            traceback.print_exc()
        except Exception:  # noqa: BLE001
            pass
        log("[selftest] 运行期间发生异常")
        exit_code = 1
    finally:
        for win in (window2, window):
            try:
                if win is not None:
                    win.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            with open(os.path.join(data_dir, "selftest_report.txt"), "w",
                      encoding="utf-8") as fh:
                fh.write("\n".join(LOG_LINES) + "\n")
        except OSError:
            pass
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)
    return exit_code


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else None
    code = run_selftest(target)
    if getattr(sys, "frozen", False):
        os._exit(code)
    sys.exit(code)
