"""规划：把「切割参数」或「JSON 布局文件」变成 Plan。"""

from __future__ import annotations

import json
import math
import os
from typing import Any, Sequence

from .geometry import (
    Grid,
    ParameterError,
    display_to_pdf_rect,
    grid_clips,
    parse_dimension,
    parse_grid,
    resolve_paper,
)
from .model import VALID_ROTATIONS, VALID_SCALES, Fragment, FragmentSpec, Plan


class SourceInfo:
    """规划阶段需要知道的源文档信息（避免规划模块依赖引擎）。"""

    __slots__ = ("path", "display_sizes", "rotations", "unusable")

    def __init__(
        self,
        path: str,
        display_sizes: list[tuple[float, float]],
        rotations: list[int],
        unusable: dict[int, str] | None = None,
    ) -> None:
        self.path = path
        self.display_sizes = display_sizes
        self.rotations = rotations
        self.unusable = unusable or {}

    @property
    def page_count(self) -> int:
        return len(self.display_sizes)


def paginate(specs: Sequence[FragmentSpec], grid: Grid) -> list[list[Fragment]]:
    """把片段按顺序填进输出页，支持显式 cell 与 new_page。"""
    pages: list[list[Fragment]] = []
    cur: list[Fragment] = []
    occupied: set[tuple[int, int]] = set()

    def flush() -> None:
        nonlocal cur, occupied
        if cur:
            pages.append(cur)
            cur = []
            occupied = set()

    def first_free() -> tuple[int, int]:
        for r in range(grid.rows):
            for c in range(grid.cols):
                if (r, c) not in occupied:
                    return r, c
        raise AssertionError("flush 后仍无空位")

    for spec in specs:
        if spec.new_page:
            flush()
        if spec.cell is None:
            if len(occupied) >= grid.cells_per_page:
                flush()
            row, col = first_free()
        else:
            row, col = spec.cell
            if not (0 <= row < grid.rows and 0 <= col < grid.cols):
                raise ParameterError(
                    f"{spec.label()} 的目标单元格 ({row},{col}) 超出 "
                    f"{grid.rows}x{grid.cols} 网格"
                )
            if (row, col) in occupied:
                flush()
        cur.append(Fragment(spec=spec, page_no=len(pages), row=row, col=col))
        occupied.add((row, col))

    flush()
    return pages


# --------------------------------------------------------------------------
# 均分切割
# --------------------------------------------------------------------------


def plan_from_cut(
    sources: Sequence[SourceInfo],
    grid: Grid,
    cut_rows: int,
    cut_cols: int,
    default_scale: str = "fit",
    warn=None,
) -> Plan:
    """按「文件顺序 → 页顺序 → 行优先」生成片段。"""
    specs: list[FragmentSpec] = []
    for doc_index, src in enumerate(sources):
        for pno, (w, h) in enumerate(src.display_sizes):
            if pno in src.unusable:
                if warn:
                    warn(f"跳过 {src.path} 第{pno + 1}页：{src.unusable[pno]}")
                continue
            for clip in grid_clips(w, h, cut_rows, cut_cols):
                specs.append(
                    FragmentSpec(
                        source=src.path,
                        doc_index=doc_index,
                        page_index=pno,
                        clip=clip,
                        scale=default_scale,
                    )
                )
    if not specs:
        raise ParameterError("没有任何可用的片段：请检查输入 PDF 是否为空或全部被跳过")
    return Plan(
        grid=grid,
        pages=paginate(specs, grid),
        source_paths=[s.path for s in sources],
        cut=(cut_rows, cut_cols),
    )


# --------------------------------------------------------------------------
# JSON 布局
# --------------------------------------------------------------------------


