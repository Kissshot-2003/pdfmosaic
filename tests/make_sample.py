"""生成测试用 PDF（含中文、矩形/线条、图片；另含旋转页样例）。

用法：
    python tests/make_sample.py                 # 默认写 out/test-samples/
    python tests/make_sample.py --out <目录>     # 显式指定输出目录

samples/ 下已提交的 PDF 是**只读输入**，本脚本默认不会覆盖它们；
需要重建 samples/ 时显式传 `--out samples`。

产物（默认 out/test-samples/）：
  sample.pdf   2 页 A4，中文 + 红框 + 线条 + 图片，四象限有标记
  extra.pdf    1 页 A4 横向，用于多文件输入测试
  rotated.pdf  2 页，第 2 页 rotation=90，用于旋转归一化测试
  rotated-corners.pdf  4 页，rotation=0/90/180/270，四角文字（B1 像素一致性）
  logo.png     测试图片
"""

from __future__ import annotations

import argparse
import os

import fitz

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")
DEFAULT_OUT = os.path.join(ROOT, "out", "test-samples")

A4 = (595.28, 841.89)
CJK = "china-s"  # PyMuPDF 内置简体中文字体


def make_logo(path: str) -> None:
    """用像素数据直接生成一张 PNG（渐变 + 色块），不依赖外部图片。"""
    w, h = 180, 120
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, w, h), False)
    for y in range(h):
        for x in range(w):
            if 20 <= x < 80 and 20 <= y < 100:
                color = (220, 60, 40)
            elif 90 <= x < 160 and 20 <= y < 60:
                color = (30, 120, 200)
            else:
                color = (int(200 + 55 * x / w), int(210 + 40 * y / h), 230)
            pix.set_pixel(x, y, color)
    pix.save(path)


def draw_page(
    page: fitz.Page, idx: int, page_w: float, page_h: float, total: int, logo: str
) -> None:
    """在页面上画：中文标题、四象限标记、边框、红框、线条、图片。"""
    quad_w, quad_h = page_w / 2, page_h / 2
    marks = [
        (0, 0, "左上 Q1", "纵向切块测试", "TOK-A1"),
        (1, 0, "右上 Q2", "文字保真", "TOK-B2"),
        (0, 1, "左下 Q3", "矢量线条", "TOK-C3"),
        (1, 1, "右下 Q4", "图片", "TOK-D4"),
    ]
    for col, row, mark, sub, token in marks:
        x = col * quad_w + 24
        y = row * quad_h + 48
        page.insert_text((x, y), mark, fontname=CJK, fontsize=24, color=(0, 0, 0))
        page.insert_text(
            (x, y + 32), f"第{idx}页 · {sub}", fontname=CJK, fontsize=14
        )
        page.insert_text(
            (x, y + 56),
            "中文提取验证：块级切割重组",
            fontname=CJK,
            fontsize=11,
            color=(0.3, 0.3, 0.3),
        )
        page.insert_text(
            (x, y + 78), token, fontname="helv", fontsize=11, color=(0.45, 0.45, 0.45)
        )

    # 页面外框（便于肉眼判断裁切边界）
    page.draw_rect(
        fitz.Rect(8, 8, page_w - 8, page_h - 8), color=(0.2, 0.2, 0.2), width=1
    )
    # 左上象限内的红色矩形 + 对角线（矢量元素）
    page.draw_rect(
        fitz.Rect(40, 120, 240, 230), color=(0.85, 0.1, 0.1), width=2.5
    )
    page.draw_line((40, 230), (240, 120), color=(0.1, 0.4, 0.85), width=1.5)

    # 左下象限：网格线条
    for i in range(6):
        y = quad_h + 40 + i * 30
        page.draw_line((40, y), (quad_w - 40, y), color=(0.3, 0.6, 0.3), width=1)

    # 右下象限：图片
    page.insert_image(
        fitz.Rect(quad_w + 60, quad_h + 120, quad_w + 240, quad_h + 240), filename=logo
    )
    page.insert_text(
        (quad_w + 60, quad_h + 270),
        "图片来自 PNG，非栅格化页面",
        fontname=CJK,
        fontsize=12,
    )


