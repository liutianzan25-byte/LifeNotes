"""导出为 Word（.docx）。

把 LifeNotes 的富文本（粗体 / 下划线 / 颜色 / 表格 / 图片）转换成 Word 文档，
图片以原图嵌入，表格保留网格，标题层级与项目符号一并保留。
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from typing import Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QImage, QTextCursor, QTextDocument, QTextListFormat

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from .image_row import render_row
from .text_set import TEXT_SET_RE, plain_text as text_set_plain_text, render_card

_IMAGE_RE = re.compile(r"lnimg://([A-Za-z0-9_\-]+)")
_ROW_RE = re.compile(r"lnrow://([A-Za-z0-9_\-]+)")
DEFAULT_FONT = "Microsoft YaHei"
MAX_IMAGE_INCHES = 6.0


def _build_qdocument(db, html: str) -> QTextDocument:
    document = QTextDocument()
    for image_id in set(_IMAGE_RE.findall(html or "")):
        got = db.get_image(image_id)
        if not got:
            continue
        _mime, data = got
        image = QImage.fromData(data)
        if not image.isNull():
            document.addResource(
                QTextDocument.ImageResource, QUrl(f"lnimg://{image_id}"), image
            )
    # 图片行：整条画布渲染成一张图，导出时按原尺寸嵌入
    for row_id in set(_ROW_RE.findall(html or "")):
        row = db.get_image_row(row_id)
        if not row:
            continue
        image = render_row(db, row, 1.0)
        if not image.isNull():
            document.addResource(
                QTextDocument.ImageResource, QUrl(f"lnrow://{row_id}"), image
            )
    # 文字集：卡片渲染成图，导出时嵌入
    for set_id in set(TEXT_SET_RE.findall(html or "")):
        entry = db.get_text_set(set_id)
        if not entry:
            continue
        image = render_card(entry.get("title") or "",
                            text_set_plain_text(entry.get("html") or ""), scale=2.0)
        if not image.isNull():
            document.addResource(
                QTextDocument.ImageResource, QUrl(f"lnset://{set_id}"), image
            )
    document.setHtml(html or "")
    return document


def _set_default_font(document: Document, name: str = DEFAULT_FONT, size: float = 10.5) -> None:
    normal = document.styles["Normal"]
    normal.font.name = name
    normal.font.size = Pt(size)
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), name)
    rfonts.set(qn("w:ascii"), name)
    rfonts.set(qn("w:hAnsi"), name)
    for level, heading_size in enumerate((18, 15, 13, 12), start=1):
        try:
            style = document.styles[f"Heading {level}"]
        except KeyError:
            continue
        style.font.name = name
        style.font.size = Pt(heading_size)
        style.font.color.rgb = RGBColor(0x1F, 0x23, 0x28)
        heading_rpr = style.element.get_or_add_rPr()
        heading_fonts = heading_rpr.get_or_add_rFonts()
        heading_fonts.set(qn("w:eastAsia"), name)


def _add_runs(paragraph, block, qt_document: QTextDocument, temp_dir: str,
              counter: list[int]) -> bool:
    """把一个 QTextBlock 的文字 / 图片写入段落，返回是否写了内容。"""
    wrote = False
    iterator = block.begin()
    while not iterator.atEnd():
        fragment = iterator.fragment()
        if fragment.isValid():
            fmt = fragment.charFormat()
            if fmt.isImageFormat():
                image_format = fmt.toImageFormat()
                resource = qt_document.resource(
                    QTextDocument.ImageResource, QUrl(image_format.name())
                )
                image = resource if isinstance(resource, QImage) else None
                if image is not None and not image.isNull():
                    counter[0] += 1
                    image_path = os.path.join(temp_dir, f"image_{counter[0]}.png")
                    image.save(image_path, "PNG")
                    width = image_format.width() or image.width()
                    inches = min(MAX_IMAGE_INCHES, max(0.5, float(width) / 96.0))
                    run = paragraph.add_run()
                    run.add_picture(image_path, width=Inches(inches))
                    wrote = True
            else:
                text = fragment.text()
                if text:
                    run = paragraph.add_run(text)
                    run.bold = fmt.fontWeight() >= 600
                    run.underline = bool(fmt.fontUnderline())
                    run.italic = bool(fmt.fontItalic())
                    point_size = fmt.fontPointSize()
                    if point_size and point_size > 0:
                        run.font.size = Pt(point_size)
                    color = fmt.foreground().color()
                    if color.isValid():
                        run.font.color.rgb = RGBColor(color.red(), color.green(), color.blue())
                    wrote = True
        iterator += 1
    return wrote


def _list_style(block) -> Optional[str]:
    text_list = block.textList()
    if text_list is None:
        return None
    fmt = text_list.format()
    if fmt.style() == QTextListFormat.ListDecimal:
        return "List Number"
    return "List Bullet"


def _add_block(block, container, qt_document: QTextDocument, temp_dir: str,
               counter: list[int]) -> None:
    style = None
    heading = block.blockFormat().headingLevel()
    if heading and 1 <= heading <= 4:
        style = f"Heading {heading}"
    else:
        style = _list_style(block)

    try:
        paragraph = container.add_paragraph(style=style) if style else container.add_paragraph()
    except KeyError:
        paragraph = container.add_paragraph()

    alignment = block.blockFormat().alignment()
    if alignment & 0x0002:  # Qt.AlignRight
        paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    elif alignment & 0x0004:  # Qt.AlignHCenter
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    wrote = _add_runs(paragraph, block, qt_document, temp_dir, counter)
    if not wrote and not block.text():
        paragraph.add_run("")


def _add_table(table, container, qt_document: QTextDocument, temp_dir: str,
               counter: list[int]) -> None:
    rows, columns = table.rows(), table.columns()
    docx_table = container.add_table(rows=rows, cols=columns)
    try:
        docx_table.style = "Table Grid"
    except KeyError:
        pass
    for row in range(rows):
        for column in range(columns):
            cell = table.cellAt(row, column)
            if cell.row() != row or cell.column() != column:
                continue  # 合并单元格的重复部分
            target = docx_table.cell(row, column)
            for paragraph in list(target.paragraphs):
                paragraph._element.getparent().remove(paragraph._element)
            iterator = cell.begin()
            while not iterator.atEnd():
                block = iterator.currentBlock()
                if block.isValid():
                    _add_block(block, target, qt_document, temp_dir, counter)
                iterator += 1
            if not target.paragraphs:
                target.add_paragraph("")
            if cell.columnSpan() > 1 and column + cell.columnSpan() <= columns:
                target.merge(docx_table.cell(row, column + cell.columnSpan() - 1))
            if cell.rowSpan() > 1 and row + cell.rowSpan() <= rows:
                target.merge(docx_table.cell(row + cell.rowSpan() - 1, column))


def export_note_to_docx(db, note_id: int, path: str) -> str:
    """把一篇文档导出为 Word 文档，返回文件路径。"""
    note = db.get_note(note_id)
    if not note:
        raise ValueError("文档不存在")

    qt_document = _build_qdocument(db, note.get("content_html") or "")
    document = Document()
    _set_default_font(document)

    title = note.get("title") or "未命名文档"
    heading = document.add_heading(title, level=1)
    heading.alignment = WD_ALIGN_PARAGRAPH.LEFT

    meta_parts = []
    if note.get("updated_at"):
        meta_parts.append("更新时间：" + note["updated_at"])
    if meta_parts:
        meta = document.add_paragraph("　·　".join(meta_parts))
        for run in meta.runs:
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
    document.add_paragraph("")

    temp_dir = tempfile.mkdtemp(prefix="lifenotes_docx_")
    counter = [0]
    try:
        cursor = QTextCursor(qt_document)
        cursor.movePosition(QTextCursor.Start)
        seen_tables: set[int] = set()
        guard = 0
        while guard < 100000:
            guard += 1
            table = cursor.currentTable()
            if table is not None and id(table) not in seen_tables:
                seen_tables.add(id(table))
                _add_table(table, document, qt_document, temp_dir, counter)
                cursor.setPosition(table.lastPosition())
                if not cursor.movePosition(QTextCursor.NextBlock):
                    break
                continue
            block = cursor.block()
            if table is None and block.isValid():
                _add_block(block, document, qt_document, temp_dir, counter)
            if not cursor.movePosition(QTextCursor.NextBlock):
                break

        directory = os.path.dirname(os.path.abspath(path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        document.save(path)
    finally:
        # 清理导出过程中生成的临时图片，避免残留
        shutil.rmtree(temp_dir, ignore_errors=True)
    return path


def is_available() -> bool:
    try:
        import docx  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True
