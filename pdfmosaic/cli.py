"""命令行入口：cut / preview / info。"""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .batch import run_batch
from .engine import (
    PdfMosaicError,
    Reporter,
    close_sources,
    compose,
    document_stats,
    open_source,
    render_preview,
    save_document,
)
from .geometry import ParameterError, parse_grid
from .planning import (
    SourceInfo,
    load_json_layout,
    paginate,
    plan_from_cut,
    plan_from_json,
    plan_to_dict,
    spec_from_span,
)
from .model import Plan
from .templates import list_templates, load_template

EXAMPLES = """示例:
  # 把 sample.pdf 每页切成 2x2，再按 2x2 排到 A4 上
  python -m pdfmosaic cut sample.pdf --cut 2x2 --layout 2x2 --paper A4 -o out.pdf

  # 多文件，按命令行顺序拼接；边距/间距用 mm
  python -m pdfmosaic cut a.pdf b.pdf --cut 1x2 --layout 3x2 --paper A3 \\
      --margin 10mm --gap 5mm -o out.pdf

  # 用 JSON 自定义裁剪矩形
  python -m pdfmosaic cut --json layout.json -o out.pdf

  # 只看规划，不写文件
  python -m pdfmosaic cut sample.pdf --cut 2x2 --dry-run

  # 渲染预览图 / 查看 PDF 信息
  python -m pdfmosaic preview out.pdf -o preview.png --dpi 110
  python -m pdfmosaic info out.pdf
"""


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-q", "--quiet", action="store_true", help="只输出错误")
    parser.add_argument("-v", "--verbose", action="store_true", help="输出规划细节")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdfmosaic",
        description="PDF 块级切割重组：把页面切成矩形块，按网格重排到新纸张，保持矢量/文字。",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"pdfmosaic {__version__}")
    sub = parser.add_subparsers(
        dest="command", required=True, metavar="{cut,preview,info,gui}"
    )

    cut = sub.add_parser(
        "cut",
        help="切割并重排，导出新 PDF",
        description="切割源 PDF 并按网格排到新纸张上导出。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EXAMPLES,
    )
    cut.add_argument("inputs", nargs="*", help="输入 PDF（按顺序处理）")
    cut.add_argument(
        "-o",
        "--output",
        default=None,
        help="输出 PDF 路径（--dry-run 时可省略）",
    )
    cut.add_argument(
        "--cut",
        metavar="RxC",
        help="把每个源页均分成 R 行 x C 列，例如 2x2、1x3（--template 时默认取模板 cut）",
    )
    cut.add_argument(
        "--template",
        metavar="NAME|PATH",
        help="版式模板名（内置 templates/）或 JSON 路径；命令行参数优先于模板",
    )
    cut.add_argument(
        "--layout",
        metavar="RxC",
        default=None,
        help="每张输出纸的网格，例如 2x2（默认 2x2）",
    )
    cut.add_argument("--paper", default=None, help="纸张：A4/A3/A5/B4/B5/Letter/Legal，或 WxH(pt)")
    cut.add_argument("--margin", default=None, help="页边距，如 24、10mm、1cm、0.4in（默认 24pt）")
    cut.add_argument("--gap", default=None, help="单元格间距，如 8、4mm（默认 8pt）")
    cut.add_argument(
        "--scale",
        choices=("fit", "stretch"),
        default="fit",
        help="默认缩放方式：fit=等比居中（默认），stretch=拉伸填满",
    )
    cut.add_argument("--json", metavar="PATH", help="JSON 布局文件（见 README）")
    cut.add_argument(
        "--span",
        metavar="PAGE:X0,Y0,X1,Y1",
        help=(
            "只输出一个跨页条带：起始页码（1-based）与连续裁剪矩形（pt）；"
            "y 超过页高时接下一页顶部继续，超出文档末尾截断并警告"
        ),
    )
    rotation = cut.add_mutually_exclusive_group()
    rotation.add_argument(
        "--skip-rotated",
        action="store_true",
        help="跳过 rotation!=0 的页（默认是归一化后正常处理）",
    )
    rotation.add_argument(
        "--no-normalize-rotation",
        action="store_true",
        help="不归一化旋转页（排查用，结果可能错位）",
    )
    cut.add_argument("--dry-run", action="store_true", help="只打印规划，不写文件")
    cut.add_argument(
        "--no-annotations",
        action="store_true",
        help="不复制注释/链接/表单控件/书签（默认复制落在片段内的对象）",
    )
    cut.add_argument("--dump-plan", metavar="PATH", help="把规划结果写成 JSON 便于复查")
    cut.add_argument("--preview", metavar="PNG", help="导出后把第 1 页渲染为 PNG")
    cut.add_argument("--dpi", type=int, default=96, help="预览 DPI（默认 96）")
    _add_common(cut)
    cut.set_defaults(func=cmd_cut)

    prev = sub.add_parser("preview", help="把 PDF 页面渲染成 PNG")
    prev.add_argument("input", help="PDF 路径")
    prev.add_argument("-o", "--output", required=True, help="输出 PNG 路径")
    prev.add_argument("--pages", default="1", help="页码，如 1、1,3、2-4、all（默认 1）")
    prev.add_argument("--dpi", type=int, default=96, help="渲染 DPI（默认 96）")
    _add_common(prev)
    prev.set_defaults(func=cmd_preview)

    info = sub.add_parser("info", help="查看 PDF 页数/尺寸/文字量")
    info.add_argument("input", help="PDF 路径")
    _add_common(info)
    info.set_defaults(func=cmd_info)

    gui = sub.add_parser(
        "gui",
        help="启动图形界面（V1.8：模板 + 批量 + 输出页管理）",
        description="打开图形界面。可附带 PDF 或工程文件路径，启动后直接加载。",
    )
    gui.add_argument("inputs", nargs="*", help="可选：启动时打开的 PDF 或 .pdfmosaic/.pdfcut 工程")
    gui.set_defaults(func=cmd_gui)

    batch = sub.add_parser(
        "batch",
        help="批量切割并排版（每个文件输出 <原名>-cut.pdf）",
        description="对多个 PDF 逐页切割并按版式排版；单个文件失败不中断。",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    batch.add_argument("inputs", nargs="+", help="输入 PDF（可多个）")
    batch.add_argument("-o", "--output-dir", required=True, help="输出目录")
    batch.add_argument("--template", metavar="NAME|PATH", help="版式模板名或路径")
    batch.add_argument("--cut", metavar="RxC", help="切割网格，默认取模板 cut")
    batch.add_argument("--layout", metavar="RxC", help="输出网格，默认取模板 rows×cols")
    batch.add_argument("--paper", default=None, help="覆盖模板纸张")
    batch.add_argument("--margin", default=None, help="覆盖模板边距")
    batch.add_argument("--gap", default=None, help="覆盖模板间距")
    batch.add_argument("--merge", action="store_true", help="合并为一个 PDF（merged-cut.pdf）")
    batch.add_argument(
        "--jobs",
        type=int,
        default=None,
        metavar="N",
        help="并行处理的文件数（默认 min(文件数, CPU 数)；--jobs 1 串行）",
    )
    batch.add_argument(
        "--no-annotations",
        action="store_true",
        help="不复制注释/链接/表单控件/书签（默认复制）",
    )
    _add_common(batch)
    batch.set_defaults(func=cmd_batch)

    return parser


# --------------------------------------------------------------------------
# cut
# --------------------------------------------------------------------------


def _parse_page_list(text: str, page_count: int) -> list[int]:
    text = text.strip().lower()
    if text == "all":
        return list(range(1, page_count + 1))
    pages: list[int] = []
    for part in text.replace("，", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            if not a.isdigit() or not b.isdigit():
                raise ParameterError(f"--pages 格式不正确：{text!r}")
            start, end = int(a), int(b)
            if start > end:
                start, end = end, start
            pages.extend(range(start, end + 1))
        else:
            if not part.isdigit():
                raise ParameterError(f"--pages 格式不正确：{text!r}")
            pages.append(int(part))
    pages = sorted({p for p in pages if 1 <= p <= page_count})
    if not pages:
        raise ParameterError(f"--pages 没有落在 1..{page_count} 范围内：{text!r}")
    return pages


def _collect_source_paths(args: argparse.Namespace, data: dict | None) -> list[str]:
    """命令行输入 + JSON sources + fragments 里出现的路径，按顺序去重。"""
    ordered: list[str] = []
    seen: set[str] = set()

    def add(path: str) -> None:
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen:
            seen.add(key)
            ordered.append(path)

    for path in args.inputs:
        add(path)
    if data:
        raw_sources = data.get("sources") or []
        if not isinstance(raw_sources, list):
            raise ParameterError("JSON 的 sources 必须是路径数组")
        for item in raw_sources:
            if not isinstance(item, str):
                raise ParameterError(f"JSON sources 里必须是字符串路径：{item!r}")
            add(item)
        for frag in data.get("fragments") or []:
            if isinstance(frag, dict) and isinstance(frag.get("source"), str):
                add(frag["source"])
    return ordered


def _build_registry(paths: list[str]) -> dict[str, int]:
    registry: dict[str, int] = {}
    for idx, path in enumerate(paths):
        registry[path] = idx
        registry[os.path.normcase(os.path.abspath(path))] = idx
        registry[path.replace("\\", "/")] = idx
    return registry


def _parse_span_arg(text: str):
    """解析 --span PAGE:X0,Y0,X1,Y1 → (pno_1based, [x0, y0, x1, y1])。"""
    if ":" not in text:
        raise ParameterError(f"--span 格式应为 PAGE:X0,Y0,X1,Y1：{text!r}")
    page_text, coords = text.split(":", 1)
    page_text = page_text.strip()
    if not page_text.isdigit() or int(page_text) < 1:
        raise ParameterError(f"--span 的页码必须是正整数：{text!r}")
    parts = [p.strip() for p in coords.replace("，", ",").split(",")]
    if len(parts) != 4:
        raise ParameterError(f"--span 需要 4 个坐标 X0,Y0,X1,Y1：{text!r}")
    try:
        values = [float(p) for p in parts]
    except ValueError as exc:
        raise ParameterError(f"--span 坐标必须是数字：{text!r}") from exc
    return int(page_text), values


def cmd_cut(args: argparse.Namespace) -> int:
    rep = Reporter(quiet=args.quiet, verbose=args.verbose)
    data = load_json_layout(args.json) if args.json else None
    paths = _collect_source_paths(args, data)
    if not paths:
        raise ParameterError(
            "没有输入文件：请给出 PDF 路径，或改用 --json 指定布局文件"
        )

    template = load_template(args.template) if args.template else None

    span_spec = None
    if getattr(args, "span", None):
        if args.json:
            raise ParameterError("--span 不能与 --json 同时使用（JSON 布局可直接写连续 clip）")
        if len(paths) != 1:
            raise ParameterError("--span 只支持单个输入 PDF")
        span_spec = _parse_span_arg(args.span)

    if args.json is None and not args.cut and template is None and span_spec is None:
        raise ParameterError(
            "缺少 --cut（例如 --cut 2x2），或改用 --template / --json / --span 提供参数"
        )
    if args.output is None and not args.dry_run:
        raise ParameterError("缺少 -o/--output（输出 PDF 路径；--dry-run 时可省略）")
    if args.json is not None and args.cut and data.get("fragments"):
        rep.warn("--json 已包含 fragments，命令行的 --cut 被忽略")

    cut_rows = cut_cols = 0
    layout_rows = layout_cols = 0
    if args.json is None:
        if span_spec is None:
            if args.cut:
                cut_rows, cut_cols = parse_grid(args.cut, "--cut")
            else:
                cut_rows, cut_cols = template.cut  # type: ignore[union-attr]
        if args.layout:
            layout_rows, layout_cols = parse_grid(args.layout, "--layout")
        elif template is not None:
            layout_rows, layout_cols = template.rows, template.cols
        else:
            layout_rows, layout_cols = 2, 2

    rotation = "skip" if args.skip_rotated else ("raw" if args.no_normalize_rotation else "normalize")

    sources = []
    try:
        for path in paths:
            src = open_source(path, rotation=rotation, reporter=rep)
            sources.append(src)
            rep.info(
                f"打开 {path}：{src.doc.page_count} 页，"
                f"可用 {src.usable_count} 页，跳过 {len(src.unusable)} 页"
            )

        infos: list[SourceInfo] = [s.info() for s in sources]

        if span_spec is not None:
            grid = _grid_from_args(args, layout_rows, layout_cols, template)
            span_page, span_clip = span_spec
            spec = spec_from_span(
                infos[0],
                span_page - 1,
                span_clip,
                "--span",
                source_path=paths[0],
                doc_index=0,
                scale=args.scale,
                warn=rep.warn,
            )
            plan = Plan(
                grid=grid,
                pages=paginate([spec], grid),
                source_paths=[s.path for s in sources],
            )
        elif args.json is not None:
            plan = plan_from_json(
                data,
                infos,
                _build_registry(paths),
                cli_paper=args.paper,
                cli_margin=args.margin,
                cli_gap=args.gap,
                cli_layout=args.layout,
                cli_cut=args.cut,
                default_scale=args.scale,
                warn=rep.warn,
            )
        else:
            grid = _grid_from_args(args, layout_rows, layout_cols, template)
            plan = plan_from_cut(
                infos, grid, cut_rows, cut_cols, args.scale, warn=rep.warn
            )

        _report_plan(plan, sources, rep, args)
        if args.dump_plan:
            _dump_plan(plan, args.dump_plan)
            rep.note(f"规划已写入：{os.path.abspath(args.dump_plan)}")
        if args.dry_run:
            rep.note("--dry-run：未写出 PDF")
            return 0

        out_doc = compose(
            plan,
            sources,
            copy_annotations=not getattr(args, "no_annotations", False),
            on_warn=rep.warn,
        )
        try:
            save_document(out_doc, args.output)
            out_pages = out_doc.page_count
        finally:
            out_doc.close()

        stats = document_stats(args.output)
        _report_output(args, stats, plan, out_pages, rep)

        if args.preview:
            pngs = render_preview(args.output, args.preview, [1], args.dpi)
            for png in pngs:
                rep.note(f"预览图：{os.path.abspath(png)}")

        if stats["page_count"] != plan.page_count:
            rep.warn(
                f"输出页数 {stats['page_count']} 与规划页数 {plan.page_count} 不一致"
            )
        total_text = sum(p["text_len"] for p in stats["pages"])
        if total_text == 0 and plan.fragment_count:
            rep.warn("输出不含可提取文字：源 PDF 可能是扫描件（纯图片），这不代表栅格化")
        return 0
    finally:
        close_sources(sources)


def _grid_from_args(args: argparse.Namespace, rows: int, cols: int, template=None):
    from .geometry import Grid, parse_dimension, resolve_paper

    paper = args.paper or (template.paper if template is not None else "A4")
    margin = (
        args.margin
        if args.margin is not None
        else (template.margin if template is not None else 24)
    )
    gap = (
        args.gap
        if args.gap is not None
        else (template.gap if template is not None else 8)
    )
    name, w, h = resolve_paper(paper)
    grid = Grid(
        paper_name=name,
        paper_w=w,
        paper_h=h,
        margin=parse_dimension(margin, "--margin"),
        gap=parse_dimension(gap, "--gap"),
        rows=rows,
        cols=cols,
    )
    grid.validate()
    return grid


def cmd_batch(args: argparse.Namespace) -> int:
    """批量切割：逐文件输出 <原名>-cut.pdf，或 --merge 输出一个合并文件。"""
    rep = Reporter(quiet=args.quiet, verbose=args.verbose)
    template = load_template(args.template) if args.template else None

    if args.cut:
        cut_rows, cut_cols = parse_grid(args.cut, "--cut")
    elif template is not None:
        cut_rows, cut_cols = template.cut
    else:
        raise ParameterError(
            "batch 需要 --cut 或 --template（例如 --template a4-2x2）"
        )

    if args.layout:
        layout_rows, layout_cols = parse_grid(args.layout, "--layout")
    elif template is not None:
        layout_rows, layout_cols = template.rows, template.cols
    else:
        layout_rows, layout_cols = cut_rows, cut_cols

    grid = _grid_from_args(args, layout_rows, layout_cols, template)

    jobs = args.jobs
    if jobs is None:
        jobs = min(len(args.inputs), os.cpu_count() or 1)
    if jobs < 1:
        raise ParameterError(f"--jobs 必须 >= 1：{jobs}")

    result = run_batch(
        list(args.inputs),
        args.output_dir,
        grid,
        cut_rows,
        cut_cols,
        merge=args.merge,
        copy_annotations=not getattr(args, "no_annotations", False),
        jobs=jobs,
    )

    rep.note(
        f"批量：{result.summary()}；切割 {cut_rows}x{cut_cols}，布局 {grid.describe()}"
    )
    for item in result.items:
        if item.ok:
            rep.note(
                f"  [OK]   {item.input_path} → {os.path.abspath(item.output_path)}"
                f"（{item.pages} 页，{item.fragments} 片段）"
            )
        else:
            rep.note(f"  [FAIL] {item.input_path}：{item.error}")
    if result.merged_path:
        rep.note(
            f"合并输出：{os.path.abspath(result.merged_path)}"
            f"（{result.merged_pages} 页）"
        )
    return 0 if result.succeeded else 1


def _report_plan(plan: Plan, sources, rep: Reporter, args: argparse.Namespace) -> None:
    pages_in = sum(s.doc.page_count for s in sources)
    skipped = sum(len(s.unusable) for s in sources)
    rep.note(
        f"输入：{len(sources)} 个文件，共 {pages_in} 页"
        + (f"（跳过 {skipped} 页）" if skipped else "")
    )
    rep.note(f"布局：{plan.grid.describe()}")
    rep.note(f"规划：{plan.summary()}")
    if args.verbose:
        for page_no, frags in enumerate(plan.pages):
            rep.note(f"  输出第 {page_no + 1} 页：{len(frags)} 个片段")
            for frag in frags:
                rep.note(
                    f"    单元格({frag.row},{frag.col}) ← {frag.spec.label()}"
                    f"  scale={frag.spec.scale} rotate={frag.spec.rotate}"
                )


def _dump_plan(plan: Plan, path: str) -> None:
    import json

    out_dir = os.path.dirname(os.path.abspath(path))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan_to_dict(plan), fh, ensure_ascii=False, indent=2)


def _report_output(args, stats: dict, plan: Plan, out_pages: int, rep: Reporter) -> None:
    rep.note(f"输出：{os.path.abspath(args.output)}（{stats['size_bytes']} 字节，{out_pages} 页）")
    for page in stats["pages"]:
        rep.note(
            f"  第{page['page']}页 {page['width']:.2f}x{page['height']:.2f}pt "
            f"文字 {page['text_len']} 字符 / 图片 {page['images']} / 矢量 {page['drawings']}"
        )
    rep.note(
        f"合计：{plan.fragment_count} 个片段 → {out_pages} 页"
        f"（每页 {plan.grid.cells_per_page} 格，期望 {plan.page_count} 页）"
    )


# --------------------------------------------------------------------------
# preview / info
# --------------------------------------------------------------------------


def cmd_preview(args: argparse.Namespace) -> int:
    rep = Reporter(quiet=args.quiet, verbose=args.verbose)
    if args.dpi <= 0 or args.dpi > 1200:
        raise ParameterError(f"--dpi 需在 1..1200 之间：{args.dpi}")
    stats = document_stats(args.input)
    pages = _parse_page_list(args.pages, stats["page_count"])
    pngs = render_preview(args.input, args.output, pages, args.dpi)
    for png in pngs:
        rep.note(f"已写出：{os.path.abspath(png)}")
    return 0


def cmd_info(args: argparse.Namespace) -> int:
    stats = document_stats(args.input)
    print(f"文件：{os.path.abspath(args.input)}（{stats['size_bytes']} 字节）")
    print(f"页数：{stats['page_count']}")
    for page in stats["pages"]:
        head = page["text_head"]
        print(
            f"  第{page['page']}页 {page['width']:.2f}x{page['height']:.2f}pt "
            f"rotation={page['rotation']} 文字 {page['text_len']} 字符 "
            f"图片 {page['images']} 矢量 {page['drawings']}"
            + (f" | {head}" if head else "")
        )
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    """启动图形界面；PySide6 延迟导入，保证单纯 CLI 使用不依赖 Qt。"""
    try:
        from .gui.app import run
    except ImportError as exc:
        print(
            f"启动 GUI 失败：PySide6 / Qt 不可用（{exc}）\n"
            '请先安装：python -m pip install "PySide6>=6.6"',
            file=sys.stderr,
        )
        return 1
    return run(args.inputs)


def _stdout_handle_ok() -> bool:
    """stdout 句柄是否可用；重定向到文件/管道时同样返回 True。"""
    if sys.stdout is None:
        return False
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        return bool(handle) and handle != ctypes.c_void_p(-1).value
    except Exception:  # noqa: BLE001
        return True


def _ensure_console() -> None:
    """windowed 打包（无控制台）时，非 GUI 子命令补齐输出。

    - 重定向/管道、cmd /c、已附加控制台：stdout 句柄有效，保持不动；
    - PowerShell 直调 windowed exe：句柄可能为空或无效，尝试 AttachConsole
      附加父进程控制台，成功后再重开 CONOUT$。
    """
    if os.name != "nt":
        return
    if _stdout_handle_ok():
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        if not kernel32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS
            return
        handle = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
        sys.stdout = handle
        sys.stderr = handle
    except Exception:  # noqa: BLE001 - 无控制台时静默降级
        pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # 无参数（双击 exe）→ 直接启动 GUI
    if not argv:
        argv = ["gui"]
    # windowed 打包下 stdout 为 None；非 GUI 子命令尝试附加父进程控制台
    if argv and argv[0] != "gui":
        _ensure_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ParameterError as exc:
        print(f"参数错误：{exc}", file=sys.stderr)
        print("用 python -m pdfmosaic cut --help 查看用法", file=sys.stderr)
        return 2
    except PdfMosaicError as exc:
        print(f"处理失败：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已中断", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