def _as_number(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ParameterError(f"JSON 字段 {what} 必须是数字：{value!r}")
    return float(value)


def resolve_span_clip(
    src: SourceInfo, pno: int, raw: Any, where: str, warn
) -> tuple[tuple[float, float, float, float], tuple] | None:
    """解析跨页条带。

    clip 的 y 坐标按「从起始页顶部连续累加」解释：y 超过起始页高度时继续取下一页顶部；
    超过文档末尾则截断并警告。未跨页（y1 在起始页内）返回 None，由 ``_parse_clip`` 处理。
    返回 (首段 clip, spans)；spans = ((页下标, clip), ...)。
    """
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise ParameterError(f"{where}：clip 必须是 [x0, y0, x1, y1] 四元数组：{raw!r}")
    x0, y0, x1, y1 = (_as_number(v, f"{where}.clip") for v in raw)
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    _w0, h0 = src.display_sizes[pno]
    if y1 <= h0 + 0.5:
        return None
    if y0 < 0:
        if warn:
            warn(f"{where}：clip 的 y0={y0} 小于 0，已夹到 0")
        y0 = 0.0
    if y1 - y0 <= 0.5:
        raise ParameterError(f"{where}：clip 没有有效高度：{list(raw)}")

    spans: list[tuple[int, tuple[float, float, float, float]]] = []
    offset = 0.0
    cur = pno
    while cur < src.page_count:
        w, h = src.display_sizes[cur]
        seg0 = max(y0, offset) - offset
        seg1 = min(y1, offset + h) - offset
        if seg1 > seg0 + 0.5:
            xa = max(0.0, x0)
            xb = min(x1, w)
            if xb > xa + 0.5 and cur not in src.unusable:
                spans.append((cur, (xa, seg0, xb, seg1)))
        offset += h
        if offset >= y1:
            break
        cur += 1
    if offset < y1 - 0.5 and warn:
        warn(
            f"{where}：跨页条带超出文档末尾，已截断（请求 y 到 {y1:.1f}pt，"
            f"可用到 {offset:.1f}pt）"
        )
    if not spans:
        raise ParameterError(
            f"{where}：跨页 clip {list(raw)} 没有有效重叠（起始第 {pno + 1} 页，文档共 "
            f"{src.page_count} 页）"
        )
    return spans[0][1], tuple(spans)


def spec_from_span(
    src: SourceInfo,
    pno: int,
    raw: Any,
    where: str,
    source_path: str | None = None,
    doc_index: int = 0,
    scale: str = "fit",
    warn=None,
):
    """由「起始页 + 连续 clip」构造 FragmentSpec（y 超出页高时为跨页条带）。"""
    if isinstance(pno, bool) or not isinstance(pno, int):
        raise ParameterError(f"{where}：页码必须是整数：{pno!r}")
    if not (0 <= pno < src.page_count):
        raise ParameterError(
            f"{where}：页码 {pno + 1} 超出范围，{src.path} 共 {src.page_count} 页"
        )
    if pno in src.unusable:
        raise ParameterError(f"{where}：{src.path} 第{pno + 1}页不可用（{src.unusable[pno]}）")
    resolved = resolve_span_clip(src, pno, raw, where, warn)
    if resolved is None:
        w, h = src.display_sizes[pno]
        clip = _parse_clip(raw, w, h, where, warn)
        spans = None
    else:
        clip, spans = resolved
    return FragmentSpec(
        source=source_path or src.path,
        doc_index=doc_index,
        page_index=pno,
        clip=clip,
        scale=scale,
        spans=spans,
    )


def _parse_clip(
    raw: Any, page_w: float, page_h: float, where: str, warn
) -> tuple[float, float, float, float]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise ParameterError(f"{where}：clip 必须是 [x0, y0, x1, y1] 四元数组：{raw!r}")
    x0, y0, x1, y1 = (_as_number(v, f"{where}.clip") for v in raw)
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0

    clamped = (
        min(max(x0, 0.0), page_w),
        min(max(y0, 0.0), page_h),
        min(max(x1, 0.0), page_w),
        min(max(y1, 0.0), page_h),
    )
    if clamped[2] - clamped[0] <= 0.5 or clamped[3] - clamped[1] <= 0.5:
        raise ParameterError(
            f"{where}：clip {list(raw)} 与页面 {page_w:.1f}x{page_h:.1f}pt 没有有效重叠"
        )
    if any(abs(a - b) > 0.01 for a, b in zip(clamped, (x0, y0, x1, y1))):
        if warn:
            warn(
                f"{where}：clip {list(raw)} 超出页面范围，已夹到 "
                f"{[round(v, 2) for v in clamped]}"
            )
    return clamped


def load_json_layout(path: str) -> dict:
    if not os.path.isfile(path):
        raise ParameterError(f"JSON 布局文件不存在：{path}")
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise ParameterError(f"JSON 解析失败（{path} 第 {exc.lineno} 行）：{exc.msg}") from exc
    if not isinstance(data, dict):
        raise ParameterError(f"JSON 布局文件顶层必须是对象：{path}")
    return data


def _json_grid(
    data: dict,
    cli_paper: str | None,
    cli_margin: Any | None,
    cli_gap: Any | None,
    cli_layout: str | None,
) -> Grid:
    paper_text = cli_paper if cli_paper is not None else data.get("paper", "A4")
    margin_raw = cli_margin if cli_margin is not None else data.get("margin", 24)
    gap_raw = cli_gap if cli_gap is not None else data.get("gap", 8)

    layout_raw = cli_layout
    if layout_raw is None:
        if data.get("layout") is not None:
            layout_raw = data["layout"]
        elif data.get("rows") is not None or data.get("columns") is not None:
            layout_raw = f"{data.get('rows', 1)}x{data.get('columns', data.get('cols', 1))}"
        else:
            layout_raw = "2x2"
    rows, cols = parse_grid(layout_raw, "JSON 的 rows/columns")

    name, w, h = resolve_paper(paper_text)
    grid = Grid(
        paper_name=name,
        paper_w=w,
        paper_h=h,
        margin=parse_dimension(margin_raw, "margin"),
        gap=parse_dimension(gap_raw, "gap"),
        rows=rows,
        cols=cols,
    )
    grid.validate()
    return grid


def plan_from_json(
    data: dict,
    sources: Sequence[SourceInfo],
    registry: dict[str, int],
    cli_paper: str | None = None,
    cli_margin: Any | None = None,
    cli_gap: Any | None = None,
    cli_layout: str | None = None,
    cli_cut: str | None = None,
    default_scale: str = "fit",
    warn=None,
) -> Plan:
    grid = _json_grid(data, cli_paper, cli_margin, cli_gap, cli_layout)

    raw_frags = data.get("fragments")
    if raw_frags is None:
        cut_text = data.get("cut") if data.get("cut") is not None else cli_cut
        if cut_text is None:
            raise ParameterError(
                "JSON 布局既没有 fragments，也没有 cut（或命令行 --cut），无法生成片段"
            )
        cut_rows, cut_cols = parse_grid(cut_text, "JSON 的 cut")
        return plan_from_cut(sources, grid, cut_rows, cut_cols, default_scale, warn)

    if not isinstance(raw_frags, list) or not raw_frags:
        raise ParameterError("JSON 的 fragments 必须是非空数组")

    specs: list[FragmentSpec] = []
    for idx, item in enumerate(raw_frags):
        where = f"fragments[{idx}]"
        if not isinstance(item, dict):
            raise ParameterError(f"{where} 必须是对象")

        src_raw = item.get("source")
        if src_raw is None:
            raise ParameterError(f"{where} 缺少 source")
        if isinstance(src_raw, bool):
            raise ParameterError(f"{where}.source 不能是布尔值")
        if isinstance(src_raw, int):
            if not (0 <= src_raw < len(sources)):
                raise ParameterError(
                    f"{where}.source={src_raw} 越界，可用下标 0..{len(sources) - 1}"
                )
            doc_index = src_raw
        elif isinstance(src_raw, str):
            if src_raw not in registry:
                raise ParameterError(
                    f"{where}.source 指向未知文件 {src_raw!r}；"
                    "请加入命令行输入或 JSON 的 sources 列表"
                )
            doc_index = registry[src_raw]
        else:
            raise ParameterError(f"{where}.source 必须是路径字符串或下标")

        src = sources[doc_index]
        page_raw = item.get("page")
        if page_raw is None:
            raise ParameterError(f"{where} 缺少 page（1-based 页码）")
        if isinstance(page_raw, bool) or not isinstance(page_raw, int):
            raise ParameterError(f"{where}.page 必须是整数：{page_raw!r}")
        pno = page_raw - 1
        if not (0 <= pno < src.page_count):
            raise ParameterError(
                f"{where}.page={page_raw} 超出范围，{src.path} 共 {src.page_count} 页"
            )
        if pno in src.unusable:
            if warn:
                warn(f"跳过 {where}：{src.path} 第{page_raw}页不可用（{src.unusable[pno]}）")
            continue

        w, h = src.display_sizes[pno]
        if item.get("clip") is None:
            raise ParameterError(f"{where} 缺少 clip")
        resolved = resolve_span_clip(src, pno, item["clip"], where, warn)
        if resolved is None:
            spans = None
            clip = _parse_clip(item["clip"], w, h, where, warn)
        else:
            clip, spans = resolved

        cell_raw = item.get("cell")
        cell: tuple[int, int] | None = None
        if cell_raw is not None:
            if (
                not isinstance(cell_raw, (list, tuple))
                or len(cell_raw) != 2
                or any(isinstance(v, bool) or not isinstance(v, int) for v in cell_raw)
            ):
                raise ParameterError(f"{where}.cell 必须是 [row, col] 两个整数：{cell_raw!r}")
            cell = (int(cell_raw[0]), int(cell_raw[1]))

        rotate = item.get("rotate", 0)
        if isinstance(rotate, bool) or not isinstance(rotate, int) or rotate % 90 != 0:
            raise ParameterError(f"{where}.rotate 必须是 0/90/180/270：{rotate!r}")
        rotate %= 360
        if rotate not in VALID_ROTATIONS:
            raise ParameterError(f"{where}.rotate 必须是 0/90/180/270：{rotate!r}")

        scale = item.get("scale", default_scale)
        if scale not in VALID_SCALES:
            raise ParameterError(
                f"{where}.scale 必须是 {'/'.join(VALID_SCALES)}：{scale!r}"
            )

        specs.append(
            FragmentSpec(
                source=src.path,
                doc_index=doc_index,
                page_index=pno,
                clip=clip,
                cell=cell,
                rotate=rotate,
                scale=scale,
                new_page=bool(item.get("new_page", False)),
                spans=spans,
            )
        )

    if not specs:
        raise ParameterError("JSON 中没有可用的片段（全部被跳过或为空）")
    return Plan(
        grid=grid,
        pages=paginate(specs, grid),
        source_paths=[s.path for s in sources],
    )


def expected_pages(fragment_count: int, grid: Grid) -> int:
    """输出页数 = ceil(片段数 / 每页格数)；显式 cell/new_page 可能更多。"""
    return math.ceil(fragment_count / grid.cells_per_page)


def plan_to_dict(plan: Plan) -> dict:
    """把 Plan 序列化回 JSON（便于 GUI 保存工程 / 调试）。"""
    out: dict[str, Any] = {
        "paper": plan.grid.paper_name,
        "paper_size": [round(plan.grid.paper_w, 4), round(plan.grid.paper_h, 4)],
        "margin": round(plan.grid.margin, 4),
        "gap": round(plan.grid.gap, 4),
        "rows": plan.grid.rows,
        "columns": plan.grid.cols,
        "sources": list(plan.source_paths),
        "fragments": [],
    }
    for frag in plan.iter_fragments():
        spec = frag.spec
        item = {
            "out_page": frag.page_no + 1,
            "source": spec.doc_index,
            "page": spec.page_index + 1,
            "clip": [round(v, 4) for v in spec.clip],
            "cell": [frag.row, frag.col],
            "rotate": spec.rotate,
            "scale": spec.scale,
        }
        spans = getattr(spec, "spans", None)
        if spans:
            item["spans"] = [
                [pno + 1, [round(v, 4) for v in clip]] for pno, clip in spans
            ]
        out["fragments"].append(item)
    return out


__all__ = [
    "SourceInfo",
    "paginate",
    "plan_from_cut",
    "plan_from_json",
    "load_json_layout",
    "expected_pages",
    "plan_to_dict",
    "display_to_pdf_rect",
    "resolve_span_clip",
    "spec_from_span",
]
