"""批量处理对话框：多文件 + 模板 + 合并选项，调用 :func:`pdfmosaic.batch.run_batch`。"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from ..batch import BatchResult, run_batch
from ..geometry import Grid, ParameterError, parse_grid
from ..templates import Template

CURRENT_LAYOUT = "（使用当前版式）"


class BatchDialog(QDialog):
    """选择文件、输出目录与模板，执行批量切割并显示汇总。"""

    def __init__(
        self,
        templates,
        current_grid: Grid,
        current_cut: tuple[int, int] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("批量处理")
        self.resize(760, 640)
        self._templates = list(templates)
        self._current_grid = current_grid
        self._last_grid: Grid | None = None
        self.result: BatchResult | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)

        files_row = QHBoxLayout()
        self.file_list = QListWidget()
        self.file_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        side = QVBoxLayout()
        self.btn_add = QPushButton("添加 PDF…")
        self.btn_remove = QPushButton("移除选中")
        self.btn_clear = QPushButton("清空")
        for btn in (self.btn_add, self.btn_remove, self.btn_clear):
            btn.setFixedHeight(28)
            side.addWidget(btn)
        side.addStretch(1)
        files_row.addWidget(self.file_list, 1)
        files_row.addLayout(side)
        layout.addLayout(files_row, 1)

        form = QFormLayout()
        out_row = QHBoxLayout()
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("输出目录")
        self.btn_out = QPushButton("浏览…")
        out_row.addWidget(self.output_edit, 1)
        out_row.addWidget(self.btn_out)
        form.addRow("输出目录", out_row)

        self.template_combo = QComboBox()
        self.template_combo.addItem(CURRENT_LAYOUT, None)
        for template in self._templates:
            self.template_combo.addItem(template.name, template)
        form.addRow("模板", self.template_combo)

        self.cut_edit = QLineEdit()
        self.cut_edit.setPlaceholderText("切割网格，如 2x2；留空 = 模板 cut 或输出网格")
        if current_cut:
            self.cut_edit.setText(f"{current_cut[0]}x{current_cut[1]}")
        form.addRow("切割", self.cut_edit)

        self.chk_merge = QCheckBox("合并为一个 PDF（merged-cut.pdf）")
        self.chk_stop = QCheckBox("遇到加密/损坏文件时停止（默认跳过并继续）")
        form.addRow("", self.chk_merge)
        form.addRow("", self.chk_stop)
        layout.addLayout(form)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("完成后的汇总会显示在这里")
        layout.addWidget(self.log, 1)

        buttons = QDialogButtonBox()
        self.btn_run = buttons.addButton("开始批量", QDialogButtonBox.ActionRole)
        self.btn_open = buttons.addButton("打开输出目录", QDialogButtonBox.ActionRole)
        self.btn_close = buttons.addButton("关闭", QDialogButtonBox.RejectRole)
        self.btn_open.setEnabled(False)
        layout.addWidget(buttons)

        self.btn_add.clicked.connect(self.add_files)
        self.btn_remove.clicked.connect(self.remove_selected)
        self.btn_clear.clicked.connect(self.file_list.clear)
        self.btn_out.clicked.connect(self.choose_output)
        self.btn_run.clicked.connect(self.run)
        self.btn_open.clicked.connect(self.open_output)
        self.btn_close.clicked.connect(self.reject)

    # ------------------------------------------------------------------ 输入

    def add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择 PDF", os.getcwd(), "PDF 文件 (*.pdf)"
        )
        self.add_paths(paths)

    def add_paths(self, paths) -> None:
        existing = {
            self.file_list.item(i).data(Qt.UserRole) for i in range(self.file_list.count())
        }
        for path in paths:
            if path in existing:
                continue
            item = QListWidgetItem(path)
            item.setData(Qt.UserRole, path)
            self.file_list.addItem(item)
            existing.add(path)

    def remove_selected(self) -> None:
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))

    def choose_output(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择输出目录", os.getcwd())
        if path:
            self.output_edit.setText(path)

    # ------------------------------------------------------------------ 执行

    def _resolve_job(self) -> tuple[Grid, int, int]:
        template: Template | None = self.template_combo.currentData()
        cut_text = self.cut_edit.text().strip()
        if cut_text:
            cut_rows, cut_cols = parse_grid(cut_text, "切割网格")
        elif template is not None:
            cut_rows, cut_cols = template.cut
        else:
            cut_rows, cut_cols = self._current_grid.rows, self._current_grid.cols

        grid = template.to_grid() if template is not None else self._current_grid
        return grid, cut_rows, cut_cols

    def run(self) -> BatchResult | None:
        paths = [self.file_list.item(i).data(Qt.UserRole) for i in range(self.file_list.count())]
        if not paths:
            QMessageBox.information(self, "没有文件", "请先添加 PDF")
            return None
        output_dir = self.output_edit.text().strip()
        if not output_dir:
            QMessageBox.information(self, "没有输出目录", "请选择输出目录")
            return None
        try:
            grid, cut_rows, cut_cols = self._resolve_job()
        except ParameterError as exc:
            QMessageBox.warning(self, "参数错误", str(exc))
            return None

        self._last_grid = grid
        self.progress.setVisible(True)
        self.progress.setRange(0, len(paths))
        self.log.clear()
        QApplication.processEvents()

        result = run_batch(
            paths,
            output_dir,
            grid,
            cut_rows,
            cut_cols,
            merge=self.chk_merge.isChecked(),
            progress=self._on_progress,
            stop_on_error=self.chk_stop.isChecked(),
        )
        self.progress.setValue(len(paths))
        self.result = result
        self._show_summary(result, grid, cut_rows, cut_cols)
        self.btn_open.setEnabled(True)
        return result

    def _on_progress(self, index: int, total: int, path: str) -> None:
        self.progress.setValue(index)
        self.log.append(f"处理中（{index + 1}/{total}）：{path}")
        QApplication.processEvents()

    def _show_summary(
        self, result: BatchResult, grid: Grid, cut_rows: int, cut_cols: int
    ) -> None:
        lines = [
            f"批量：{result.summary()}",
            f"切割 {cut_rows}x{cut_cols}，布局 {grid.describe()}",
            "",
        ]
        for item in result.items:
            if item.ok:
                lines.append(
                    f"[OK]   {os.path.basename(item.input_path)} → "
                    f"{os.path.basename(item.output_path or '')}"
                    f"（{item.pages} 页 / {item.fragments} 片段）"
                )
            else:
                lines.append(f"[FAIL] {os.path.basename(item.input_path)}：{item.error}")
        if result.merged_path:
            lines.append(f"\n合并输出：{result.merged_path}（{result.merged_pages} 页）")
        self.log.setPlainText("\n".join(lines))

    def open_output(self) -> None:
        path = self.output_edit.text().strip()
        if path and os.path.isdir(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(path)))
