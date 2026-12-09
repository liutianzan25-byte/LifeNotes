"""图片工具：格式识别与规范化（过大的图片自动缩小）。

editor.py（正文内图片）与 image_row.py（图片行画布）共用，避免循环导入。
"""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"}

MAX_IMAGE_SIDE = 1600
MAX_STORED_BYTES = 4 * 1024 * 1024


def is_image_path(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in _IMAGE_EXT


def sniff_mime(data: bytes) -> Optional[str]:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"GIF8":
        return "image/gif"
    if data[:2] == b"BM":
        return "image/bmp"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def prepare_image_bytes(data: bytes) -> tuple[str, bytes]:
    """规范图片数据：过大的图片自动缩小，返回 (mime, bytes)。"""
    image = QImage.fromData(data)
    if image.isNull():
        raise ValueError("无法识别的图片数据")
    width, height = image.width(), image.height()
    needs_scale = max(width, height) > MAX_IMAGE_SIDE
    if not needs_scale and len(data) <= MAX_STORED_BYTES:
        mime = sniff_mime(data)
        if mime:
            return mime, data
    if needs_scale:
        image = image.scaled(
            MAX_IMAGE_SIDE, MAX_IMAGE_SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
    keep_alpha = image.hasAlphaChannel()
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if keep_alpha:
        image.save(buffer, "PNG")
        mime = "image/png"
    else:
        image.save(buffer, "JPG", 88)
        mime = "image/jpeg"
    return mime, bytes(buffer.data())
