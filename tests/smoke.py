"""端到端 smoke 测试：成功路径 + 错误路径 + 输出自检。

用法：
    python tests/smoke.py            # 全部用例
    python tests/smoke.py -k json    # 只跑名字含 json 的用例

前置：无需手动准备；脚本会运行 tests/make_sample.py --out out/test-samples 生成临时样例。
samples/ 只作为只读输入（layout-demo.json），测试不会写入受版本控制的 samples/。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

import fitz

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
TEST_SAMPLES = os.path.join(OUT, "test-samples")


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

ENV = dict(os.environ)
ENV["PYTHONIOENCODING"] = "utf-8"
ENV["PYTHONUTF8"] = "1"


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=ENV,
    )


def page_count(path: str) -> int:
    doc = fitz.open(path)
    try:
        return doc.page_count
    finally:
        doc.close()


def text_chars(path: str) -> int:
    doc = fitz.open(path)
    try:
        return sum(len("".join(p.get_text("text").split())) for p in doc)
    finally:
        doc.close()


def make_locked_pdf(path: str) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "locked", fontsize=14)
    doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret")
    doc.close()


def make_corrupt_pdf(path: str) -> None:
    with open(path, "wb") as fh:
        fh.write(b"%PDF-1.4\nthis is not a real pdf\n")


def make_zero_page_pdf(path: str) -> None:
    with open(path, "wb") as fh:
        fh.write(
            b"%PDF-1.4\n"
            b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
            b"2 0 obj\n<< /Type /Pages /Kids [] /Count 0 >>\nendobj\n"
            b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"
        )


def make_bad_json(path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write('{"fragments": [{"source": 0, "page": 1, "clip": [0, 0, 10, 10]}, }')


def make_overflow_json(path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(
            '{\n  "paper": "A4",\n  "rows": 1,\n  "columns": 1,\n'
            '  "sources": ["out/test-samples/sample.pdf"],\n'
            '  "fragments": [\n'
            '    {"source": 0, "page": 1, "clip": [-50, -50, 400, 300]}\n'
            "  ]\n}\n"
        )


def make_annotated_pdf(path: str) -> None:
    """注释/链接/表单/书签样例：3 页 400x600。"""
    doc = fitz.open()
    for _ in range(3):
        doc.new_page(width=400, height=600)
    p1, p2, p3 = doc[0], doc[1], doc[2]
    p1.insert_text((40, 60), "TOP KEEP", fontsize=18)
    p1.insert_text((40, 450), "BOTTOM KEEP", fontsize=18)
    h = p1.add_highlight_annot(fitz.Rect(40, 40, 200, 70))
    h.set_info(content="HL-TOP")
    h.set_colors(stroke=(1, 1, 0))
    h.update()
    t = p1.add_text_annot((60, 120), "NOTE-TOP")
    t.update()
    ft = p1.add_freetext_annot(fitz.Rect(60, 420, 240, 470), "FT-BOTTOM")
    ft.update()
    sq = p1.add_rect_annot(fitz.Rect(60, 350, 180, 400))
    sq.set_info(content="SQ-BOTTOM")
    sq.update()
    p1.insert_link(
        {"kind": fitz.LINK_URI, "from": fitz.Rect(100, 150, 250, 180),
         "uri": "https://example.com/top"}
    )
    p1.insert_link(
        {"kind": fitz.LINK_URI, "from": fitz.Rect(100, 500, 250, 530),
         "uri": "https://example.com/bottom"}
    )
    p1.insert_link(
        {"kind": fitz.LINK_GOTO, "from": fitz.Rect(260, 150, 380, 180), "page": 1}
    )
    w1 = fitz.Widget()
    w1.field_type = fitz.PDF_WIDGET_TYPE_TEXT
    w1.field_name = "field_top"
    w1.field_value = "TOP"
    w1.rect = fitz.Rect(100, 200, 300, 230)
    p1.add_widget(w1)
    w2 = fitz.Widget()
    w2.field_type = fitz.PDF_WIDGET_TYPE_TEXT
    w2.field_name = "field_bottom"
    w2.field_value = "BOT"
    w2.rect = fitz.Rect(100, 540, 300, 570)
    p1.add_widget(w2)

    p2.insert_text((40, 60), "PAGE TWO", fontsize=18)
    p3.insert_text((40, 60), "PAGE THREE", fontsize=18)

    doc.set_toc([[1, "Chapter 1", 1], [1, "Chapter 2", 2], [1, "Chapter 3", 3]])
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def make_annot_layout(path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(
            '{\n  "paper": "A4", "rows": 1, "columns": 2, "margin": 20, "gap": 10,\n'
            '  "sources": ["out/test-samples/annots.pdf"],\n'
            '  "fragments": [\n'
            '    {"source": 0, "page": 1, "clip": [0, 0, 400, 300]},\n'
            '    {"source": 0, "page": 1, "clip": [0, 300, 400, 600]},\n'
            '    {"source": 0, "page": 3, "clip": [0, 0, 400, 600]}\n'
            "  ]\n}\n"
        )


def _cell_rects(page):
    margin, gap, cols = 20.0, 10.0, 2
    w = page.rect.width
    h = page.rect.height
    cw = (w - 2 * margin - gap) / cols
    return [
        fitz.Rect(margin + i * (cw + gap), margin, margin + i * (cw + gap) + cw, h - margin)
        for i in range(cols)
    ]


def check_annot_copy(path: str):
    problems = []
    doc = fitz.open(path)
    try:
        if doc.page_count != 2:
            return [f"页数 {doc.page_count} != 2"]
        p0 = doc[0]
        cells = _cell_rects(p0)
        annots = list(p0.annots())
        by_type = {}
        for a in annots:
            by_type.setdefault(a.type[1], []).append(a)
        contents = {a.info.get("content", ""): a for a in annots}

        for need in ("Highlight", "Text", "FreeText", "Square"):
            if need not in by_type:
                problems.append(f"缺少 {need} 注释（实际 {sorted(by_type)}）")
        if "HL-TOP" not in contents:
            problems.append("缺少 highlight 内容 HL-TOP")
        if "NOTE-TOP" not in contents:
            problems.append("缺少 text 注释 NOTE-TOP")
        if "FT-BOTTOM" not in contents:
            problems.append("缺少 FreeText FT-BOTTOM")
        if "SQ-BOTTOM" not in contents:
            problems.append("缺少 Square SQ-BOTTOM")

        def center(a):
            r = fitz.Rect(a.rect)
            return fitz.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)

        for key in ("HL-TOP", "NOTE-TOP"):
            if key in contents and not cells[0].contains(center(contents[key])):
                problems.append(f"{key} 未落在上方单元格：{contents[key].rect}")
        for key in ("FT-BOTTOM", "SQ-BOTTOM"):
            if key in contents and not cells[1].contains(center(contents[key])):
                problems.append(f"{key} 未落在下方单元格：{contents[key].rect}")

        # 链接：两条 URI 在各自单元格，GOTO（目标第2页未切割）应丢弃
        links = p0.get_links()
        uris = {l.get("uri"): l for l in links if l.get("kind") == fitz.LINK_URI}
        if set(uris) != {"https://example.com/top", "https://example.com/bottom"}:
            problems.append(f"URI 链接不符合预期：{sorted(uris)}")
        else:
            top_c = fitz.Point((uris["https://example.com/top"]["from"].x0 + uris["https://example.com/top"]["from"].x1) / 2,
                               (uris["https://example.com/top"]["from"].y0 + uris["https://example.com/top"]["from"].y1) / 2)
            bot_c = fitz.Point((uris["https://example.com/bottom"]["from"].x0 + uris["https://example.com/bottom"]["from"].x1) / 2,
                               (uris["https://example.com/bottom"]["from"].y0 + uris["https://example.com/bottom"]["from"].y1) / 2)
            if not cells[0].contains(top_c):
                problems.append("顶部链接位置不在单元格 0")
            if not cells[1].contains(bot_c):
                problems.append("底部链接位置不在单元格 1")
        if any(l.get("kind") == fitz.LINK_GOTO for l in links):
            problems.append("指向未切割页的 GOTO 链接应被丢弃")

        # 表单控件
        widgets = {w.field_name: w for w in (p0.widgets() or [])}
        if set(widgets) != {"field_top", "field_bottom"}:
            problems.append(f"表单字段不符合预期：{sorted(widgets)}")
        else:
            if widgets["field_top"].field_value != "TOP":
                problems.append("field_top 值不是 TOP")
            if widgets["field_bottom"].field_value != "BOT":
                problems.append("field_bottom 值不是 BOT")
            for name, cell_idx in (("field_top", 0), ("field_bottom", 1)):
                w = widgets[name]
                r = fitz.Rect(w.rect)
                c = fitz.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
                if not cells[cell_idx].contains(c):
                    problems.append(f"{name} 位置不在单元格 {cell_idx}")

        # 第 2 页（源第 3 页）无注释
        if list(doc[1].annots()):
            problems.append("输出第 2 页不应有注释")

        # 书签：Chapter 1 → 1，Chapter 3 → 2，Chapter 2 丢弃
        toc = doc.get_toc(simple=True)
        titles = [(t[1], t[2]) for t in toc]
        if titles != [("Chapter 1", 1), ("Chapter 3", 2)]:
            problems.append(f"书签映射不符合预期：{titles}")
    finally:
        doc.close()
    return problems


def check_no_annot_copy(path: str):
    problems = []
    doc = fitz.open(path)
    try:
        for i in range(doc.page_count):
            page = doc[i]
            if list(page.annots()):
                problems.append(f"第{i + 1}页不应有注释")
            if page.get_links():
                problems.append(f"第{i + 1}页不应有链接")
            if list(page.widgets() or []):
                problems.append(f"第{i + 1}页不应有表单")
        if doc.get_toc():
            problems.append(f"关闭复制后不应有书签：{doc.get_toc()}")
    finally:
        doc.close()
    return problems


def make_span_pdf(path: str) -> None:
    """跨页条带样例：3 页 400x600，每页有顶部与底部标记。"""
    doc = fitz.open()
    for _ in range(3):
        doc.new_page(width=400, height=600)
    p1, p2, p3 = doc[0], doc[1], doc[2]
    p1.insert_text((40, 80), "P1-TOP", fontsize=18)
    p1.insert_text((40, 580), "P1-BAND", fontsize=18)
    p2.insert_text((40, 60), "P2-BAND", fontsize=18)
    p2.insert_text((40, 420), "P2-OTHER", fontsize=18)
    p3.insert_text((40, 80), "P3-TOP", fontsize=18)
    p3.insert_text((40, 580), "P3-BAND", fontsize=18)
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def make_span_layout(path: str, page: int, clip, name: str = "span") -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(
            '{\n  "paper": "A4", "rows": 1, "columns": 1, "margin": 20, "gap": 0,\n'
            '  "sources": ["out/test-samples/span.pdf"],\n'
            '  "fragments": [\n'
            f'    {{"source": 0, "page": {page}, "clip": {list(clip)}}}\n'
            "  ]\n}\n"
        )


def check_batch_same(dir_a: str, dir_b: str):
    problems = []
    for name in ("sample-cut.pdf", "extra-cut.pdf"):
        pa = os.path.join(dir_a, name)
        pb = os.path.join(dir_b, name)
        if not (os.path.isfile(pa) and os.path.isfile(pb)):
            return []
        da, db = fitz.open(pa), fitz.open(pb)
        try:
            if da.page_count != db.page_count:
                problems.append(f"{name} 页数不同：{da.page_count} vs {db.page_count}")
                continue
            for i in range(da.page_count):
                ta = "".join(da[i].get_text().split())
                tb = "".join(db[i].get_text().split())
                if ta != tb:
                    problems.append(f"{name} 第{i + 1}页文字不同")
                xa, xb = da[i].get_pixmap(), db[i].get_pixmap()
                if (xa.width, xa.height) != (xb.width, xb.height) or xa.samples != xb.samples:
                    problems.append(f"{name} 第{i + 1}页像素不同")
        finally:
            da.close()
            db.close()
    return problems


def check_span_output(path: str):
    problems = []
    doc = fitz.open(path)
    try:
        if doc.page_count != 1:
            return [f"跨页条带输出页数 {doc.page_count} != 1"]
        page = doc[0]
        text = "".join(page.get_text().split())
        for word in ("P1-BAND", "P2-BAND"):
            if word not in text:
                problems.append(f"输出缺少 {word}：{text[:80]}")
        for word in ("P1-TOP", "P2-OTHER", "P3-TOP"):
            if word in text:
                problems.append(f"输出不应包含 {word}")
        r1 = page.search_for("P1-BAND")
        r2 = page.search_for("P2-BAND")
        if r1 and r2:
            if not (r1[0].y1 <= r2[0].y0 + 0.5):
                problems.append(f"顺序不对：P1-BAND y={r1[0].y0:.1f}, P2-BAND y={r2[0].y0:.1f}")
            if abs(r1[0].x0 - r2[0].x0) > 1.5:
                problems.append(f"两段左边界不一致：{r1[0].x0:.1f} vs {r2[0].x0:.1f}")
            if abs(r1[0].width - r2[0].width) > 2.0:
                problems.append(f"两段宽度不一致：{r1[0].width:.1f} vs {r2[0].width:.1f}")
    finally:
        doc.close()
    return problems


def check_span_boundary(path: str):
    problems = []
    doc = fitz.open(path)
    try:
        text = "".join("".join(p.get_text().split()) for p in doc)
        if "P1-BAND" not in text:
            problems.append("页边界输出缺少 P1-BAND")
        for word in ("P1-TOP", "P2-BAND", "P2-OTHER"):
            if word in text:
                problems.append(f"页边界输出不应包含 {word}")
    finally:
        doc.close()
    return problems


def check_span_truncate(path: str):
    problems = []
    doc = fitz.open(path)
    try:
        text = "".join("".join(p.get_text().split()) for p in doc)
        if "P3-BAND" not in text:
            problems.append("截断输出缺少 P3-BAND")
        if "P3-TOP" in text:
            problems.append("截断输出不应包含 P3-TOP")
    finally:
        doc.close()
    return problems


class Case:
    def __init__(self, name, args, expect, pages=None, stderr_has=None, stdout_has=None,
                 verify_plan=None, out_file=None, text_required=None, check=None):
        self.name = name
        self.args = args
        self.expect = expect
        self.pages = pages
        self.stderr_has = stderr_has
        self.stdout_has = stdout_has
        self.verify_plan = verify_plan
        self.out_file = out_file
        self.text_required = text_required
        self.check = check


def cases() -> list[Case]:
    o = lambda name, ext="pdf": os.path.join("out", f"{name}.{ext}")  # noqa: E731
    p = lambda name: os.path.join("out", f"{name}.plan.json")  # noqa: E731
    return [
        Case(
            "cut-2x2-layout-2x2",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "--cut", "2x2", "--layout", "2x2",
             "--paper", "A4", "--margin", "24", "--gap", "8", "-o", o("smoke-2x2"),
             "--dump-plan", p("smoke-2x2"), "--preview", o("smoke-2x2-p1", "png")],
            expect=0, pages=2, verify_plan=p("smoke-2x2"), out_file=o("smoke-2x2"),
        ),
        Case(
            "cut-multi-3x2",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "out/test-samples/extra.pdf", "--cut", "2x2",
             "--layout", "3x2", "--paper", "A4", "--margin", "10mm", "--gap", "5mm",
             "-o", o("smoke-multi"), "--dump-plan", p("smoke-multi")],
            expect=0, pages=2, verify_plan=p("smoke-multi"), out_file=o("smoke-multi"),
        ),
        Case(
            "cut-rotated-normalized",
            ["-m", "pdfmosaic", "cut", "out/test-samples/rotated.pdf", "--cut", "1x2", "--layout", "1x2",
             "-o", o("smoke-rot"), "--dump-plan", p("smoke-rot")],
            expect=0, pages=2, verify_plan=p("smoke-rot"),
            stdout_has="归一化", out_file=o("smoke-rot"),
        ),
        Case(
            "cut-rotated-corners-1x1",
            ["-m", "pdfmosaic", "cut", "out/test-samples/rotated-corners.pdf", "--cut", "1x1",
             "--layout", "1x1", "-o", o("smoke-rot-corners"), "--dump-plan",
             p("smoke-rot-corners")],
            expect=0, pages=4, verify_plan=p("smoke-rot-corners"),
            text_required=["TOPLEFT", "TOPRIGHT", "BOTLEFT", "BOTRIGHT"],
            out_file=o("smoke-rot-corners"),
        ),
        Case(
            "cut-rotated-skip",
            ["-m", "pdfmosaic", "cut", "out/test-samples/rotated.pdf", "--cut", "1x2", "--layout", "1x2",
             "--skip-rotated", "-o", o("smoke-rot-skip"), "--dump-plan", p("smoke-rot-skip")],
            expect=0, pages=1, verify_plan=p("smoke-rot-skip"),
            stderr_has="已跳过", out_file=o("smoke-rot-skip"),
        ),
        Case(
            "cut-json-demo",
            ["-m", "pdfmosaic", "cut", "--json", "samples/layout-demo.json", "-o", o("smoke-json"),
             "--dump-plan", p("smoke-json")],
            expect=0, pages=1, verify_plan=p("smoke-json"), out_file=o("smoke-json"),
        ),
        Case(
            "cut-1x1",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "--cut", "1x1", "--layout", "1x1",
             "-o", o("smoke-1x1")],
            expect=0, pages=2, out_file=o("smoke-1x1"),
        ),
        Case(
            "dry-run",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "--cut", "2x2", "--dry-run",
             "-o", o("smoke-dryrun")],
            expect=0, stdout_has="--dry-run：未写出 PDF", out_file=None,
        ),
        Case(
            "error-missing-cut",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "-o", o("smoke-bad1")],
            expect=2, stderr_has="--cut",
        ),
        Case(
            "error-unknown-paper",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "--cut", "2x2", "--paper", "A9",
             "-o", o("smoke-bad2")],
            expect=2, stderr_has="未知纸张",
        ),
        Case(
            "error-margin-too-big",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "--cut", "2x2", "--margin", "400",
             "-o", o("smoke-bad3")],
            expect=2, stderr_has="边距过大",
        ),
        Case(
            "error-grid-too-dense",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "--cut", "2x2", "--layout", "1x10",
             "--paper", "A5", "--margin", "20", "--gap", "45", "-o", o("smoke-bad4")],
            expect=2, stderr_has="单元格太小",
        ),
        Case(
            "error-zero-rows",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "--cut", "0x2", "-o", o("smoke-bad5")],
            expect=2, stderr_has="必须 >= 1",
        ),
        Case(
            "error-missing-file",
            ["-m", "pdfmosaic", "cut", "out/test-samples/nope.pdf", "--cut", "2x2", "-o", o("smoke-bad6")],
            expect=1, stderr_has="文件不存在",
        ),
        Case(
            "error-locked-pdf",
            ["-m", "pdfmosaic", "cut", "out/test-samples/locked.pdf", "--cut", "2x2", "-o", o("smoke-bad7")],
            expect=1, stderr_has="需要密码",
        ),
        Case(
            "error-corrupt-pdf",
            ["-m", "pdfmosaic", "cut", "out/test-samples/corrupt.pdf", "--cut", "2x2",
             "-o", o("smoke-bad10")],
            expect=1, stderr_has="无法打开 PDF",
        ),
        Case(
            "error-zero-page-pdf",
            ["-m", "pdfmosaic", "info", "out/test-samples/zero.pdf"],
            expect=1, stderr_has="没有任何页面",
        ),
        Case(
            "error-bad-json",
            ["-m", "pdfmosaic", "cut", "--json", "out/bad.json", "-o", o("smoke-bad8")],
            expect=2, stderr_has="JSON 解析失败",
        ),
        Case(
            "json-clip-clamped",
            ["-m", "pdfmosaic", "cut", "--json", "out/overflow.json", "-o", o("smoke-clamp")],
            expect=0, stderr_has="已夹到", out_file=o("smoke-clamp"),
        ),
        Case(
            "error-preview-page-range",
            ["-m", "pdfmosaic", "preview", "out/test-samples/sample.pdf", "-o", o("smoke-bad9", "png"),
             "--pages", "9"],
            expect=2, stderr_has="--pages",
        ),
        Case(
            "help",
            ["-m", "pdfmosaic", "cut", "--help"],
            expect=0, stdout_has="--cut",
        ),
        Case(
            "batch-3files",
            ["-m", "pdfmosaic", "batch", "out/test-samples/sample.pdf", "out/test-samples/extra.pdf",
             "out/test-samples/rotated.pdf", "--template", "a4-2x2",
             "-o", "out/smoke-batch"],
            expect=0, stdout_has="成功 3",
            out_file="out/smoke-batch/sample-cut.pdf", pages=2,
        ),
        Case(
            "batch-merge",
            ["-m", "pdfmosaic", "batch", "out/test-samples/sample.pdf", "out/test-samples/extra.pdf",
             "--template", "a4-2x2", "--merge", "-o", "out/smoke-batch-merge"],
            expect=0, stdout_has="合并输出",
            out_file="out/smoke-batch-merge/merged-cut.pdf", pages=3,
        ),
        Case(
            "batch-jobs-1",
            ["-m", "pdfmosaic", "batch", "out/test-samples/sample.pdf",
             "out/test-samples/extra.pdf", "--template", "a4-2x2", "--jobs", "1",
             "-o", "out/smoke-batch-j1"],
            expect=0, pages=2,
            out_file="out/smoke-batch-j1/sample-cut.pdf",
        ),
        Case(
            "batch-jobs-4",
            ["-m", "pdfmosaic", "batch", "out/test-samples/sample.pdf",
             "out/test-samples/extra.pdf", "--template", "a4-2x2", "--jobs", "4",
             "-o", "out/smoke-batch-j4"],
            expect=0, pages=2,
            out_file="out/smoke-batch-j4/sample-cut.pdf",
            check=lambda: check_batch_same("out/smoke-batch-j1", "out/smoke-batch-j4"),
        ),
        Case(
            "batch-partial-failure",
            ["-m", "pdfmosaic", "batch", "out/test-samples/sample.pdf", "out/test-samples/locked.pdf",
             "out/does-not-exist.pdf", "--template", "a4-2x2", "--jobs", "4",
             "-o", "out/smoke-batch-partial"],
            expect=0, stdout_has="失败 2",
            out_file="out/smoke-batch-partial/sample-cut.pdf", pages=2,
        ),
        Case(
            "cut-template",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "--template", "a4-2x2",
             "-o", "out/smoke-cut-tpl.pdf"],
            expect=0, out_file="out/smoke-cut-tpl.pdf", pages=2,
        ),
        Case(
            "cut-template-override",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "--template", "a4-3x3",
             "--cut", "2x2", "--layout", "3x3", "-o", "out/smoke-cut-tpl2.pdf"],
            expect=0, out_file="out/smoke-cut-tpl2.pdf", pages=1,
        ),
        Case(
            "copy-annotations",
            ["-m", "pdfmosaic", "cut", "--json", "out/annot-layout.json",
             "-o", o("smoke-annots"), "--dump-plan", p("smoke-annots")],
            expect=0, pages=2, out_file=o("smoke-annots"),
            verify_plan=p("smoke-annots"), stderr_has="书签",
            check=lambda: check_annot_copy(o("smoke-annots")),
        ),
        Case(
            "no-annotations",
            ["-m", "pdfmosaic", "cut", "--json", "out/annot-layout.json",
             "--no-annotations", "-o", o("smoke-noannots")],
            expect=0, pages=2, out_file=o("smoke-noannots"),
            check=lambda: check_no_annot_copy(o("smoke-noannots")),
        ),
        Case(
            "cross-page-json",
            ["-m", "pdfmosaic", "cut", "--json", "out/span-layout.json",
             "-o", o("smoke-span"), "--dump-plan", p("smoke-span")],
            expect=0, pages=1, out_file=o("smoke-span"),
            verify_plan=p("smoke-span"), check=lambda: check_span_output(o("smoke-span")),
        ),
        Case(
            "cross-page-boundary",
            ["-m", "pdfmosaic", "cut", "--json", "out/span-boundary.json",
             "-o", o("smoke-span-edge")],
            expect=0, pages=1, out_file=o("smoke-span-edge"),
            check=lambda: check_span_boundary(o("smoke-span-edge")),
        ),
        Case(
            "cross-page-truncate",
            ["-m", "pdfmosaic", "cut", "--json", "out/span-truncate.json",
             "-o", o("smoke-span-trunc")],
            expect=0, pages=1, out_file=o("smoke-span-trunc"),
            stderr_has="截断",
            check=lambda: check_span_truncate(o("smoke-span-trunc")),
        ),
        Case(
            "cross-page-span-option",
            ["-m", "pdfmosaic", "cut", "out/test-samples/span.pdf",
             "--span", "1:40,500,360,800", "--layout", "1x1",
             "-o", o("smoke-span-opt")],
            expect=0, pages=1, out_file=o("smoke-span-opt"),
            check=lambda: check_span_output(o("smoke-span-opt")),
        ),
        Case(
            "error-template-missing",
            ["-m", "pdfmosaic", "cut", "out/test-samples/sample.pdf", "--template", "no-such-template",
             "-o", "out/smoke-badtpl.pdf"],
            expect=2, stderr_has="找不到模板",
        ),
    ]


def main() -> int:
    only = None
    if "-k" in sys.argv:
        only = sys.argv[sys.argv.index("-k") + 1]

    os.makedirs(OUT, exist_ok=True)
    for stale in (
        "out/smoke-batch", "out/smoke-batch-merge", "out/smoke-batch-partial",
        "out/smoke-batch-j1", "out/smoke-batch-j4",
    ):
        shutil.rmtree(os.path.join(ROOT, stale), ignore_errors=True)
    subprocess.run(
        [sys.executable, "tests/make_sample.py", "--out", "out/test-samples"],
        cwd=ROOT,
        check=True,
        env=ENV,
    )
    make_locked_pdf(os.path.join(TEST_SAMPLES, "locked.pdf"))
    make_corrupt_pdf(os.path.join(TEST_SAMPLES, "corrupt.pdf"))
    make_zero_page_pdf(os.path.join(TEST_SAMPLES, "zero.pdf"))
    make_bad_json(os.path.join(OUT, "bad.json"))
    make_overflow_json(os.path.join(OUT, "overflow.json"))
    make_annotated_pdf(os.path.join(TEST_SAMPLES, "annots.pdf"))
    make_annot_layout(os.path.join(OUT, "annot-layout.json"))
    make_span_pdf(os.path.join(TEST_SAMPLES, "span.pdf"))
    make_span_layout(os.path.join(OUT, "span-layout.json"), 1, [40, 500, 360, 800])
    make_span_layout(os.path.join(OUT, "span-boundary.json"), 1, [40, 500, 360, 600])
    make_span_layout(os.path.join(OUT, "span-truncate.json"), 3, [40, 500, 360, 900])

    failures = 0
    total = 0
    for case in cases():
        if only and only not in case.name:
            continue
        total += 1
        proc = run(case.args)
        problems: list[str] = []
        if proc.returncode != case.expect:
            problems.append(f"退出码 {proc.returncode}，期望 {case.expect}")
        if case.stderr_has and case.stderr_has not in (proc.stderr + proc.stdout):
            problems.append(f"输出中没有 {case.stderr_has!r}")
        if case.stdout_has and case.stdout_has not in proc.stdout:
            problems.append(f"stdout 中没有 {case.stdout_has!r}")
        if case.pages is not None and case.out_file and os.path.isfile(case.out_file):
            actual = page_count(case.out_file)
            if actual != case.pages:
                problems.append(f"页数 {actual}，期望 {case.pages}")
        if case.out_file and case.expect == 0 and not os.path.isfile(case.out_file):
            problems.append(f"输出文件不存在：{case.out_file}")
        if case.text_required and case.out_file and os.path.isfile(case.out_file):
            doc = fitz.open(case.out_file)
            try:
                all_text = "".join(
                    "".join(doc[i].get_text("text").split()) for i in range(doc.page_count)
                )
            finally:
                doc.close()
            missing = [t for t in case.text_required if t not in all_text]
            if missing:
                problems.append(f"输出缺少文字：{missing}")
        if case.check is not None:
            problems.extend(case.check())
        if case.verify_plan:
            v = run(["tests/verify.py", "--output", case.out_file, "--plan", case.verify_plan])
            if v.returncode != 0:
                problems.append("verify.py 未通过：" + v.stdout.strip().splitlines()[-1])

        status = "PASS" if not problems else "FAIL"
        print(f"[{status}] {case.name}")
        if problems:
            failures += 1
            for msg in problems:
                print(f"        - {msg}")
            tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
            for line in tail:
                print(f"        | {line}")

    print(f"\n{total - failures}/{total} 个用例通过")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
