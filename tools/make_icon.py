"""生成 LifeNotes 应用图标 assets/app.ico（需要 Pillow）。"""

from __future__ import annotations

import os

from PIL import Image, ImageDraw

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "app.ico")
SIZE = 512


def rounded(draw, box, radius, fill):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def main() -> None:
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    # 背景：蓝色渐变圆角方块
    for y in range(SIZE):
        ratio = y / SIZE
        r = int(26 + (12 - 26) * ratio)
        g = int(115 + (60 - 115) * ratio)
        b = int(232 + (160 - 232) * ratio)
        draw.line([(0, y), (SIZE, y)], fill=(r, g, b, 255))
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE - 1, SIZE - 1], radius=110, fill=255)
    canvas.putalpha(mask)
    draw = ImageDraw.Draw(canvas)

    # 白色纸页
    page = [96, 78, SIZE - 96, SIZE - 78]
    rounded(draw, page, 34, (255, 255, 255, 255))

    # 纸页左侧装订条
    draw.rounded_rectangle([96, 78, 150, SIZE - 78], radius=34, fill=(226, 236, 253, 255))
    draw.rectangle([130, 78, 150, SIZE - 78], fill=(226, 236, 253, 255))

    # 文本行
    line_color = (154, 160, 166, 255)
    y = 150
    widths = [250, 210, 250, 180]
    for index, width in enumerate(widths):
        draw.rounded_rectangle([190, y, 190 + width, y + 22], radius=11, fill=line_color)
        y += 58

    # 四种颜色的小圆点（对应黑 / 红 / 蓝 / 绿四色文字）
    colors = [(32, 33, 36, 255), (208, 2, 27, 255), (26, 115, 232, 255), (30, 142, 62, 255)]
    x = 190
    for color in colors:
        draw.ellipse([x, 386, x + 46, 432], fill=color)
        x += 66

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    canvas.save(OUT, format="ICO", sizes=sizes)
    print(f"icon written: {OUT}")


if __name__ == "__main__":
    main()
