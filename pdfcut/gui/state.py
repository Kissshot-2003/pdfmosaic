"""GUI 状态模型：源页引用、片段、撤销栈。

这里只放"数据"，不碰 Qt 控件；导出所需的 FragmentSpec/Plan 由 :mod:`pdfcut.gui.export`
从这些数据组装，保证 GUI 与 CLI 走同一条核心路径。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from PySide6.QtCore import QObject, Signal

from ..engine import SourceDoc


@dataclass(frozen=True)
class PageRef:
    """一个可用的源页（已归一化为 rotation=0 的显示页）。"""

    doc_index: int          # 在 documents 列表中的下标 → FragmentSpec.doc_index
    page_index: int         # 源页号 0-based → FragmentSpec.page_index
    width: float            # 归一化显示宽（pt）
    height: float
    work_page_no: int       # SourceDoc.work 中的页号

    @property
    def label(self) -> str:
        return f"第{self.page_index + 1}页"


@dataclass(frozen=True)
class ClipFragment:
    """一个框选片段：源页 + 归一化显示坐标下的裁剪矩形。"""

    page: PageRef
    clip: tuple[float, float, float, float]

    @property
    def width(self) -> float:
        return self.clip[2] - self.clip[0]

    @property
    def height(self) -> float:
        return self.clip[3] - self.clip[1]

    def size_text(self) -> str:
        return f"{self.width:.0f}×{self.height:.0f} pt"


class DocumentItem:
    """一个已打开的源文档（复用 engine.SourceDoc 的归一化副本）。"""

    def __init__(self, path: str, doc_index: int, source: SourceDoc) -> None:
        self.path = path
        self.doc_index = doc_index
        self.source = source
        self.pages: list[PageRef] = []
        for pno, (w, h) in enumerate(source.display_sizes):
            work_pno = source.work_page_no(pno)
            if work_pno >= 0:  # 尺寸异常/被跳过的页不进入界面
                self.pages.append(
                    PageRef(
                        doc_index=doc_index,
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


class FragmentStore(QObject):
    """片段列表 + 快照撤销栈。

    片段是不可变值对象，任何变更都替换整个列表，撤销时恢复上一份列表，
    实现简单且不会出现"撤销后对象已失效"的问题。
    """

    changed = Signal()

    MAX_UNDO = 100

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._fragments: list[ClipFragment] = []
        self._undo: list[list[ClipFragment]] = []

    # ------------------------------------------------------------------ 查询

    @property
    def fragments(self) -> tuple[ClipFragment, ...]:
        return tuple(self._fragments)

    def __len__(self) -> int:
        return len(self._fragments)

    def can_undo(self) -> bool:
        return bool(self._undo)

    def for_page(self, page: PageRef) -> list[tuple[int, ClipFragment]]:
        """返回当前页上的片段（全局序号, 片段），用于画布绘制。"""
        return [(i, f) for i, f in enumerate(self._fragments) if f.page == page]

    # ------------------------------------------------------------------ 变更

    def _snapshot(self) -> None:
        self._undo.append(list(self._fragments))
        if len(self._undo) > self.MAX_UNDO:
            self._undo.pop(0)

    def _commit(self) -> None:
        self.changed.emit()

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
        self._snapshot()
        self._fragments.append(fragment)
        self._commit()
        return fragment

    def remove(self, index: int) -> None:
        if not (0 <= index < len(self._fragments)):
            return
        self._snapshot()
        del self._fragments[index]
        self._commit()

    def move(self, index: int, delta: int) -> int:
        """把片段上/下移一格，返回新下标。"""
        target = index + delta
        if not (0 <= index < len(self._fragments)) or not (
            0 <= target < len(self._fragments)
        ):
            return index
        self._snapshot()
        item = self._fragments.pop(index)
        self._fragments.insert(target, item)
        self._commit()
        return target

    def clear(self) -> None:
        if not self._fragments:
            return
        self._snapshot()
        self._fragments.clear()
        self._commit()

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._fragments = self._undo.pop()
        self._commit()
        return True

    def reset(self) -> None:
        """清空片段与撤销栈（关闭全部文档时使用），不发 changed 信号。"""
        self._fragments.clear()
        self._undo.clear()
