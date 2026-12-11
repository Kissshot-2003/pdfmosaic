"""主窗口：文档/页面树、页面画布、片段列表、版式与导出。"""

from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)

from ..engine import PdfCutError, Reporter, close_sources, open_source
from ..geometry import Grid, ParameterError
from .canvas import PageView
from .export import build_grid, build_plan, export_pdf
from .preview import ExportPreviewDialog
from .state import ClipFragment, DocumentItem, FragmentStore, PageRef
from .thumbs import fragment_pixmap, page_pixmap

HINT_TEXT = "打开 PDF（Ctrl+O 或拖入窗口）后，在页面上拖动框选片段"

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
"""


class MainWindow(QMainWindow):
    """V1 GUI：固定网格 + 框选多区域。"""

    PAGE_DPI = 150       # 画布显示用的页面位图分辨率（仅显示，导出为矢量）
    THUMB_WIDTH = 96     # 左侧页缩略图宽度（px）
    FRAG_THUMB = 72      # 右侧片段缩略图宽度（px）

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.documents: list[DocumentItem] = []
        self.store = FragmentStore(self)
        self.current_page: PageRef | None = None
        self.dirty = False
        self._layout_grid: Grid | None = None
        self._page_thumb_cache: dict[tuple[int, int], QPixmap] = {}
        self._frag_thumb_cache: dict[tuple, QPixmap] = {}

        self.setWindowTitle("pdfcut V1")
        self.resize(1440, 900)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)

        self._build_actions()
        self._build_ui()
        self._connect()
        self._on_layout_changed()          # 初始化版式信息
        self._update_actions()
        self._update_title()
        self._update_status()
        self.canvas.show_hint(HINT_TEXT)

    # ------------------------------------------------------------------ 构建

    def _build_actions(self) -> None:
        self.act_open = QAction("打开 PDF…", self)
        self.act_open.setShortcut(QKeySequence.StandardKey.Open)
        self.act_export = QAction("导出 PDF…", self)
        self.act_export.setShortcut(QKeySequence("Ctrl+E"))
        self.act_undo = QAction("撤销", self)
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_close_all = QAction("关闭全部文档", self)
        self.act_quit = QAction("退出", self)
        self.act_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self.act_about = QAction("关于 pdfcut", self)

        menubar = self.menuBar()
        file_menu = menubar.addMenu("文件")
        file_menu.addAction(self.act_open)
        file_menu.addAction(self.act_export)
        file_menu.addSeparator()
        file_menu.addAction(self.act_close_all)
        file_menu.addSeparator()
        file_menu.addAction(self.act_quit)

        edit_menu = menubar.addMenu("编辑")
        edit_menu.addAction(self.act_undo)

        help_menu = menubar.addMenu("帮助")
        help_menu.addAction(self.act_about)

        toolbar = QToolBar("主工具栏", self)
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(16, 16))
        toolbar.addAction(self.act_open)
        toolbar.addAction(self.act_export)
        toolbar.addSeparator()
        toolbar.addAction(self.act_undo)
        self.addToolBar(toolbar)

    def _build_ui(self) -> None:
        # ---- 左：文档 / 页面树
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(8, 8, 8, 8)
        left_layout.setSpacing(6)
        doc_label = QLabel("文档 / 页面")
        doc_label.setStyleSheet("color:#3b4452;font-weight:600;")
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(self.THUMB_WIDTH, self.THUMB_WIDTH))
        self.tree.setAnimated(True)
        self.tree.setMinimumWidth(280)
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
        right.setMinimumWidth(330)
        right.setMaximumWidth(430)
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
        right_layout.addWidget(frag_group, 1)

        layout_group = QGroupBox("版式")
        form = QFormLayout(layout_group)
        form.setContentsMargins(10, 8, 10, 8)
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
        right_layout.addWidget(layout_group)

        self.btn_export = QPushButton("导出 PDF")
        self.btn_export.setObjectName("export")
        self.btn_export.setMinimumHeight(38)
        right_layout.addWidget(self.btn_export)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(center)
        splitter.addWidget(right)
        splitter.setSizes([320, 760, 350])
        splitter.setStretchFactor(1, 1)
        splitter.setChildrenCollapsible(False)
        self.setCentralWidget(splitter)

        self.status_hint = QLabel("拖动框选 · Ctrl+滚轮缩放 · Ctrl+Z 撤销")
        self.status_hint.setStyleSheet("color:#6b7280;")
        self.statusBar().addPermanentWidget(self.status_hint)
        self.statusBar().showMessage("就绪")

    def _connect(self) -> None:
        self.act_open.triggered.connect(self.open_files_dialog)
        self.act_export.triggered.connect(self.export_dialog)
        self.act_undo.triggered.connect(self.undo)
        self.act_close_all.triggered.connect(self.close_all)
        self.act_quit.triggered.connect(self.close)
        self.act_about.triggered.connect(self._about)

        self.store.changed.connect(self._on_store_changed)
        self.canvas.selectionMade.connect(self._on_selection)
        self.tree.itemClicked.connect(self._on_tree_clicked)

        self.frag_list.itemSelectionChanged.connect(self._update_actions)
        self.btn_up.clicked.connect(lambda: self._move_fragment(-1))
        self.btn_down.clicked.connect(lambda: self._move_fragment(1))
        self.btn_remove.clicked.connect(self._remove_fragment)
        self.btn_clear.clicked.connect(self._clear_fragments)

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
                widget.currentIndexChanged.connect(self._on_layout_changed)
            else:
                widget.valueChanged.connect(self._on_layout_changed)

        self.btn_export.clicked.connect(self.export_dialog)

    # ------------------------------------------------------------------ 打开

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
        existing = {
            os.path.normcase(os.path.abspath(d.path)) for d in self.documents
        }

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
            except PdfCutError as exc:
                errors.append(str(exc))
                continue

            doc = DocumentItem(path, len(self.documents), source)
            self.documents.append(doc)
            existing.add(key)
            added.append(doc)
            warnings.extend(reporter.warnings)
            self._add_tree_item(doc)

        if added and self.current_page is None and added[0].pages:
            self.select_page(added[0].pages[0])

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
        self.tree.addTopLevelItem(root)
        for page in doc.pages:
            child = QTreeWidgetItem(
                [f"{page.label} · {page.width:.0f}×{page.height:.0f}"]
            )
            child.setToolTip(
                0,
                f"{page.label}　{page.width:.2f}×{page.height:.2f} pt\n"
                f"源文件：{doc.path}",
            )
            child.setData(0, Qt.UserRole, page)
            icon = self._page_thumb(doc, page)
            if icon is not None:
                child.setIcon(0, QIcon(icon))
            root.addChild(child)
        root.setExpanded(True)

    def _page_thumb(self, doc: DocumentItem, page: PageRef) -> QPixmap | None:
        key = (doc.doc_index, page.page_index)
        cached = self._page_thumb_cache.get(key)
        if cached is not None:
            return cached
        try:
            dpi = max(10, round(self.THUMB_WIDTH / page.width * 72))
            pix = page_pixmap(doc.source, page, dpi=dpi)
        except PdfCutError:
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
            fragment.page.doc_index,
            fragment.page.page_index,
            tuple(round(v, 2) for v in fragment.clip),
        )
        cached = self._frag_thumb_cache.get(key)
        if cached is not None:
            return cached
        doc = self.documents[fragment.page.doc_index]
        try:
            pix = fragment_pixmap(doc.source, fragment, width=self.FRAG_THUMB)
        except PdfCutError:
            return QPixmap()
        self._frag_thumb_cache[key] = pix
        return pix

    # ------------------------------------------------------------------ 页面

    def select_page(self, page: PageRef) -> None:
        if not (0 <= page.doc_index < len(self.documents)):
            return
        doc = self.documents[page.doc_index]
        try:
            pixmap = page_pixmap(doc.source, page, dpi=self.PAGE_DPI)
        except PdfCutError as exc:
            QMessageBox.warning(self, "无法显示页面", str(exc))
            return

        self.current_page = page
        self.canvas.set_page(page, pixmap, self.store.for_page(page))
        self.page_label.setText(
            f"{doc.name} · 第 {page.page_index + 1} 页 · "
            f"{page.width:.0f}×{page.height:.0f} pt"
        )
        self._sync_tree_selection(page)

    def _on_tree_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        page = item.data(0, Qt.UserRole)
        if isinstance(page, PageRef):
            self.select_page(page)

    def _sync_tree_selection(self, page: PageRef) -> None:
        it = QTreeWidgetItemIterator(self.tree)
        while it.value():
            item = it.value()
            if item.data(0, Qt.UserRole) == page:
                self.tree.setCurrentItem(item)
                return
            it += 1

    # ------------------------------------------------------------------ 片段

    def _on_selection(self, rect) -> None:
        if self.current_page is None:
            return
        fragment = self.store.add(
            self.current_page,
            (rect.left(), rect.top(), rect.right(), rect.bottom()),
        )
        if fragment is None:
            self.statusBar().showMessage("框选区域太小，已忽略", 3000)
            return
        self.statusBar().showMessage(
            f"已添加片段 {len(self.store)}：{fragment.size_text()}", 3000
        )
        QTimer.singleShot(3200, self._update_status)

    def _on_store_changed(self) -> None:
        self.dirty = True
        self._refresh_fragment_list()
        if self.current_page is not None:
            self.canvas.set_fragments(self.store.for_page(self.current_page))
        self._update_layout_info()
        self._update_actions()
        self._update_title()
        self._update_status()

    def _refresh_fragment_list(self, select_index: int | None = None) -> None:
        row = self.frag_list.currentRow() if select_index is None else select_index
        self.frag_list.blockSignals(True)
        self.frag_list.clear()
        for index, fragment in enumerate(self.store.fragments):
            doc = self.documents[fragment.page.doc_index]
            item = QListWidgetItem(
                QIcon(self._fragment_thumb(fragment)),
                f"{index + 1}. {doc.name} · {fragment.page.label}\n{fragment.size_text()}",
            )
            item.setSizeHint(QSize(0, 86))
            self.frag_list.addItem(item)
        self.frag_list.blockSignals(False)
        if 0 <= row < self.frag_list.count():
            self.frag_list.setCurrentRow(row)
        elif self.frag_list.count():
            self.frag_list.setCurrentRow(min(len(self.store) - 1, self.frag_list.count() - 1))

    def _selected_row(self) -> int:
        return self.frag_list.currentRow()

    def _move_fragment(self, delta: int) -> None:
        row = self._selected_row()
        if row < 0:
            return
        new_row = self.store.move(row, delta)
        self._refresh_fragment_list(new_row)
        self._update_actions()

    def _remove_fragment(self) -> None:
        row = self._selected_row()
        if row < 0:
            return
        self.store.remove(row)
        self._refresh_fragment_list(min(row, max(len(self.store) - 1, 0)))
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
            self.store.clear()

    def undo(self) -> None:
        if self.store.undo():
            self.statusBar().showMessage("已撤销上一步", 3000)
        else:
            self.statusBar().showMessage("没有可撤销的操作", 3000)

    # ------------------------------------------------------------------ 版式

    def _on_layout_changed(self, *_args) -> None:
        self._layout_grid = self._current_grid()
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

    def _update_layout_info(self) -> None:
        grid = self._layout_grid
        if grid is None:
            self.cell_label.setText("—")
            self.pages_label.setText("—")
            return
        self.cell_label.setText(f"{grid.cell_w:.1f} × {grid.cell_h:.1f} pt")
        if not self.store.fragments or not self.documents:
            self.pages_label.setText(f"0 页（每页 {grid.cells_per_page} 格）")
            return
        try:
            plan = build_plan(self.store.fragments, self.documents, grid)
            self.pages_label.setText(
                f"{plan.page_count} 页（{plan.fragment_count} 片段 / 每页 "
                f"{grid.cells_per_page} 格）"
            )
        except Exception as exc:  # noqa: BLE001 - 提示而非崩溃
            self.pages_label.setText(f"规划失败：{exc}")

    # ------------------------------------------------------------------ 导出

    def export_to(self, path: str) -> dict:
        """无对话框导出（供测试/脚本调用），返回 document_stats。"""
        grid = self._current_grid()
        if grid is None:
            raise ParameterError("版式参数不合法，请先修正右侧提示")
        if not self.store.fragments:
            raise PdfCutError("没有片段可导出")
        plan = build_plan(self.store.fragments, self.documents, grid)
        stats = export_pdf(plan, [d.source for d in self.documents], path)
        self.dirty = False
        self._update_title()
        self._update_status()
        return stats

    def export_dialog(self) -> None:
        if not self.store.fragments:
            QMessageBox.information(self, "没有片段", "请先在页面上拖动框选片段")
            return
        grid = self._current_grid()
        if grid is None:
            QMessageBox.warning(
                self, "版式参数不合法", self.warn_label.text() or "请检查版式设置"
            )
            return

        suggested = os.path.join(os.getcwd(), "pdfcut-v1.pdf")
        path, _ = QFileDialog.getSaveFileName(
            self, "导出 PDF", suggested, "PDF 文件 (*.pdf)"
        )
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"

        try:
            stats = self.export_to(path)
        except (PdfCutError, ParameterError) as exc:
            QMessageBox.critical(self, "导出失败", str(exc))
            return

        self.statusBar().showMessage(f"已导出：{path}", 8000)
        dialog = ExportPreviewDialog(path, stats, grid, len(self.store), self)
        dialog.exec()

    # ------------------------------------------------------------------ 其它

    def close_all(self) -> None:
        if not self.documents:
            return
        ret = QMessageBox.question(
            self,
            "关闭全部文档",
            "关闭全部文档并清空片段？（未导出的片段会丢失）",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ret != QMessageBox.Yes:
            return
        self._reset_workspace()

    def _reset_workspace(self) -> None:
        close_sources([d.source for d in self.documents])
        self.documents.clear()
        self.store.reset()
        self.current_page = None
        self.tree.clear()
        self.frag_list.clear()
        self._page_thumb_cache.clear()
        self._frag_thumb_cache.clear()
        self.canvas.show_hint(HINT_TEXT)
        self.page_label.setText("未打开页面")
        self.dirty = False
        self._update_layout_info()
        self._update_actions()
        self._update_title()
        self._update_status()

    def _update_actions(self) -> None:
        has_fragments = bool(self.store)
        can_export = has_fragments and self._layout_grid is not None
        self.act_undo.setEnabled(self.store.can_undo())
        self.act_export.setEnabled(can_export)
        self.btn_export.setEnabled(can_export)
        for btn in (self.btn_remove, self.btn_clear):
            btn.setEnabled(has_fragments)
        row = self._selected_row()
        self.btn_up.setEnabled(has_fragments and row > 0)
        self.btn_down.setEnabled(has_fragments and 0 <= row < len(self.store) - 1)

    def _update_title(self) -> None:
        if not self.documents:
            self.setWindowTitle("pdfcut V1 — 未打开文件")
            return
        pages = sum(len(d.pages) for d in self.documents)
        parts = [f"{len(self.documents)} 个文件 / {pages} 页", f"{len(self.store)} 个片段"]
        if self.dirty and len(self.store):
            parts.append("未导出 *")
        self.setWindowTitle("pdfcut V1 — " + " · ".join(parts))

    def _update_status(self) -> None:
        grid = self._layout_grid
        layout = (
            f"{grid.paper_name} {grid.rows}×{grid.cols}（每页 {grid.cells_per_page} 格）"
            if grid is not None
            else "版式参数不合法"
        )
        pages = sum(len(d.pages) for d in self.documents)
        message = (
            f"已打开 {len(self.documents)} 个文件 / {pages} 页；"
            f"{len(self.store)} 个片段；版式 {layout}"
        )
        if self.dirty and len(self.store) and self.documents:
            message += " · 未导出"
        self.statusBar().showMessage(message)

    def _about(self) -> None:
        QMessageBox.about(
            self,
            "关于 pdfcut",
            "pdfcut V1（GUI MVP）\n\n"
            "固定网格 + 框选多区域：把 PDF 页面切成矩形块，按网格重排到新纸张，"
            "全程矢量复制、不栅格化。\n\n"
            "导出复用 V0 的 planning / engine 核心，与命令行结果一致。\n"
            "PySide6 / PyMuPDF",
        )

    # ------------------------------------------------------------------ 事件

    def dragEnterEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if any(u.isLocalFile() and u.toLocalFile().lower().endswith(".pdf") for u in urls):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [
            u.toLocalFile()
            for u in event.mimeData().urls()
            if u.isLocalFile() and u.toLocalFile().lower().endswith(".pdf")
        ]
        if paths:
            self.load_files(paths)
            event.acceptProposedAction()

    def closeEvent(self, event) -> None:
        if self.store.fragments and self.dirty:
            ret = QMessageBox.question(
                self,
                "退出确认",
                "还有片段没有导出，确定退出吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ret != QMessageBox.Yes:
                event.ignore()
                return
        self._shutdown()
        event.accept()

    def _shutdown(self) -> None:
        close_sources([d.source for d in self.documents])
        self.documents.clear()
