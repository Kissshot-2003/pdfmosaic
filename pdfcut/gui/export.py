"""导出适配层：GUI 状态 → V0 的 FragmentSpec / Plan → engine 导出。

GUI 不自己拼 PDF，只负责把片段列表翻译成 Plan；导出与 CLI 完全同一条代码路径。
"""

from __future__ import annotations

from typing import Callable

from ..engine import PdfCutError, compose, document_stats, save_document
from ..geometry import Grid, resolve_paper
from ..model import FragmentSpec, Plan
from ..planning import paginate
from .content import effective_clip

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


def assign_placements(
    fragments, grid: Grid, on_conflict: ConflictHook | None = None
) -> list[tuple[int, int, int]]:
    """计算每个片段的 (输出页, 行, 列)。

    规则（文档同步说明）：

    * 页数固定为 ``ceil(片段数 / 每页格数)``，手动目标格**不会**增加页数；
    * 默认按列表顺序、行优先填格；
    * 显式 ``cell`` 只在**该片段所属页内**生效（页由列表顺序决定）；
    * 同一页两个片段指定同一格 → 列表中**靠后的片段占用**该格，
      靠前的片段回退到该页第一个空位，并通过 ``on_conflict`` 提示；
    * 目标格超出当前网格 → 视为自动填充并提示。
    """
    total = len(fragments)
    if total == 0:
        return []
    per_page = grid.cells_per_page
    page_count = (total + per_page - 1) // per_page
    slots = [(r, c) for r in range(grid.rows) for c in range(grid.cols)]
    placements: list[tuple[int, int, int] | None] = [None] * total

    for page in range(page_count):
        indices = list(range(page * per_page, min((page + 1) * per_page, total)))
        used: dict[tuple[int, int], int] = {}

        # 1) 显式目标格：逆序处理，实现"靠后的片段优先"
        for index in reversed(indices):
            cell = fragments[index].cell
            if cell is None:
                continue
            row, col = cell
            if not (0 <= row < grid.rows and 0 <= col < grid.cols):
                if on_conflict:
                    on_conflict(
                        index,
                        f"片段 {index + 1} 的目标格 ({row},{col}) 超出 "
                        f"{grid.rows}×{grid.cols} 网格，已改为自动填充",
                    )
                continue
            if cell in used:
                if on_conflict:
                    on_conflict(
                        index,
                        f"片段 {index + 1} 与片段 {used[cell] + 1} 争用格 ({row},{col})，"
                        "靠后的片段优先，前者改为自动填充",
                    )
                continue
            used[cell] = index

        # 2) 其余片段（自动 + 回退）按列表顺序取第一个空位
        taken = set(used.values())
        for index in indices:
            if index in taken:
                continue
            free = next(slot for slot in slots if slot not in used)
            used[free] = index

        for (row, col), index in used.items():
            placements[index] = (page, row, col)

    return [p for p in placements if p is not None]


def build_plan(
    fragments,
    documents,
    grid: Grid,
    on_conflict: ConflictHook | None = None,
) -> Plan:
    """按列表顺序把片段填进网格（行优先，由 planning.paginate 决定分页）。"""
    index_by_uid = {doc.uid: i for i, doc in enumerate(documents)}
    placements = assign_placements(fragments, grid, on_conflict)

    specs = []
    previous_page = -1
    for fragment, (page, row, col) in zip(fragments, placements):
        doc_index = index_by_uid.get(fragment.page.doc_uid)
        if doc_index is None:  # 文档已被移除，防御性跳过
            if on_conflict:
                on_conflict(0, "片段引用的文档已不存在，已跳过")
            continue
        specs.append(
            FragmentSpec(
                source=documents[doc_index].path,
                doc_index=doc_index,
                page_index=fragment.page.page_index,
                clip=effective_clip(documents[doc_index].source, fragment),
                cell=(row, col),
                rotate=fragment.rotate % 360,
                scale="fit",
                new_page=page != previous_page,
            )
        )
        previous_page = page

    pages = paginate(specs, grid)
    return Plan(
        grid=grid,
        pages=pages,
        source_paths=[d.path for d in documents],
    )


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
        raise PdfCutError(
            f"输出页数异常：写入 {page_count} 页，读回 {stats['page_count']} 页"
        )
    return stats
