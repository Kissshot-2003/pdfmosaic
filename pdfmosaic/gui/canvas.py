"""页面画布：显示当前页、框选、片段编辑。

场景坐标就是 pt（1 单位 = 1pt，左上原点），片段矩形直接就是 clip，
因此拖动/缩放/吸附的结果无需再做坐标换算。
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
)

from .snap import MOVE, reference_lines, snap_rect
from .state import ClipFragment, PageRef

MIN_ZOOM = 0.05
MAX_ZOOM = 20.0
MIN_SELECT_PT = 4.0
MIN_FRAGMENT_PT = 4.0
HANDLE_PT = 7.0          # 手柄半宽（scene 单位，随视图缩放换算，屏幕尺寸恒定）

_ACCENT = QColor("#1d4ed8")
_ACCENT_FILL = QColor(29, 78, 216, 34)
_BASE = QColor("#c2410c")
_BASE_FILL = QColor(194, 65, 12, 24)


def _make_paper(width: float, height: float) -> QGraphicsRectItem:
    paper = QGraphicsRectItem(QRectF(0, 0, width, height))
    paper.setBrush(QBrush(QColor("#ffffff")))
    paper.setPen(QPen(QColor("#c9d1d9"), 0.8))
    paper.setZValue(-2)
    return paper


class FragmentItem(QGraphicsItem):
    """一个片段矩形：绘制边框/序号/8 个手柄，提供命中测试。"""

    def __init__(self, index: int, clip, label: str = "") -> None:
        super().__init__()
        self.index = index
        self._rect = QRectF(clip[0], clip[1], clip[2] - clip[0], clip[3] - clip[1])
        self._selected = False
        self._h = HANDLE_PT
        self._label = label
        self.setAcceptedMouseButtons(Qt.NoButton)
        self.setZValue(10)

    # ------------------------------------------------------------------ 几何

    @property
    def rect(self) -> QRectF:
        return QRectF(self._rect)

    def set_rect(self, rect: QRectF) -> None:
        if rect == self._rect:
            return
        self.prepareGeometryChange()
        self._rect = QRectF(rect)
        self.update()

    def set_selected(self, selected: bool) -> None:
        if selected == self._selected:
            return
        self._selected = selected
        self.update()

    def set_handle_scale(self, view_scale: float) -> None:
        handle = HANDLE_PT / max(view_scale, 1e-3)
        if abs(handle - self._h) < 1e-3:
            return
        self.prepareGeometryChange()
        self._h = handle
        self.update()

    def set_label(self, text: str) -> None:
        self._label = text
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802 - Qt 接口
        margin = self._h * 1.2
        return self._rect.adjusted(-margin, -margin, margin, margin)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self._rect)
        for point in self._handle_points().values():
            path.addRect(self._handle_rect(point))
        return path

    def _handle_points(self) -> dict[str, QPointF]:
        r = self._rect
        cx = (r.left() + r.right()) / 2.0
        cy = (r.top() + r.bottom()) / 2.0
        return {
            "tl": QPointF(r.left(), r.top()),
            "t": QPointF(cx, r.top()),
            "tr": QPointF(r.right(), r.top()),
            "r": QPointF(r.right(), cy),
            "br": QPointF(r.right(), r.bottom()),
            "b": QPointF(cx, r.bottom()),
            "bl": QPointF(r.left(), r.bottom()),
            "l": QPointF(r.left(), cy),
        }

    def _handle_rect(self, point: QPointF) -> QRectF:
        half = self._h * 0.62
        return QRectF(point.x() - half, point.y() - half, half * 2, half * 2)

    def handle_at(self, pos: QPointF) -> str | None:
        tolerance = self._h * 1.15
        # 角优先，避免与边中点重叠时误判
        points = self._handle_points()
        for key in ("tl", "tr", "bl", "br", "t", "r", "b", "l"):
            point = points[key]
            if abs(pos.x() - point.x()) <= tolerance and abs(pos.y() - point.y()) <= tolerance:
                return key
        return None

    def contains_point(self, pos: QPointF) -> bool:
        return self._rect.contains(pos)

    # ------------------------------------------------------------------ 绘制

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        painter.setRenderHint(QPainter.Antialiasing, True)
        color = _ACCENT if self._selected else _BASE
        pen = QPen(color)
        pen.setWidthF(1.6 if self._selected else 1.2)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(QBrush(_ACCENT_FILL if self._selected else _BASE_FILL))
        painter.drawRect(self._rect)

        if self._selected:
            handle_pen = QPen(_ACCENT)
            handle_pen.setWidthF(1.2)
            handle_pen.setCosmetic(True)
            painter.setPen(handle_pen)
            painter.setBrush(QBrush(QColor("#ffffff")))
            for point in self._handle_points().values():
                painter.drawRect(self._handle_rect(point))

        font = QFont()
        font.setPointSizeF(9.0)
        painter.setFont(font)
        painter.setPen(QPen(QColor("#7c2d12")))
        painter.drawText(self._rect.topLeft() + QPointF(3, 12), self._label)


class _Drag:
    """一次拖动（移动或缩放手柄）的起始状态。"""

    __slots__ = ("index", "mode", "start", "rect")

    def __init__(self, index: int, mode: str, start: QPointF, rect) -> None:
        self.index = index
        self.mode = mode
        self.start = start
        self.rect = rect


class PageView(QGraphicsView):
    """页面视图。

    坐标：场景单位为 pt，左上原点。框选/拖动/缩放产生的矩形可直接作为 clip。
    """

    selectionMade = Signal(QRectF)          # 框选新片段
    fragmentClicked = Signal(int)           # 点中已有片段
    emptyClicked = Signal()                 # 点击空白
    geometryChanged = Signal(int, object)   # 拖动中（实时，不写状态）
    geometryCommitted = Signal(int, object)  # 松开（提交）
    nudgeRequested = Signal(int, float, float)  # 方向键微调

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setBackgroundBrush(QColor("#e8ecf1"))
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setFocusPolicy(Qt.StrongFocus)

        self._page: PageRef | None = None
        self._page_item = None
        self._items: list[FragmentItem] = []
        self._entries: list[tuple[int, ClipFragment]] = []
        self._selected: int | None = None

        self._rubber = None
        self._origin: QPointF | None = None
        self._drag: _Drag | None = None
        self._drag_preview = None
        self._panning = False
        self._fit_mode = True
        self._snap_enabled = True

    # ------------------------------------------------------------------ 页面

    @property
    def page(self) -> PageRef | None:
        return self._page

    @property
    def selected_index(self) -> int | None:
        return self._selected

    def set_page(
        self, page: PageRef, pixmap: QPixmap, fragments: list[tuple[int, ClipFragment]]
    ) -> None:
        self._page = page
        self._rubber = None
        self._origin = None
        self._drag = None
        self._items.clear()
        self._scene.clear()
        self._selected = None

        paper = _make_paper(page.width, page.height)
        self._scene.addItem(paper)

        item = self._scene.addPixmap(pixmap)
        item.setTransformationMode(Qt.SmoothTransformation)
        if pixmap.width() > 0:
            item.setScale(page.width / pixmap.width())
        item.setPos(0, 0)
        item.setZValue(-1)
        self._page_item = item

        self._scene.setSceneRect(QRectF(0, 0, page.width, page.height))
        self.set_fragments(fragments)
        self.fit_page()

    def show_hint(self, text: str) -> None:
        self._page = None
        self._page_item = None
        self._items.clear()
        self._entries.clear()
        self._selected = None
        self._rubber = None
        self._origin = None
        self._drag = None
        self._scene.clear()
        self._scene.setSceneRect(QRectF(0, 0, 480, 300))
        item = self._scene.addSimpleText(text)
        font = QFont()
        font.setPointSizeF(12)
        item.setFont(font)
        item.setBrush(QColor("#78808c"))
        rect = item.boundingRect()
        item.setPos((480 - rect.width()) / 2, (300 - rect.height()) / 2)
        self.fitInView(self._scene.sceneRect(), Qt.KeepAspectRatio)
        self._fit_mode = True

    def set_fragments(self, fragments: list[tuple[int, ClipFragment]]) -> None:
        """重建片段图形（保持选中索引）。"""
        for item in self._items:
            self._scene.removeItem(item)
        self._items = []
        self._entries = list(fragments)
        scale = self.transform().m11() or 1.0

        for index, fragment in fragments:
            label = str(index + 1)
            if fragment.rotate % 360:
                label += f" ↻{fragment.rotate % 360}°"
            if fragment.trim:
                label += " ✂"
            item = FragmentItem(index, fragment.clip, label)
            item.set_handle_scale(scale)
            self._scene.addItem(item)
            self._items.append(item)

        if self._selected is not None and not any(
            i == self._selected for i, _ in fragments
        ):
            self._selected = None
        self._apply_selection()

    def set_selected(self, index: int | None) -> None:
        self._selected = index
        self._apply_selection()

    def _apply_selection(self) -> None:
        for item in self._items:
            item.set_selected(item.index == self._selected)

    def update_fragment(self, index: int, clip) -> None:
        """实时更新某个片段的显示矩形（拖动过程中）。"""
        for item in self._items:
            if item.index == index:
                item.set_rect(QRectF(clip[0], clip[1], clip[2] - clip[0], clip[3] - clip[1]))
                return

    # ------------------------------------------------------------------ 缩放

    def scale_factor(self) -> float:
        return self.transform().m11() or 1.0

    def fit_page(self) -> None:
        if self._page is None:
            return
        self.fitInView(
            self._scene.sceneRect().adjusted(-12, -12, 12, 12), Qt.KeepAspectRatio
        )
        self._fit_mode = True
        self._sync_handles()

    def reset_zoom(self) -> None:
        self.resetTransform()
        self._fit_mode = False
        self._sync_handles()

    def set_zoom_scale(self, scale: float) -> None:
        scale = max(MIN_ZOOM, min(MAX_ZOOM, float(scale)))
        self.resetTransform()
        self.scale(scale, scale)
        self._fit_mode = False
        self._sync_handles()

    def zoom(self, factor: float) -> None:
        current = self.transform().m11()
        target = current * factor
        if not (MIN_ZOOM <= target <= MAX_ZOOM):
            return
        self.scale(factor, factor)
        self._fit_mode = False
        self._sync_handles()

    def _sync_handles(self) -> None:
        scale = self.scale_factor()
        for item in self._items:
            item.set_handle_scale(scale)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit_mode and self._page is not None:
            self.fit_page()
        else:
            self._sync_handles()

    def wheelEvent(self, event) -> None:
        # 滚轮直接缩放（以鼠标为中心）；Ctrl+滚轮同效
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.zoom(factor)
        event.accept()

    # ------------------------------------------------------------------ 吸附

    def set_snap_enabled(self, enabled: bool) -> None:
        self._snap_enabled = bool(enabled)

    def snap_enabled(self) -> bool:
        return self._snap_enabled

    def snap_threshold_pt(self) -> float:
        """屏幕 4px 换算成文档 pt，保证缩放后手感一致。"""
        from .snap import SNAP_PIXELS

        return SNAP_PIXELS / max(self.scale_factor(), 1e-3)

    # ------------------------------------------------------------------ 命中

    def _hit_fragment(self, scene_pos: QPointF):
        for item in reversed(self._items):
            handle = item.handle_at(scene_pos)
            if handle:
                return item, handle
        for item in reversed(self._items):
            if item.contains_point(scene_pos):
                return item, MOVE
        return None, None

    def _entry_clip(self, index: int):
        for i, fragment in self._entries:
            if i == index:
                return fragment.clip
        return None

    # ------------------------------------------------------------------ 鼠标

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or self._page is None:
            super().mousePressEvent(event)
            return
        self.setFocus(Qt.MouseFocusReason)
        if self._panning:
            super().mousePressEvent(event)
            return
        scene_pos = self.mapToScene(event.position().toPoint())

        item, mode = self._hit_fragment(scene_pos)
        if item is not None:
            self._drag = _Drag(item.index, mode, scene_pos, item.rect)
            self._selected = item.index
            self._apply_selection()
            self.fragmentClicked.emit(item.index)
            event.accept()
            return

        # 空白处：开始框选
        self._origin = scene_pos
        pen = QPen(_ACCENT)
        pen.setStyle(Qt.DashLine)
        pen.setWidthF(1.2)
        pen.setCosmetic(True)
        self._rubber = self._scene.addRect(QRectF(), pen, QBrush(QColor(37, 99, 235, 30)))
        self._rubber.setZValue(20)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        scene_pos = self.mapToScene(event.position().toPoint())
        if self._drag is not None:
            rect = self._rect_for_drag(scene_pos)
            self.update_fragment(self._drag.index, rect)
            self.geometryChanged.emit(self._drag.index, rect)
            event.accept()
            return
        if self._rubber is not None and self._origin is not None:
            self._rubber.setRect(self._clamped_rect(self._origin, scene_pos))
            event.accept()
            return
        # hover 光标
        if self._page is not None and not self._panning:
            item, mode = self._hit_fragment(scene_pos)
            if item is not None:
                cursors = {
                    "tl": Qt.SizeFDiagCursor,
                    "br": Qt.SizeFDiagCursor,
                    "tr": Qt.SizeBDiagCursor,
                    "bl": Qt.SizeBDiagCursor,
                    "l": Qt.SizeHorCursor,
                    "r": Qt.SizeHorCursor,
                    "t": Qt.SizeVerCursor,
                    "b": Qt.SizeVerCursor,
                    MOVE: Qt.SizeAllCursor,
                }
                self.setCursor(cursors.get(mode, Qt.ArrowCursor))
            else:
                self.setCursor(Qt.CrossCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            rect = self._rect_for_drag(scene_pos)
            index = self._drag.index
            self._drag = None
            self.update_fragment(index, rect)
            self.geometryCommitted.emit(index, rect)
            event.accept()
            return

        if self._rubber is not None and self._origin is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            rect = self._clamped_rect(self._origin, scene_pos)
            self._scene.removeItem(self._rubber)
            self._rubber = None
            self._origin = None
            if rect.width() >= MIN_SELECT_PT and rect.height() >= MIN_SELECT_PT:
                self.selectionMade.emit(rect)
            else:
                self.emptyClicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _clamped_rect(self, a: QPointF, b: QPointF) -> QRectF:
        if self._page is None:
            return QRectF()
        rect = QRectF(a, b).normalized()
        return rect.intersected(QRectF(0, 0, self._page.width, self._page.height))

    def _rect_for_drag(self, scene_pos: QPointF):
        """根据拖动模式计算新矩形，并应用边界、最小尺寸与吸附。"""
        drag = self._drag
        assert drag is not None
        page = self._page
        assert page is not None

        dx = scene_pos.x() - drag.start.x()
        dy = scene_pos.y() - drag.start.y()
        x0, y0, x1, y1 = drag.rect.x(), drag.rect.y(), drag.rect.right(), drag.rect.bottom()

        if drag.mode == MOVE:
            x0 += dx
            y0 += dy
            x1 += dx
            y1 += dy
        else:
            if drag.mode in ("l", "tl", "bl"):
                x0 = min(x0 + dx, x1 - MIN_FRAGMENT_PT)
            if drag.mode in ("r", "tr", "br"):
                x1 = max(x1 + dx, x0 + MIN_FRAGMENT_PT)
            if drag.mode in ("t", "tl", "tr"):
                y0 = min(y0 + dy, y1 - MIN_FRAGMENT_PT)
            if drag.mode in ("b", "bl", "br"):
                y1 = max(y1 + dy, y0 + MIN_FRAGMENT_PT)

        # 夹到页面内
        x0 = min(max(0.0, x0), page.width)
        x1 = min(max(0.0, x1), page.width)
        y0 = min(max(0.0, y0), page.height)
        y1 = min(max(0.0, y1), page.height)
        if x1 - x0 < MIN_FRAGMENT_PT:
            if drag.mode in ("l", "tl", "bl"):
                x0 = max(0.0, x1 - MIN_FRAGMENT_PT)
            else:
                x1 = min(page.width, x0 + MIN_FRAGMENT_PT)
        if y1 - y0 < MIN_FRAGMENT_PT:
            if drag.mode in ("t", "tl", "tr"):
                y0 = max(0.0, y1 - MIN_FRAGMENT_PT)
            else:
                y1 = min(page.height, y0 + MIN_FRAGMENT_PT)

        rect = (x0, y0, x1, y1)
        if self._snap_enabled:
            targets_x, targets_y = reference_lines(
                page.width,
                page.height,
                [(i, fragment.clip) for i, fragment in self._entries],
                exclude=drag.index,
            )
            rect = snap_rect(rect, drag.mode, targets_x, targets_y, self.snap_threshold_pt())
            x0, y0, x1, y1 = rect
            x0 = min(max(0.0, x0), page.width)
            x1 = min(max(0.0, x1), page.width)
            y0 = min(max(0.0, y0), page.height)
            y1 = min(max(0.0, y1), page.height)
            rect = (x0, y0, x1, y1)
        return rect

    # ------------------------------------------------------------------ 键盘

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key == Qt.Key_Space and not event.isAutoRepeat():
            self._panning = True
            self.setDragMode(QGraphicsView.ScrollHandDrag)
            self.setCursor(Qt.OpenHandCursor)
            event.accept()
            return
        if self._selected is not None and key in (
            Qt.Key_Left,
            Qt.Key_Right,
            Qt.Key_Up,
            Qt.Key_Down,
        ):
            step = 10.0 if event.modifiers() & Qt.ShiftModifier else 1.0
            dx = 0.0
            dy = 0.0
            if key == Qt.Key_Left:
                dx = -step
            elif key == Qt.Key_Right:
                dx = step
            elif key == Qt.Key_Up:
                dy = -step
            elif key == Qt.Key_Down:
                dy = step
            self.nudgeRequested.emit(self._selected, dx, dy)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self._panning = False
            self.setDragMode(QGraphicsView.NoDrag)
            self.unsetCursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    # ------------------------------------------------------------------ 测试辅助

    def commit_selection(self, rect: QRectF) -> None:
        """与鼠标松开走同一条提交路径（供测试/脚本使用）。"""
        if self._page is None:
            return
        rect = rect.intersected(QRectF(0, 0, self._page.width, self._page.height))
        if rect.width() >= MIN_SELECT_PT and rect.height() >= MIN_SELECT_PT:
            self.selectionMade.emit(rect)

    def drag_geometry(self, index: int, mode: str, offset) -> tuple:
        """测试辅助：按给定模式与位移计算新矩形（不产生鼠标事件）。"""
        for item in self._items:
            if item.index == index:
                self._drag = _Drag(index, mode, QPointF(0, 0), item.rect)
                try:
                    return self._rect_for_drag(QPointF(offset[0], offset[1]))
                finally:
                    self._drag = None
        return ()


class QGraphicsRectItemHelper:
    """创建页面白底矩形（避免在 view 里直接依赖 QGraphicsRectItem 的构造细节）。"""

    @staticmethod
    def make_paper(width: float, height: float):
        from PySide6.QtWidgets import QGraphicsRectItem

        paper = QGraphicsRectItem(QRectF(0, 0, width, height))
        paper.setBrush(QBrush(QColor("#ffffff")))
        paper.setPen(QPen(QColor("#c9d1d9"), 0.8))
        paper.setZValue(-2)
        return paper
