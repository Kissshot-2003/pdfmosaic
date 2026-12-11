"""GUI 状态模型：源页引用、片段、文档。

这里只放"数据"，不碰 Qt 控件；导出所需的 FragmentSpec/Plan 由 :mod:`pdfcut.gui.export`
从这些数据组装，保证 GUI 与 CLI 走同一条核心路径。

V1.5 起用 ``doc_uid`` 标识文档（而不是列表下标），这样移除/恢复文档时片段引用
不会失效；``doc_index`` 只在导出瞬间由列表顺序推导。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from PySide6.QtCore import QObject, Signal

from ..engine import SourceDoc

VALID_ROTATIONS = (0, 90, 180, 270)


@dataclass(frozen=True)
class PageRef:
    """一个可用的源页（已归一化为 rotation=0 的显示页）。"""

    doc_uid: int            # 稳定文档标识（不是列表下标）
    page_index: int         # 源页号 0-based → FragmentSpec.page_index
    width: float            # 归一化显示宽（pt）
    height: float
    work_page_no: int       # SourceDoc.work 中的页号

    @property
    def label(self) -> str:
        return f"第{self.page_index + 1}页"


@dataclass(frozen=True)
class ClipFragment:
    """一个框选片段：源页 + 裁剪矩形 + 旋转 + 可选目标格 + 裁剪留白选项。"""

    page: PageRef
    clip: tuple[float, float, float, float]
    rotate: int = 0
    cell: tuple[int, int] | None = None
    trim: bool = False

    @property
    def width(self) -> float:
        return self.clip[2] - self.clip[0]

    @property
    def height(self) -> float:
        return self.clip[3] - self.clip[1]

    def size_text(self) -> str:
        return f"{self.width:.0f}×{self.height:.0f} pt"

    def describe(self) -> str:
        """列表项第二行：尺寸 + 旋转 + 目标格 + 裁剪。"""
        parts = [self.size_text()]
        if self.rotate % 360:
            parts.append(f"↻{self.rotate % 360}°")
        if self.cell is not None:
            parts.append(f"格({self.cell[0]},{self.cell[1]})")
        if self.trim:
            parts.append("裁剪留白")
        return " · ".join(parts)

    def with_rotate(self, degrees: int) -> "ClipFragment":
        return replace(self, rotate=degrees % 360)

    def with_cell(self, cell: tuple[int, int] | None) -> "ClipFragment":
        return replace(self, cell=cell)

    def with_clip(self, clip: tuple[float, float, float, float]) -> "ClipFragment":
        return replace(self, clip=tuple(float(v) for v in clip))

    def with_trim(self, trim: bool) -> "ClipFragment":
        return replace(self, trim=bool(trim))


class DocumentItem:
    """一个已打开的源文档（复用 engine.SourceDoc 的归一化副本）。"""

    def __init__(self, uid: int, path: str, source: SourceDoc) -> None:
        self.uid = uid
        self.path = path
        self.source = source
        self.pages: list[PageRef] = []
        for pno, (w, h) in enumerate(source.display_sizes):
            work_pno = source.work_page_no(pno)
            if work_pno >= 0:  # 尺寸异常/被跳过的页不进入界面
                self.pages.append(
                    PageRef(
                        doc_uid=uid,
                        page_index=pno,
                        width=w,
                        height=h,
                        work_page_no=work_pno,
                    )
                )

    @property
    def name(self) -> str:
        import os

        return os.path.basename(self.path)

    def page_by_index(self, page_index: int) -> PageRef | None:
        for page in self.pages:
            if page.page_index == page_index:
                return page
        return None


class FragmentStore(QObject):
    """片段列表（不可变值对象）。

    撤销历史由 :class:`pdfcut.gui.mainwindow.MainWindow` 统一维护（文档与片段
    需要在同一个快照里），这里只负责数据与变更信号。
    """

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._fragments: list[ClipFragment] = []

    # ------------------------------------------------------------------ 查询

    @property
    def fragments(self) -> tuple[ClipFragment, ...]:
        return tuple(self._fragments)

    def __len__(self) -> int:
        return len(self._fragments)

    def for_page(self, page: PageRef) -> list[tuple[int, ClipFragment]]:
        """返回当前页上的片段（全局序号, 片段），用于画布绘制。"""
        return [(i, f) for i, f in enumerate(self._fragments) if f.page == page]

    def count_for_doc(self, doc_uid: int) -> int:
        return sum(1 for f in self._fragments if f.page.doc_uid == doc_uid)

    # ------------------------------------------------------------------ 变更

    def _commit(self) -> None:
        self.changed.emit()

    def set_fragments(self, fragments: Iterable[ClipFragment]) -> None:
        """整体替换（撤销/恢复工程用）。"""
        self._fragments = list(fragments)
        self._commit()

    def add(self, page: PageRef, clip: Iterable[float]) -> ClipFragment | None:
        """添加一个片段；矩形非法（过小/空）时返回 None。"""
        x0, y0, x1, y1 = (float(v) for v in clip)
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        x0 = max(0.0, min(x0, page.width))
        x1 = max(0.0, min(x1, page.width))
        y0 = max(0.0, min(y0, page.height))
        y1 = max(0.0, min(y1, page.height))
        if x1 - x0 < 1.0 or y1 - y0 < 1.0:
            return None
        fragment = ClipFragment(page=page, clip=(x0, y0, x1, y1))
        self._fragments.append(fragment)
        self._commit()
        return fragment

    def remove(self, index: int) -> None:
        if not (0 <= index < len(self._fragments)):
            return
        del self._fragments[index]
        self._commit()

    def move(self, index: int, delta: int) -> int:
        """把片段上/下移一格，返回新下标。"""
        target = index + delta
        if not (0 <= index < len(self._fragments)) or not (
            0 <= target < len(self._fragments)
        ):
            return index
        item = self._fragments.pop(index)
        self._fragments.insert(target, item)
        self._commit()
        return target

    def set_clip(self, index: int, clip) -> bool:
        """替换片段矩形（自动夹到页面内）；矩形过小则拒绝。"""
        if not (0 <= index < len(self._fragments)):
            return False
        fragment = self._fragments[index]
        x0, y0, x1, y1 = (float(v) for v in clip)
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        x0 = max(0.0, min(x0, fragment.page.width))
        x1 = max(0.0, min(x1, fragment.page.width))
        y0 = max(0.0, min(y0, fragment.page.height))
        y1 = max(0.0, min(y1, fragment.page.height))
        if x1 - x0 < 1.0 or y1 - y0 < 1.0:
            return False
        if (x0, y0, x1, y1) == fragment.clip:
            return True
        self._fragments[index] = fragment.with_clip((x0, y0, x1, y1))
        self._commit()
        return True

    def translate(self, index: int, dx: float, dy: float) -> bool:
        """平移片段（保持尺寸），夹在页面内。"""
        if not (0 <= index < len(self._fragments)):
            return False
        fragment = self._fragments[index]
        x0, y0, x1, y1 = fragment.clip
        width, height = x1 - x0, y1 - y0
        new_x0 = min(max(0.0, x0 + dx), max(0.0, fragment.page.width - width))
        new_y0 = min(max(0.0, y0 + dy), max(0.0, fragment.page.height - height))
        new_clip = (new_x0, new_y0, new_x0 + width, new_y0 + height)
        if new_clip == fragment.clip:
            return False
        self._fragments[index] = fragment.with_clip(new_clip)
        self._commit()
        return True

    def set_trim(self, index: int, trim: bool) -> None:
        if not (0 <= index < len(self._fragments)):
            return
        fragment = self._fragments[index]
        if fragment.trim == bool(trim):
            return
        self._fragments[index] = fragment.with_trim(trim)
        self._commit()

    def set_trim_all(self, trim: bool) -> None:
        if not any(f.trim != bool(trim) for f in self._fragments):
            return
        self._fragments = [f.with_trim(trim) for f in self._fragments]
        self._commit()

    def rotate(self, index: int, degrees: int = 90) -> None:
        if not (0 <= index < len(self._fragments)):
            return
        self._fragments[index] = self._fragments[index].with_rotate(
            self._fragments[index].rotate + degrees
        )
        self._commit()

    def set_cell(self, index: int, cell: tuple[int, int] | None) -> None:
        if not (0 <= index < len(self._fragments)):
            return
        self._fragments[index] = self._fragments[index].with_cell(cell)
        self._commit()

    def clear(self) -> None:
        if not self._fragments:
            return
        self._fragments.clear()
        self._commit()

    def reset(self) -> None:
        """清空片段（关闭工作区时使用），不发 changed 信号。"""
        self._fragments.clear()
