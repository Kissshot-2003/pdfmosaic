"""输出自检：验证页数、纸张尺寸、文字保真、单元格对齐、未栅格化。

用法：
    python -m pdfmosaic cut samples/sample.pdf --cut 2x2 --layout 2x2 --paper A4 \
        -o out/sample-2x2-A4.pdf --dump-plan out/sample-2x2-A4.plan.json
    python tests/verify.py --output out/sample-2x2-A4.pdf \
        --plan out/sample-2x2-A4.plan.json

检查项：
    A 输出页数 == 规划页数
    B 每页尺寸 ≈ 规划纸张（±0.5pt）
    C 每页都有可提取文字（存在文字片段时）
    D 每个片段的文字内容 == 源页 clip 内的文字（相似度 >= 0.95）
    E 单元格间隙与页边距没有被内容"成片"占据（每行/列暗像素 < 20%）
    F 页面中没有覆盖大半页的位图（证明没有整页栅格化）
    G 旋转页归一化后的 work 页与源页 get_pixmap() 逐像素一致（B1，rot=0/90/180/270）
"""

from __future__ import annotations

import argparse
import difflib
import json
import math
import os
import sys
from collections import Counter

import fitz

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def setup_console() -> None:
    """GBK 控制台下特殊字符（如 ↻）会抛 UnicodeEncodeError，统一改为 UTF-8 + replace。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass
    if os.name == "nt" and getattr(sys.stdout, "isatty", lambda: False)():
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:  # noqa: BLE001
            pass


setup_console()

from pdfmosaic.engine import Reporter, close_sources, open_source  # noqa: E402
from pdfmosaic.geometry import Grid, parse_dimension  # noqa: E402

PASS = "PASS"
FAIL = "FAIL"


def norm_text(text: str) -> str:
    return "".join(text.split())


def pixmap_diff(a: fitz.Pixmap, b: fitz.Pixmap) -> int:
    """逐字节比较两张 pixmap，返回不同字节数；尺寸/通道数不同返回 -1。

    B1 回归的判据：归一化 work 页与源页 ``get_pixmap()`` 必须完全一致（diff == 0）。
    """
    if (a.width, a.height, a.n, a.stride) != (b.width, b.height, b.n, b.stride):
        return -1
    return sum(1 for x, y in zip(a.samples, b.samples) if x != y)


def check_rotation_normalize(record) -> None:
    """G：旋转页归一化后 work 页必须与源页显示像素逐一致。

    覆盖 ``samples/rotated.pdf``（第 2 页 rot=90）与自造的
    ``samples/rotated-corners.pdf``（rot=0/90/180/270，四角文字 + 红框）。
    """
    targets = [
        (os.path.join(ROOT, "samples", "rotated.pdf"), [0, 1]),
        (os.path.join(ROOT, "samples", "rotated-corners.pdf"), [0, 1, 2, 3]),
    ]
    for path, pages in targets:
        if not os.path.isfile(path):
            record(False, "G 归一化像素", f"缺少样例 {path}（先运行 tests/make_sample.py）")
            continue
        label = os.path.basename(path)
        src = fitz.open(path)
        source = open_source(path, rotation="normalize", reporter=Reporter(quiet=True))
        try:
            for pno in pages:
                rot = src[pno].rotation
                name = f"G 归一化像素 {label} p{pno + 1}（rot={rot}）"
                wp = source.work_page_no(pno)
                if wp < 0:
                    record(False, name, "work 页不可用")
                    continue
                work_page = source.work[wp]
                ref = src[pno].get_pixmap()
                got = work_page.get_pixmap()
                diff = pixmap_diff(ref, got)
                src_words = Counter(src[pno].get_text().split())
                work_words = Counter(work_page.get_text().split())
                same_text = src_words == work_words
                record(
                    diff == 0 and same_text,
                    name,
                    f"像素差 {diff} 字节 / {ref.width}x{ref.height}，"
                    f"文字{'一致' if same_text else '不一致'}"
                    f"（源 {sum(src_words.values())} 词 / work {sum(work_words.values())} 词）",
                )
        finally:
            close_sources([source])
            src.close()


def band_overflow(
    pix: fitz.Pixmap, x0: float, y0: float, x1: float, y1: float, scale: float,
    threshold: int, frac: float = 0.2,
) -> tuple[float, str]:
    """检查细长空白带是否被内容"成片"占据。

    返回 (最大占比, 位置描述)。只统计带子短边方向的暗像素比例：
    竖直间隙逐行看横向占比，水平间隙/页边距逐列看纵向占比。
    这样能抓住真正的溢出（整段内容压进间隙），而忽略 1px 抗锯齿端点。
    """
    px0 = max(0, int(math.floor(x0 * scale)))
    py0 = max(0, int(math.floor(y0 * scale)))
    px1 = min(pix.width, int(math.ceil(x1 * scale)))
    py1 = min(pix.height, int(math.ceil(y1 * scale)))
    if px1 - px0 < 1 or py1 - py0 < 1:
        return 0.0, ""

    samples = pix.samples
    n = pix.n
    stride = pix.stride
    vertical = (x1 - x0) <= (y1 - y0)   # 细长竖直带
    best_ratio = 0.0
    best_at = ""
    if vertical:
        span = px1 - px0
        for y in range(py0, py1):
            row = y * stride
            cnt = 0
            for x in range(px0, px1):
                i = row + x * n
                if (samples[i] + samples[i + 1] + samples[i + 2]) // 3 < threshold:
                    cnt += 1
            ratio = cnt / span
            if ratio > best_ratio:
                best_ratio, best_at = ratio, f"y≈{y / scale:.0f}pt"
    else:
        span = py1 - py0
        for x in range(px0, px1):
            base = x * n
            cnt = 0
            for y in range(py0, py1):
                i = y * stride + base
                if (samples[i] + samples[i + 1] + samples[i + 2]) // 3 < threshold:
                    cnt += 1
            ratio = cnt / span
            if ratio > best_ratio:
                best_ratio, best_at = ratio, f"x≈{x / scale:.0f}pt"
    return (best_ratio, best_at) if best_ratio >= frac else (0.0, "")


def main() -> int:
    ap = argparse.ArgumentParser(description="pdfmosaic 输出自检")
    ap.add_argument("--output", required=True, help="待检查的输出 PDF")
    ap.add_argument("--plan", required=True, help="--dump-plan 生成的规划 JSON")
    ap.add_argument("--min-ratio", type=float, default=0.95, help="文字相似度阈值（默认 0.95）")
    ap.add_argument("--whiteness", type=int, default=246, help="空白判定阈值（默认 246）")
    args = ap.parse_args()

    if not os.path.isfile(args.output):
        print(f"[{FAIL}] 输出文件不存在：{args.output}")
        return 1
    with open(args.plan, "r", encoding="utf-8") as fh:
        plan = json.load(fh)

    grid = Grid(
        paper_name=plan.get("paper", "?"),
        paper_w=float(plan["paper_size"][0]),
        paper_h=float(plan["paper_size"][1]),
        margin=parse_dimension(plan.get("margin", 0), "margin"),
        gap=parse_dimension(plan.get("gap", 0), "gap"),
        rows=int(plan["rows"]),
        cols=int(plan["columns"]),
    )

    fragments = plan["fragments"]
    expected_pages = max(int(f["out_page"]) for f in fragments)

    out = fitz.open(args.output)
    reporter = Reporter(quiet=True)
    sources = []
    failures: list[str] = []
    results: list[tuple[str, str, str]] = []

    def record(ok: bool, name: str, detail: str) -> None:
        results.append((PASS if ok else FAIL, name, detail))
        if not ok:
            failures.append(f"{name}: {detail}")

    try:
        # G 旋转归一化像素一致性（B1）
        check_rotation_normalize(record)

        for path in plan["sources"]:
            sources.append(open_source(path, rotation="normalize", reporter=reporter))

        # A 页数
        record(
            out.page_count == expected_pages,
            "A 页数",
            f"输出 {out.page_count} 页，规划 {expected_pages} 页",
        )

        # B 纸张尺寸 / C 文字量 / F 无整页位图
        for pno in range(out.page_count):
            page = out[pno]
            w, h = page.rect.width, page.rect.height
            size_ok = abs(w - grid.paper_w) <= 0.5 and abs(h - grid.paper_h) <= 0.5
            record(
                size_ok,
                f"B 尺寸 p{pno + 1}",
                f"{w:.2f}x{h:.2f}pt（期望 {grid.paper_w:.2f}x{grid.paper_h:.2f}）",
            )
            text_len = len(norm_text(page.get_text("text")))
            record(text_len > 0, f"C 文字 p{pno + 1}", f"可提取 {text_len} 个非空白字符")

            big = []
            for img in page.get_images(full=True):
                try:
                    bbox = page.get_image_bbox(img[7] if len(img) > 7 else img, transform=False)
                except Exception:  # noqa: BLE001
                    continue
                if bbox.is_empty:
                    continue
                ratio = (bbox.width * bbox.height) / (w * h)
                if ratio > 0.6:
                    big.append(round(ratio, 3))
            record(
                not big,
                f"F 非栅格 p{pno + 1}",
                "无覆盖 >60% 页面的位图" if not big else f"存在大面积位图：{big}",
            )

        # D 片段文字映射
        for idx, frag in enumerate(fragments):
            doc_index = int(frag["source"])
            src = sources[doc_index]
            pno = int(frag["page"]) - 1
            clip = fitz.Rect(*frag["clip"])
            cell = fitz.Rect(*grid.cell_rect(*frag["cell"]))

            spans = frag.get("spans")
            if spans:
                parts = []
                for span_page, span_clip in spans:
                    sp = src.work[src.work_index[int(span_page) - 1]]
                    parts.append(sp.get_text("text", clip=fitz.Rect(*span_clip)))
                src_text = norm_text("\n".join(parts))
            else:
                work_page = src.work[src.work_index[pno]]
                src_text = norm_text(work_page.get_text("text", clip=clip))
            dst_page = out[int(frag["out_page"]) - 1]
            dst_text = norm_text(dst_page.get_text("text", clip=cell))

            if not src_text:
                record(True, f"D 文字映射 #{idx}", "源 clip 无文字（图片/空白块），跳过")
                continue
            src_c, dst_c = Counter(src_text), Counter(dst_text)
            # 源块文字应完整出现在目标格内（切割线穿过文字时，目标格可能多出边缘字符）
            if all(dst_c[ch] >= cnt for ch, cnt in src_c.items()):
                ratio = 1.0
            else:
                ratio = difflib.SequenceMatcher(None, src_text, dst_text).ratio()
            record(
                ratio >= args.min_ratio,
                f"D 文字映射 #{idx}",
                f"源 {len(src_text)} 字符 / 输出 {len(dst_text)} 字符，"
                f"相似度 {ratio:.3f}（阈值 {args.min_ratio}）",
            )

        # E 间隙 / 边距区域必须为空白
        for pno in range(out.page_count):
            page = out[pno]
            pix = page.get_pixmap(dpi=72)  # 1pt = 1px
            scale = pix.width / page.rect.width
            bands: list[tuple[str, float, float, float, float]] = []
            # 竖直间隙（列之间）；两端各让 1.5pt，避开源内容在切割线处被截断的抗锯齿端点
            inset = 1.5
            for c in range(grid.cols - 1):
                x0, _, x1, _ = grid.cell_rect(0, c)
                bands.append(
                    (
                        f"列间隙{c + 1}",
                        x1 + inset,
                        grid.margin + inset,
                        x1 + grid.gap - inset,
                        grid.paper_h - grid.margin - inset,
                    )
                )
            # 水平间隙（行之间）
            for r in range(grid.rows - 1):
                _, y0, _, y1 = grid.cell_rect(r, 0)
                bands.append(
                    (
                        f"行间隙{r + 1}",
                        grid.margin + inset,
                        y1 + inset,
                        grid.paper_w - grid.margin - inset,
                        y1 + grid.gap - inset,
                    )
                )
            # 四边页边距（内侧让 1.5pt）
            bands.append(("上边距", 0, 0, grid.paper_w, grid.margin - inset))
            bands.append(
                ("下边距", 0, grid.paper_h - grid.margin + inset, grid.paper_w, grid.paper_h)
            )
            bands.append(("左边距", 0, 0, grid.margin - inset, grid.paper_h))
            bands.append(
                ("右边距", grid.paper_w - grid.margin + inset, 0, grid.paper_w, grid.paper_h)
            )
            dark = []
            for name, x0, y0, x1, y1 in bands:
                ratio, where = band_overflow(
                    pix, x0, y0, x1, y1, scale, args.whiteness
                )
                if ratio:
                    dark.append(f"{name}(占比 {ratio:.0%} @ {where})")
            record(
                not dark,
                f"E 边界空白 p{pno + 1}",
                "间隙/边距无内容溢出" if not dark else "有内容进入间隙/边距：" + "，".join(dark),
            )
    finally:
        close_sources(sources)
        out.close()

    print(f"检查对象：{os.path.abspath(args.output)}")
    print(f"规划：{len(fragments)} 个片段 / {expected_pages} 页 / 网格 {grid.rows}x{grid.cols}")
    for status, name, detail in results:
        print(f"[{status}] {name}：{detail}")

    if failures:
        print(f"\n结果：{len(failures)} 项失败 / 共 {len(results)} 项")
        return 1
    print(f"\n结果：全部 {len(results)} 项通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
