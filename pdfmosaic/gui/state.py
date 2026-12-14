"""GUI 状态模型：源页引用、片段、输出页。

V1.7 起输出页是显式对象：``OutputPage.cells`` 保存 ``(row, col) -> fragment uid``。
片段本身是不可变值对象（含稳定 ``uid``），页面决定顺序与位置；导出严格按页面列表。

撤销历史仍由 :class:`pdfmosaic.gui.mainwindow.MainWindow` 统一维护，
快照通过 :meth:`FragmentStore.snapshot` / :meth:`FragmentStore.restore` 存取。
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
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
    """一个框选片段：源页 + 裁剪矩形 + 旋转 + 目标格 + 裁剪留白选项。"""

    page: PageRef
    clip: tuple[float, float, float, float]
    rotate: int = 0
    cell: tuple[int, int] | None = None
    trim: bool = False
    uid: int = 0
    offset_dx: float = 0.0      # 相对单元格中心的横向偏移（pt）
    offset_dy: float = 0.0
    scale: float = 1.0          # 片段缩放（0.2–3.0）

    @property
    def width(self) -> float:
        return self.clip[2] - self.clip[0]

    @property
    def height(self) -> float:
        return self.clip[3] - self.clip[1]

    def size_text(self) -> str:
        return f"{self.width:.0f}×{self.height:.0f} pt"

    def describe(self) -> str:
        """列表项第二行：尺寸 + 旋转 + 目标格 + 裁剪 + 偏移/缩放。"""
        parts = [self.size_text()]
        if self.rotate % 360:
            parts.append(f"↻{self.rotate % 360}°")
        if self.cell is not None:
            parts.append(f"格({self.cell[0]},{self.cell[1]})")
        if self.trim:
            parts.append("裁剪留白")
        if abs(self.offset_dx) > 0.01 or abs(self.offset_dy) > 0.01:
            parts.append(f"偏移({self.offset_dx:+.0f},{self.offset_dy:+.0f})")
        if abs(self.scale - 1.0) > 0.005:
            parts.append(f"×{self.scale:.2f}")
        return " · ".join(parts)

    def with_rotate(self, degrees: int) -> "ClipFragment":
        return replace(self, rotate=degrees % 360)

    def with_cell(self, cell: tuple[int, int] | None) -> "ClipFragment":
        return replace(self, cell=cell)

    def with_clip(self, clip: tuple[float, float, float, float]) -> "ClipFragment":
        return replace(self, clip=tuple(float(v) for v in clip))

    def with_trim(self, trim: bool) -> "ClipFragment":
        return replace(self, trim=bool(trim))

    def with_offset(self, dx: float, dy: float) -> "ClipFragment":
        return replace(self, offset_dx=float(dx), offset_dy=float(dy))

    def with_scale(self, scale: float) -> "ClipFragment":
        return replace(self, scale=min(3.0, max(0.2, float(scale))))


@dataclass
class OutputPage:
    """一页输出：格位 → 片段 uid。空字典表示空白页。"""

    cells: dict[tuple[int, int], int] = field(default_factory=dict)

    @property
    def is_blank(self) -> bool:
        return not self.cells

    def copy(self) -> "OutputPage":
        return OutputPage(dict(self.cells))


@dataclass(frozen=True)
class StoreSnapshot:
    """片段与页面的一次快照（撤销用）。"""

    fragments: dict[int, ClipFragment]
    pages: tuple[OutputPage, ...]
    next_uid: int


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
    """片段 + 输出页。"""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._by_uid: dict[int, ClipFragment] = {}
        self._pages: list[OutputPage] = []
        self._next_uid = 1
        self._rows = 2
        self._cols = 2

    # ------------------------------------------------------------------ 查询

    @property
    def pages(self) -> tuple[OutputPage, ...]:
        return tuple(self._pages)

    @property
    def page_count(self) -> int:
        return len(self._pages)

    @property
    def fragments(self) -> tuple[ClipFragment, ...]:
        """按页面顺序（页序 + 格位行优先）排列的片段。"""
        ordered: list[ClipFragment] = []
        for page in self._pages:
            for key in sorted(page.cells):
                fragment = self._by_uid.get(page.cells[key])
                if fragment is not None:
                    ordered.append(fragment)
        return tuple(ordered)

    def __len__(self) -> int:
        return len(self._by_uid)

    def for_page(self, page: PageRef) -> list[tuple[int, ClipFragment]]:
        """当前源页上的片段（索引与 ``fragments`` 顺序一致），用于画布。"""
        return [(i, f) for i, f in enumerate(self.fragments) if f.page == page]

    def count_for_doc(self, doc_uid: int) -> int:
        return sum(1 for f in self._by_uid.values() if f.page.doc_uid == doc_uid)

    def locate(self, uid: int) -> tuple[int, int, int] | None:
        """返回 (页号, 行, 列)；不在任何页时返回 None。"""
        for page_index, page in enumerate(self._pages):
            for (row, col), value in page.cells.items():
                if value == uid:
                    return page_index, row, col
        return None

    def page_fragment_count(self, page_index: int) -> int:
        if not (0 <= page_index < len(self._pages)):
            return 0
        return len(self._pages[page_index].cells)

    def fragments_on_page(self, page_index: int) -> list[tuple[tuple[int, int], ClipFragment]]:
        if not (0 <= page_index < len(self._pages)):
            return []
        items = []
        for key in sorted(self._pages[page_index].cells):
            uid = self._pages[page_index].cells[key]
            fragment = self._by_uid.get(uid)
            if fragment is not None:
                items.append((key, fragment))
        return items

    # ------------------------------------------------------------------ 网格

    def set_grid(self, rows: int, cols: int) -> None:
        self._rows = max(1, int(rows))
        self._cols = max(1, int(cols))

    @property
    def grid(self) -> tuple[int, int]:
        return self._rows, self._cols

    def _first_empty(self, page_index: int) -> tuple[int, int] | None:
        if not (0 <= page_index < len(self._pages)):
            return None
        page = self._pages[page_index]
        for row in range(self._rows):
            for col in range(self._cols):
                if (row, col) not in page.cells:
                    return row, col
        return None

    # ------------------------------------------------------------------ 变更

    def _commit(self) -> None:
        self.changed.emit()

    def _set_fragment(self, fragment: ClipFragment) -> None:
        self._by_uid[fragment.uid] = fragment

    def add(self, page: PageRef, clip: Iterable[float]) -> ClipFragment | None:
        """添加片段到最后一页的第一个空格；无页或已满时新建一页。"""
        x0, y0, x1, y1 = (float(v) for v in clip)
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        x0 = max(0.0, min(x0, page.width))
        x1 = max(0.0, min(x1, page.width))
        y0 = max(0.0, min(y0, page.height))
        y1 = max(0.0, min(y1, page.height))
        if x1 - x0 < 1.0 or y1 - y0 < 1.0:
            return None

        uid = self._next_uid
        self._next_uid += 1
        fragment = ClipFragment(page=page, clip=(x0, y0, x1, y1), uid=uid)
        self._by_uid[uid] = fragment

        slot = None
        if self._pages:
            slot = self._first_empty(len(self._pages) - 1)
        if slot is None:
            self._pages.append(OutputPage())
            slot = (0, 0)
        self._pages[-1].cells[slot] = uid
        self._set_fragment(fragment.with_cell(slot))
        self._commit()
        return self._by_uid[uid]

    def remove(self, index: int) -> None:
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return
        uid = ordered[index].uid
        for page in self._pages:
            for key, value in list(page.cells.items()):
                if value == uid:
                    del page.cells[key]
        self._by_uid.pop(uid, None)
        self._commit()

    def move(self, index: int, delta: int) -> int:
        """与相邻片段交换位置（同页或跨页），返回片段的新索引。"""
        ordered = self.fragments
        target = index + delta
        if not (0 <= index < len(ordered)) or not (0 <= target < len(ordered)):
            return index
        first, second = ordered[index], ordered[target]
        loc_first = self.locate(first.uid)
        loc_second = self.locate(second.uid)
        if loc_first is None or loc_second is None:
            return index
        p1, r1, c1 = loc_first
        p2, r2, c2 = loc_second
        self._pages[p1].cells[(r1, c1)] = second.uid
        self._pages[p2].cells[(r2, c2)] = first.uid
        self._set_fragment(first.with_cell((r2, c2)))
        self._set_fragment(second.with_cell((r1, c1)))
        self._commit()
        for i, fragment in enumerate(self.fragments):
            if fragment.uid == first.uid:
                return i
        return index

    def set_clip(self, index: int, clip) -> bool:
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return False
        fragment = ordered[index]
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
        self._set_fragment(fragment.with_clip((x0, y0, x1, y1)))
        self._commit()
        return True

    def translate(self, index: int, dx: float, dy: float) -> bool:
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return False
        fragment = ordered[index]
        x0, y0, x1, y1 = fragment.clip
        width, height = x1 - x0, y1 - y0
        new_x0 = min(max(0.0, x0 + dx), max(0.0, fragment.page.width - width))
        new_y0 = min(max(0.0, y0 + dy), max(0.0, fragment.page.height - height))
        new_clip = (new_x0, new_y0, new_x0 + width, new_y0 + height)
        if new_clip == fragment.clip:
            return False
        self._set_fragment(fragment.with_clip(new_clip))
        self._commit()
        return True

    def set_trim(self, index: int, trim: bool) -> None:
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return
        fragment = ordered[index]
        if fragment.trim == bool(trim):
            return
        self._set_fragment(fragment.with_trim(trim))
        self._commit()

    def set_trim_all(self, trim: bool) -> None:
        if not any(f.trim != bool(trim) for f in self._by_uid.values()):
            return
        for uid, fragment in list(self._by_uid.items()):
            self._by_uid[uid] = fragment.with_trim(trim)
        self._commit()

    def rotate(self, index: int, degrees: int = 90) -> None:
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return
        fragment = ordered[index]
        self._set_fragment(fragment.with_rotate(fragment.rotate + degrees))
        self._commit()

    # ---- 位置/页面 ---------------------------------------------------------

    def place(self, uid: int, page_index: int, row: int, col: int) -> tuple[bool, str]:
        """把片段放到指定页/格；冲突时与占位片段交换。"""
        loc = self.locate(uid)
        if loc is None:
            return False, "片段不在任何页面"
        if not (0 <= page_index < len(self._pages)):
            return False, "目标页不存在"
        if not (0 <= row < self._rows and 0 <= col < self._cols):
            return False, f"目标格 ({row},{col}) 超出 {self._rows}×{self._cols} 网格"
        page = self._pages[page_index]
        occupant = page.cells.get((row, col))
        if occupant == uid:
            return True, "位置未变"
        source_page, source_row, source_col = loc
        if occupant is not None:
            # 交换：占位片段回到源位置
            self._pages[source_page].cells[(source_row, source_col)] = occupant
            self._set_fragment(self._by_uid[occupant].with_cell((source_row, source_col)))
            page.cells[(row, col)] = uid
            self._set_fragment(self._by_uid[uid].with_cell((row, col)))
            self._commit()
            return True, "与目标格片段交换"
        page.cells[(row, col)] = uid
        if (source_page, source_row, source_col) != (page_index, row, col):
            del self._pages[source_page].cells[(source_row, source_col)]
        self._set_fragment(self._by_uid[uid].with_cell((row, col)))
        self._commit()
        return True, "已移动"

    def set_cell(self, index: int, cell: tuple[int, int] | None) -> bool:
        """把片段移到当前页的指定格（None = 该页第一个空格）。"""
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return False
        fragment = ordered[index]
        loc = self.locate(fragment.uid)
        if loc is None:
            return False
        page_index = loc[0]
        if cell is None:
            slot = self._first_empty(page_index)
            if slot is None:
                return False
            ok, _ = self.place(fragment.uid, page_index, slot[0], slot[1])
            return ok
        ok, _ = self.place(fragment.uid, page_index, cell[0], cell[1])
        return ok

    def set_offset(self, index: int, dx: float, dy: float) -> None:
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return
        fragment = ordered[index]
        if abs(fragment.offset_dx - dx) < 1e-6 and abs(fragment.offset_dy - dy) < 1e-6:
            return
        self._set_fragment(fragment.with_offset(dx, dy))
        self._commit()

    def set_scale(self, index: int, scale: float) -> None:
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return
        fragment = ordered[index]
        clamped = min(3.0, max(0.2, float(scale)))
        if abs(fragment.scale - clamped) < 1e-6:
            return
        self._set_fragment(fragment.with_scale(clamped))
        self._commit()

    def set_transform(
        self, index: int, dx: float, dy: float, scale: float, notify: bool = True
    ) -> None:
        """一次提交偏移 + 缩放（属性面板/预览用）。

        ``notify=False`` 时只更新数据不发 changed（拖动过程中避免整窗刷新），
        结束时调用 :meth:`notify_changed` 统一刷新。
        """
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return
        fragment = ordered[index]
        clamped = min(3.0, max(0.2, float(scale)))
        if (
            abs(fragment.offset_dx - dx) < 1e-6
            and abs(fragment.offset_dy - dy) < 1e-6
            and abs(fragment.scale - clamped) < 1e-6
        ):
            return
        self._set_fragment(
            fragment.with_offset(dx, dy).with_scale(clamped)
        )
        if notify:
            self._commit()

    def notify_changed(self) -> None:
        self._commit()

    def reset_transform(self, index: int) -> None:
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return
        fragment = ordered[index]
        if (
            abs(fragment.offset_dx) < 1e-6
            and abs(fragment.offset_dy) < 1e-6
            and abs(fragment.scale - 1.0) < 1e-6
        ):
            return
        self._set_fragment(fragment.with_offset(0.0, 0.0).with_scale(1.0))
        self._commit()

    def move_fragment_to_page(
        self, index: int, page_index: int, row: int, col: int
    ) -> tuple[bool, str]:
        ordered = self.fragments
        if not (0 <= index < len(ordered)):
            return False, "片段不存在"
        return self.place(ordered[index].uid, page_index, row, col)

    # ---- 页面操作 ---------------------------------------------------------

    def add_blank_page(self, index: int | None = None) -> int:
        at = len(self._pages) if index is None else max(0, min(index, len(self._pages)))
        self._pages.insert(at, OutputPage())
        self._commit()
        return at

    def duplicate_page(self, page_index: int, insert_after: bool = True) -> int:
        """深拷贝一页的片段与格位，插入到该页之后（或之前）。"""
        if not (0 <= page_index < len(self._pages)):
            return page_index
        source = self._pages[page_index]
        cells: dict[tuple[int, int], int] = {}
        for key, uid in source.cells.items():
            fragment = self._by_uid.get(uid)
            if fragment is None:
                continue
            new_uid = self._next_uid
            self._next_uid += 1
            self._by_uid[new_uid] = replace(fragment, uid=new_uid, cell=key)
            cells[key] = new_uid
        at = page_index + 1 if insert_after else page_index
        self._pages.insert(at, OutputPage(cells))
        self._commit()
        return at

    def remove_page(self, page_index: int) -> list[int]:
        """删除一页及其实例；返回被移除的片段 uid。"""
        if not (0 <= page_index < len(self._pages)):
            return []
        page = self._pages.pop(page_index)
        removed = list(page.cells.values())
        for uid in removed:
            self._by_uid.pop(uid, None)
        self._commit()
        return removed

    def remove_doc_fragments(self, doc_uid: int) -> int:
        """移除某个源文档的全部片段（移除文档时使用）。"""
        uids = [uid for uid, f in self._by_uid.items() if f.page.doc_uid == doc_uid]
        if not uids:
            return 0
        for page in self._pages:
            for key, value in list(page.cells.items()):
                if value in uids:
                    del page.cells[key]
        for uid in uids:
            self._by_uid.pop(uid, None)
        self._commit()
        return len(uids)

    def move_page(self, from_index: int, to_index: int) -> int:
        if not (0 <= from_index < len(self._pages)):
            return from_index
        to_index = max(0, min(to_index, len(self._pages) - 1))
        if from_index == to_index:
            return from_index
        page = self._pages.pop(from_index)
        self._pages.insert(to_index, page)
        self._commit()
        return to_index

    def reflow(self) -> int:
        """网格变小后，把越界格移到空格或新页；返回移动的片段数。"""
        moved = 0
        overflow: list[int] = []
        for page in self._pages:
            for (row, col), uid in list(page.cells.items()):
                if row >= self._rows or col >= self._cols:
                    del page.cells[(row, col)]
                    overflow.append(uid)
        for uid in overflow:
            slot = None
            for page_index in range(len(self._pages)):
                slot = self._first_empty(page_index)
                if slot is not None:
                    self._pages[page_index].cells[slot] = uid
                    break
            if slot is None:
                self._pages.append(OutputPage())
                self._pages[-1].cells[(0, 0)] = uid
            self._set_fragment(self._by_uid[uid].with_cell(slot or (0, 0)))
            moved += 1
        if moved:
            self._commit()
        return moved

    # ------------------------------------------------------------------ 撤销

    def snapshot(self) -> StoreSnapshot:
        return StoreSnapshot(
            fragments=dict(self._by_uid),
            pages=tuple(page.copy() for page in self._pages),
            next_uid=self._next_uid,
        )

    def restore(self, snapshot: StoreSnapshot) -> None:
        self._by_uid = dict(snapshot.fragments)
        self._pages = [page.copy() for page in snapshot.pages]
        self._next_uid = snapshot.next_uid
        self._commit()

    # ------------------------------------------------------------------ 工程

    def load_state(
        self,
        fragments: list[ClipFragment],
        pages: list[OutputPage] | None,
        grid: tuple[int, int] = (2, 2),
    ) -> None:
        """从工程/推导结果重建；pages 为 None 时按旧逻辑自动分页。"""
        self.set_grid(*grid)
        self._by_uid = {f.uid: f for f in fragments}
        if pages is None:
            from .export import pages_from_placements

            pages = pages_from_placements(fragments, self._rows, self._cols)
        self._pages = [page.copy() for page in pages]
        self._next_uid = max(self._by_uid, default=0) + 1
        self._commit()

    def set_fragments(self, fragments: Iterable[ClipFragment]) -> None:
        """兼容旧调用：整体替换片段，并按当前网格自动分页。"""
        items = list(fragments)
        self.load_state(items, None, (self._rows, self._cols))

    def clear(self) -> None:
        if not self._by_uid and not self._pages:
            return
        self._by_uid.clear()
        self._pages.clear()
        self._commit()

    def reset(self) -> None:
        """清空片段与页面（关闭工作区时使用），不发 changed 信号。"""
        self._by_uid.clear()
        self._pages.clear()