def build_sample(path: str, logo: str) -> None:
    doc = fitz.open()
    for i in range(2):
        page = doc.new_page(width=A4[0], height=A4[1])
        draw_page(page, i + 1, A4[0], A4[1], 2, logo)
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def build_extra(path: str) -> None:
    doc = fitz.open()
    page = doc.new_page(width=A4[1], height=A4[0])  # 横向
    page.insert_text((40, 80), "横向附加页 extra.pdf", fontname=CJK, fontsize=28)
    page.insert_text(
        (40, 130), "用于测试多文件输入的拼接顺序", fontname=CJK, fontsize=16
    )
    page.draw_rect(fitz.Rect(40, 180, 420, 380), color=(0.1, 0.5, 0.5), width=3)
    page.draw_line((40, 380), (420, 180), color=(0.8, 0.4, 0.1), width=2)
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def build_rotated(path: str) -> None:
    doc = fitz.open()
    # 第 1 页：正常竖页
    p1 = doc.new_page(width=A4[0], height=A4[1])
    p1.insert_text((40, 80), "正常页 第1页", fontname=CJK, fontsize=26)
    p1.insert_text((40, 130), "旋转归一化测试 normal", fontname=CJK, fontsize=14)
    p1.draw_rect(fitz.Rect(40, 160, 300, 320), color=(0.2, 0.2, 0.8), width=2)

    # 第 2 页：横向 mediabox 400x200，rotation=90 → 显示 200x400
    p2 = doc.new_page(width=400, height=200)
    p2.insert_text((20, 40), "ROTATED", fontname="helv", fontsize=22)
    p2.insert_text((20, 90), "旋转页第2页", fontname=CJK, fontsize=20)
    p2.draw_rect(fitz.Rect(20, 110, 380, 180), color=(0.9, 0.2, 0.2), width=2)
    p2.set_rotation(90)
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def build_rotated_corners(path: str) -> None:
    """4 页 400x200，四角文字 + 红框，rotation = 0/90/180/270。

    B1 回归用例：归一化后的 work 页必须与源页 ``get_pixmap()`` 逐像素一致。
    """
    doc = fitz.open()
    corners = (
        ((20, 40), "TOPLEFT"),
        ((240, 40), "TOPRIGHT"),
        ((20, 180), "BOTLEFT"),
        ((240, 180), "BOTRIGHT"),
    )
    for rot in (0, 90, 180, 270):
        page = doc.new_page(width=400, height=200)
        for (x, y), label in corners:
            page.insert_text((x, y), label, fontname="helv", fontsize=28)
        page.draw_rect(fitz.Rect(300, 100, 380, 190), color=(0.9, 0.1, 0.1), width=3)
        page.set_rotation(rot)
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="生成测试用 PDF（默认 out/test-samples）")
    ap.add_argument(
        "--out",
        default=DEFAULT_OUT,
        help="输出目录（默认 out/test-samples；重建 samples 请显式传 --out samples）",
    )
    args = ap.parse_args(argv)
    target = os.path.abspath(args.out)
    os.makedirs(target, exist_ok=True)
    logo = os.path.join(target, "logo.png")
    make_logo(logo)
    build_sample(os.path.join(target, "sample.pdf"), logo)
    build_extra(os.path.join(target, "extra.pdf"))
    build_rotated(os.path.join(target, "rotated.pdf"))
    build_rotated_corners(os.path.join(target, "rotated-corners.pdf"))
    for name in ("sample.pdf", "extra.pdf", "rotated.pdf", "rotated-corners.pdf"):
        path = os.path.join(target, name)
        doc = fitz.open(path)
        print(
            f"{name}: {doc.page_count} 页, "
            f"首页 {doc[0].rect.width:.1f}x{doc[0].rect.height:.1f}pt"
        )
        doc.close()
    print(f"输出目录：{target}")


if __name__ == "__main__":
    main()
