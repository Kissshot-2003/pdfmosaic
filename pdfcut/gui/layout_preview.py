"""拼版预览对话框：按当前版式生成临时 PDF，逐页查看后再决定导出。

预览只读：不修改工程状态（不置 dirty、不改片段列表）。
临时文件在对话框关闭时删除。
"""

from __future__ import annotations

import os
import shutil
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ..engine import compose, PdfCutError, render_preview, save_document
from ..model import Plan


class LayoutPreviewDialog(QDialog):
    """拼版预览：临时 PDF + 逐页缩略图。"""

    def __init__(self, plan: Plan, sources, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("拼版预览")
        self.resize(760, 900)
        self.approved = False
        self._plan = plan
        self._sources = list(sources)
        self._tmpdir = tempfile.mkdtemp(prefix="pdfcut-preview-")
        self._tmp_pdf = os.path.join(self._tmpdir, "preview.pdf")
        self._page = 1
        self._built = False
        self._error: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        self.title = QLabel()
        self.title.setStyleSheet("font-size: 15px; font-weight: 600;")
        layout.addWidget(self.title)

        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setMinimumSize(600, 560)
        self.image.setStyleSheet(
            "background: #e8ecf1; border: 1px solid #d0d7e2; border-radius: 6px;"
        )
        layout.addWidget(self.image, 1)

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

        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#4b5563;")
        layout.addWidget(self.info)

        buttons = QDialogButtonBox()
        self.btn_export = buttons.addButton("导出 PDF…", QDialogButtonBox.AcceptRole)
        self.btn_close = buttons.addButton("关闭", QDialogButtonBox.RejectRole)
        self.btn_export.setDefault(True)
        layout.addWidget(buttons)

        self.btn_prev.clicked.connect(lambda: self._goto(self._page - 1))
        self.btn_next.clicked.connect(lambda: self._goto(self._page + 1))
        self.btn_export.clicked.connect(self._accept_export)
        self.btn_close.clicked.connect(self.reject)

        self._build_preview()
        self.finished.connect(self._cleanup)

    # ------------------------------------------------------------------ 构建

    def _build_preview(self) -> None:
        try:
            doc = compose(self._plan, self._sources)
            try:
                save_document(doc, self._tmp_pdf)
                page_count = doc.page_count
            finally:
                doc.close()
        except Exception as exc:  # noqa: BLE001 - 预览失败要给可读提示
            self._error = str(exc)
            self.title.setText("拼版预览失败")
            self.image.setText(f"无法生成预览：\n{exc}")
            self.btn_export.setEnabled(False)
            return

        self._built = True
        self._page_count = page_count
        grid = self._plan.grid
        self.title.setText(
            f"拼版预览：{page_count} 页（{self._plan.fragment_count} 个片段 / "
            f"每页 {grid.cells_per_page} 格 · {grid.paper_name} {grid.rows}×{grid.cols}）"
        )
        self.info.setText(
            "导出前检查排版结果；预览不会修改工程状态。"
            "预览中的页面按 72 dpi 渲染，正式导出仍是矢量。"
        )
        self._goto(1)

    # ------------------------------------------------------------------ 翻页

    def _goto(self, page: int) -> None:
        if not self._built:
            return
        page = max(1, min(page, self._page_count))
        self._page = page
        png = os.path.join(self._tmpdir, f"page-{page}.png")
        try:
            if not os.path.isfile(png):
                render_preview(self._tmp_pdf, png, [page], dpi=90)
            pix = QPixmap(png)
            if not pix.isNull():
                self.image.setPixmap(pix.scaledToHeight(560, Qt.SmoothTransformation))
            else:
                self.image.setText("（第 {} 页渲染失败）".format(page))
        except PdfCutError as exc:
            self.image.setText(f"第 {page} 页渲染失败：{exc}")

        self.page_label.setText(f"第 {page} / {self._page_count} 页")
        self.btn_prev.setEnabled(page > 1)
        self.btn_next.setEnabled(page < self._page_count)
        self.info.setText(
            f"第 {page} 页 · 纸张 {self._plan.grid.paper_name} "
            f"{self._plan.grid.paper_w:.0f}×{self._plan.grid.paper_h:.0f} pt · "
            f"本例共 {self._plan.fragment_count} 个片段"
        )

    # ------------------------------------------------------------------ 导出

    def _accept_export(self) -> None:
        self.approved = True
        self.accept()

    def _cleanup(self, *_args) -> None:
        shutil.rmtree(self._tmpdir, ignore_errors=True)
