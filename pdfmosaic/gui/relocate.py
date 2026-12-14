"""缺文件重新定位：匹配逻辑 + 对话框。"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)


def match_by_basename(
    missing: list[tuple[int, str]],
    resolved: dict[int, str],
    chosen_index: int,
    chosen_path: str,
) -> dict[int, str]:
    """记录一次定位，并按同名文件自动匹配其它缺失项。

    例如把 ``A/sample.pdf`` 定位到 ``B/sample.pdf``，则 ``C/sample.pdf`` 也会尝试
    ``B/sample.pdf``（同 basename），存在即采用。
    """
    resolved = dict(resolved)
    resolved[chosen_index] = chosen_path
    base = os.path.basename(chosen_path)
    folder = os.path.dirname(chosen_path)
    for index, path in missing:
        if index in resolved:
            continue
        if os.path.basename(path) == base:
            candidate = os.path.join(folder, base)
            if os.path.isfile(candidate):
                resolved[index] = candidate
    return resolved


class MissingFilesDialog(QDialog):
    """列出缺失的源文件，允许逐个定位；取消/继续时未定位的按跳过处理。"""

    def __init__(self, missing: list[tuple[int, str]], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("源文件缺失")
        self.resize(720, 420)
        self._missing = list(missing)
        self.resolved: dict[int, str] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        tip = QLabel(
            "以下源文件找不到。可以逐个定位；定位后同名的其它缺失文件会自动匹配。\n"
            "未定位的文件将按跳过处理（其片段会被清理）。"
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)

        self.list = QListWidget()
        self.list.setWordWrap(True)
        layout.addWidget(self.list, 1)

        buttons = QDialogButtonBox()
        self.btn_locate = buttons.addButton("定位文件…", QDialogButtonBox.ActionRole)
        self.btn_skip = buttons.addButton("全部跳过", QDialogButtonBox.RejectRole)
        self.btn_continue = buttons.addButton("继续", QDialogButtonBox.AcceptRole)
        self.btn_locate.clicked.connect(self._locate)
        self.btn_skip.clicked.connect(self.reject)
        self.btn_continue.clicked.connect(self.accept)
        layout.addWidget(buttons)

        self._refresh()

    def _refresh(self) -> None:
        self.list.clear()
        pending = 0
        for index, path in self._missing:
            if index in self.resolved:
                text = f"✔ {path}\n    → {self.resolved[index]}"
            else:
                text = f"✘ {path}"
                pending += 1
            item = QListWidgetItem(text)
            item.setToolTip(path)
            self.list.addItem(item)
        self.btn_locate.setEnabled(pending > 0)
        self.btn_continue.setText("继续" if pending == 0 else f"继续（跳过 {pending} 个）")

    def _locate(self) -> None:
        pending = [m for m in self._missing if m[0] not in self.resolved]
        if not pending:
            return
        index, path = pending[0]
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "定位缺失的源文件",
            os.path.dirname(path),
            "PDF 文件 (*.pdf);;所有文件 (*)",
        )
        if not chosen:
            return
        self.resolved = match_by_basename(self._missing, self.resolved, index, chosen)
        self._refresh()
