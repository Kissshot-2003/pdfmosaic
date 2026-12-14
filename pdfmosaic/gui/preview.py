"""导出完成对话框：第 1 页预览 + 统计信息。"""

from __future__ import annotations

import os
import shutil
import tempfile

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
)

from ..engine import PdfMosaicError, render_preview
from ..geometry import Grid


class ExportPreviewDialog(QDialog):
    """复用 V0 的 render_preview 渲染第 1 页，避免预览与导出口径不一致。"""

    def __init__(
        self,
        output_path: str,
        stats: dict,
        grid: Grid,
        fragment_count: int,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("导出完成")
        self.resize(720, 860)
        self._tmpdir = tempfile.mkdtemp(prefix="pdfmosaic-v1-")
        self._output_path = output_path

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        title = QLabel(f"已生成 {stats['page_count']} 页 PDF")
        title.setStyleSheet("font-size: 15px; font-weight: 600;")
        layout.addWidget(title)

        preview = QLabel()
        preview.setAlignment(Qt.AlignCenter)
        preview.setStyleSheet(
            "background: #e8ecf1; border: 1px solid #d0d7e2; border-radius: 6px;"
        )
        preview.setMinimumHeight(300)
        try:
            png = os.path.join(self._tmpdir, "preview.png")
            render_preview(output_path, png, [1], dpi=110)
            pix = QPixmap(png)
            if not pix.isNull():
                preview.setPixmap(
                    pix.scaledToHeight(520, Qt.SmoothTransformation)
                )
        except PdfMosaicError as exc:  # 预览失败不影响导出结果
            preview.setText(f"预览渲染失败：{exc}")
        layout.addWidget(preview, 1)

        first = stats["pages"][0] if stats.get("pages") else {}
        info = QLabel(
            f"输出：{output_path}\n"
            f"页数：{stats['page_count']}（{fragment_count} 个片段 / 每页 {grid.cells_per_page} 格）\n"
            f"纸张：{grid.paper_name}　第 1 页 {first.get('width', 0):.2f}×"
            f"{first.get('height', 0):.2f} pt　可提取文字 {first.get('text_len', 0)} 字符"
        )
        info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        info.setWordWrap(True)
        layout.addWidget(info)

        buttons = QDialogButtonBox()
        open_btn = buttons.addButton("打开所在文件夹", QDialogButtonBox.ActionRole)
        close_btn = buttons.addButton("关闭", QDialogButtonBox.AcceptRole)
        open_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(os.path.dirname(os.path.abspath(self._output_path)))
            )
        )
        close_btn.clicked.connect(self.accept)
        layout.addWidget(buttons)

        self.finished.connect(self._cleanup)

    def _cleanup(self, *_args) -> None:
        shutil.rmtree(self._tmpdir, ignore_errors=True)
