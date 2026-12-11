"""GUI offscreen 冒烟：窗口构建、加载、框选、撤销、版式校验、导出、截图。

用法：
    python tests/gui_smoke.py

强制使用 offscreen 平台，不需要显示器。产物：
    out/gui-smoke.pdf            3 片段 → A4 2x2 → 1 页（验收用例）
    out/gui-smoke-5frag.pdf      5 片段 → A4 2x2 → 2 页（多页用例）
    out/gui-main.png             主窗口截图
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fitz  # noqa: E402
from PySide6.QtCore import QMimeData, QPoint, QPointF, QRectF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDropEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from pdfcut.gui.app import create_window  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
SAMPLES = os.path.join(ROOT, "samples")

failures: list[str] = []


def check(ok: bool, name: str, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"：{detail}" if detail else ""))
    if not ok:
        failures.append(name)


def main() -> int:
    os.makedirs(OUT, exist_ok=True)

    app, win = create_window(
        [os.path.join(SAMPLES, "sample.pdf")],
        size=(1440, 900),
    )
    win.show()
    app.processEvents()

    # 0) 拖拽加载（QDropEvent → dropEvent）
    extra_path = os.path.join(SAMPLES, "extra.pdf")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(extra_path)])
    enter = QDragEnterEvent(
        QPoint(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier
    )
    app.sendEvent(win, enter)
    drop = QDropEvent(
        QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier
    )
    app.sendEvent(win, drop)
    app.processEvents()
    check(len(win.documents) == 2, "拖拽 PDF 到窗口后加载", f"实际 {len(win.documents)}")

    # 1) 窗口与文档加载
    check(len(win.documents) == 2, "加载 2 个文件", f"实际 {len(win.documents)}")
    pages_total = sum(len(d.pages) for d in win.documents)
    check(pages_total == 3, "可用页数 3", f"实际 {pages_total}")
    check(win.windowTitle().startswith("pdfcut V1"), "窗口标题", win.windowTitle())

    # 2) 选中第 1 页，框选 3 个片段（走画布同一条提交路径）
    page = win.documents[0].pages[0]
    win.select_page(page)
    app.processEvents()
    check(win.canvas.page == page, "画布已切换到首页")

    rects = [
        QRectF(20, 20, 240, 200),      # 左上（含 TOK-A1）
        QRectF(320, 60, 200, 240),     # 右上（含 TOK-B2）
        QRectF(60, 480, 200, 300),     # 下半页
    ]
    for rect in rects:
        win.canvas.commit_selection(rect)
        app.processEvents()
    check(len(win.store) == 3, "框选生成 3 个片段", f"实际 {len(win.store)}")
    check(
        [f.clip for f in win.store.fragments][0] == (20.0, 20.0, 260.0, 220.0),
        "clip 等于框选矩形（pt，左上原点）",
        str(win.store.fragments[0].clip),
    )

    # 3) 撤销 / 重加
    win.store.undo()
    check(len(win.store) == 2, "Ctrl+Z 撤销后剩 2 个", f"实际 {len(win.store)}")
    win.canvas.commit_selection(QRectF(300, 500, 180, 240))
    app.processEvents()
    check(len(win.store) == 3, "补回第 3 个片段", f"实际 {len(win.store)}")

    # 4) 版式 A4 2x2
    win.paper_combo.setCurrentText("A4")
    win.rows_spin.setValue(2)
    win.cols_spin.setValue(2)
    win.margin_spin.setValue(24)
    win.gap_spin.setValue(8)
    app.processEvents()
    check(win._layout_grid is not None, "版式有效", win.cell_label.text())
    check(win.pages_label.text().startswith("1 页"), "预计 1 页", win.pages_label.text())

    # 5) 截图（3 片段 + 选中首项，最接近验收场景）
    win.frag_list.setCurrentRow(0)
    app.processEvents()
    shot = os.path.join(OUT, "gui-main.png")
    pix = win.grab()
    check(not pix.isNull(), "窗口截图成功", f"{pix.width()}x{pix.height()}")
    pix.save(shot)
    check(os.path.isfile(shot), "截图已保存", shot)

    # 6) 非法版式被拦截
    win.margin_spin.setValue(400)
    app.processEvents()
    check(
        win._layout_grid is None and win.warn_label.isVisible(),
        "边距过大被拦截并提示",
        win.warn_label.text()[:40],
    )
    check(not win.btn_export.isEnabled(), "非法版式时导出按钮禁用")
    win.margin_spin.setValue(24)
    app.processEvents()
    check(win._layout_grid is not None and win.btn_export.isEnabled(), "恢复合法版式")

    # 7) 移动与删除（含撤销）
    original = [f.clip for f in win.store.fragments]
    win.frag_list.setCurrentRow(0)
    win._move_fragment(1)
    app.processEvents()
    moved = [f.clip for f in win.store.fragments]
    check(moved[0] == original[1] and moved[1] == original[0], "下移改变片段顺序")
    win.undo()
    app.processEvents()
    check([f.clip for f in win.store.fragments] == original, "撤销恢复原顺序")

    win.frag_list.setCurrentRow(2)
    win._remove_fragment()
    app.processEvents()
    check(len(win.store) == 2, "删除片段", f"实际 {len(win.store)}")
    win.undo()
    app.processEvents()
    check(len(win.store) == 3, "撤销删除", f"实际 {len(win.store)}")

    # 8) 导出：3 片段 / 2x2 → 1 页
    output = os.path.join(OUT, "gui-smoke.pdf")
    if os.path.exists(output):
        os.remove(output)
    stats = win.export_to(output)
    check(os.path.isfile(output), "导出文件存在", output)
    check(stats["page_count"] == 1, "导出页数 = ceil(3/4) = 1", f"实际 {stats['page_count']}")
    first = stats["pages"][0]
    check(
        abs(first["width"] - 595.28) < 0.5 and abs(first["height"] - 841.89) < 0.5,
        "页面尺寸 A4",
        f"{first['width']}x{first['height']}pt",
    )
    check(first["text_len"] > 0, "可提取文字", f"{first['text_len']} 字符")

    doc = fitz.open(output)
    try:
        text = "".join(doc[0].get_text().split())
    finally:
        doc.close()
    expected_tokens = ["TOK-A1", "TOK-B2"]
    found = [tok for tok in expected_tokens if tok in text]
    check(len(found) == len(expected_tokens), "输出包含各片段独有文字", "、".join(found))

    # 9) 5 片段 → 2 页（验证分页）
    win.select_page(page)
    win.canvas.commit_selection(QRectF(320, 500, 200, 240))
    win.canvas.commit_selection(QRectF(20, 700, 200, 100))
    app.processEvents()
    check(len(win.store) == 5, "片段增至 5 个", f"实际 {len(win.store)}")
    output2 = os.path.join(OUT, "gui-smoke-5frag.pdf")
    if os.path.exists(output2):
        os.remove(output2)
    stats2 = win.export_to(output2)
    check(stats2["page_count"] == 2, "5 片段 / 2x2 → 2 页", f"实际 {stats2['page_count']}")

    # 10) 真实鼠标事件链：press -> move -> release 生成片段
    page2 = win.documents[0].pages[1]
    win.select_page(page2)
    app.processEvents()
    before = len(win.store)
    view = win.canvas
    start = view.mapFromScene(QPointF(60, 60))
    end = view.mapFromScene(QPointF(260, 220))
    QTest.mousePress(view.viewport(), Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(view.viewport(), end)
    QTest.mouseRelease(view.viewport(), Qt.LeftButton, Qt.NoModifier, end)
    app.processEvents()
    check(len(win.store) == before + 1, "鼠标拖拽框选（真实事件链）", f"实际 {len(win.store)}")
    if len(win.store) == before + 1:
        added_clip = win.store.fragments[-1]
        check(
            added_clip.page.page_index == 1,
            "框选片段绑定到当前页（第 2 页）",
            f"page_index={added_clip.page.page_index}",
        )

    win.dirty = False
    win.close()
    app.processEvents()

    print(f"\n{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
