"""主窗口：文档/页面树、页面画布、片段列表、版式、工程与导出。"""

from __future__ import annotations

import os
import shutil
import tempfile
import time

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)

from ..engine import (
    PdfMosaicError,
    Reporter,
    SourceDoc,
    close_sources,
    compose,
    open_source,
    render_preview,
    save_document,
)
from ..geometry import Grid, ParameterError
from ..model import Plan
from ..templates import list_templates, save_template, user_dir
from .batch_dialog import BatchDialog
from .canvas import PageView
from .export import build_grid, build_plan, export_pdf, overflow_count
from .layout_preview import LayoutPreviewDialog
from .preview import ExportPreviewDialog
from .project import (
    EXTENSION as PROJECT_EXTENSION,
    LEGACY_EXTENSION as LEGACY_PROJECT_EXTENSION,
    ProjectError,
    build_project,
    read_project,
    write_project,
)
from .relocate import MissingFilesDialog
from .state import (
    ClipFragment,
    DocumentItem,
    FragmentStore,
    OutputPage,
    PageRef,
)
from .thumbs import fragment_pixmap, safe_render_page

APP_VERSION = "2.3.0"
WINDOW_TITLE = "PDFMosaic V2.3"


def _as_project_path(path: str) -> str:
    """把任意后缀的工程路径规范成 .pdfmosaic（旧 .pdfcut 也不覆盖原文件）。"""
    if path.lower().endswith(PROJECT_EXTENSION):
        return path
    root, ext = os.path.splitext(path)
    if ext.lower() == LEGACY_PROJECT_EXTENSION:
        return root + PROJECT_EXTENSION
    return path + PROJECT_EXTENSION

HINT_TEXT = "打开 PDF（Ctrl+O 或拖入窗口）后，在页面上拖动框选片段"


