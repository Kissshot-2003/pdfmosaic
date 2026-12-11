"""导出适配层：GUI 状态 → V0 的 FragmentSpec / Plan → engine 导出。

GUI 不自己拼 PDF，只负责把片段列表翻译成 Plan；导出与 CLI 完全同一条代码路径。
"""

from __future__ import annotations

from ..engine import PdfCutError, compose, document_stats, save_document
from ..geometry import Grid, resolve_paper
from ..model import FragmentSpec, Plan
from ..planning import paginate
from .state import ClipFragment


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


def build_plan(fragments, documents, grid: Grid) -> Plan:
    """按列表顺序把片段填进网格（行优先，由 planning.paginate 决定分页）。"""
    specs = [
        FragmentSpec(
            source=documents[f.page.doc_index].path,
            doc_index=f.page.doc_index,
            page_index=f.page.page_index,
            clip=f.clip,
            scale="fit",
        )
        for f in fragments
    ]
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
