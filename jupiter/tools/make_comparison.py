"""Build the README comparison images from real v2.0.1 and v3.1.1 screenshots.

Usage (from the repository root, with Pillow installed):
    python jupiter/tools/make_comparison.py

The old screenshots are the original v2.0.1 images kept in ../assets. The new
ones are captured from the v3.1.1 release (docs/library-jupiter.png and
docs/editor-jupiter.png). No application UI is redrawn here; only labels,
rounded corners and a warm frame are added around the real screenshots.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

JUPITER = Path(__file__).resolve().parent.parent
REPO = JUPITER.parent
OUT = JUPITER / "docs" / "screenshots"

FONT_REGULAR = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"

INK = "#2F2118"
MUTED = "#776552"
ACCENT = "#B25832"
ACCENT_SOFT = "#F7E6DB"
PAGE = "#F4EBDD"
CARD = "#FFFCF7"
BORDER = "#E3D2BC"
OLD_BADGE = "#64717F"
OLD_BADGE_SOFT = "#E7EBEF"
RULE = "#DDCCB6"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REGULAR, size)


def text_width(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont) -> int:
    return round(draw.textlength(text, font=fnt))


def rounded_box(canvas: Image.Image, box: tuple[int, int, int, int], radius: int, fill: str, outline: str | None = None, width: int = 1) -> None:
    ImageDraw.Draw(canvas).rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def paste_rounded(canvas: Image.Image, image: Image.Image, xy: tuple[int, int], radius: int) -> None:
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width - 1, image.height - 1), radius=radius, fill=255)
    canvas.paste(image, xy, mask)


def cover(image_path: Path, size: tuple[int, int]) -> Image.Image:
    image = Image.open(image_path).convert("RGB")
    image = ImageOps.fit(image, size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.25))
    return image


def card(canvas: Image.Image, x: int, y: int, width: int, height: int, image_path: Path, label_row: int, radius: int = 22) -> Image.Image:
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x, y + 8, x + width, y + height + 8), radius=radius, fill=(72, 43, 20, 38))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    canvas.paste(Image.alpha_composite(canvas.convert("RGBA"), shadow).convert("RGB"))
    ImageDraw.Draw(canvas).rounded_rectangle((x, y, x + width, y + height), radius=radius, fill=CARD, outline=BORDER, width=2)
    picture = cover(image_path, (width - 4, height - label_row - 2))
    paste_rounded(canvas, picture, (x + 2, y + label_row), 18)
    return canvas


def label_row(canvas: Image.Image, draw: ImageDraw.ImageDraw, x: int, y: int, width: int, old: bool, version: str, title: str, tech: str) -> None:
    badge_font = font(26, bold=True)
    badge_text = ("旧版 " if old else "新版 ") + version
    badge_w = text_width(draw, badge_text, badge_font) + 44
    badge_fill = OLD_BADGE_SOFT if old else ACCENT_SOFT
    badge_ink = OLD_BADGE if old else ACCENT
    rounded_box(canvas, (x + 24, y + 19, x + 24 + badge_w, y + 68), 18, badge_fill)
    draw.text((x + 46, y + 25), badge_text, font=badge_font, fill=badge_ink)
    draw.text((x + 24 + badge_w + 20, y + 22), title, font=font(29, bold=True), fill=INK)
    tech_font = font(22)
    draw.text((x + width - 24 - text_width(draw, tech, tech_font), y + 29), tech, font=tech_font, fill=MUTED)


def header(canvas: Image.Image, number: str, title: str, subtitle: str) -> int:
    draw = ImageDraw.Draw(canvas)
    draw.text((64, 46), f"LIFENOTES  ·  界面进化 {number}", font=font(25, bold=True), fill=ACCENT)
    draw.text((64, 86), title, font=font(58, bold=True), fill=INK)
    draw.text((66, 164), subtitle, font=font(27), fill=MUTED)
    arrow_font = font(29, bold=True)
    arrow = "v2.0.1   →   v3.1.1"
    pill_w = text_width(draw, arrow, arrow_font) + 60
    rounded_box(canvas, (2560 - 64 - pill_w, 75, 2560 - 64, 139), 32, ACCENT_SOFT)
    draw.text((2560 - 64 - pill_w + 30, 87), arrow, font=arrow_font, fill=ACCENT)
    return 224


def footer(canvas: Image.Image, number: str, note: str) -> None:
    draw = ImageDraw.Draw(canvas)
    y = canvas.height - 76
    draw.line((64, y - 25, 2560 - 64, y - 25), fill=RULE, width=2)
    draw.text((64, y), "LifeNotes · 木星书房  |  github.com/liutianzan25-byte/LifeNotes", font=font(21), fill=MUTED)
    right = f"对比 {number}  ·  {note}"
    draw.text((2560 - 64 - text_width(draw, right, font(21)), y), right, font=font(21), fill=MUTED)


def build(stem: str, number: str, title: str, subtitle: str, old: dict, new: dict, footer_note: str) -> Path:
    width, height = 2560, 1250
    canvas = Image.new("RGB", (width, height), PAGE)
    draw = ImageDraw.Draw(canvas)
    # Very light paper-grain-like corner washes, kept subtle so screenshots stay clear.
    wash = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wash)
    wd.ellipse((1880, -460, 3000, 520), fill=(190, 98, 55, 14))
    wd.ellipse((-420, 820, 500, 1780), fill=(123, 143, 116, 12))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), wash.filter(ImageFilter.GaussianBlur(140))).convert("RGB")
    draw = ImageDraw.Draw(canvas)
    top = header(canvas, number, title, subtitle)
    card_w, card_h = 1192, 840
    left_x, right_x = 64, width - 64 - card_w
    card_y = top + 10

    for x, item in ((left_x, old), (right_x, new)):
        card(canvas, x, card_y, card_w, card_h, item["image"], 88)
        draw = ImageDraw.Draw(canvas)
        label_row(canvas, draw, x, card_y, card_w, item["old"], item["version"], item["title"], item["tech"])
        if item.get("caption"):
            # Captions live under the two cards, not over the screenshots.
            pass
    draw = ImageDraw.Draw(canvas)
    # Short takeaway lines under each card.
    left_caption = old["caption"]
    right_caption = new["caption"]
    caption_font = font(24)
    draw.text((left_x + 16, card_y + card_h + 24), left_caption, font=caption_font, fill=MUTED)
    draw.text((right_x + 16, card_y + card_h + 24), right_caption, font=caption_font, fill=INK)
    footer(canvas, number, footer_note)
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / f"{stem}.png"
    canvas.save(target, "PNG", optimize=True)
    return target


def main() -> None:
    home = build(
        "compare-v2.0.1-v3.1.1-home",
        "01",
        "主界面：从冷灰面板，到一张暖纸",
        "同一款本地笔记软件。旧版是 Python / PySide6 冷灰界面，新版是 Rust + WebView2 的木星书房。",
        {
            "old": True,
            "version": "v2.0.1",
            "title": "冷灰界面 · 最近文档总览",
            "tech": "Python / PySide6",
            "image": REPO / "assets" / "screenshot.png",
            "caption": "旧版：冷灰底、固定功能栏、最近文档网格。",
        },
        {
            "old": False,
            "version": "v3.1.1",
            "title": "暖纸木色 · 书房目录与大文件夹卡片",
            "tech": "Rust + WebView2",
            "image": JUPITER / "docs" / "library-jupiter.png",
            "caption": "新版：默认纸张 960px，首页只保留文件夹与未归档文档。",
        },
        "主界面",
    )
    editor = build(
        "compare-v2.0.1-v3.1.1-editor",
        "02",
        "编辑页：从基础格式，到完整的木星书房",
        "旧版用固定左栏承载功能入口；新版把宽度还给正文，工具条收为 720px，文字与纸面都更安静。",
        {
            "old": True,
            "version": "v2.0.1",
            "title": "冷灰编辑页 · 左侧功能栏占宽",
            "tech": "Python / PySide6",
            "image": REPO / "assets" / "screenshot_editor.png",
            "caption": "旧版：白纸、冷灰背景，工具条仅保留基础控件。",
        },
        {
            "old": False,
            "version": "v3.1.1",
            "title": "暖纸编辑页 · 720px 富文本工具条",
            "tech": "Rust + WebView2",
            "image": JUPITER / "docs" / "editor-jupiter.png",
            "caption": "新版：无左栏遮挡，保持工具条宽度稳定，并支持多条编辑时间记录。",
        },
        "编辑页",
    )
    print(home)
    print(editor)


if __name__ == "__main__":
    main()
