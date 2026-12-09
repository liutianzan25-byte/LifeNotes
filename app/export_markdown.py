"""Markdown 导出。

图片会落到 Markdown 同级的 ``<文件名>_assets`` 目录里，正文保持可携带；
标准图片、整条图片行和文字集卡片都会转成独立图片。

这里不直接用 QTextDocument.toMarkdown()：Qt 在部分字体环境下会丢掉中文粗体，
自己遍历文本块可以稳定保留粗体、下划线、颜色、列表和表格。
"""

from __future__ import annotations

import os
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QTextCursor, QTextDocument, QTextListFormat

from .image_row import render_row
from .text_set import TEXT_SET_RE, plain_text as text_set_plain_text, render_card

_IMAGE_RE = re.compile(r"lnimg://([A-Za-z0-9_\-]+)")
_ROW_RE = re.compile(r"lnrow://([A-Za-z0-9_\-]+)")


def _unique_assets_dir(base: str) -> str:
    candidate = base
    index = 2
    while os.path.isdir(candidate) and os.listdir(candidate):
        candidate = f"{base}_{index}"
        index += 1
    os.makedirs(candidate, exist_ok=True)
    return candidate


def _safe_stem(path: str) -> str:
    stem = os.path.splitext(os.path.basename(path))[0].strip()
    stem = re.sub(r'[\\/:*?"<>|]+', "_", stem)
    return stem or "note"


def _escape_text(text: str) -> str:
    text = text.replace("\\", "\\\\")
    for char in ("`", "*", "_", "[", "]"):
        text = text.replace(char, "\\" + char)
    return (text.replace("\r\n", "\n").replace("\r", "\n")
            .replace("\u2028", "\n").replace("\n", "  \n"))


def _render_fragment(fragment, skip_bold: bool = False) -> str:
    fmt = fragment.charFormat()
    if fmt.isImageFormat():
        name = fmt.toImageFormat().name()
        if not name or name.startswith(("lnimg://", "lnrow://", "lnset://")):
            return ""
        return f"![图片](<{name}>)"
    text = fragment.text()
    if not text:
        return ""
    text = text.replace("\ufffc", "")
    if not text:
        return ""
    rendered = _escape_text(text)
    if fmt.fontUnderline():
        rendered = f"<u>{rendered}</u>"
    if fmt.fontItalic():
        rendered = f"*{rendered}*"
    if fmt.fontWeight() >= 600 and not skip_bold:
        rendered = f"**{rendered}**"
    color = fmt.foreground().color()
    if fmt.foreground().style() != Qt.NoBrush and color.isValid():
        name = color.name().lower()
        if name not in ("#000000", "#1f2328"):
            rendered = f'<span style="color:{name}">{rendered}</span>'
    if fmt.isAnchor() and fmt.anchorHref():
        rendered = f"[{rendered}]({fmt.anchorHref()})"
    return rendered


def _inline_block(block, skip_bold: bool = False) -> str:
    parts = []
    iterator = block.begin()
    while not iterator.atEnd():
        fragment = iterator.fragment()
        if fragment.isValid():
            parts.append(_render_fragment(fragment, skip_bold=skip_bold))
        iterator += 1
    return "".join(parts).strip()


def _render_block(block) -> str:
    heading = block.blockFormat().headingLevel()
    content = _inline_block(block, skip_bold=bool(heading))
    if not content:
        return ""
    if heading and 1 <= heading <= 6:
        return "#" * heading + " " + content
    text_list = block.textList()
    if text_list is not None:
        list_format = text_list.format()
        if list_format.style() == QTextListFormat.ListDecimal:
            marker = f"{text_list.itemNumber(block) + 1}. "
        else:
            marker = "- "
        indent = "  " * max(0, int(block.blockFormat().indent()) - 1)
        return indent + marker + content
    return content


def _cell_text(cell) -> str:
    parts = []
    iterator = cell.begin()
    while not iterator.atEnd():
        block = iterator.currentBlock()
        if block.isValid():
            text = _inline_block(block)
            if text:
                parts.append(text)
        iterator += 1
    return "<br>".join(parts) if parts else " "


