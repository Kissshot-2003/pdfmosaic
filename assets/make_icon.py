"""生成应用图标 assets/PDFMosaic.ico（切割意象：纸张 + 虚线十字 + 四块内容）。

用法：python assets/make_icon.py
"""

from __future__ import annotations

import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
S = 512

WHITE = (255, 255, 255, 255)
BLUE = (37, 99, 235, 255)
ORANGE = (217, 119, 6, 255)
BLOCKS = [
    (96, 64, 236, 226, (219, 234, 254, 255)),
    (268, 64, 408, 226, (254, 215, 170, 255)),
    (96, 274, 236, 426, (209, 250, 229, 255)),
    (268, 274, 408, 426, (254, 226, 226, 255)),
]


def draw_icon() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 纸张阴影 + 纸张
    draw.rounded_rectangle((74, 46, 454, 472), radius=38, fill=(15, 23, 42, 40))
    draw.rounded_rectangle((58, 28, 438, 454), radius=34, fill=WHITE, outline=BLUE, width=14)

    # 四块"切好的内容"
    for x0, y0, x1, y1, color in BLOCKS:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=14, fill=color)

    # 切割虚线（十字）
    for x in range(64, 434, 44):
        draw.line((x, 250, x + 22, 250), fill=ORANGE, width=10)
    for y in range(34, 450, 44):
        draw.line((248, y, 248, y + 22), fill=ORANGE, width=10)

    # 右下角小"新页"意象
    draw.rounded_rectangle((352, 356, 470, 470), radius=18, fill=WHITE, outline=ORANGE, width=10)
    draw.line((370, 392, 452, 392), fill=(148, 163, 184, 255), width=8)
    draw.line((370, 418, 452, 418), fill=(148, 163, 184, 255), width=8)
    return img


def main() -> None:
    os.makedirs(ASSETS, exist_ok=True)
    img = draw_icon()
    png_path = os.path.join(ASSETS, "PDFMosaic.png")
    ico_path = os.path.join(ASSETS, "PDFMosaic.ico")
    img.save(png_path)
    img.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("wrote", png_path, os.path.getsize(png_path), "bytes")
    print("wrote", ico_path, os.path.getsize(ico_path), "bytes")


if __name__ == "__main__":
    main()
