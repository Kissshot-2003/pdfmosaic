"""数据模型：片段、布局方案。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .geometry import Grid

VALID_ROTATIONS = (0, 90, 180, 270)
VALID_SCALES = ("fit", "stretch")


@dataclass(frozen=True)
class FragmentSpec:
    """一个待放置的片段（尚未分页定位）。"""

    source: str                      # 源文件路径
    doc_index: int                   # 在源文档列表中的下标
    page_index: int                  # 源页 0-based
    clip: tuple[float, float, float, float]   # 归一化显示坐标，左上原点
    cell: tuple[int, int] | None = None       # 目标单元格 (row, col)，None=自动
    rotate: int = 0
    scale: str = "fit"
    new_page: bool = False
    offset_dx: float = 0.0          # 相对单元格中心的横向偏移（pt）
    offset_dy: float = 0.0
    user_scale: float = 1.0         # 片段缩放（0.2–3.0），与 fit/stretch 互不影响
    # 跨页条带（V2.3）：((源页 0-based, 该页 clip 四元组), ...)；None=普通单页片段
    spans: tuple[tuple[int, tuple[float, float, float, float]], ...] | None = None

    def label(self) -> str:
        page = self.page_index + 1
        x0, y0, x1, y1 = self.clip
        return (
            f"{self.source} 第{page}页 "
            f"clip=({x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f})"
        )


@dataclass(frozen=True)
class Fragment:
    """已分页定位的片段。"""

    spec: FragmentSpec
    page_no: int      # 输出页 0-based
    row: int
    col: int


@dataclass
class Plan:
    """一次完整的输出规划。"""

    grid: Grid
    pages: list[list[Fragment]] = field(default_factory=list)
    source_paths: list[str] = field(default_factory=list)
    cut: tuple[int, int] | None = None   # (rows, cols) 均分切割参数，JSON 自定义时可能为 None

    @property
    def fragment_count(self) -> int:
        return sum(len(p) for p in self.pages)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    def iter_fragments(self) -> Iterable[Fragment]:
        for page in self.pages:
            yield from page

    def summary(self) -> str:
        cut = f"切割 {self.cut[0]}x{self.cut[1]}，" if self.cut else ""
        return (
            f"{cut}{self.fragment_count} 个片段 / 每页 {self.grid.cells_per_page} 格 "
            f"→ {self.page_count} 页"
        )
