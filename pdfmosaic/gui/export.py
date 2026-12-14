"""导出适配层：GUI 状态 → V0 的 FragmentSpec / Plan → engine 导出。

V1.7 起导出严格按显式输出页：``pages`` 中每个 ``OutputPage.cells`` 决定格位，
空页会生成真正的空白纸张页。旧工程（无 pages）用 :func:`pages_from_placements`
按 V1.6 的自动填充逻辑推导。
"""

from __future__ import annotations

from typing import Callable

from ..engine import PdfMosaicError, compose, document_stats, save_document
from ..geometry import Grid, resolve_paper, target_rect
from ..model import Fragment, FragmentSpec, Plan
from .content import effective_clip
from .state import OutputPage

ConflictHook = Callable[[int, str], None]


def build_grid(
    paper: str, rows: int, cols: int, margin: float, gap: float
) -> Grid:
    """构建并校验版式；非法参数抛 geometry.ParameterError。"""
    name, w, h = resolve_paper(paper)
    grid = Grid(
        paper_name=name,
        paper_w=w,
        paper_h=h,
        margin=float(margin),
        gap=float(gap),
        rows=int(rows),
        cols=int(cols),
    )
    grid.validate()
    return grid


def assign_cells_legacy(
    fragments, rows: int, cols: int, on_conflict: ConflictHook | None = None
) -> list[tuple[int, int, int]]:
    """V1.6 的自动填充规则：页数 = ceil(n/cells)，显式 cell 在该页内换位。

    仅用于旧工程迁移；GUI 的显式页面不再走这里。
    """
    total = len(fragments)
    if total == 0:
        return []
    per_page = max(1, rows * cols)
    page_count = (total + per_page - 1) // per_page
    slots = [(r, c) for r in range(rows) for c in range(cols)]
    placements: list[tuple[int, int, int] | None] = [None] * total

    for page in range(page_count):
        indices = list(range(page * per_page, min((page + 1) * per_page, total)))
        used: dict[tuple[int, int], int] = {}

        for index in reversed(indices):
            cell = fragments[index].cell
            if cell is None:
                continue
            row, col = cell
            if not (0 <= row < rows and 0 <= col < cols):
                if on_conflict:
                    on_conflict(
                        index,
                        f"片段 {index + 1} 的目标格 ({row},{col}) 超出 "
                        f"{rows}×{cols} 网格，已改为自动填充",
                    )
                continue
            if cell in used:
                if on_conflict:
                    on_conflict(
                        index,
                        f"片段 {index + 1} 与片段 {used[cell] + 1} 争用格 "
                        f"({row},{col})，靠后的片段优先，前者改为自动填充",
                    )
                continue
            used[cell] = index

        taken = set(used.values())
        for index in indices:
            if index in taken:
                continue
            free = next(slot for slot in slots if slot not in used)
            used[free] = index

        for (row, col), index in used.items():
            placements[index] = (page, row, col)

    return [p for p in placements if p is not None]


def pages_from_placements(
    fragments, rows: int, cols: int, on_conflict: ConflictHook | None = None
) -> list[OutputPage]:
    """旧工程（schema < 2）迁移：按自动填充结果生成显式页面。"""
    placements = assign_cells_legacy(fragments, rows, cols, on_conflict)
    pages: list[OutputPage] = []
    for fragment, (page, row, col) in zip(fragments, placements):
        while len(pages) <= page:
            pages.append(OutputPage())
        pages[page].cells[(row, col)] = fragment.uid
    return pages


def build_plan(
    fragments,
    pages,
    documents,
    grid: Grid,
    on_conflict: ConflictHook | None = None,
) -> Plan:
    """按显式页面列表构造 Plan（保留空白页）。"""
    index_by_uid = {doc.uid: i for i, doc in enumerate(documents)}
    by_uid = {f.uid: f for f in fragments}

    if not pages and fragments:
        pages = pages_from_placements(fragments, grid.rows, grid.cols, on_conflict)

    plan_pages: list[list[Fragment]] = []
    for page_index, page in enumerate(pages):
        frags: list[Fragment] = []
        for (row, col) in sorted(page.cells):
            uid = page.cells[(row, col)]
            fragment = by_uid.get(uid)
            if fragment is None:
                if on_conflict:
                    on_conflict(0, f"第 {page_index + 1} 页引用了不存在的片段，已跳过")
                continue
            if not (0 <= row < grid.rows and 0 <= col < grid.cols):
                if on_conflict:
                    on_conflict(
                        0,
                        f"第 {page_index + 1} 页的格 ({row},{col}) 超出 "
                        f"{grid.rows}×{grid.cols} 网格，已跳过",
                    )
                continue
            doc_index = index_by_uid.get(fragment.page.doc_uid)
            if doc_index is None:
                if on_conflict:
                    on_conflict(0, "片段引用的文档已不存在，已跳过")
                continue
            spec = FragmentSpec(
                source=documents[doc_index].path,
                doc_index=doc_index,
                page_index=fragment.page.page_index,
                clip=effective_clip(documents[doc_index].source, fragment),
                cell=(row, col),
                rotate=fragment.rotate % 360,
                scale="fit",
                new_page=False,
                offset_dx=fragment.offset_dx,
                offset_dy=fragment.offset_dy,
                user_scale=fragment.scale,
            )
            frags.append(
                Fragment(spec=spec, page_no=page_index, row=row, col=col)
            )
        plan_pages.append(frags)

    return Plan(
        grid=grid,
        pages=plan_pages,
        source_paths=[d.path for d in documents],
    )


def overflow_count(plan: Plan) -> int:
    """超出纸张页边的片段数量（导出时会被裁到页面）。"""
    grid = plan.grid
    count = 0
    for frag in plan.iter_fragments():
        spec = frag.spec
        target = target_rect(
            grid.cell_rect(frag.row, frag.col),
            getattr(spec, "offset_dx", 0.0),
            getattr(spec, "offset_dy", 0.0),
            getattr(spec, "user_scale", 1.0),
        )
        if (
            target[0] < -0.01
            or target[1] < -0.01
            or target[2] > grid.paper_w + 0.01
            or target[3] > grid.paper_h + 0.01
        ):
            count += 1
    return count


def export_pdf(plan: Plan, sources, output: str) -> dict:
    """执行导出并读回校验，返回 document_stats 结果。"""
    doc = compose(plan, sources)
    try:
        save_document(doc, output)
        page_count = doc.page_count
    finally:
        doc.close()

    stats = document_stats(output)
    if stats["page_count"] != page_count:
        raise PdfMosaicError(
            f"输出页数异常：写入 {page_count} 页，读回 {stats['page_count']} 页"
        )
    return stats
