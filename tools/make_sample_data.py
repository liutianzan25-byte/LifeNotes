"""生成一份「样例数据」（不含任何真实笔记内容），供二次开发 / AI 测试使用。

用法：
    .venv\\Scripts\\python.exe tools\\make_sample_data.py <输出目录>

会在 <输出目录> 下生成 lifenotes.db，其中包含：
分组、示例文档、四种颜色的文字、带图片的表格、并排的三张图片、一张大图。
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import Database  # noqa: E402
from app.image_row import new_row  # noqa: E402


def gradient_png(width: int, height: int, c1: str, c2: str, label: str) -> bytes:
    image = QImage(width, height, QImage.Format_ARGB32)
    painter = QPainter(image)
    grad = QLinearGradient(0, 0, width, height)
    grad.setColorAt(0, QColor(c1))
    grad.setColorAt(1, QColor(c2))
    painter.fillRect(0, 0, width, height, grad)
    painter.setPen(QColor("#ffffff"))
    font = painter.font()
    font.setPointSize(max(12, width // 14))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(image.rect(), Qt.AlignCenter, label)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sample_data")
    os.makedirs(target, exist_ok=True)
    app = QApplication(sys.argv[:1])  # noqa: F841  QPainter 需要 QApplication
    db = Database(os.path.join(target, "lifenotes.db"))

    gid = db.create_group("生活经验")
    db.create_group("读书笔记")

    photos = [
        db.add_image("image/png", gradient_png(600, 400, "#2f6feb", "#8ab4f8", "营地")),
        db.add_image("image/png", gradient_png(600, 400, "#1e8e3e", "#a8e6a1", "徒步")),
        db.add_image("image/png", gradient_png(600, 400, "#d0021b", "#ffb3a7", "晚餐")),
        db.add_image("image/png", gradient_png(300, 200, "#6b4fbb", "#d5c2ff", "表格图片")),
        db.add_image("image/png", gradient_png(900, 420, "#0f4fa8", "#7fb0ff", "全景照片")),
    ]

    # 一条图片行（画布）：两张图片 + 第一张图片的说明
    row = new_row(820, 300)
    for index, image_id in enumerate(photos[:2]):
        row["items"].append({
            "type": "image", "id": image_id,
            "x": 12.0 + index * 300.0, "y": 12.0,
            "w": 280.0, "h": 187.0, "angle": 0.0,
        })
    row["items"][0]["caption"] = {
        "text": "图片行示例：说明宽度固定，字号与正文一致。",
        "color": "#1a73e8",
        "align": "center",
    }
    text = ("示例文档 粗体示例 下划线示例 这是一个用于二次开发 / 自检的样例文档，"
            "其中包含表格、图片行与四种颜色。")
    db.create_note(gid, title="样例笔记", html="<p>全局搜索示例。</p>",
                   text="全局搜索示例。")
    db.create_note(None, title="未分组笔记", html="<p>未分组的笔记。</p>", text="未分组的笔记。")
    # 示例文档最后创建（更新时间最新，打开程序时会默认显示它，便于看到图片行）
    note_id = db.create_note(gid, title="示例文档（样例数据）", html="", text=text)
    row_id = db.create_image_row(note_id, dict(row))
    html = (
        '<h2>示例文档</h2>'
        '<p><span style="font-size:11pt; font-weight:700;">粗体示例</span>　'
        '<span style="font-size:11pt; text-decoration: underline;">下划线示例</span>　'
        '<span style="font-size:11pt; color:#000000;">黑</span>　'
        '<span style="font-size:11pt; color:#d0021b;">红</span>　'
        '<span style="font-size:11pt; color:#1a73e8;">蓝</span>　'
        '<span style="font-size:11pt; color:#1e8e3e;">绿</span></p>'
        '<p>这是一个用于二次开发 / 自检的样例文档，其中包含表格、图片行、四色文字。</p>'
        '<table border="1" style="border-collapse: collapse;" width="100%">'
        '<tr><td>表格里的图片（按单元格宽度自适应）：</td>'
        f'<td><img src="lnimg://{photos[3]}" width="240" height="160" /></td></tr>'
        '<tr><td>第二行</td><td>普通单元格</td></tr></table>'
        '<p>下面是一条图片行（在正文里直接编辑：拖动移动、四角缩放、左右旋转 90°，'
        '右键图片可添加说明）：</p>'
        f'<p><img src="lnrow://{row_id}" width="820" height="300" /></p>'
    )
    set_id = db.create_text_set(
        note_id, "文字集示例",
        '<p><b>文字集</b>：把不想显示在正文里的文字收进卡片里，双击卡片编辑。</p>'
        '<p>· 编辑规则和正文完全一样：<b>粗体</b>、<u>下划线</u>、'
        '<span style="color:#d0021b;">红</span>、'
        '<span style="color:#1a73e8;">蓝</span>、'
        '<span style="color:#1e8e3e;">绿</span></p>'
        '<p>· 一张卡片放不下时，正文里再放一张，可以并排摆。</p>',
    )
    html += (
        '<p>下面是一张文字集卡片（双击卡片编辑，卡片底部显示半透明标题）：</p>'
        f'<p><img src="lnset://{set_id}" width="120" height="80" /></p>'
        '<p>下面是一张单独的大图（在表格外插入时会自动成为图片行）：</p>'
        f'<p><img src="lnimg://{photos[4]}" width="620" height="290" /></p>'
    )
    db.update_note(note_id, "示例文档（样例数据）", html, text)
    stats = db.stats()
    print(f"样例数据已生成：{stats['db_path']}")
    print(f"  文档 {stats['notes']} 篇 / 分组 {stats['groups']} 个 / "
          f"图片 {stats['images']} 张 / {stats['db_size'] / 1024:.0f} KB")
    print(f"  示例文档 id = {note_id}")
    db.close()


if __name__ == "__main__":
    main()
