"""页面画布：显示当前页、缩放、鼠标框选。

场景坐标就是 pt（1 单位 = 1pt，左上原点），页面位图只做显示缩放，
因此框选得到的 QRectF 可以直接作为 clip 使用，不做任何坐标换算。
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsRectItem, QGraphicsScene, QGraphicsView

from .state import ClipFragment, PageRef

MIN_ZOOM = 0.05
MAX_ZOOM = 20.0
MIN_SELECT_PT = 4.0  # 小于 4pt 的拖动视为误触


class PageView(QGraphicsView):
    """页面视图。``selectionMade`` 发出的是场景坐标（pt）下的矩形。"""

    selectionMade = Signal(QRectF)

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

        self._page: PageRef | None = None
        self._page_item = None
        self._frag_items: list = []
        self._rubber: QGraphicsRectItem | None = None
        self._origin: QPointF | None = None
        self._fit_mode = True

    # ------------------------------------------------------------------ 页面

    @property
    def page(self) -> PageRef | None:
        return self._page

    def set_page(
        self, page: PageRef, pixmap: QPixmap, fragments: list[tuple[int, ClipFragment]]
    ) -> None:
        """换页：重建场景，位图缩放到 pt 尺寸，然后适应窗口。"""
        self._page = page
        self._rubber = None
        self._origin = None
        self._scene.clear()
        self._frag_items.clear()

        # 纸张底色（纯白），便于看清页面边界
        paper = QGraphicsRectItem(QRectF(0, 0, page.width, page.height))
        paper.setBrush(QBrush(QColor("#ffffff")))
        paper.setPen(QPen(QColor("#c9d1d9"), 0.8))
        paper.setZValue(-2)
        self._scene.addItem(paper)

        item = self._scene.addPixmap(pixmap)
        item.setTransformationMode(Qt.SmoothTransformation)
        if pixmap.width() > 0:
            item.setScale(page.width / pixmap.width())  # 1 scene unit = 1pt
        item.setPos(0, 0)
        item.setZValue(-1)
        self._page_item = item

        self._scene.setSceneRect(QRectF(0, 0, page.width, page.height))
        self.set_fragments(fragments)
        self.fit_page()

    def show_hint(self, text: str) -> None:
        """没有打开页面时的占位提示。"""
        self._page = None
        self._page_item = None
        self._frag_items.clear()
        self._rubber = None
        self._origin = None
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
        """重绘当前页上的片段框（不改变视图缩放）。"""
        for item in self._frag_items:
            self._scene.removeItem(item)
        self._frag_items.clear()
        if self._page is None:
            return

        rect_pen = QPen(QColor("#c2410c"))
        rect_pen.setWidthF(1.4)
        rect_pen.setCosmetic(True)
        fill = QBrush(QColor(194, 65, 12, 26))
        text_brush = QColor("#7c2d12")
        font = QFont()
        font.setPointSizeF(9)

        for index, fragment in fragments:
            x0, y0, x1, y1 = fragment.clip
            rect = QGraphicsRectItem(QRectF(x0, y0, x1 - x0, y1 - y0))
            rect.setPen(rect_pen)
            rect.setBrush(fill)
            rect.setZValue(10)
            self._scene.addItem(rect)
            self._frag_items.append(rect)

            label_text = str(index + 1)
            if fragment.rotate % 360:
                label_text += f" ↻{fragment.rotate % 360}°"
            label = self._scene.addSimpleText(label_text)
            label.setFont(font)
            label.setBrush(text_brush)
            label.setPos(x0 + 2, y0 + 1)
            label.setZValue(11)
            self._frag_items.append(label)

    # ------------------------------------------------------------------ 缩放

    def fit_page(self) -> None:
        if self._page is None:
            return
        self.fitInView(
            self._scene.sceneRect().adjusted(-12, -12, 12, 12), Qt.KeepAspectRatio
        )
        self._fit_mode = True

    def reset_zoom(self) -> None:
        """1 pt = 1 屏幕像素。"""
        self.resetTransform()
        self._fit_mode = False

    def zoom(self, factor: float) -> None:
        current = self.transform().m11()
        target = current * factor
        if not (MIN_ZOOM <= target <= MAX_ZOOM):
            return
        self.scale(factor, factor)
        self._fit_mode = False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit_mode and self._page is not None:
            self.fit_page()

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier:
            self.zoom(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)
            event.accept()
            return
        super().wheelEvent(event)

    # ------------------------------------------------------------------ 框选

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._page is not None:
            self._origin = self.mapToScene(event.position().toPoint())
            pen = QPen(QColor("#2563eb"))
            pen.setStyle(Qt.DashLine)
            pen.setWidthF(1.2)
            pen.setCosmetic(True)
            self._rubber = QGraphicsRectItem()
            self._rubber.setPen(pen)
            self._rubber.setBrush(QBrush(QColor(37, 99, 235, 30)))
            self._rubber.setZValue(20)
            self._scene.addItem(self._rubber)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._rubber is not None and self._origin is not None:
            current = self.mapToScene(event.position().toPoint())
            self._rubber.setRect(self._clamped_rect(self._origin, current))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._rubber is not None and self._origin is not None:
            current = self.mapToScene(event.position().toPoint())
            rect = self._clamped_rect(self._origin, current)
            self._scene.removeItem(self._rubber)
            self._rubber = None
            self._origin = None
            if rect.width() >= MIN_SELECT_PT and rect.height() >= MIN_SELECT_PT:
                self.selectionMade.emit(rect)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _clamped_rect(self, a: QPointF, b: QPointF) -> QRectF:
        """两点矩形并夹到页面范围内。"""
        if self._page is None:
            return QRectF()
        rect = QRectF(a, b).normalized()
        return rect.intersected(
            QRectF(0, 0, self._page.width, self._page.height)
        )

    def commit_selection(self, rect: QRectF) -> None:
        """供测试/脚本使用：与鼠标松开走同一条提交路径。"""
        rect = rect.intersected(
            QRectF(0, 0, self._page.width, self._page.height)
        ) if self._page else QRectF()
        if rect.width() >= MIN_SELECT_PT and rect.height() >= MIN_SELECT_PT:
            self.selectionMade.emit(rect)