def _render_table(table) -> str:
    rows, columns = table.rows(), table.columns()
    if rows <= 0 or columns <= 0:
        return ""
    lines = []
    for row in range(rows):
        cells = []
        for column in range(columns):
            cell = table.cellAt(row, column)
            text = _cell_text(cell).replace("|", "\\|")
            cells.append(text or " ")
        lines.append("|" + "|".join(cells) + "|")
        if row == 0:
            lines.append("|" + "|".join("---" for _ in range(columns)) + "|")
    return "\n".join(lines)


def _render_document(document: QTextDocument) -> str:
    cursor = QTextCursor(document)
    cursor.movePosition(QTextCursor.Start)
    parts: list[str] = []
    seen_tables: set[int] = set()
    guard = 0
    while guard < 200000:
        guard += 1
        table = cursor.currentTable()
        if table is not None and id(table) not in seen_tables:
            seen_tables.add(id(table))
            rendered = _render_table(table)
            if rendered:
                parts.append(rendered)
            cursor.setPosition(table.lastPosition())
            if not cursor.movePosition(QTextCursor.NextBlock):
                break
            continue
        block = cursor.block()
        if table is None and block.isValid():
            rendered = _render_block(block)
            if rendered:
                parts.append(rendered)
        if not cursor.movePosition(QTextCursor.NextBlock):
            break
    return "\n\n".join(parts).strip()


def export_note_to_markdown(db, note_id: int, path: str) -> str:
    """把一篇文档导出为 Markdown；返回写入的文件路径。"""
    note = db.get_note(note_id)
    if not note:
        raise ValueError("文档不存在")
    html = note.get("content_html") or ""
    directory = os.path.dirname(os.path.abspath(path)) or os.getcwd()
    os.makedirs(directory, exist_ok=True)
    stem = _safe_stem(path)
    assets_dir = None
    counter = 0

    def asset_path(prefix: str, image: QImage) -> str:
        nonlocal counter, assets_dir
        if assets_dir is None:
            assets_dir = _unique_assets_dir(os.path.join(directory, f"{stem}_assets"))
        counter += 1
        name = f"{prefix}_{counter:03d}.png"
        image.save(os.path.join(assets_dir, name), "PNG")
        return f"{os.path.basename(assets_dir)}/{name}"

    try:
        for image_id in sorted(set(_IMAGE_RE.findall(html))):
            got = db.get_image(image_id)
            if not got:
                continue
            _mime, data = got
            image = QImage.fromData(data)
            if image.isNull():
                continue
            relative = asset_path("image", image)
            html = html.replace(f"lnimg://{image_id}", relative)

        for row_id in sorted(set(_ROW_RE.findall(html))):
            row = db.get_image_row(row_id)
            if not row:
                continue
            image = render_row(db, row, 2.0)
            if image.isNull():
                continue
            relative = asset_path("row", image)
            html = html.replace(f"lnrow://{row_id}", relative)

        for set_id in sorted(set(TEXT_SET_RE.findall(html))):
            entry = db.get_text_set(set_id)
            if not entry:
                continue
            image = render_card(entry.get("title") or "",
                                text_set_plain_text(entry.get("html") or ""), scale=2.0)
            if image.isNull():
                continue
            relative = asset_path("textset", image)
            html = html.replace(f"lnset://{set_id}", relative)

        document = QTextDocument()
        document.setHtml(html)
        body = _render_document(document)
        title = note.get("title") or "未命名文档"
        text = f"# {title}\n\n{body.rstrip()}\n"
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path
    except Exception:
        # 导出失败时不留下没有 Markdown 引用的半成品图片。
        if assets_dir and os.path.isdir(assets_dir):
            for name in os.listdir(assets_dir):
                try:
                    os.remove(os.path.join(assets_dir, name))
                except OSError:
                    pass
            try:
                os.rmdir(assets_dir)
            except OSError:
                pass
        raise
