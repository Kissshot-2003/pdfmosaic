"""拼版预览：可编辑的页内微调（拖动/角缩放/双击重置/方向键/吸附）。

所有编辑直接写回 ``FragmentStore``（offset_dx/offset_dy/scale），并进入主窗口的
统一撤销栈；对话框提供「还原到打开预览时」按钮。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QGraphicsItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QVBoxLayout,
)

from ..geometry import target_rect
from ..model import Plan
from .snap import SNAP_PIXELS, reference_lines, snap_rect
from .thumbs import fragment_pixmap

MIN_SCALE = 0.2
MAX_SCALE = 3.0
HANDLE_PT = 7.0

_ACCENT = QColor("#1d4ed8")
_BASE = QColor("#c2410c")


class PreviewItem(QGraphicsItem):
    """预览中的片段：缩略图 + 边框 + 选中时 4 角手柄。"""

    def __init__(self, index: int, rect, pixmap: QPixmap, label: str) -> None:
        super().__init__()
        self.index = index
        self._rect = QRectF(*rect)
        self._pixmap = pixmap
        self._label = label
        self._selected = False
        self.setAcceptedMouseButtons(Qt.NoButton)
        self.setZValue(10)

    def set_rect(self, rect) -> None:
        if rect == self._rect:
            return
        self.prepareGeometryChange()
        self._rect = QRectF(*rect)
        self.update()

    @property
    def rect(self) -> QRectF:
        return QRectF(self._rect)

    def set_selected(self, selected: bool) -> None:
        if selected == self._selected:
            return
        self._selected = selected
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802
        return self._rect.adjusted(-HANDLE_PT * 2, -HANDLE_PT * 2, HANDLE_PT * 2, HANDLE_PT * 2)

    def _corners(self) -> dict[str, QPointF]:
        r = self._rect
        return {
            "tl": QPointF(r.left(), r.top()),
            "tr": QPointF(r.right(), r.top()),
            "bl": QPointF(r.left(), r.bottom()),
            "br": QPointF(r.right(), r.bottom()),
        }

    def handle_at(self, pos: QPointF) -> str | None:
        for key, point in self._corners().items():
            if abs(pos.x() - point.x()) <= HANDLE_PT + 3 and abs(pos.y() - point.y()) <= HANDLE_PT + 3:
                return key
        return None

    def contains_point(self, pos: QPointF) -> bool:
        return self._rect.contains(pos)

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        painter.setRenderHint(QPainter.Antialiasing, True)
        if not self._pixmap.isNull():
            painter.drawPixmap(
                self._rect, self._pixmap, QRectF(self._pixmap.rect())
            )
        pen = QPen(_ACCENT if self._selected else _BASE)
        pen.setWidthF(1.6 if self._selected else 1.0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(self._rect)

        if self._selected:
            painter.setBrush(QBrush(QColor("#ffffff")))
            for point in self._corners().values():
                half = HANDLE_PT / 2
                painter.drawRect(
                    QRectF(point.x() - half, point.y() - half, HANDLE_PT, HANDLE_PT)
                )

        font = QFont()
        font.setPointSizeF(9.0)
        painter.setFont(font)
        painter.setPen(QPen(QColor("#7c2d12")))
        painter.drawText(self._rect.topLeft() + QPointF(3, 12), self._label)


class PreviewView(QGraphicsView):
    """预览画布：场景单位 = pt。"""

    selectionChanged = Signal(int)
    transformChanged = Signal(int, float, float, float)  # index, dx, dy, scale
    editStarted = Signal()
    editFinished = Signal()
    nudgeRequested = Signal(int, float, float)
    resetRequested = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor("#e8ecf1"))
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setFocusPolicy(Qt.StrongFocus)

        self._page_w = 0.0
        self._page_h = 0.0
        self._items: list[PreviewItem] = []
        self._states: dict[int, dict] = {}
        self._selected: int | None = None
        self._drag = None

    # ------------------------------------------------------------------ 页面

    def set_page(self, page_w: float, page_h: float, entries) -> None:
        self._page_w = float(page_w)
        self._page_h = float(page_h)
        self._scene.clear()
        self._items = []
        self._states = {}
        self._selected = None
        self._drag = None

        paper = QGraphicsRectItem(QRectF(0, 0, page_w, page_h))
        paper.setBrush(QBrush(QColor("#ffffff")))
        paper.setPen(QPen(QColor("#c9d1d9"), 0.8))
        paper.setZValue(-2)
        self._scene.addItem(paper)

        for index, cell, dx, dy, scale, pixmap, label in entries:
            rect = target_rect(cell, dx, dy, scale)
            item = PreviewItem(index, rect, pixmap, label)
            self._scene.addItem(item)
            self._items.append(item)
            self._states[index] = {
                "cell": tuple(cell),
                "dx": dx,
                "dy": dy,
                "scale": scale,
                "item": item,
            }
        self._scene.setSceneRect(QRectF(0, 0, page_w, page_h))
        self.fitInView(
            self._scene.sceneRect().adjusted(-18, -18, 18, 18), Qt.KeepAspectRatio
        )

    def set_selected(self, index: int | None) -> None:
        self._selected = index
        for item in self._items:
            item.set_selected(item.index == index)

    @property
    def selected_index(self) -> int | None:
        return self._selected

    def state(self, index: int):
        st = self._states.get(index)
        if st is None:
            return None
        return st["cell"], st["dx"], st["dy"], st["scale"]

    def item_rect(self, index: int) -> QRectF:
        st = self._states.get(index)
        return QRectF(st["item"].rect) if st is not None else QRectF()

    def set_transform(self, index: int, dx: float, dy: float, scale: float) -> None:
        st = self._states.get(index)
        if st is None:
            return
        st["dx"], st["dy"], st["scale"] = dx, dy, scale
        st["item"].set_rect(target_rect(st["cell"], dx, dy, scale))

    # ------------------------------------------------------------------ 命中

    def _hit(self, pos: QPointF):
        for item in reversed(self._items):
            handle = item.handle_at(pos)
            if handle:
                return item, handle
        for item in reversed(self._items):
            if item.contains_point(pos):
                return item, "move"
        return None, None

    def _targets(self, exclude: int):
        others = [
            (index, (st["item"].rect.left(), st["item"].rect.top(),
                     st["item"].rect.right(), st["item"].rect.bottom()))
            for index, st in self._states.items()
            if index != exclude
        ]
        return reference_lines(self._page_w, self._page_h, others, exclude=None)

    def _snap_threshold(self) -> float:
        return SNAP_PIXELS / max(self.transform().m11(), 1e-3)

    # ------------------------------------------------------------------ 鼠标

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or not self._states:
            super().mousePressEvent(event)
            return
        self.setFocus(Qt.MouseFocusReason)
        pos = self.mapToScene(event.position().toPoint())
        item, mode = self._hit(pos)
        if item is None:
            self.set_selected(None)
            self.selectionChanged.emit(-1)
            super().mousePressEvent(event)
            return
        st = self._states[item.index]
        self._drag = {
            "index": item.index,
            "mode": mode,
            "start": pos,
            "dx": st["dx"],
            "dy": st["dy"],
            "scale": st["scale"],
            "cell": st["cell"],
        }
        self.set_selected(item.index)
        self.selectionChanged.emit(item.index)
        self.editStarted.emit()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is None:
            super().mouseMoveEvent(event)
            return
        pos = self.mapToScene(event.position().toPoint())
        drag = self._drag
        index = drag["index"]
        st = self._states[index]
        cell = drag["cell"]

        if drag["mode"] == "move":
            dx = pos.x() - drag["start"].x()
            dy = pos.y() - drag["start"].y()
            raw = target_rect(cell, drag["dx"] + dx, drag["dy"] + dy, st["scale"])
            targets_x, targets_y = self._targets(index)
            snapped = snap_rect(raw, "move", targets_x, targets_y, self._snap_threshold())
            new_dx = (snapped[0] + snapped[2]) / 2.0 - (cell[0] + cell[2]) / 2.0
            new_dy = (snapped[1] + snapped[3]) / 2.0 - (cell[1] + cell[3]) / 2.0
            self.set_transform(index, new_dx, new_dy, st["scale"])
            self.transformChanged.emit(index, new_dx, new_dy, st["scale"])
        else:
            center = QPointF(
                (cell[0] + cell[2]) / 2.0 + st["dx"],
                (cell[1] + cell[3]) / 2.0 + st["dy"],
            )
            start_dist = math.hypot(
                drag["start"].x() - center.x(), drag["start"].y() - center.y()
            )
            dist = math.hypot(pos.x() - center.x(), pos.y() - center.y())
            factor = dist / max(start_dist, 1e-3)
            new_scale = min(MAX_SCALE, max(MIN_SCALE, drag["scale"] * factor))
            self.set_transform(index, st["dx"], st["dy"], new_scale)
            self.transformChanged.emit(index, st["dx"], st["dy"], new_scale)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag is not None:
            self._drag = None
            self.editFinished.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        pos = self.mapToScene(event.position().toPoint())
        item, _mode = self._hit(pos)
        if item is not None:
            self.resetRequested.emit(item.index)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:
        if self._selected is not None and event.key() in (
            Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down
        ):
            step = 10.0 if event.modifiers() & Qt.ShiftModifier else 1.0
            dx = dy = 0.0
            if event.key() == Qt.Key_Left:
                dx = -step
            elif event.key() == Qt.Key_Right:
                dx = step
            elif event.key() == Qt.Key_Up:
                dy = -step
            else:
                dy = step
            self.nudgeRequested.emit(self._selected, dx, dy)
            event.accept()
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event) -> None:
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)
        event.accept()

    # ------------------------------------------------------------------ 测试辅助

    def drag_transform(self, index: int, mode: str, offset) -> tuple:
        """按给定模式与位移计算并应用变换（不产生鼠标事件）。"""
        st = self._states.get(index)
        if st is None:
            return ()
        cell = st["cell"]
        start = QPointF(cell[0], cell[1])
        pos = QPointF(start.x() + offset[0], start.y() + offset[1])
        if mode == "move":
            raw = target_rect(cell, st["dx"] + offset[0], st["dy"] + offset[1], st["scale"])
            targets_x, targets_y = self._targets(index)
            snapped = snap_rect(raw, "move", targets_x, targets_y, self._snap_threshold())
            new_dx = (snapped[0] + snapped[2]) / 2.0 - (cell[0] + cell[2]) / 2.0
            new_dy = (snapped[1] + snapped[3]) / 2.0 - (cell[1] + cell[3]) / 2.0
            self.set_transform(index, new_dx, new_dy, st["scale"])
            self.transformChanged.emit(index, new_dx, new_dy, st["scale"])
            return new_dx, new_dy, st["scale"]
        center = QPointF((cell[0] + cell[2]) / 2 + st["dx"], (cell[1] + cell[3]) / 2 + st["dy"])
        dist = math.hypot(pos.x() - center.x(), pos.y() - center.y())
        new_scale = min(MAX_SCALE, max(MIN_SCALE, dist / max(1.0, abs(cell[2] - cell[0]) / 2)))
        self.set_transform(index, st["dx"], st["dy"], new_scale)
        self.transformChanged.emit(index, st["dx"], st["dy"], new_scale)
        return st["dx"], st["dy"], new_scale


class LayoutPreviewDialog(QDialog):
    """可编辑的拼版预览：编辑写回 store，并提供「还原到打开预览时」。"""

    def __init__(
        self,
        plan: Plan,
        sources,
        parent=None,
        store=None,
        documents=None,
        host=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("拼版预览（可编辑）")
        self.resize(820, 940)
        self.approved = False
        self._plan = plan
        self._sources = list(sources)
        self._store = store
        self._documents = documents or []
        self._host = host
        self._page = 1
        self._thumbs: dict[int, QPixmap] = {}
        self._snapshot = store.snapshot() if store is not None else None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(8)

        self.title = QLabel()
        self.title.setStyleSheet("font-size: 15px; font-weight: 600;")
        layout.addWidget(self.title)

        self.info = QLabel("拖动片段移动；拖四角缩放；双击重置；方向键微调（Shift 10pt）")
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#4b5563;")
        layout.addWidget(self.info)

        self.view = PreviewView()
        layout.addWidget(self.view, 1)

        nav = QHBoxLayout()
        self.btn_prev = QPushButton("上一页")
        self.btn_next = QPushButton("下一页")
        self.page_label = QLabel("—")
        self.page_label.setAlignment(Qt.AlignCenter)
        nav.addWidget(self.btn_prev)
        nav.addStretch(1)
        nav.addWidget(self.page_label)
        nav.addStretch(1)
        nav.addWidget(self.btn_next)
        layout.addLayout(nav)

        buttons = QDialogButtonBox()
        self.btn_restore = buttons.addButton("还原到打开预览时", QDialogButtonBox.ResetRole)
        self.btn_export = buttons.addButton("导出 PDF…", QDialogButtonBox.AcceptRole)
        self.btn_close = buttons.addButton("关闭", QDialogButtonBox.RejectRole)
        self.btn_export.setDefault(True)
        layout.addWidget(buttons)

        self.btn_prev.clicked.connect(lambda: self._goto(self._page - 1))
        self.btn_next.clicked.connect(lambda: self._goto(self._page + 1))
        self.btn_restore.clicked.connect(self._restore)
        self.btn_export.clicked.connect(self._accept_export)
        self.btn_close.clicked.connect(self.reject)

        self.view.selectionChanged.connect(self._on_selection)
        self.view.transformChanged.connect(self._on_transform_changed)
        self.view.editStarted.connect(self._on_edit_started)
        self.view.editFinished.connect(self._on_edit_finished)
        self.view.nudgeRequested.connect(self._on_nudge)
        self.view.resetRequested.connect(self._on_reset)

        if self._store is None:
            self.info.setText("只读预览（未提供工程状态）")
        self._goto(1)

    # ------------------------------------------------------------------ 页面

    def _page_count(self) -> int:
        if self._store is not None and self._store.pages:
            return len(self._store.pages)
        return max(1, self._plan.page_count)

    def _goto(self, page: int) -> None:
        page = max(1, min(page, self._page_count()))
        self._page = page
        self._load_page(page)

    def _load_page(self, page: int) -> None:
        grid = self._plan.grid
        entries = []
        if self._store is not None and page - 1 < len(self._store.pages):
            for (row, col), fragment in self._store.fragments_on_page(page - 1):
                index = self._fragment_index(fragment.uid)
                if index is None:
                    continue
                cell = grid.cell_rect(row, col)
                entries.append(
                    (
                        index,
                        cell,
                        fragment.offset_dx,
                        fragment.offset_dy,
                        fragment.scale,
                        self._thumb(fragment),
                        str(index + 1),
                    )
                )
        self.view.set_page(grid.paper_w, grid.paper_h, entries)
        self.title.setText(
            f"拼版预览：第 {page} / {self._page_count()} 页 · "
            f"{grid.paper_name} {grid.paper_w:.0f}×{grid.paper_h:.0f} pt"
        )
        self.page_label.setText(f"第 {page} / {self._page_count()} 页")
        self.btn_prev.setEnabled(page > 1)
        self.btn_next.setEnabled(page < self._page_count())
        self._on_selection(-1)

    def _fragment_index(self, uid: int):
        if self._store is None:
            return None
        for index, fragment in enumerate(self._store.fragments):
            if fragment.uid == uid:
                return index
        return None

    def _thumb(self, fragment) -> QPixmap:
        if fragment.uid in self._thumbs:
            return self._thumbs[fragment.uid]
        doc = next(
            (d for d in self._documents if d.uid == fragment.page.doc_uid), None
        )
        if doc is None:
            return QPixmap()
        pix = fragment_pixmap(doc.source, fragment, width=180)
        self._thumbs[fragment.uid] = pix
        return pix

    # ------------------------------------------------------------------ 编辑

    def _on_selection(self, index: int) -> None:
        if index < 0:
            self.info.setText(
                "拖动片段移动；拖四角缩放；双击重置；方向键微调（Shift 10pt）"
            )
            return
        state = self.view.state(index)
        if state is None:
            return
        cell, dx, dy, scale = state
        rect = target_rect(cell, dx, dy, scale)
        self.info.setText(
            f"片段 {index + 1}：rect ({rect[0]:.0f},{rect[1]:.0f})-"
            f"({rect[2]:.0f},{rect[3]:.0f}) · 偏移 ({dx:+.0f},{dy:+.0f}) pt · "
            f"缩放 ×{scale:.2f}"
        )

    def _on_edit_started(self) -> None:
        if self._host is not None:
            self._host.preview_push_undo()

    def _on_transform_changed(self, index: int, dx: float, dy: float, scale: float) -> None:
        if self._store is not None:
            self._store.set_transform(index, dx, dy, scale, notify=False)
        self._on_selection(index)

    def _on_edit_finished(self) -> None:
        if self._store is not None:
            self._store.notify_changed()
        index = self.view.selected_index
        self._on_selection(index if index is not None else -1)

    def _on_nudge(self, index: int, dx: float, dy: float) -> None:
        state = self.view.state(index)
        if state is None or self._store is None:
            return
        _cell, ox, oy, scale = state
        if self._host is not None:
            self._host.preview_push_undo()
        self._store.set_transform(index, ox + dx, oy + dy, scale)
        self.view.set_transform(index, ox + dx, oy + dy, scale)
        self._on_selection(index)

    def _on_reset(self, index: int) -> None:
        if self._store is None:
            return
        if self._host is not None:
            self._host.preview_push_undo()
        self._store.reset_transform(index)
        self.view.set_transform(index, 0.0, 0.0, 1.0)
        self.view.set_selected(index)
        self._on_selection(index)

    def _restore(self) -> None:
        if self._store is None or self._snapshot is None:
            return
        self._store.restore(self._snapshot)
        self._load_page(self._page)
        self.info.setText("已还原到打开预览时的状态")

    # ------------------------------------------------------------------ 导出

    def _accept_export(self) -> None:
        self.approved = True
        self.accept()
