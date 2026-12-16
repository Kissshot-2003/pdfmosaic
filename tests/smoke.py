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


class Case:
    def __init__(self, name, args, expect, pages=None, stderr_has=None, stdout_has=None,
                 verify_plan=None, out_file=None, text_required=None):
        self.name = name
        self.args = args
        self.expect = expect
        self.pages = pages
        self.stderr_has = stderr_has
        self.stdout_has = stdout_has
        self.verify_plan = verify_plan
        self.out_file = out_file
        self.text_required = text_required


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
            "batch-partial-failure",
            ["-m", "pdfmosaic", "batch", "out/test-samples/sample.pdf", "out/test-samples/locked.pdf",
             "out/does-not-exist.pdf", "--template", "a4-2x2",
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
    for stale in ("out/smoke-batch", "out/smoke-batch-merge", "out/smoke-batch-partial"):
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