class PageListWidget(QListWidget):
    """输出页列表：拖动排序时只发信号，由 store 统一移动；自绘插入指示线。"""

    pageMoveRequested = Signal(int, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._drag_row = -1
        self._drop_row = -1
        self._drop_after = False
        self._dragging = False

    def startDrag(self, actions) -> None:  # noqa: N802 - Qt 接口
        self._drag_row = self.currentRow()
        self._dragging = True
        self._drop_row = -1
        super().startDrag(actions)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        super().dragMoveEvent(event)
        pos = event.position().toPoint()
        index = self.indexAt(pos)
        if index.isValid():
            rect = self.visualRect(index)
            self._drop_row = index.row()
            self._drop_after = pos.y() > rect.center().y()
        else:
            self._drop_row = self.count()
            self._drop_after = True
        self.viewport().update()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._dragging = False
        self._drop_row = -1
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        source = self._drag_row if self._drag_row >= 0 else self.currentRow()
        if self._drop_row >= self.count():
            target = self.count() - 1
        elif self._drop_row >= 0:
            target = self._drop_row + (1 if self._drop_after else 0)
            target = min(target, self.count() - 1)
        else:
            target = self.count() - 1
        if target > source:
            target -= 1
        self._dragging = False
        self._drop_row = -1
        self.viewport().update()
        event.ignore()
        if source >= 0 and target >= 0 and source != target:
            self.pageMoveRequested.emit(source, target)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if not self._dragging or self._drop_row < 0:
            return
        painter = QPainter(self.viewport())
        pen = QPen(QColor("#2563eb"))
        pen.setWidth(3)
        painter.setPen(pen)
        if self._drop_row >= self.count():
            y = self.viewport().height() - 2
            left, right = 4, self.viewport().width() - 4
        else:
            rect = self.visualRect(self.model().index(self._drop_row, 0))
            y = rect.bottom() + 1 if self._drop_after else rect.top() - 1
            left, right = rect.left(), rect.right()
        painter.drawLine(left, y, right, y)


class PageTreeWidget(QTreeWidget):
    """源页树：拖动排序只发信号，由 MainWindow 重排文档页顺序。"""

    sourcePageMoved = Signal(int, int, int)  # doc_uid, from_order, to_order

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt 接口
        item = self.currentItem()
        if item is None or item.parent() is None:
            event.ignore()
            return
        parent = item.parent()
        doc_uid = item.data(0, Qt.UserRole + 1)
        target = self.itemAt(event.position().toPoint())
        if target is None:
            to_order = parent.childCount() - 1
        else:
            target_parent = target.parent()
            if target_parent is not parent:
                event.ignore()
                return
            to_order = target_parent.indexOfChild(target)
        from_order = parent.indexOfChild(item)
        if to_order > from_order:
            to_order -= 1
        event.ignore()
        if doc_uid is None or to_order < 0 or from_order == to_order:
            return
        self.sourcePageMoved.emit(int(doc_uid), from_order, to_order)


class MoveToPageDialog(QDialog):
    """选择目标输出页与格位。"""

    def __init__(self, page_count: int, rows: int, cols: int, current: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("移动到页")
        self.resize(320, 200)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        form = QFormLayout()

        self.page_combo = QComboBox()
        for index in range(page_count):
            self.page_combo.addItem(f"第 {index + 1} 页", index)
        self.page_combo.setCurrentIndex(max(0, min(current, page_count - 1)))
        form.addRow("目标页", self.page_combo)

        self.row_spin = QSpinBox()
        self.row_spin.setRange(0, max(0, rows - 1))
        self.col_spin = QSpinBox()
        self.col_spin.setRange(0, max(0, cols - 1))
        form.addRow("行", self.row_spin)
        form.addRow("列", self.col_spin)
        layout.addLayout(form)

        tip = QLabel("目标格已有片段时会与它交换位置。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#6b7280;")
        layout.addWidget(tip)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> tuple[int, int, int]:
        return (
            int(self.page_combo.currentData()),
            self.row_spin.value(),
            self.col_spin.value(),
        )

STYLE = """
QGroupBox {
    font-weight: 600;
    border: 1px solid #d8dee6;
    border-radius: 6px;
    margin-top: 10px;
    padding-top: 12px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: #3b4452;
}
QListWidget, QTreeWidget {
    background: #ffffff;
    border: 1px solid #d8dee6;
    border-radius: 6px;
}
QListWidget::item:selected, QTreeWidget::item:selected {
    background: #dbeafe;
    color: #1e3a5f;
}
QTabWidget::pane { border: 1px solid #d8dee6; border-radius: 6px; }
QPushButton#export {
    background: #2563eb;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 10px;
    font-weight: 600;
    font-size: 14px;
}
QPushButton#export:disabled { background: #c7d2fe; }
QLabel#cellInfo { color: #4b5563; }
QLabel#warn { color: #b91c1c; }
QLabel#conflict { color: #b45309; }
"""


class MainWindow(QMainWindow):
    """V1.5 GUI：固定网格 + 框选 + 工程文件 + 旋转/目标格 + 拼版预览。"""

    PAGE_DPI = 150       # 画布显示用的页面位图分辨率（仅显示，导出为矢量）
    THUMB_WIDTH = 96     # 左侧页缩略图宽度（px）
    FRAG_THUMB = 72      # 右侧片段缩略图宽度（px）
    MAX_UNDO = 100

    def __init__(self, parent=None) -> None:
        super().__init__(parent)

        self.documents: list[DocumentItem] = []
        self.store = FragmentStore(self)
        self.current_page: PageRef | None = None
        self._selected_uid: int | None = None
        self.dirty = False
        self.project_path: str | None = None

        self._next_uid = 1
        self._owned_sources: list[SourceDoc] = []   # 打开过的文档（关闭工作区时统一释放）
        self._history: list[tuple] = []   # (documents, StoreSnapshot, pages_order, layout, kind)
        self._redo: list[tuple] = []
        self._suppress_dirty = False
        self._default_trim = False
        self._templates = []
        self._page_thumb_cache: dict[tuple, QPixmap] = {}
        self._page_thumb_render_count = 0

        self._layout: tuple[str, int, int, float, float] | None = None
        self._layout_grid: Grid | None = None
        self._last_reflow_moved = 0
        self._temporary_until = 0.0
        self._page_thumb_cache: dict[tuple[int, int], QPixmap] = {}
        self._frag_thumb_cache: dict[tuple, QPixmap] = {}

        self.setWindowTitle(WINDOW_TITLE)
        self.resize(1460, 920)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)

        self._build_actions()
        self._build_ui()
        self._connect()
        self._on_layout_changed()
        self._update_actions()
        self._update_title()
        self._update_status()
        self.canvas.show_hint(HINT_TEXT)
        self._refresh_page_panel()
        self._refresh_templates()

    # ------------------------------------------------------------------ 构建

    def _build_actions(self) -> None:
        self.act_open = QAction("打开 PDF…", self)
        self.act_open.setShortcut(QKeySequence.StandardKey.Open)

        self.act_open_project = QAction("打开工程…", self)
        self.act_open_project.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.act_batch = QAction("批量处理…", self)
        self.act_batch.setShortcut(QKeySequence("Ctrl+B"))
        self.act_save_project = QAction("保存工程", self)
        self.act_save_project.setShortcut(QKeySequence.StandardKey.Save)
        self.act_save_project_as = QAction("工程另存为…", self)
        self.act_save_project_as.setShortcut(QKeySequence("Ctrl+Shift+S"))

        self.act_export = QAction("导出 PDF…", self)
        self.act_export.setShortcut(QKeySequence("Ctrl+E"))
        self.act_preview = QAction("预览拼版…", self)
        self.act_preview.setShortcut(QKeySequence("Ctrl+P"))

        self.act_undo = QAction("撤销", self)
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_redo = QAction("重做", self)
        self.act_redo.setShortcuts(
            [QKeySequence.StandardKey.Redo, QKeySequence("Ctrl+Shift+Z")]
        )
        self.act_rotate = QAction("旋转片段 90°", self)
        self.act_rotate.setShortcut(QKeySequence("R"))
        self.act_delete_fragment = QAction("删除选中片段", self)
        self.act_delete_fragment.setShortcuts(
            [QKeySequence("Delete"), QKeySequence("Backspace")]
        )
        self.act_snap = QAction("吸附", self)
        self.act_snap.setCheckable(True)
        self.act_snap.setChecked(True)
        self.act_snap.setShortcut(QKeySequence("Ctrl+Shift+A"))
        self.act_snap.setToolTip("拖动/缩放时吸附到页面边、中心线与其它片段（Ctrl+Shift+A）")

        self.act_close_all = QAction("关闭全部文档", self)
        self.act_quit = QAction("退出", self)
        self.act_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self.act_about = QAction("关于 PDFMosaic", self)

        menubar = self.menuBar()

        file_menu = menubar.addMenu("文件")
        file_menu.addAction(self.act_open)
        file_menu.addAction(self.act_batch)
        file_menu.addAction(self.act_open_project)
        file_menu.addSeparator()
        file_menu.addAction(self.act_save_project)
        file_menu.addAction(self.act_save_project_as)
        file_menu.addSeparator()
        file_menu.addAction(self.act_preview)
        file_menu.addAction(self.act_export)
        file_menu.addSeparator()
        file_menu.addAction(self.act_close_all)
        file_menu.addSeparator()
        file_menu.addAction(self.act_quit)

        edit_menu = menubar.addMenu("编辑")
        edit_menu.addAction(self.act_undo)
        edit_menu.addAction(self.act_redo)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_rotate)
        edit_menu.addAction(self.act_delete_fragment)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_snap)

        help_menu = menubar.addMenu("帮助")
        help_menu.addAction(self.act_about)

        toolbar = QToolBar("主工具栏", self)
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(16, 16))
        toolbar.addAction(self.act_open)
        toolbar.addAction(self.act_batch)
        toolbar.addAction(self.act_open_project)
        toolbar.addAction(self.act_save_project)
        toolbar.addSeparator()
        toolbar.addAction(self.act_preview)
        toolbar.addAction(self.act_export)
        toolbar.addSeparator()
        toolbar.addAction(self.act_undo)
        toolbar.addAction(self.act_redo)
        toolbar.addAction(self.act_snap)
        self.addToolBar(toolbar)

    def _build_ui(self) -> None:
        # ---- 左：文档 / 页面树
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(8, 8, 8, 8)
        left_layout.setSpacing(6)
        doc_label = QLabel("文档 / 页面")
        doc_label.setStyleSheet("color:#3b4452;font-weight:600;")
        self.tree = PageTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(self.THUMB_WIDTH, self.THUMB_WIDTH))
        self.tree.setAnimated(True)
        self.tree.setMinimumWidth(280)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.setDragDropMode(QAbstractItemView.InternalMove)
        self.tree.setDefaultDropAction(Qt.MoveAction)
        self.tree.setDragEnabled(True)
        self.tree.setDropIndicatorShown(True)
        left_layout.addWidget(doc_label)
        left_layout.addWidget(self.tree, 1)

        # ---- 中：画布 + 工具条
        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(0)

        bar = QWidget()
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(10, 6, 10, 6)
        self.page_label = QLabel("未打开页面")
        self.page_label.setStyleSheet("color:#3b4452;")
        bar_layout.addWidget(self.page_label)
        bar_layout.addStretch(1)
        self.btn_fit = QPushButton("适应窗口")
        self.btn_actual = QPushButton("100%")
        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_out = QPushButton("−")
        for btn in (self.btn_fit, self.btn_actual, self.btn_zoom_out, self.btn_zoom_in):
            btn.setFixedHeight(26)
            bar_layout.addWidget(btn)
        center_layout.addWidget(bar)

        self.canvas = PageView()
        center_layout.addWidget(self.canvas, 1)

        # ---- 右：片段 + 版式 + 导出
        right = QWidget()
        right.setMinimumWidth(340)
        right.setMaximumWidth(450)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 8, 8, 8)
        right_layout.setSpacing(8)

        frag_group = QGroupBox("片段")
        frag_layout = QVBoxLayout(frag_group)
        frag_layout.setContentsMargins(8, 8, 8, 8)
        self.frag_list = QListWidget()
        self.frag_list.setIconSize(QSize(self.FRAG_THUMB, self.FRAG_THUMB))
        self.frag_list.setWordWrap(True)
        self.frag_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.frag_list.setContextMenuPolicy(Qt.CustomContextMenu)
        frag_layout.addWidget(self.frag_list, 1)

        btn_row = QHBoxLayout()
        self.btn_up = QPushButton("上移")
        self.btn_down = QPushButton("下移")
        self.btn_remove = QPushButton("删除")
        self.btn_clear = QPushButton("清空")
        for btn in (self.btn_up, self.btn_down, self.btn_remove, self.btn_clear):
            btn.setFixedHeight(26)
            btn_row.addWidget(btn)
        frag_layout.addLayout(btn_row)

        prop_row = QHBoxLayout()
        self.btn_rotate = QPushButton("旋转 90°")
        self.btn_rotate.setToolTip("顺时针旋转选中片段（快捷键 R）")
        self.btn_rotate.setFixedHeight(26)
        self.chk_auto = QCheckBox("自动填格")
        self.chk_auto.setToolTip("取消勾选后可手动指定目标行/列")
        self.cell_row = QSpinBox()
        self.cell_row.setRange(0, 9)
        self.cell_row.setPrefix("行 ")
        self.cell_col = QSpinBox()
        self.cell_col.setRange(0, 9)
        self.cell_col.setPrefix("列 ")
        for widget in (self.cell_row, self.cell_col):
            widget.setFixedWidth(66)
            widget.setFixedHeight(26)
        prop_row.addWidget(self.btn_rotate)
        prop_row.addWidget(self.chk_auto)
        prop_row.addWidget(self.cell_row)
        prop_row.addWidget(self.cell_col)
        prop_row.addStretch(1)
        frag_layout.addLayout(prop_row)

        geom = QGridLayout()
        geom.setHorizontalSpacing(6)
        geom.setVerticalSpacing(4)
        self.spin_x0 = self._make_geometry_spin("x0")
        self.spin_x1 = self._make_geometry_spin("x1")
        self.spin_y0 = self._make_geometry_spin("y0")
        self.spin_y1 = self._make_geometry_spin("y1")
        geom.addWidget(self.spin_x0, 0, 0)
        geom.addWidget(self.spin_x1, 0, 1)
        geom.addWidget(self.spin_y0, 1, 0)
        geom.addWidget(self.spin_y1, 1, 1)
        frag_layout.addLayout(geom)

        trim_row = QHBoxLayout()
        self.chk_trim = QCheckBox("旋转后裁剪留白")
        self.chk_trim.setToolTip("按内容包围盒（留 2pt 余量）裁剪，再等比放入目标格")
        self.btn_trim_all = QPushButton("应用到全部")
        self.btn_trim_all.setFixedHeight(26)
        trim_row.addWidget(self.chk_trim)
        trim_row.addStretch(1)
        trim_row.addWidget(self.btn_trim_all)
        frag_layout.addLayout(trim_row)

        transform_row = QHBoxLayout()
        self.spin_dx = self._make_transform_spin("dx ", -1000.0, 1000.0, 1.0, 1)
        self.spin_dy = self._make_transform_spin("dy ", -1000.0, 1000.0, 1.0, 1)
        self.spin_scale = self._make_transform_spin("×", 0.2, 3.0, 0.05, 2)
        self.btn_reset_transform = QPushButton("重置位置/缩放")
        self.btn_reset_transform.setFixedHeight(26)
        transform_row.addWidget(self.spin_dx)
        transform_row.addWidget(self.spin_dy)
        transform_row.addWidget(self.spin_scale)
        transform_row.addWidget(self.btn_reset_transform)
        frag_layout.addLayout(transform_row)

        page_group = QGroupBox("输出页")
        page_layout = QVBoxLayout(page_group)
        page_layout.setContentsMargins(8, 8, 8, 8)
        self.page_list = PageListWidget()
        self.page_list.setIconSize(QSize(112, 150))
        self.page_list.setWordWrap(True)
        self.page_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.page_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.page_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.page_list.setDefaultDropAction(Qt.MoveAction)
        self.page_list.setDragEnabled(True)
        page_layout.addWidget(self.page_list, 1)

        page_btn_row = QHBoxLayout()
        self.btn_page_dup = QPushButton("复制页")
        self.btn_page_blank = QPushButton("空白页")
        self.btn_page_up = QPushButton("上移")
        self.btn_page_down = QPushButton("下移")
        self.btn_page_del = QPushButton("删除页")
        for btn in (
            self.btn_page_dup,
            self.btn_page_blank,
            self.btn_page_up,
            self.btn_page_down,
            self.btn_page_del,
        ):
            btn.setFixedHeight(26)
            page_btn_row.addWidget(btn)
        page_layout.addLayout(page_btn_row)

        self.tabs = QTabWidget()
        self.tabs.addTab(frag_group, "片段")
        self.tabs.addTab(page_group, "页面")
        right_layout.addWidget(self.tabs, 1)

        layout_group = QGroupBox("版式")
        form = QFormLayout(layout_group)
        form.setContentsMargins(10, 8, 10, 8)

        template_row = QHBoxLayout()
        self.template_combo = QComboBox()
        self.template_combo.setToolTip("选择模板立即应用纸张/网格/边距/间距/吸附")
        self.btn_save_template = QPushButton("另存为模板…")
        self.btn_save_template.setFixedHeight(26)
        template_row.addWidget(self.template_combo, 1)
        template_row.addWidget(self.btn_save_template)
        form.addRow("模板", template_row)

        self.paper_combo = QComboBox()
        for name in ("A4", "A3", "A5", "B5", "Letter", "Legal"):
            self.paper_combo.addItem(name)
        form.addRow("纸张", self.paper_combo)

        grid_row = QWidget()
        grid_layout = QHBoxLayout(grid_row)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_spin = QSpinBox()
        self.rows_spin.setRange(1, 10)
        self.rows_spin.setValue(2)
        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 10)
        self.cols_spin.setValue(2)
        grid_layout.addWidget(self.rows_spin)
        grid_layout.addWidget(QLabel("×"))
        grid_layout.addWidget(self.cols_spin)
        grid_layout.addStretch(1)
        form.addRow("网格（行×列）", grid_row)

        self.margin_spin = QDoubleSpinBox()
        self.margin_spin.setRange(0, 300)
        self.margin_spin.setDecimals(1)
        self.margin_spin.setValue(24)
        self.margin_spin.setSuffix(" pt")
        form.addRow("边距", self.margin_spin)

        self.gap_spin = QDoubleSpinBox()
        self.gap_spin.setRange(0, 200)
        self.gap_spin.setDecimals(1)
        self.gap_spin.setValue(8)
        self.gap_spin.setSuffix(" pt")
        form.addRow("间距", self.gap_spin)

        self.cell_label = QLabel("—")
        self.cell_label.setObjectName("cellInfo")
        form.addRow("单元格", self.cell_label)

        self.pages_label = QLabel("—")
        self.pages_label.setObjectName("cellInfo")
        form.addRow("预计", self.pages_label)

        self.warn_label = QLabel("")
        self.warn_label.setObjectName("warn")
        self.warn_label.setWordWrap(True)
        self.warn_label.setVisible(False)
        form.addRow(self.warn_label)

        self.conflict_label = QLabel("")
        self.conflict_label.setObjectName("conflict")
        self.conflict_label.setWordWrap(True)
        self.conflict_label.setVisible(False)
        form.addRow(self.conflict_label)
        right_layout.addWidget(layout_group)

        self.btn_preview = QPushButton("预览拼版")
        self.btn_preview.setMinimumHeight(34)
        right_layout.addWidget(self.btn_preview)

        self.btn_export = QPushButton("导出 PDF")
        self.btn_export.setObjectName("export")
        self.btn_export.setMinimumHeight(38)
        right_layout.addWidget(self.btn_export)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(center)
        splitter.addWidget(right)
        splitter.setSizes([320, 760, 360])
        splitter.setStretchFactor(1, 1)
        splitter.setChildrenCollapsible(False)
        self.setCentralWidget(splitter)

        self.status_hint = QLabel("拖动框选 · R 旋转 · Ctrl+滚轮缩放 · Ctrl+Z 撤销")
        self.status_hint.setStyleSheet("color:#6b7280;")
        self.selection_label = QLabel("未选中片段")
        self.selection_label.setStyleSheet("color:#3b4452;")
        self.statusBar().addPermanentWidget(self.selection_label, 1)
        self.statusBar().addPermanentWidget(self.status_hint)
        self.statusBar().showMessage("就绪")

    def _make_geometry_spin(self, prefix: str) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setPrefix(f"{prefix} ")
        spin.setDecimals(1)
        spin.setRange(0.0, 20000.0)
        spin.setFixedHeight(26)
        spin.setKeyboardTracking(False)
        spin.editingFinished.connect(self._apply_geometry_from_spins)
        return spin

    def _make_transform_spin(
        self, prefix: str, low: float, high: float, step: float, decimals: int
    ) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setPrefix(prefix)
        spin.setRange(low, high)
        spin.setSingleStep(step)
        spin.setDecimals(decimals)
        spin.setFixedHeight(26)
        spin.setKeyboardTracking(False)
        spin.editingFinished.connect(self._apply_transform_from_spins)
        return spin

    def _connect(self) -> None:
        self._cell_timer = QTimer(self)
        self._cell_timer.setSingleShot(True)
        self._cell_timer.timeout.connect(self._commit_cell_spins)
        self.act_open.triggered.connect(self.open_files_dialog)
        self.act_batch.triggered.connect(self.open_batch_dialog)
        self.act_open_project.triggered.connect(self.open_project_dialog)
        self.act_save_project.triggered.connect(self.save_project_dialog)
        self.act_save_project_as.triggered.connect(lambda: self.save_project_dialog(force_new=True))
        self.act_export.triggered.connect(self.export_dialog)
        self.act_preview.triggered.connect(self.preview_layout)
        self.act_undo.triggered.connect(self.undo)
        self.act_redo.triggered.connect(self.redo)
        self.act_rotate.triggered.connect(self.rotate_selected)
        self.act_delete_fragment.triggered.connect(self._remove_fragment)

        self.act_close_all.triggered.connect(self.close_all)
        self.act_quit.triggered.connect(self.close)
        self.act_about.triggered.connect(self._about)

        self.store.changed.connect(self._on_store_changed)
        self.canvas.selectionMade.connect(self._on_selection)
        self.canvas.fragmentClicked.connect(self._select_fragment)
        self.canvas.emptyClicked.connect(self._on_empty_clicked)
        self.canvas.geometryChanged.connect(self._on_geometry_preview)
        self.canvas.geometryCommitted.connect(self._on_geometry_committed)
        self.canvas.nudgeRequested.connect(self._on_nudge)
        self.act_snap.toggled.connect(self.canvas.set_snap_enabled)
        self.canvas.set_snap_enabled(self.act_snap.isChecked())
        self.chk_trim.toggled.connect(self._on_trim_toggled)
        self.btn_trim_all.clicked.connect(self._apply_trim_all)
        self.btn_reset_transform.clicked.connect(self._reset_transform)
        self.tree.itemClicked.connect(self._on_tree_clicked)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.sourcePageMoved.connect(self._on_source_page_moved)

        self.frag_list.itemSelectionChanged.connect(self._on_fragment_selected)
        self.frag_list.customContextMenuRequested.connect(self._frag_menu)
        self.btn_up.clicked.connect(lambda: self._move_fragment(-1))
        self.btn_down.clicked.connect(lambda: self._move_fragment(1))
        self.btn_remove.clicked.connect(self._remove_fragment)
        self.btn_clear.clicked.connect(self._clear_fragments)
        self.btn_rotate.clicked.connect(self.rotate_selected)
        self.chk_auto.toggled.connect(self._on_auto_cell_toggled)
        self.cell_row.valueChanged.connect(self._on_cell_spin_changed)
        self.cell_col.valueChanged.connect(self._on_cell_spin_changed)

        self.btn_fit.clicked.connect(self.canvas.fit_page)
        self.btn_actual.clicked.connect(self.canvas.reset_zoom)
        self.btn_zoom_in.clicked.connect(lambda: self.canvas.zoom(1.2))
        self.btn_zoom_out.clicked.connect(lambda: self.canvas.zoom(1 / 1.2))

        for widget in (
            self.paper_combo,
            self.rows_spin,
            self.cols_spin,
            self.margin_spin,
            self.gap_spin,
        ):
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self._on_layout_edited)
            else:
                widget.valueChanged.connect(self._on_layout_edited)

        self.btn_preview.clicked.connect(self.preview_layout)
        self.btn_export.clicked.connect(self.export_dialog)

        self.btn_save_template.clicked.connect(self.save_template_dialog)
        self.template_combo.activated.connect(self._on_template_activated)

        self.page_list.pageMoveRequested.connect(self._move_output_page_to)
        self.page_list.customContextMenuRequested.connect(self._page_menu)
        self.btn_page_dup.clicked.connect(self._duplicate_page_after_current)
        self.btn_page_blank.clicked.connect(self._insert_blank_page)
        self.btn_page_up.clicked.connect(lambda: self._shift_page(-1))
        self.btn_page_down.clicked.connect(lambda: self._shift_page(1))
        self.btn_page_del.clicked.connect(lambda: self._delete_current_page(True))

    # ------------------------------------------------------------------ 打开 PDF

    def open_files_dialog(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "打开 PDF", os.getcwd(), "PDF 文件 (*.pdf)"
        )
        if paths:
            self.load_files(paths)

    def load_files(self, paths: list[str]) -> tuple[list[DocumentItem], list[str]]:
        """打开一批 PDF；返回 (新增文档, 错误信息)。已打开的文件会跳过。"""
        added: list[DocumentItem] = []
        errors: list[str] = []
        warnings: list[str] = []
        existing = {os.path.normcase(os.path.abspath(d.path)) for d in self.documents}

        for raw in paths:
            path = os.path.abspath(raw)
            if not os.path.isfile(path):
                errors.append(f"文件不存在：{raw}")
                continue
            key = os.path.normcase(path)
            if key in existing:
                continue

            reporter = Reporter(quiet=True)
            try:
                source = open_source(path, "normalize", reporter)
            except PdfMosaicError as exc:
                errors.append(str(exc))
                continue

            doc = DocumentItem(self._next_uid, path, source)
            self._next_uid += 1
            self.documents.append(doc)
            self._owned_sources.append(source)
            existing.add(key)
            added.append(doc)
            warnings.extend(reporter.warnings)
            self._add_tree_item(doc)

        if added and self.current_page is None and added[0].pages:
            self.select_page(added[0].pages[0])
        elif added:
            self._update_layout_info()

        if errors:
            QMessageBox.warning(self, "部分文件未打开", "\n".join(errors))
        if warnings:
            self.statusBar().showMessage(
                f"{len(warnings)} 条导入提示（例如页面含注释/表单）", 6000
            )

        self._update_actions()
        self._update_title()
        self._update_status()
        return added, errors

    def _add_tree_item(self, doc: DocumentItem) -> None:
        root = QTreeWidgetItem([f"{doc.name}（{len(doc.pages)} 页）"])
        root.setToolTip(0, doc.path)
        root.setFlags(root.flags() & ~Qt.ItemIsSelectable)
        root.setData(0, Qt.UserRole + 1, doc.uid)
        self.tree.addTopLevelItem(root)
        for page in doc.pages:
            child = QTreeWidgetItem([f"{page.label} · {page.width:.0f}×{page.height:.0f}"])
            child.setToolTip(
                0,
                f"{page.label}　{page.width:.2f}×{page.height:.2f} pt\n源文件：{doc.path}",
            )
            child.setData(0, Qt.UserRole, page)
            child.setData(0, Qt.UserRole + 1, doc.uid)
            icon = self._page_thumb(doc, page)
            if icon is not None:
                child.setIcon(0, QIcon(icon))
            root.addChild(child)
        root.setExpanded(True)

    def _rebuild_tree(self) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        for doc in self.documents:
            self._add_tree_item(doc)
        self.tree.blockSignals(False)
        if self.current_page is not None:
            self._sync_tree_selection(self.current_page)

    def _page_thumb(self, doc: DocumentItem, page: PageRef) -> QPixmap | None:
        key = (doc.uid, page.page_index)
        cached = self._page_thumb_cache.get(key)
        if cached is not None:
            return cached
        work = doc.source.work
        if not (0 <= page.work_page_no < work.page_count):
            return None
        try:
            dpi = max(10, round(self.THUMB_WIDTH / max(page.width, 1e-6) * 72))
            pix = safe_render_page(work[page.work_page_no], dpi=dpi).pixmap
        except Exception:  # noqa: BLE001 - 缩略图失败不影响其它功能
            return None
        if pix.isNull():
            return None
        scaled = pix.scaled(
            self.THUMB_WIDTH, self.THUMB_WIDTH, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self._page_thumb_cache[key] = scaled
        return scaled

    def _fragment_thumb(self, fragment: ClipFragment) -> QPixmap:
        key = (
            fragment.page.doc_uid,
            fragment.page.page_index,
            tuple(round(v, 2) for v in fragment.clip),
            fragment.rotate % 360,
            bool(fragment.trim),
        )
        cached = self._frag_thumb_cache.get(key)
        if cached is not None:
            return cached
        doc = self._doc_by_uid(fragment.page.doc_uid)
        if doc is None:
            return QPixmap()
        try:
            pix = fragment_pixmap(doc.source, fragment, width=self.FRAG_THUMB)
        except Exception:  # noqa: BLE001 - 含超大页渲染异常
            return QPixmap()
        self._frag_thumb_cache[key] = pix
        return pix

    # ------------------------------------------------------------------ 文档/页面

    def _doc_by_uid(self, uid: int) -> DocumentItem | None:
        for doc in self.documents:
            if doc.uid == uid:
                return doc
        return None

    def select_page(self, page: PageRef) -> None:
        doc = self._doc_by_uid(page.doc_uid)
        if doc is None:
            return
        work = doc.source.work
        if not (0 <= page.work_page_no < work.page_count):
            self.statusBar().showMessage("页面不存在，无法显示", 5000)
            return
        # 统一安全渲染：预算限幅 + 梯度降级 + 占位图，异常不进入 Qt 事件循环
        try:
            info = safe_render_page(work[page.work_page_no], dpi=self.PAGE_DPI)
        except Exception as exc:  # noqa: BLE001 - 含 MemoryError / FzErrorLimit
            self.statusBar().showMessage(f"页面渲染失败：{exc}", 8000)
            self.page_label.setText(
                f"{doc.name} · 第 {page.page_index + 1} 页 · 渲染失败"
            )
            return

        self.current_page = page
        self.canvas.set_page(page, info.pixmap, self.store.for_page(page))
        self.page_label.setText(
            f"{doc.name} · 第 {page.page_index + 1} 页 · "
            f"{page.width:.0f}×{page.height:.0f} pt"
        )
        if not info.ok:
            self._show_temporary(
                f"页面过大（{page.width:.0f}×{page.height:.0f} pt），已显示占位图；"
                f"{info.message}",
                8000,
            )
        elif info.dpi < self.PAGE_DPI - 0.5:
            self._show_temporary(
                f"页面较大，已按 {info.dpi:.1f} dpi 渲染"
                f"（{info.width}×{info.height} 像素，"
                f"约 {info.pixels * 3 / 1024 / 1024:.0f} MB）",
                6000,
            )
        self._sync_tree_selection(page)

    def _on_tree_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        page = item.data(0, Qt.UserRole)
        if not isinstance(page, PageRef):
            return
        try:
            self.select_page(page)
        except Exception as exc:  # noqa: BLE001 - 绝不让渲染异常逃出 Qt 槽
            self.statusBar().showMessage(f"无法显示页面：{exc}", 8000)

    def _sync_tree_selection(self, page: PageRef) -> None:
        it = QTreeWidgetItemIterator(self.tree)
        while it.value():
            item = it.value()
            if item.data(0, Qt.UserRole) == page:
                self.tree.setCurrentItem(item)
                return
            it += 1

    def _on_source_page_moved(self, doc_uid: int, from_order: int, to_order: int) -> None:
        """拖动排序源页：只改显示/遍历顺序，片段仍绑定原页码。"""
        doc = self._doc_by_uid(doc_uid)
        if doc is None:
            return
        if not (0 <= from_order < len(doc.pages)):
            return
        to_order = max(0, min(to_order, len(doc.pages) - 1))
        if from_order == to_order:
            return
        self._push_history()
        page = doc.pages.pop(from_order)
        doc.pages.insert(to_order, page)
        self._rebuild_tree()
        if self.current_page is not None and self._doc_by_uid(
            self.current_page.doc_uid
        ) is not None:
            self._sync_tree_selection(self.current_page)
        self.dirty = True
        self._update_title()
        self._update_status()
        self.statusBar().showMessage(
            f"{doc.name}：第 {from_order + 1} 页移动到第 {to_order + 1} 位"
            "（片段仍绑定原页码）",
            5000,
        )

    def _tree_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        uid = item.data(0, Qt.UserRole + 1)
        if uid is None:
            return
        doc = self._doc_by_uid(uid)
        if doc is None:
            return
        menu = QMenu(self)
        remove = menu.addAction(f"移除文档「{doc.name}」…")
        remove.triggered.connect(lambda: self.remove_document(uid))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def remove_document(self, doc_uid: int, confirm: bool = True) -> bool:
        """移除一个源文档及其片段（可用 Ctrl+Z 恢复）。"""
        doc = self._doc_by_uid(doc_uid)
        if doc is None:
            return False
        count = self.store.count_for_doc(doc_uid)
        if confirm:
            ret = QMessageBox.question(
                self,
                "移除文档",
                f"移除文档「{doc.name}」？\n"
                f"它上面的 {count} 个片段会一起移除（可 Ctrl+Z 撤销）。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ret != QMessageBox.Yes:
                return False

        self._push_history()
        self.documents = [d for d in self.documents if d.uid != doc_uid]
        if self.current_page is not None and self.current_page.doc_uid == doc_uid:
            self.current_page = None
            self.canvas.show_hint(HINT_TEXT)
            self.page_label.setText("未打开页面")
        self._rebuild_tree()
        self.store.remove_doc_fragments(doc_uid)   # 触发刷新与 dirty
        if self.current_page is None and self.documents and self.documents[0].pages:
            self.select_page(self.documents[0].pages[0])
        self._update_actions()
        self._update_title()
        self._update_status()
        return True

    # ------------------------------------------------------------------ 片段

    def _on_selection(self, rect) -> None:
        if self.current_page is None:
            return
        self._push_history()
        fragment = self.store.add(
            self.current_page,
            (rect.left(), rect.top(), rect.right(), rect.bottom()),
        )
        if fragment is None:
            self._history.pop()
            self.statusBar().showMessage("框选区域太小，已忽略", 3000)
            return
        if self._default_trim:
            self.store.set_trim(len(self.store) - 1, True)
        self.statusBar().showMessage(
            f"已添加片段 {len(self.store)}：{fragment.size_text()}", 3000
        )
        self._select_fragment(len(self.store) - 1)
        QTimer.singleShot(3200, self._update_status)

    def _on_store_changed(self) -> None:
        if not self._suppress_dirty:
            self.dirty = True
        self._refresh_fragment_list()
        self._refresh_page_panel()
        if self.current_page is not None:
            self.canvas.set_fragments(self.store.for_page(self.current_page))
        self._sync_fragment_controls()
        self._update_layout_info()
        self._update_actions()
        self._update_title()
        self._update_status()

    def _on_fragment_selected(self) -> None:
        row = self._selected_row()
        fragments = self.store.fragments
        self._selected_uid = (
            fragments[row].uid if 0 <= row < len(fragments) else None
        )
        self.canvas.set_selected(row if self._selected_uid is not None else None)
        self._sync_fragment_controls()
        self._update_actions()

    # ---- 画布交互 -----------------------------------------------------------

    def _select_fragment(self, index: int) -> None:
        fragments = self.store.fragments
        if not (0 <= index < len(fragments)):
            return
        self._selected_uid = fragments[index].uid
        self.frag_list.blockSignals(True)
        self.frag_list.setCurrentRow(index)
        self.frag_list.blockSignals(False)
        self.canvas.set_selected(index)
        self._sync_fragment_controls()
        self._update_actions()

    def _on_empty_clicked(self) -> None:
        self._selected_uid = None
        self.frag_list.blockSignals(True)
        self.frag_list.setCurrentRow(-1)
        self.frag_list.blockSignals(False)
        self.canvas.set_selected(None)
        self._sync_fragment_controls()
        self._update_actions()

    def _on_geometry_preview(self, index: int, rect) -> None:
        # 拖动过程中只更新数值与显示，不写 store（避免重建 item）
        self._sync_geometry_spins(rect=rect)
        self._update_selection_status(rect=rect)

    def _on_geometry_committed(self, index: int, rect) -> None:
        self._push_history()
        if not self.store.set_clip(index, rect):
            self._history.pop()
            if self.current_page is not None:
                self.canvas.set_fragments(self.store.for_page(self.current_page))
                self.canvas.set_selected(index)
            self.statusBar().showMessage("矩形太小或越界，已恢复原值", 4000)
            self._sync_geometry_spins()
            return
        self.canvas.set_selected(index)
        self._sync_fragment_controls()

    def _on_nudge(self, index: int, dx: float, dy: float) -> None:
        self._push_history()
        if not self.store.translate(index, dx, dy):
            self._history.pop()
            self.statusBar().showMessage("已到页面边界", 2000)

    # ---- 几何数值 -----------------------------------------------------------

    def _sync_geometry_spins(self, rect=None) -> None:
        fragment = self._selected_fragment()
        spins = (self.spin_x0, self.spin_x1, self.spin_y0, self.spin_y1)
        for spin in spins:
            spin.blockSignals(True)
        try:
            enabled = fragment is not None
            for spin in spins:
                spin.setEnabled(enabled)
                spin.setRange(0.0, 20000.0)
            if fragment is not None:
                page = fragment.page
                self.spin_x0.setRange(0.0, page.width)
                self.spin_x1.setRange(0.0, page.width)
                self.spin_y0.setRange(0.0, page.height)
                self.spin_y1.setRange(0.0, page.height)
                values = rect if rect is not None else fragment.clip
                self.spin_x0.setValue(values[0])
                self.spin_y0.setValue(values[1])
                self.spin_x1.setValue(values[2])
                self.spin_y1.setValue(values[3])
        finally:
            for spin in spins:
                spin.blockSignals(False)
        self._update_selection_status(rect=rect)

    def _apply_geometry_from_spins(self) -> None:
        fragment = self._selected_fragment()
        if fragment is None:
            return
        rect = (
            self.spin_x0.value(),
            self.spin_y0.value(),
            self.spin_x1.value(),
            self.spin_y1.value(),
        )
        if rect[2] - rect[0] < 1.0 or rect[3] - rect[1] < 1.0:
            self.statusBar().showMessage(
                "数值无效：x1 必须大于 x0，y1 必须大于 y0，已恢复", 4000
            )
            self._sync_geometry_spins()
            return
        if tuple(round(v, 1) for v in rect) == tuple(round(v, 1) for v in fragment.clip):
            return
        self._push_history()
        if not self.store.set_clip(self._selected_row(), rect):
            self._history.pop()
            self._sync_geometry_spins()
            self.statusBar().showMessage("矩形越界或过小，已恢复", 3000)

    # ---- 裁剪留白 -----------------------------------------------------------

    def _on_trim_toggled(self, checked: bool) -> None:
        fragment = self._selected_fragment()
        if fragment is None or fragment.trim == checked:
            return
        self._push_history()
        self.store.set_trim(self._selected_row(), checked)
        self.statusBar().showMessage(
            "已启用裁剪留白" if checked else "已关闭裁剪留白", 2500
        )

    def _apply_trim_all(self) -> None:
        if not len(self.store):
            return
        self._push_history()
        self.store.set_trim_all(self.chk_trim.isChecked())
        self.statusBar().showMessage(
            f"已将裁剪留白（{self.chk_trim.isChecked() and '开' or '关'}）应用到全部片段",
            3000,
        )

    def _update_selection_status(self, rect=None) -> None:
        fragment = self._selected_fragment()
        if fragment is None:
            self.selection_label.setText("未选中片段")
            return
        doc = self._doc_by_uid(fragment.page.doc_uid)
        name = doc.name if doc is not None else "?"
        clip = rect if rect is not None else fragment.clip
        text = (
            f"选中：{name} 第{fragment.page.page_index + 1}页 · "
            f"{clip[2] - clip[0]:.0f}×{clip[3] - clip[1]:.0f} pt · "
            f"clip({clip[0]:.0f},{clip[1]:.0f})-({clip[2]:.0f},{clip[3]:.0f})"
        )
        loc = self.store.locate(fragment.uid)
        if loc is not None:
            text += f"　| 输出第 {loc[0] + 1} 页 格({loc[1]},{loc[2]})"
        if fragment.rotate % 360:
            text += f" ↻{fragment.rotate % 360}°"
        if fragment.trim:
            text += " ✂"
        if abs(fragment.offset_dx) > 0.01 or abs(fragment.offset_dy) > 0.01:
            text += f"　偏移({fragment.offset_dx:+.0f},{fragment.offset_dy:+.0f})pt"
        if abs(fragment.scale - 1.0) > 0.005:
            text += f" ×{fragment.scale:.2f}"
        self.selection_label.setText(text)

    def _refresh_fragment_list(self, select_index: int | None = None) -> None:
        """重建列表；默认按 ``_selected_uid`` 保持选中（页面顺序可能变化）。"""
        fragments = self.store.fragments
        if select_index is None:
            target = (
                next(
                    (i for i, f in enumerate(fragments) if f.uid == self._selected_uid),
                    -1,
                )
                if self._selected_uid is not None
                else -1
            )
        else:
            target = select_index

        self.frag_list.blockSignals(True)
        try:
            self.frag_list.clear()
            for index, fragment in enumerate(fragments):
                doc = self._doc_by_uid(fragment.page.doc_uid)
                name = doc.name if doc is not None else "（缺失文档）"
                item = QListWidgetItem(
                    QIcon(self._fragment_thumb(fragment)),
                    f"{index + 1}. {name} · {fragment.page.label}\n{fragment.describe()}",
                )
                item.setSizeHint(QSize(0, 90))
                self.frag_list.addItem(item)
            if 0 <= target < len(fragments):
                self.frag_list.setCurrentRow(target)
                self._selected_uid = fragments[target].uid
            else:
                self.frag_list.setCurrentRow(-1)
                self._selected_uid = None
        finally:
            self.frag_list.blockSignals(False)
        self.canvas.set_selected(target if 0 <= target < len(fragments) else None)
        self._sync_fragment_controls()

    def _selected_row(self) -> int:
        return self.frag_list.currentRow()

    def _selected_fragment(self) -> ClipFragment | None:
        row = self._selected_row()
        fragments = self.store.fragments
        if 0 <= row < len(fragments):
            return fragments[row]
        return None

    def _sync_fragment_controls(self) -> None:
        fragment = self._selected_fragment()
        has = fragment is not None
        self.btn_rotate.setEnabled(has)
        self.chk_auto.setEnabled(has)

        self.chk_auto.blockSignals(True)
        self.cell_row.blockSignals(True)
        self.cell_col.blockSignals(True)
        try:
            auto = fragment is None or fragment.cell is None
            self.chk_auto.setChecked(bool(auto))
            grid = self._layout_grid
            max_row = (grid.rows - 1) if grid is not None else 9
            max_col = (grid.cols - 1) if grid is not None else 9
            self.cell_row.setRange(0, max(0, max_row))
            self.cell_col.setRange(0, max(0, max_col))
            if fragment is not None and fragment.cell is not None:
                self.cell_row.setValue(min(fragment.cell[0], max(0, max_row)))
                self.cell_col.setValue(min(fragment.cell[1], max(0, max_col)))
            self.cell_row.setEnabled(has and not auto)
            self.cell_col.setEnabled(has and not auto)
        finally:
            self.chk_auto.blockSignals(False)
            self.cell_row.blockSignals(False)
            self.cell_col.blockSignals(False)

        self.chk_trim.blockSignals(True)
        self.chk_trim.setChecked(bool(fragment.trim) if fragment is not None else False)
        self.chk_trim.blockSignals(False)
        self.chk_trim.setEnabled(has)
        self.btn_trim_all.setEnabled(bool(len(self.store)))

        for spin, value in (
            (self.spin_dx, fragment.offset_dx if fragment is not None else 0.0),
            (self.spin_dy, fragment.offset_dy if fragment is not None else 0.0),
            (self.spin_scale, fragment.scale if fragment is not None else 1.0),
        ):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
            spin.setEnabled(has)
        self.btn_reset_transform.setEnabled(has)

        self._sync_geometry_spins()

    def _apply_transform_from_spins(self) -> None:
        fragment = self._selected_fragment()
        if fragment is None:
            return
        dx = self.spin_dx.value()
        dy = self.spin_dy.value()
        scale = self.spin_scale.value()
        if (
            abs(dx - fragment.offset_dx) < 0.01
            and abs(dy - fragment.offset_dy) < 0.01
            and abs(scale - fragment.scale) < 0.005
        ):
            return
        self._push_history()
        self.store.set_transform(self._selected_row(), dx, dy, scale)
        self.statusBar().showMessage(
            f"偏移 ({dx:+.1f}, {dy:+.1f}) pt，缩放 ×{scale:.2f}", 3000
        )

    def _reset_transform(self) -> None:
        fragment = self._selected_fragment()
        if fragment is None:
            return
        self._push_history()
        self.store.reset_transform(self._selected_row())
        self.statusBar().showMessage("已重置位置与缩放", 3000)

    def _move_fragment(self, delta: int) -> None:
        row = self._selected_row()
        if row < 0:
            return
        target = row + delta
        if not (0 <= target < len(self.store)):
            return
        uid = self.store.fragments[row].uid
        self._push_history()
        self.store.move(row, delta)
        self._selected_uid = uid
        self._refresh_fragment_list()
        self._update_actions()

    def _remove_fragment(self) -> None:
        row = self._selected_row()
        if row < 0:
            return
        self._push_history()
        self.store.remove(row)
        self._selected_uid = None
        self._refresh_fragment_list(-1)
        self._update_actions()

    def _clear_fragments(self) -> None:
        if not len(self.store):
            return
        ret = QMessageBox.question(
            self,
            "清空片段",
            f"确定删除全部 {len(self.store)} 个片段吗？（可 Ctrl+Z 撤销）",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ret == QMessageBox.Yes:
            self._push_history()
            self._selected_uid = None
            self.store.clear()

    def rotate_selected(self) -> None:
        row = self._selected_row()
        if row < 0:
            self.statusBar().showMessage("先选中一个片段再旋转", 3000)
            return
        self._push_history()
        self.store.rotate(row, 90)
        fragment = self._selected_fragment()
        if fragment is not None:
            self.statusBar().showMessage(
                f"片段 {row + 1} 旋转为 {fragment.rotate}°", 3000
            )

    def _on_auto_cell_toggled(self, checked: bool) -> None:
        fragment = self._selected_fragment()
        if fragment is None:
            return
        if checked and fragment.cell is None:
            return
        if not checked and fragment.cell is not None:
            return
        self._push_history()
        if checked:
            if not self.store.set_cell(self._selected_row(), None):
                self._history.pop()
                self.statusBar().showMessage("该页已没有空格", 3000)
                return
            self.statusBar().showMessage("已移到该页第一个空格", 3000)
        else:
            loc = self.store.locate(fragment.uid)
            if loc is None:
                self._history.pop()
                return
            ok, message = self.store.place(
                fragment.uid, loc[0], self.cell_row.value(), self.cell_col.value()
            )
            if not ok:
                self._history.pop()
                self.statusBar().showMessage(message, 3000)
                return
            self.statusBar().showMessage(message, 3000)

    def _on_cell_spin_changed(self, _value: int) -> None:
        """行/列 spin 分两步变化，合并成一次提交，避免中间格造成误移动。"""
        if self.chk_auto.isChecked():
            return
        self._cell_timer.start(0)

    def _commit_cell_spins(self) -> None:
        if self.chk_auto.isChecked():
            return
        fragment = self._selected_fragment()
        if fragment is None:
            return
        cell = (self.cell_row.value(), self.cell_col.value())
        if fragment.cell == cell:
            return
        loc = self.store.locate(fragment.uid)
        if loc is None:
            return
        self._push_history()
        ok, message = self.store.place(fragment.uid, loc[0], cell[0], cell[1])
        if not ok:
            self._history.pop()
            self.statusBar().showMessage(message, 3000)
            return
        self.statusBar().showMessage(message, 3000)

    def _frag_menu(self, pos) -> None:
        item = self.frag_list.itemAt(pos)
        if item is None:
            return
        self.frag_list.setCurrentItem(item)
        menu = QMenu(self)
        rotate = menu.addAction("顺时针旋转 90°")
        rotate.triggered.connect(self.rotate_selected)
        auto = menu.addAction("改为自动填格")
        auto.triggered.connect(lambda: self._on_auto_cell_toggled(True))
        move_page = menu.addAction("移动到页…")
        move_page.triggered.connect(self._move_fragment_to_page_dialog)
        menu.addSeparator()
        remove = menu.addAction("删除片段")
        remove.triggered.connect(self._remove_fragment)
        menu.exec(self.frag_list.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ 输出页

    def _current_page_row(self) -> int:
        return self.page_list.currentRow()

    def _page_signature(self, page) -> tuple:
        """页面内容签名：只随版式、格位与片段属性变化。"""
        grid = self._layout_grid
        if grid is None:
            return ()
        by_uid = {f.uid: f for f in self.store.fragments}
        cells = []
        for (row, col) in sorted(page.cells):
            fragment = by_uid.get(page.cells[(row, col)])
            if fragment is None:
                cells.append((row, col, None))
                continue
            doc = self._doc_by_uid(fragment.page.doc_uid)
            cells.append(
                (
                    row,
                    col,
                    os.path.normcase(doc.path) if doc is not None else "",
                    fragment.page.page_index,
                    tuple(round(v, 2) for v in fragment.clip),
                    fragment.rotate % 360,
                    fragment.trim,
                )
            )
        return (
            grid.paper_name,
            round(grid.paper_w, 2),
            round(grid.paper_h, 2),
            grid.rows,
            grid.cols,
            round(grid.margin, 2),
            round(grid.gap, 2),
            tuple(cells),
        )

    def _render_page_thumb(self, plan, page_index: int) -> QPixmap:
        """只渲染单页（临时 PDF），用于缩略图缓存未命中时。"""
        if not (0 <= page_index < len(plan.pages)):
            return QPixmap()
        tmpdir = tempfile.mkdtemp(prefix="pdfmosaic-pagethumb-")
        try:
            pdf = os.path.join(tmpdir, "page.pdf")
            single = Plan(
                grid=plan.grid,
                pages=[plan.pages[page_index]],
                source_paths=plan.source_paths,
            )
            doc = compose(single, [d.source for d in self.documents])
            try:
                save_document(doc, pdf)
            finally:
                doc.close()
            png = os.path.join(tmpdir, "page.png")
            render_preview(pdf, png, [1], dpi=40)
            self._page_thumb_render_count += 1
            return QPixmap(png)
        except Exception:  # noqa: BLE001 - 缩略图失败不影响功能
            return QPixmap()
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def _refresh_page_panel(self, select: int | None = None) -> None:
        if not hasattr(self, "page_list"):
            return
        row = self.page_list.currentRow() if select is None else select
        if self.store.pages and row < 0:
            row = 0

        thumbs: list = []
        plan = None
        if self.store.pages and self._layout_grid is not None:
            try:
                plan, _conflicts = self._plan_and_conflicts()
            except Exception:  # noqa: BLE001
                plan = None
            for index, page in enumerate(self.store.pages):
                signature = self._page_signature(page)
                pix = self._page_thumb_cache.get(signature)
                if pix is None and plan is not None:
                    pix = self._render_page_thumb(plan, index)
                    if len(self._page_thumb_cache) > 200:
                        self._page_thumb_cache.clear()
                    self._page_thumb_cache[signature] = pix
                thumbs.append(pix if pix is not None else QPixmap())

        self.page_list.blockSignals(True)
        try:
            self.page_list.clear()
            for index, page in enumerate(self.store.pages):
                icon = (
                    QIcon(thumbs[index])
                    if index < len(thumbs) and not thumbs[index].isNull()
                    else QIcon()
                )
                text = f"第 {index + 1} 页\n" + (
                    "空白页" if page.is_blank else f"{len(page.cells)} 个片段"
                )
                item = QListWidgetItem(icon, text)
                item.setSizeHint(QSize(0, 172))
                item.setData(Qt.UserRole, index)
                self.page_list.addItem(item)
            if self.store.pages:
                row = max(0, min(row, len(self.store.pages) - 1))
                self.page_list.setCurrentRow(row)
        finally:
            self.page_list.blockSignals(False)
        self._update_actions()

    def _duplicate_page_after_current(self) -> None:
        row = self._current_page_row()
        if row < 0:
            return
        self._push_history()
        new_row = self.store.duplicate_page(row, insert_after=True)
        self._refresh_page_panel(new_row)
        self.statusBar().showMessage(
            f"已复制第 {row + 1} 页 → 第 {new_row + 1} 页", 4000
        )

    def _copy_page_to_end(self) -> None:
        row = self._current_page_row()
        if row < 0:
            return
        self._push_history()
        new_row = self.store.duplicate_page(row, insert_after=True)
        if new_row != len(self.store.pages) - 1:
            new_row = self.store.move_page(new_row, len(self.store.pages) - 1)
        self._refresh_page_panel(new_row)
        self.statusBar().showMessage(
            f"已复制第 {row + 1} 页并追加到末尾（第 {new_row + 1} 页）", 4000
        )

    def _insert_blank_page(self) -> None:
        row = self._current_page_row()
        at = len(self.store.pages) if row < 0 else row + 1
        self._push_history()
        new_row = self.store.add_blank_page(at)
        self._refresh_page_panel(new_row)
        self.statusBar().showMessage(f"已插入空白页（第 {new_row + 1} 页）", 4000)

    def _delete_current_page(self, confirm: bool = True) -> bool:
        row = self._current_page_row()
        if row < 0:
            return False
        count = len(self.store.pages[row].cells)
        if confirm:
            ret = QMessageBox.question(
                self,
                "删除页",
                f"删除第 {row + 1} 页及其 {count} 个片段？\n（可 Ctrl+Z 撤销）",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ret != QMessageBox.Yes:
                return False
        self._push_history()
        self.store.remove_page(row)
        self._refresh_page_panel(min(row, len(self.store.pages) - 1))
        self.statusBar().showMessage(f"已删除第 {row + 1} 页", 4000)
        return True

    def _shift_page(self, delta: int) -> None:
        row = self._current_page_row()
        target = row + delta
        if row < 0 or not (0 <= target < len(self.store.pages)):
            return
        self._move_output_page_to(row, target)

    def _move_output_page_to(self, source: int, target: int) -> None:
        if not (0 <= source < len(self.store.pages)):
            return
        if not (0 <= target < len(self.store.pages)) or source == target:
            return
        self._push_history()
        self.store.move_page(source, target)
        self._refresh_page_panel(target)
        self.statusBar().showMessage(
            f"第 {source + 1} 页已移动到第 {target + 1} 位", 4000
        )

    def _page_menu(self, pos) -> None:
        item = self.page_list.itemAt(pos)
        if item is not None:
            self.page_list.setCurrentRow(self.page_list.row(item))
        menu = QMenu(self)
        menu.addAction("插入副本（当前页之后）", self._duplicate_page_after_current)
        menu.addAction("复制到末尾", self._copy_page_to_end)
        menu.addAction("插入空白页", self._insert_blank_page)
        menu.addSeparator()
        menu.addAction("上移", lambda: self._shift_page(-1))
        menu.addAction("下移", lambda: self._shift_page(1))
        menu.addAction("删除页", lambda: self._delete_current_page(True))
        menu.exec(self.page_list.viewport().mapToGlobal(pos))

    def _move_fragment_to_page_dialog(self) -> None:
        row = self._selected_row()
        if row < 0 or not self.store.pages or self._layout_grid is None:
            return
        fragment = self.store.fragments[row]
        loc = self.store.locate(fragment.uid)
        current = loc[0] if loc is not None else 0
        dialog = MoveToPageDialog(
            len(self.store.pages),
            self._layout_grid.rows,
            self._layout_grid.cols,
            current,
            self,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        target_page, target_row, target_col = dialog.values()
        self._push_history()
        ok, message = self.store.move_fragment_to_page(
            row, target_page, target_row, target_col
        )
        if not ok:
            self._history.pop()
            QMessageBox.warning(self, "无法移动", message)
            return
        self._refresh_page_panel(target_page)
        self.statusBar().showMessage(message, 4000)

    # ------------------------------------------------------------------ 撤销

    def _pages_order(self) -> tuple:
        return tuple((doc.uid, tuple(doc.pages)) for doc in self.documents)

    def _restore_pages_order(self, order) -> None:
        by_uid = {doc.uid: doc for doc in self.documents}
        for uid, pages in order:
            doc = by_uid.get(uid)
            if doc is not None:
                doc.pages = list(pages)

    def _state_entry(self, kind: str = "other"):
        """当前完整状态：文档、片段/页、源页序、版式（H1：版式随历史恢复）。

        ``kind`` 只用于判断连续的版式调整能否合并为一个撤销步。
        """
        return (
            tuple(self.documents),
            self.store.snapshot(),
            self._pages_order(),
            self._layout,
            kind,
        )

    def _push_history(self, kind: str = "other") -> None:
        self._history.append(self._state_entry(kind))
        self._redo.clear()
        if len(self._history) > self.MAX_UNDO:
            self._history.pop(0)

    def _push_layout_history(self) -> None:
        """连续调整版式时只保留最早的一次（一次撤销回到最初的版式）。"""
        if self._history and self._history[-1][4] == "layout":
            self._redo.clear()
            return
        self._push_history("layout")

    def can_undo(self) -> bool:
        return bool(self._history)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> None:
        if not self._history:
            self.statusBar().showMessage("没有可撤销的操作", 3000)
            return
        self._redo.append(self._state_entry())
        moved = self._restore_state(self._history.pop())
        suffix = f"（{moved} 个越界片段已移到空位）" if moved else ""
        self.statusBar().showMessage(f"已撤销上一步{suffix}", 4000)

    def redo(self) -> None:
        if not self._redo:
            self.statusBar().showMessage("没有可重做的操作", 3000)
            return
        self._history.append(self._state_entry())
        moved = self._restore_state(self._redo.pop())
        suffix = f"（{moved} 个越界片段已移到空位）" if moved else ""
        self.statusBar().showMessage(f"已重做上一步{suffix}", 4000)

    def _restore_state(self, entry) -> int:
        """恢复一次历史状态：先回滚文档/片段，再恢复版式并做越界一致性处理。

        返回因版式恢复而被移动的越界片段数（0 表示没有越界）。
        """
        docs, snapshot, pages_order, layout, _kind = entry
        self.documents = list(docs)
        self._restore_pages_order(pages_order)
        self._suppress_dirty = True
        try:
            self.store.restore(snapshot)
        finally:
            self._suppress_dirty = False

        # 版式连同网格一起恢复；apply_layout 内部的 _on_layout_changed 会
        # set_grid + reflow，把任何越界格移到空位/新页（H1：不静默丢弃）。
        if layout is not None:
            self.apply_layout(*layout)
        else:  # 兼容没有版式字段的旧历史
            self._last_reflow_moved = self.store.reflow()
        moved = self._last_reflow_moved
        self.dirty = True
        self._rebuild_tree()
        self._restore_current_page()
        self._refresh_fragment_list()
        self._refresh_page_panel()
        self._update_actions()
        self._update_title()
        self._update_status()
        return moved

    def _restore_current_page(self) -> None:
        page = self.current_page
        if page is not None and self._doc_by_uid(page.doc_uid) is not None:
            self.select_page(page)
            return
        self.current_page = None
        self.canvas.show_hint(HINT_TEXT)
        self.page_label.setText("未打开页面")
        if self.documents and self.documents[0].pages:
            self.select_page(self.documents[0].pages[0])

    # ------------------------------------------------------------------ 版式

    def _layout_state(self) -> tuple[str, int, int, float, float]:
        """当前控件表示的版式：paper, rows, cols, margin, gap。"""
        return (
            self.paper_combo.currentText(),
            int(self.rows_spin.value()),
            int(self.cols_spin.value()),
            float(self.margin_spin.value()),
            float(self.gap_spin.value()),
        )

    def _on_layout_edited(self, *_args) -> None:
        """用户改动版式控件：写入历史并置 dirty（H1 / M3），再应用网格。"""
        if self._layout is not None and self._layout_state() != self._layout:
            self._push_layout_history()
            self.dirty = True
        self._on_layout_changed()

    def _on_layout_changed(self, *_args) -> None:
        self._layout = self._layout_state()
        self._layout_grid = self._current_grid()
        self._last_reflow_moved = 0
        if self._layout_grid is not None:
            self.store.set_grid(self._layout_grid.rows, self._layout_grid.cols)
            moved = self.store.reflow()
            self._last_reflow_moved = moved
            if moved:
                self.statusBar().showMessage("网格变小：越界片段已移到空位或新页", 5000)
                self._refresh_page_panel()
        self._sync_fragment_controls()
        self._update_layout_info()
        self._update_actions()

    def _current_grid(self) -> Grid | None:
        try:
            grid = build_grid(
                self.paper_combo.currentText(),
                self.rows_spin.value(),
                self.cols_spin.value(),
                self.margin_spin.value(),
                self.gap_spin.value(),
            )
        except ParameterError as exc:
            self.warn_label.setText(str(exc))
            self.warn_label.setVisible(True)
            return None
        self.warn_label.setVisible(False)
        return grid

    def apply_layout(self, paper: str, rows: int, cols: int, margin: float, gap: float) -> None:
        """批量设置版式控件（加载工程时使用，避免中间状态反复校验）。"""
        widgets = (
            self.paper_combo,
            self.rows_spin,
            self.cols_spin,
            self.margin_spin,
            self.gap_spin,
        )
        for widget in widgets:
            widget.blockSignals(True)
        try:
            index = self.paper_combo.findText(str(paper))
            if index >= 0:
                self.paper_combo.setCurrentIndex(index)
            self.rows_spin.setValue(int(rows))
            self.cols_spin.setValue(int(cols))
            self.margin_spin.setValue(float(margin))
            self.gap_spin.setValue(float(gap))
        finally:
            for widget in widgets:
                widget.blockSignals(False)
        self._on_layout_changed()

    def _plan_and_conflicts(self):
        """构建当前计划的 Plan 与目标格冲突列表（不修改状态）。"""
        conflicts: list[str] = []
        grid = self._layout_grid
        plan = build_plan(
            self.store.fragments,
            self.store.pages,
            self.documents,
            grid,
            on_conflict=lambda _index, message: conflicts.append(message),
        )
        return plan, conflicts

    def _update_layout_info(self) -> None:
        grid = self._layout_grid
        if grid is None:
            self.cell_label.setText("—")
            self.pages_label.setText("—")
            self.conflict_label.setVisible(False)
            return
        self.cell_label.setText(f"{grid.cell_w:.1f} × {grid.cell_h:.1f} pt")
        if not self.documents:
            self.pages_label.setText(f"0 页（每页 {grid.cells_per_page} 格）")
            self.conflict_label.setVisible(False)
            return
        try:
            plan, conflicts = self._plan_and_conflicts()
        except Exception as exc:  # noqa: BLE001 - 提示而非崩溃
            self.pages_label.setText(f"规划失败：{exc}")
            self.conflict_label.setVisible(False)
            return
        self.pages_label.setText(
            f"{plan.page_count} 页（{plan.fragment_count} 片段 / 每页 "
            f"{grid.cells_per_page} 格）"
        )
        if conflicts:
            self.conflict_label.setText("；".join(conflicts[:2]))
            self.conflict_label.setVisible(True)
        else:
            self.conflict_label.setVisible(False)

    # ------------------------------------------------------------------ 模板/批量

    def _refresh_templates(self) -> None:
        self._templates = list_templates()
        self.template_combo.blockSignals(True)
        try:
            self.template_combo.clear()
            self.template_combo.addItem("（当前版式）", None)
            for index, template in enumerate(self._templates):
                self.template_combo.addItem(template.name, index)
        finally:
            self.template_combo.blockSignals(False)

    def _on_template_activated(self, combo_index: int) -> None:
        data = self.template_combo.itemData(combo_index)
        if data is None or not (0 <= data < len(self._templates)):
            return
        template = self._templates[data]
        target = (template.paper, template.rows, template.cols, template.margin, template.gap)
        if self._layout is not None and target != self._layout:
            self._push_layout_history()
            self.dirty = True
        self.apply_layout(*target)
        self.act_snap.setChecked(template.snap)
        self._default_trim = template.trim
        self.statusBar().showMessage(
            f"已应用模板 {template.name}（{template.paper} "
            f"{template.rows}×{template.cols}）",
            5000,
        )

    def save_template_dialog(self) -> None:
        grid = self._current_grid()
        if grid is None:
            QMessageBox.warning(
                self, "版式参数不合法", self.warn_label.text() or "请检查版式设置"
            )
            return
        default = os.path.join(user_dir(), "自定义.json")
        path, _ = QFileDialog.getSaveFileName(
            self, "另存为模板", default, "模板 (*.json)"
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            saved = save_template(
                path,
                name=os.path.splitext(os.path.basename(path))[0],
                paper=grid.paper_name,
                rows=grid.rows,
                cols=grid.cols,
                margin=grid.margin,
                gap=grid.gap,
                trim=self._default_trim,
                snap=self.act_snap.isChecked(),
                cut=f"{grid.rows}x{grid.cols}",
            )
        except ParameterError as exc:
            QMessageBox.critical(self, "保存模板失败", str(exc))
            return
        self._refresh_templates()
        target = os.path.normcase(os.path.abspath(saved))
        for combo_index in range(self.template_combo.count()):
            data = self.template_combo.itemData(combo_index)
            if data is None:
                continue
            if os.path.normcase(os.path.abspath(self._templates[data].path)) == target:
                self.template_combo.blockSignals(True)
                self.template_combo.setCurrentIndex(combo_index)
                self.template_combo.blockSignals(False)
                break
        self.statusBar().showMessage(f"模板已保存：{saved}", 6000)

    def open_batch_dialog(self) -> None:
        grid = self._current_grid()
        if grid is None:
            QMessageBox.warning(
                self, "版式参数不合法", self.warn_label.text() or "请检查版式设置"
            )
            return
        dialog = BatchDialog(
            self._templates, grid, (grid.rows, grid.cols), self
        )
        dialog.exec()

    # ------------------------------------------------------------------ 工程

    def _default_project_path(self) -> str:
        if self.project_path:
            return _as_project_path(self.project_path)
        return os.path.join(os.getcwd(), "未命名.pdfmosaic")

    def save_project_dialog(self, force_new: bool = False) -> bool:
        if not self.documents:
            QMessageBox.information(self, "没有打开的文档", "请先打开 PDF")
            return False
        grid = self._current_grid()
        if grid is None:
            QMessageBox.warning(
                self, "版式参数不合法", self.warn_label.text() or "请检查版式设置"
            )
            return False

        path = None if force_new else self.project_path
        if path and path.lower().endswith(LEGACY_PROJECT_EXTENSION):
            # V2.2：旧工程另存为 .pdfmosaic，不覆盖原 .pdfcut 文件
            new_path = _as_project_path(path)
            QMessageBox.information(
                self,
                "旧工程另存为",
                f"该工程是更名前保存的 .pdfcut 文件。\n"
                f"将另存为：{os.path.basename(new_path)}\n（原文件保持不变）",
            )
            path = new_path
        elif path and not path.lower().endswith(PROJECT_EXTENSION):
            path = _as_project_path(path)
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "保存工程",
                self._default_project_path(),
                "PDFMosaic 工程 (*.pdfmosaic)",
            )
            if not path:
                return False
            path = _as_project_path(path)
        try:
            self.save_project_to(path)
        except (ProjectError, OSError) as exc:
            QMessageBox.critical(self, "保存工程失败", str(exc))
            return False
        return True

    def save_project_to(self, path: str) -> str:
        """无对话框保存（测试/脚本用），返回绝对路径。"""
        grid = self._current_grid()
        if grid is None:
            raise ProjectError(
                "版式参数不合法：" + (self.warn_label.text() or "请检查版式设置")
            )
        view = None
        if self.current_page is not None:
            doc = self._doc_by_uid(self.current_page.doc_uid)
            if doc is not None:
                view = {
                    "path": doc.path,
                    "page": self.current_page.page_index + 1,
                    "zoom": round(self.canvas.scale_factor(), 4),
                }
        data = build_project(
            path,
            self.documents,
            self.store.fragments,
            grid,
            snap=self.act_snap.isChecked(),
            view=view,
            pages=self.store.pages,
        )
        write_project(path, data)
        self.project_path = os.path.abspath(path)
        self.dirty = False
        self._update_title()
        self._update_status()
        self.statusBar().showMessage(f"工程已保存：{self.project_path}", 5000)
        return self.project_path

    def open_project_dialog(self) -> None:
        if not self._confirm_discard("打开工程"):
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "打开工程", os.getcwd(),
            "PDFMosaic 工程 (*.pdfmosaic *.pdfcut)"
        )
        if path:
            self.load_project(path)

    def load_project(self, path: str, relocator=None) -> bool:
        """读取工程并恢复文档/片段/版式。

        ``relocator`` 可选：``callable(missing: list[(index, path)]) -> dict[index, path]``，
        用于测试注入"重新定位"结果；默认弹出 :class:`MissingFilesDialog`。
        """
        try:
            project = read_project(path)
        except ProjectError as exc:
            QMessageBox.critical(self, "打开工程失败", str(exc))
            return False
        return self._apply_project(project, relocator=relocator)

    def _ask_relocate(self, missing: list[tuple[int, str]]) -> dict[int, str]:
        dialog = MissingFilesDialog(missing, self)
        if dialog.exec() == QDialog.Accepted:
            return dialog.resolved
        return {}

    def _apply_project(self, project, relocator=None) -> bool:
        warnings = list(project.warnings)
        skipped: list[str] = []
        relocated_count = 0

        self._reset_workspace()

        # 1) 先确认路径：存在的直接用，缺失的收集后统一重新定位
        paths: list[str | None] = []
        missing_entries: list[tuple[int, str]] = []
        for index, entry in enumerate(project.sources):
            if os.path.isfile(entry.path):
                paths.append(entry.path)
            else:
                paths.append(None)
                missing_entries.append((index, entry.path))

        if missing_entries:
            resolver = relocator if relocator is not None else self._ask_relocate
            resolved = resolver(missing_entries) or {}
            for index, new_path in resolved.items():
                if 0 <= index < len(paths) and os.path.isfile(new_path):
                    paths[index] = os.path.abspath(new_path)
                    relocated_count += 1

        # 2) 打开可用文档；缺失/损坏的保留 None 占位，片段稍后清理
        matched: list[DocumentItem | None] = []
        for index, path in enumerate(paths):
            if path is None or not os.path.isfile(path):
                skipped.append(project.sources[index].path)
                matched.append(None)
                continue
            reporter = Reporter(quiet=True)
            try:
                source = open_source(os.path.abspath(path), "normalize", reporter)
            except PdfMosaicError as exc:
                skipped.append(f"{path}：{exc}")
                matched.append(None)
                continue
            doc = DocumentItem(self._next_uid, os.path.abspath(path), source)
            self._next_uid += 1
            self.documents.append(doc)
            self._owned_sources.append(source)
            matched.append(doc)
            warnings.extend(reporter.warnings)

        # 3) 版式
        layout = project.layout if isinstance(project.layout, dict) else {}
        try:
            paper = str(layout.get("paper") or "A4")
            rows = int(layout.get("rows") or 2)
            cols = int(layout.get("cols") or 2)
            margin = float(layout["margin"]) if layout.get("margin") is not None else 24.0
            gap = float(layout["gap"]) if layout.get("gap") is not None else 8.0
        except (TypeError, ValueError) as exc:
            warnings.append(f"工程版式字段无效（{exc}），已使用默认 A4 2×2 / 24 / 8")
            paper, rows, cols, margin, gap = "A4", 2, 2, 24.0, 8.0
        self.apply_layout(paper, rows, cols, margin, gap)
        self.act_snap.setChecked(bool(project.snap))

        # 4) 片段
        fragments: list[ClipFragment] = []
        entry_uid: dict[int, int] = {}
        dropped = 0
        for index, entry in enumerate(project.fragments):
            if not (0 <= entry.source < len(matched)):
                warnings.append(f"fragments[{index}] 的 source 下标越界，已跳过")
                dropped += 1
                continue
            doc = matched[entry.source]
            if doc is None:
                warnings.append(f"fragments[{index}] 引用的文档未加载，已跳过")
                dropped += 1
                continue
            page = doc.page_by_index(entry.page - 1)
            if page is None:
                warnings.append(f"fragments[{index}] 的页码 {entry.page} 不存在，已跳过")
                dropped += 1
                continue

            x0, y0, x1, y1 = entry.clip
            x0, x1 = sorted((x0, x1))
            y0, y1 = sorted((y0, y1))
            x0 = max(0.0, min(x0, page.width))
            x1 = max(0.0, min(x1, page.width))
            y0 = max(0.0, min(y0, page.height))
            y1 = max(0.0, min(y1, page.height))
            if x1 - x0 < 1 or y1 - y0 < 1:
                warnings.append(f"fragments[{index}] 的 clip 无有效区域，已跳过")
                dropped += 1
                continue

            cell = entry.cell
            if cell is not None and self._layout_grid is not None:
                if not (
                    0 <= cell[0] < self._layout_grid.rows
                    and 0 <= cell[1] < self._layout_grid.cols
                ):
                    warnings.append(
                        f"fragments[{index}] 的目标格 {cell} 超出网格，已改为自动填充"
                    )
                    cell = None

            uid = len(fragments) + 1
            entry_uid[index] = uid
            fragments.append(
                ClipFragment(
                    page=page,
                    clip=(x0, y0, x1, y1),
                    rotate=entry.rotate,
                    cell=cell,
                    trim=entry.trim,
                    uid=uid,
                    offset_dx=entry.offset_dx,
                    offset_dy=entry.offset_dy,
                    scale=entry.scale,
                )
            )
        if dropped:
            warnings.append(f"共 {dropped} 个片段因引用失效被清理")

        # 5) 显式页面（schema 2）；旧工程为 None → 自动推导
        pages: list[OutputPage] | None = None
        if project.pages is not None:
            pages = []
            for page_index, cells in enumerate(project.pages):
                page = OutputPage()
                for (row, col, frag_index) in cells:
                    uid = entry_uid.get(frag_index)
                    if uid is None:
                        warnings.append(
                            f"pages[{page_index}] 引用了已跳过的片段 {frag_index}，已忽略"
                        )
                        continue
                    if not (0 <= row < rows and 0 <= col < cols):
                        warnings.append(
                            f"pages[{page_index}] 的格 ({row},{col}) 超出 "
                            f"{rows}×{cols} 网格，已忽略"
                        )
                        continue
                    if (row, col) in page.cells:
                        warnings.append(
                            f"pages[{page_index}] 的格 ({row},{col}) 重复，已保留先出现者"
                        )
                        continue
                    page.cells[(row, col)] = uid
                pages.append(page)

        self._suppress_dirty = True
        try:
            self.store.load_state(fragments, pages, (rows, cols))
        finally:
            self._suppress_dirty = False

        self.project_path = project.path
        self.dirty = False
        self._history.clear()
        self._redo.clear()
        self._rebuild_tree()
        self._refresh_fragment_list(0 if fragments else -1)
        self._refresh_page_panel()
        self._update_layout_info()
        self._update_actions()
        self._update_title()
        self._update_status()

        # 5) 视图状态（当前页 + 缩放）
        target_page = self.documents[0].pages[0] if self.documents else None
        zoom = None
        view = project.view
        if isinstance(view, dict) and self.documents:
            vpath = view.get("path")
            if isinstance(vpath, str):
                for doc in self.documents:
                    if os.path.normcase(os.path.abspath(doc.path)) == os.path.normcase(
                        os.path.abspath(vpath)
                    ):
                        vpage = view.get("page")
                        if isinstance(vpage, int):
                            page = doc.page_by_index(vpage - 1)
                            if page is not None:
                                target_page = page
                        break
            if isinstance(view.get("zoom"), (int, float)) and view["zoom"] > 0:
                zoom = float(view["zoom"])

        if target_page is not None:
            self.select_page(target_page)
            if zoom is not None:
                self.canvas.set_zoom_scale(zoom)
        else:
            self.current_page = None
            self.canvas.show_hint("工程中的源文件均不可用，请重新打开 PDF")
            self.page_label.setText("未打开页面")

        if skipped or warnings or relocated_count:
            message = []
            if missing_entries and not relocated_count:
                message.append(
                    "以下源文件缺失，已跳过（可用「打开工程」后重新定位）：\n"
                    + "\n".join(path for _, path in missing_entries)
                )
            elif relocated_count:
                message.append(f"已重新定位 {relocated_count} 个源文件。")
            if skipped and relocated_count:
                message.append("仍无法打开：\n" + "\n".join(skipped))
            if warnings:
                message.append("其他提示：\n" + "\n".join(warnings[:10]))
            QMessageBox.warning(self, "工程已打开（部分内容缺失）", "\n\n".join(message))
        else:
            if project.legacy:
                self.statusBar().showMessage(
                    f"已打开旧版 .pdfcut 工程：{project.path}"
                    "（保存时将另存为 .pdfmosaic，原文件不变）",
                    8000,
                )
            else:
                self.statusBar().showMessage(
                    f"工程已打开：{project.path}（{len(fragments)} 个片段）", 6000
                )
        return True

    # ------------------------------------------------------------------ 导出/预览

    def export_to(self, path: str) -> dict:
        """无对话框导出（供测试/脚本调用），返回 document_stats。"""
        grid = self._current_grid()
        if grid is None:
            raise ParameterError("版式参数不合法，请先修正右侧提示")
        if not self.store.pages:
            raise PdfMosaicError("没有输出页可导出")
        plan, conflicts = self._plan_and_conflicts()
        stats = export_pdf(plan, [d.source for d in self.documents], path)
        self._update_title()
        overflow = overflow_count(plan)
        if conflicts:
            self.statusBar().showMessage("导出完成（个别片段被跳过，见版式面板提示）", 6000)
        elif overflow:
            self.statusBar().showMessage(
                f"导出完成：{overflow} 个片段超出页面，已裁切到纸张内", 6000
            )
        return stats

    def export_dialog(self) -> None:
        if not self.store.pages:
            QMessageBox.information(self, "没有输出页", "请先在页面上拖动框选片段")
            return
        grid = self._current_grid()
        if grid is None:
            QMessageBox.warning(
                self, "版式参数不合法", self.warn_label.text() or "请检查版式设置"
            )
            return

        suggested = os.path.join(os.getcwd(), "PDFMosaic-v15.pdf")
        path, _ = QFileDialog.getSaveFileName(
            self, "导出 PDF", suggested, "PDF 文件 (*.pdf)"
        )
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"

        try:
            stats = self.export_to(path)
        except (PdfMosaicError, ParameterError) as exc:
            QMessageBox.critical(self, "导出失败", str(exc))
            return

        self.statusBar().showMessage(f"已导出：{path}", 8000)
        dialog = ExportPreviewDialog(path, stats, grid, len(self.store), self)
        dialog.exec()

    def preview_layout(self) -> None:
        """拼版预览：生成临时 PDF 逐页查看，确认后再走导出对话框。"""
        if not self.store.fragments:
            QMessageBox.information(self, "没有片段", "请先在页面上拖动框选片段")
            return
        grid = self._current_grid()
        if grid is None:
            QMessageBox.warning(
                self, "版式参数不合法", self.warn_label.text() or "请检查版式设置"
            )
            return
        try:
            plan, conflicts = self._plan_and_conflicts()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "预览失败", str(exc))
            return
        if conflicts:
            self.statusBar().showMessage("部分目标格冲突，预览已按自动填充处理", 5000)

        dialog = LayoutPreviewDialog(
            plan,
            [d.source for d in self.documents],
            self,
            store=self.store,
            documents=self.documents,
            host=self,
        )
        result = dialog.exec()
        if result == QDialog.Accepted and dialog.approved:
            self.export_dialog()

    def preview_push_undo(self) -> None:
        """供拼版预览在拖动开始时压入撤销快照。"""
        self._push_history()

    # ------------------------------------------------------------------ 关闭/工作区

    def close_all(self) -> None:
        if not self.documents and not self.store.fragments:
            return
        if not self._confirm_discard("关闭全部文档"):
            return
        self._reset_workspace()
        self.project_path = None
        self.dirty = False
        self._update_layout_info()
        self._update_actions()
        self._update_title()
        self._update_status()

    def _reset_workspace(self) -> None:
        """关闭所有源文档并清空片段/历史（不询问）。"""
        self._history.clear()
        self._redo.clear()
        self.store.reset()
        close_sources(self._owned_sources)
        self._owned_sources.clear()
        self.documents.clear()
        self.current_page = None
        self._selected_uid = None
        self.tree.clear()
        self.frag_list.clear()
        self._page_thumb_cache.clear()
        self._frag_thumb_cache.clear()
        self.canvas.show_hint(HINT_TEXT)
        self.page_label.setText("未打开页面")
        self.selection_label.setText("未选中片段")
        self.canvas.set_selected(None)
        if hasattr(self, "page_list"):
            self.page_list.clear()
        self.dirty = False
        self._sync_fragment_controls()

    def _confirm_discard(self, action: str) -> bool:
        """有未保存修改时询问；返回是否可以继续。"""
        if not self.dirty:
            return True
        buttons = QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel
        ret = QMessageBox.warning(
            self,
            "未保存的工程修改",
            f"当前工作区有未保存的修改。\n是否在{action}前保存工程？",
            buttons,
            QMessageBox.Save,
        )
        if ret == QMessageBox.Cancel:
            return False
        if ret == QMessageBox.Save:
            return self.save_project_dialog()
        return True

    # ------------------------------------------------------------------ 状态

    def _update_actions(self) -> None:
        has_fragments = bool(self.store)
        has_pages = bool(self.store.pages)
        can_export = has_pages and self._layout_grid is not None
        self.act_undo.setEnabled(self.can_undo())
        self.act_redo.setEnabled(self.can_redo())
        self.act_export.setEnabled(can_export)
        self.act_preview.setEnabled(can_export)
        self.act_rotate.setEnabled(has_fragments)
        self.btn_export.setEnabled(can_export)
        self.btn_preview.setEnabled(can_export)
        for btn in (self.btn_remove, self.btn_clear):
            btn.setEnabled(has_fragments)
        row = self._selected_row()
        self.btn_up.setEnabled(has_fragments and row > 0)
        self.btn_down.setEnabled(has_fragments and 0 <= row < len(self.store) - 1)
        self.act_save_project.setEnabled(bool(self.documents))
        page_row = self._current_page_row()
        self.btn_page_dup.setEnabled(has_pages)
        self.btn_page_del.setEnabled(has_pages)
        self.btn_page_up.setEnabled(has_pages and page_row > 0)
        self.btn_page_down.setEnabled(
            has_pages and 0 <= page_row < len(self.store.pages) - 1
        )

    def _update_title(self) -> None:
        parts = [WINDOW_TITLE]
        if self.project_path:
            parts.append(f"工程 {os.path.basename(self.project_path)}")
        if self.documents:
            pages = sum(len(d.pages) for d in self.documents)
            parts.append(f"{len(self.documents)} 个文件 / {pages} 页")
            parts.append(f"{len(self.store)} 个片段")
            parts.append(f"{self.store.page_count} 个输出页")
        else:
            parts.append("未打开文件")
        if self.dirty and (self.documents or len(self.store)):
            parts.append("未保存 *")
        self.setWindowTitle(" — ".join(parts))

    def _show_temporary(self, message: str, timeout_ms: int = 5000) -> None:
        """显示临时提示，并在 timeout 内阻止 _update_status 覆盖它。"""
        self._temporary_until = time.monotonic() + timeout_ms / 1000.0
        self.statusBar().showMessage(message, timeout_ms)
        # 超时后恢复常驻状态文本
        QTimer.singleShot(timeout_ms + 50, self._update_status)

    def _update_status(self) -> None:
        if time.monotonic() < self._temporary_until:
            return
        grid = self._layout_grid
        layout = (
            f"{grid.paper_name} {grid.rows}×{grid.cols}（每页 {grid.cells_per_page} 格）"
            if grid is not None
            else "版式参数不合法"
        )
        pages = sum(len(d.pages) for d in self.documents)
        project = self.project_path or "未保存工程"
        message = (
            f"工程：{project}　|　已打开 {len(self.documents)} 个文件 / {pages} 页；"
            f"{len(self.store)} 个片段 / {self.store.page_count} 个输出页；版式 {layout}"
        )
        try:
            plan, _conflicts = self._plan_and_conflicts()
            overflow = overflow_count(plan)
        except Exception:  # noqa: BLE001
            overflow = 0
        if overflow:
            message += f" · 超出页面 {overflow} 个（导出时裁切）"
        if self.dirty and (self.documents or len(self.store)):
            message += " · 未保存"
        self.statusBar().showMessage(message)

    def _about(self) -> None:
        import platform

        import fitz
        from PySide6 import __version__ as pyside_version
        from PySide6.QtCore import qVersion

        QMessageBox.about(
            self,
            "关于 PDFMosaic",
            f"PDFMosaic {APP_VERSION}\n\n"
            "块级切割重组：框选矩形 → 按网格重排到新纸张，全程矢量复制、不栅格化。\n"
            "支持页内偏移/缩放、显式输出页、模板、批量处理与工程文件。\n\n"
            f"PyMuPDF {fitz.version[0]}（MuPDF {fitz.version[1]}）\n"
            f"PySide6 {pyside_version} / Qt {qVersion()}\n"
            f"Python {platform.python_version()}\n\n"
            "许可：AGPL-3.0（Copyright (C) 2026 PDFMosaic contributors）\n"
            "第三方声明见 THIRD-PARTY-NOTICES.md；完整许可见 LICENSE。",
        )

    # ------------------------------------------------------------------ 事件

    def dragEnterEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if any(
            u.isLocalFile()
            and (u.toLocalFile().lower().endswith(".pdf")
                 or u.toLocalFile().lower().endswith(PROJECT_EXTENSION)
                 or u.toLocalFile().lower().endswith(LEGACY_PROJECT_EXTENSION))
            for u in urls
        ):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        pdfs: list[str] = []
        projects: list[str] = []
        for url in event.mimeData().urls():
            if not url.isLocalFile():
                continue
            path = url.toLocalFile()
            if path.lower().endswith(".pdf"):
                pdfs.append(path)
            elif path.lower().endswith((PROJECT_EXTENSION, LEGACY_PROJECT_EXTENSION)):
                projects.append(path)
        if projects:
            if self._confirm_discard("打开工程"):
                self.load_project(projects[0])
            event.acceptProposedAction()
        elif pdfs:
            self.load_files(pdfs)
            event.acceptProposedAction()

    def closeEvent(self, event) -> None:
        if not self._confirm_discard("退出"):
            event.ignore()
            return
        self._shutdown()
        event.accept()

    def _shutdown(self) -> None:
        close_sources(self._owned_sources)
        self._owned_sources.clear()
        self.documents.clear()
