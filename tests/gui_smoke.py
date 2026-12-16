"""GUI offscreen 冒烟（V1.7）：框选编辑、吸附、裁剪、工程、输出页管理、重定位。

用法：
    python tests/gui_smoke.py

强制使用 offscreen 平台。产物：
    out/gui-smoke.pdf          3 片段（含 1 个旋转+裁剪）→ A4 2x2 → 1 页
    out/gui-v17-dup.pdf        复制页 → 2 页
    out/gui-v17-blank.pdf      插入空白页 → 2 页（第 2 页空白）
    out/gui-v17-move.pdf       片段换页后导出
    out/gui-smoke.pdfmosaic       验收工程（schema 2，含 pages）
    out/gui-legacy.pdfmosaic      模拟 schema 1 旧工程
    out/gui-main.png           主窗口截图
"""

from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def setup_console() -> None:
    """让 GBK 控制台也能完整跑完测试（UTF-8 + replace，真实控制台切 65001）。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass
    if os.name == "nt" and getattr(sys.stdout, "isatty", lambda: False)():
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:  # noqa: BLE001
            pass


setup_console()

import fitz  # noqa: E402
from PySide6.QtCore import QMimeData, QPoint, QPointF, QRectF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDropEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QMessageBox, QTreeWidgetItemIterator  # noqa: E402

from pdfmosaic.gui.app import create_window  # noqa: E402
from pdfmosaic.gui.layout_preview import LayoutPreviewDialog  # noqa: E402
from pdfmosaic.gui.thumbs import MAX_PIXELS, page_pixmap, safe_render_page  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
SAMPLES = os.path.join(ROOT, "samples")

failures: list[str] = []


def check(ok: bool, name: str, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"：{detail}" if detail else ""))
    if not ok:
        failures.append(name)


def silence_dialogs() -> None:
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)


def tree_item_for_page(win, page):
    it = QTreeWidgetItemIterator(win.tree)
    while it.value():
        if it.value().data(0, Qt.UserRole) == page:
            return it.value()
        it += 1
    return None


def make_huge_pdf(path: str) -> None:
    """H2 样例：20000×20000 / 8000×4000 / 正常 A4 三页。"""
    doc = fitz.open()
    for w, h, label in (
        (20000, 20000, "HUGE"),
        (8000, 4000, "WIDE"),
        (595.28, 841.89, "NORMAL"),
    ):
        page = doc.new_page(width=w, height=h)
        page.insert_text((40, 120), f"{label} {w:.0f}x{h:.0f}", fontname="helv", fontsize=48)
        page.draw_rect(
            fitz.Rect(40, 200, max(80, w - 40), max(240, h - 40)),
            color=(0.9, 0.1, 0.1),
            width=4,
        )
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def out_of_grid(store):
    """返回落在当前网格之外的格位（页号, 行, 列），用于 H1 越界检查。"""
    rows, cols = store.grid
    bad = []
    for pno, page in enumerate(store.pages):
        for (row, col) in page.cells:
            if row >= rows or col >= cols:
                bad.append((pno, row, col))
    return bad


def find_index(win, uid: int) -> int:
    for index, fragment in enumerate(win.store.fragments):
        if fragment.uid == uid:
            return index
    return -1


def document_key(win):
    """页面结构 + 每格片段属性（忽略 uid）。"""
    by_uid = {f.uid: f for f in win.store.fragments}
    pages = []
    for page in win.store.pages:
        cells = []
        for (row, col) in sorted(page.cells):
            fragment = by_uid[page.cells[(row, col)]]
            cells.append(
                (
                    row,
                    col,
                    fragment.page.page_index,
                    tuple(round(v, 2) for v in fragment.clip),
                    fragment.rotate,
                    fragment.trim,
                )
            )
        pages.append(cells)
    return pages


def ink_ratio(pdf_path, cell, page_index: int = 0, dpi: int = 60) -> float:
    doc = fitz.open(pdf_path)
    try:
        pix = doc[page_index].get_pixmap(dpi=dpi, clip=cell)
        samples, n, stride = pix.samples, pix.n, pix.stride
        dark = 0
        for y in range(pix.height):
            row = y * stride
            for x in range(pix.width):
                i = row + x * n
                if (samples[i] + samples[i + 1] + samples[i + 2]) // 3 < 245:
                    dark += 1
        total = max(1, pix.width * pix.height)
        return dark / total
    finally:
        doc.close()


def content_span(pdf_path, cell, page_index: int = 0, dpi: int = 72):
    doc = fitz.open(pdf_path)
    try:
        pix = doc[page_index].get_pixmap(dpi=dpi, clip=cell)
        samples, n, stride = pix.samples, pix.n, pix.stride
        xs, ys = [], []
        for y in range(pix.height):
            row = y * stride
            for x in range(pix.width):
                i = row + x * n
                if (samples[i] + samples[i + 1] + samples[i + 2]) // 3 < 245:
                    xs.append(x)
                    ys.append(y)
        if not xs:
            return (0.0, 0.0)
        scale = 72.0 / dpi
        return ((max(xs) - min(xs) + 1) * scale, (max(ys) - min(ys) + 1) * scale)
    finally:
        doc.close()


def page_texts(pdf_path) -> list[str]:
    doc = fitz.open(pdf_path)
    try:
        return ["".join(doc[i].get_text("text").split()) for i in range(doc.page_count)]
    finally:
        doc.close()


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    silence_dialogs()

    app, win = create_window([], size=(1440, 900))
    win.show()
    app.processEvents()

    # 1) 拖拽加载
    sample = os.path.join(SAMPLES, "sample.pdf")
    extra = os.path.join(SAMPLES, "extra.pdf")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(sample)])
    app.sendEvent(
        win,
        QDragEnterEvent(QPoint(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier),
    )
    app.sendEvent(
        win,
        QDropEvent(QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier),
    )
    app.processEvents()
    check(len(win.documents) == 1, "拖拽 PDF 到窗口后加载", f"{len(win.documents)} 个文件")

    win.load_files([extra])
    app.processEvents()
    check(len(win.documents) == 2, "加载 2 个文件", f"实际 {len(win.documents)}")
    pages_total = sum(len(d.pages) for d in win.documents)
    check(pages_total == 3, "可用页数 3", f"实际 {pages_total}")
    check(win.windowTitle().startswith("PDFMosaic V2.3"), "窗口标题", win.windowTitle())

    # 2) 框选 3 个片段
    page = win.documents[0].pages[0]
    win.select_page(page)
    app.processEvents()
    for rect in (QRectF(20, 20, 240, 200), QRectF(320, 60, 200, 240), QRectF(60, 480, 200, 300)):
        win.canvas.commit_selection(rect)
    app.processEvents()
    check(len(win.store) == 3, "框选生成 3 个片段", f"实际 {len(win.store)}")
    check(win.store.page_count == 1, "3 片段落在 1 个输出页", f"{win.store.page_count} 页")
    check(
        win.store.fragments[0].clip == (20.0, 20.0, 260.0, 220.0),
        "clip 等于框选矩形（pt，左上原点）",
        str(win.store.fragments[0].clip),
    )

    # 3) 撤销 / 重加，并记录稳定 uid
    win.undo()
    check(len(win.store) == 2, "撤销框选后剩 2 个", f"实际 {len(win.store)}")
    win.canvas.commit_selection(QRectF(300, 500, 180, 240))
    app.processEvents()
    check(len(win.store) == 3, "补回第 3 个片段", f"实际 {len(win.store)}")
    uids = [f.uid for f in win.store.fragments]

    # 4) 版式 A4 2x2
    win.paper_combo.setCurrentText("A4")
    win.rows_spin.setValue(2)
    win.cols_spin.setValue(2)
    win.margin_spin.setValue(24)
    win.gap_spin.setValue(8)
    app.processEvents()
    check(win._layout_grid is not None, "版式有效", win.cell_label.text())

    # 5) 旋转第 2 个片段（uid 定位）
    win._select_fragment(find_index(win, uids[1]))
    win.rotate_selected()
    app.processEvents()
    frag1 = win.store.fragments[find_index(win, uids[1])]
    check(frag1.rotate == 90, "旋转片段 90°", f"rotate={frag1.rotate}")
    check(
        "↻90" in win.frag_list.item(find_index(win, uids[1])).text(),
        "列表显示旋转标记",
        win.frag_list.item(find_index(win, uids[1])).text().splitlines()[-1],
    )

    from pdfmosaic.gui.thumbs import fragment_pixmap  # noqa: PLC0415

    doc0 = win.documents[frag1.page.doc_uid].source
    thumb0 = fragment_pixmap(doc0, frag1.with_rotate(0), width=72)
    thumb90 = fragment_pixmap(doc0, frag1.with_rotate(90), width=72)
    check(
        not thumb0.isNull() and not thumb90.isNull() and thumb0.toImage() != thumb90.toImage(),
        "片段缩略图跟随旋转",
    )

    # 6) 手动目标格 (1,0)：与占用者交换
    win._select_fragment(find_index(win, uids[0]))
    win.chk_auto.setChecked(False)
    win.cell_row.setValue(1)
    win.cell_col.setValue(0)
    app.processEvents()
    loc0 = win.store.locate(uids[0])
    check(loc0[1:] == (1, 0), "手动目标格 (1,0)", str(loc0))
    check(
        win.store.fragments[find_index(win, uids[0])].cell == (1, 0),
        "片段属性同步目标格",
    )

    # 7) 同格冲突 → 交换
    win._select_fragment(find_index(win, uids[1]))
    win.chk_auto.setChecked(False)
    win.cell_row.setValue(1)
    win.cell_col.setValue(0)
    app.processEvents()
    loc0 = win.store.locate(uids[0])
    loc1 = win.store.locate(uids[1])
    check(
        loc1[1:] == (1, 0) and loc0[1:] == (0, 1),
        "同格冲突时两片段交换位置",
        f"{loc0} / {loc1}",
    )
    check("交换" in win.statusBar().currentMessage(), "交换提示", win.statusBar().currentMessage())
    win.chk_auto.setChecked(True)
    app.processEvents()
    check(
        win.store.locate(uids[1])[1:] == (1, 1),
        "自动填格移到页内第一个空格",
        str(win.store.locate(uids[1])),
    )

    # 8) 截图
    win._select_fragment(find_index(win, uids[0]))
    win.tabs.setCurrentIndex(0)
    app.processEvents()
    shot = os.path.join(OUT, "gui-main.png")
    pix = win.grab()
    check(not pix.isNull(), "窗口截图成功", f"{pix.width()}x{pix.height()}")
    pix.save(shot)
    check(os.path.isfile(shot), "截图已保存", shot)

    # 9) 非法版式
    win.margin_spin.setValue(400)
    app.processEvents()
    check(
        win._layout_grid is None and win.warn_label.isVisible(),
        "边距过大被拦截并提示",
        win.warn_label.text()[:30],
    )
    check(not win.btn_export.isEnabled(), "非法版式时导出按钮禁用")
    win.margin_spin.setValue(24)
    app.processEvents()
    check(win._layout_grid is not None and win.btn_export.isEnabled(), "恢复合法版式")

    # 10) 片段交换位置 / 删除 / 撤销
    order_before = [f.uid for f in win.store.fragments]
    win._select_fragment(find_index(win, uids[0]))
    win._move_fragment(1)
    app.processEvents()
    check([f.uid for f in win.store.fragments] != order_before, "下移交换片段位置")
    win.undo()
    app.processEvents()
    check([f.uid for f in win.store.fragments] == order_before, "撤销恢复顺序")

    win._select_fragment(find_index(win, uids[2]))
    win._remove_fragment()
    app.processEvents()
    check(len(win.store) == 2, "删除片段", f"实际 {len(win.store)}")
    win.undo()
    app.processEvents()
    check(len(win.store) == 3, "撤销删除", f"实际 {len(win.store)}")
    check(
        win.store.fragments[find_index(win, uids[1])].rotate == 90,
        "撤销后旋转仍在",
    )

    # 11) 导出 3 片段 → 1 页
    output = os.path.join(OUT, "gui-smoke.pdf")
    if os.path.exists(output):
        os.remove(output)
    stats = win.export_to(output)
    check(stats["page_count"] == 1, "导出页数 = 1", f"实际 {stats['page_count']}")
    first = stats["pages"][0]
    check(
        abs(first["width"] - 595.28) < 0.5 and abs(first["height"] - 841.89) < 0.5,
        "页面尺寸 A4",
        f"{first['width']}x{first['height']}pt",
    )
    check(first["text_len"] > 0, "可提取文字", f"{first['text_len']} 字符")

    grid = win._layout_grid
    loc_rot = win.store.locate(uids[1])
    cell_rot = fitz.Rect(*grid.cell_rect(loc_rot[1], loc_rot[2]))
    loc0 = win.store.locate(uids[0])
    cell0 = fitz.Rect(*grid.cell_rect(loc0[1], loc0[2]))
    doc = fitz.open(output)
    try:
        text_rot = "".join(doc[0].get_text("text", clip=cell_rot).split())
        text0 = "".join(doc[0].get_text("text", clip=cell0).split())
        spans = [
            s
            for b in doc[0].get_text("dict", clip=cell_rot)["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
        ]
    finally:
        doc.close()
    tok = next((s for s in spans if "TOK-B2" in s["text"]), None)
    check(tok is not None, "旋转片段内容完整（TOK-B2 存在）")
    check(
        tok is not None
        and (tok["bbox"][3] - tok["bbox"][1]) > (tok["bbox"][2] - tok["bbox"][0]),
        "旋转后文字为竖排（bbox 高>宽）",
    )
    check("TOK-A1" in text0, "第 1 个片段位于其目标格", text0[:30])

    # 11b) 画布编辑：手柄、内部拖动、吸附、方向键、属性、Delete
    idx0 = find_index(win, uids[0])
    win._select_fragment(idx0)
    app.processEvents()
    check(win.canvas.selected_index == idx0, "画布选中片段")
    check(
        [win.spin_x0.value(), win.spin_y0.value(), win.spin_x1.value(), win.spin_y1.value()]
        == [20.0, 20.0, 260.0, 220.0],
        "属性面板显示 clip 数值",
    )

    view = win.canvas
    handle_start = view.mapFromScene(QPointF(260, 120))
    handle_end = view.mapFromScene(QPointF(280, 120))
    QTest.mousePress(view.viewport(), Qt.LeftButton, Qt.NoModifier, handle_start)
    QTest.mouseMove(view.viewport(), handle_end)
    QTest.mouseRelease(view.viewport(), Qt.LeftButton, Qt.NoModifier, handle_end)
    app.processEvents()
    rect = win.store.fragments[find_index(win, uids[0])].clip
    check(
        abs(rect[2] - 280) < 1.5 and abs(rect[3] - 220) < 1.5,
        "鼠标拖右手柄缩放 clip",
        str(rect),
    )
    win.undo()
    app.processEvents()
    check(
        win.store.fragments[find_index(win, uids[0])].clip == (20.0, 20.0, 260.0, 220.0),
        "撤销手柄缩放",
    )

    move_start = view.mapFromScene(QPointF(80, 80))
    move_end = view.mapFromScene(QPointF(90, 90))
    QTest.mousePress(view.viewport(), Qt.LeftButton, Qt.NoModifier, move_start)
    QTest.mouseMove(view.viewport(), move_end)
    QTest.mouseRelease(view.viewport(), Qt.LeftButton, Qt.NoModifier, move_end)
    app.processEvents()
    rect = win.store.fragments[find_index(win, uids[0])].clip
    check(
        abs(rect[0] - 30) < 1.5 and abs(rect[1] - 30) < 1.5,
        "鼠标拖动内部移动 clip",
        str(rect),
    )
    win.undo()
    app.processEvents()

    # 吸附
    win._select_fragment(find_index(win, uids[0]))
    win.act_snap.setChecked(False)
    no_snap = view.drag_geometry(idx0, "move", (-19.0, 0))
    check(abs(no_snap[0] - 1.0) < 0.01, "关闭吸附后不吸附", str(no_snap))
    win.act_snap.setChecked(True)
    snapped = view.drag_geometry(idx0, "move", (-19.0, 0))
    check(abs(snapped[0]) < 0.01, "吸附到页面左边", str(snapped))
    centred = view.drag_geometry(idx0, "move", (37.0, 0))
    check(abs(centred[2] - 297.64) < 0.6, "吸附到页面中心线", str(centred))
    neighbour = view.drag_geometry(idx0, "move", (41.0, 0))
    check(abs(neighbour[0] - 60.0) < 0.01, "吸附到其它片段左边", str(neighbour))
    check(view.snap_threshold_pt() > 0, "吸附阈值按缩放换算", f"{view.snap_threshold_pt():.2f} pt")

    # 方向键
    win._select_fragment(idx0)
    view.setFocus()
    QTest.keyClick(view, Qt.Key_Right)
    app.processEvents()
    check(
        win.store.fragments[find_index(win, uids[0])].clip == (21.0, 20.0, 261.0, 220.0),
        "方向键微调 1pt",
    )
    QTest.keyClick(view, Qt.Key_Down, Qt.ShiftModifier)
    app.processEvents()
    check(
        win.store.fragments[find_index(win, uids[0])].clip == (21.0, 30.0, 261.0, 230.0),
        "Shift+方向键微调 10pt",
    )
    win.undo()
    win.undo()
    app.processEvents()

    # 属性数值
    win._select_fragment(idx0)
    win.spin_x0.setValue(40.0)
    win.spin_x1.setValue(240.0)
    win._apply_geometry_from_spins()
    app.processEvents()
    check(
        win.store.fragments[find_index(win, uids[0])].clip == (40.0, 20.0, 240.0, 220.0),
        "属性数值编辑生效",
    )
    win.spin_x0.setValue(240.0)
    win.spin_x1.setValue(200.0)
    win._apply_geometry_from_spins()
    app.processEvents()
    check(
        win.store.fragments[find_index(win, uids[0])].clip == (40.0, 20.0, 240.0, 220.0)
        and "无效" in win.statusBar().currentMessage(),
        "非法数值被拒绝且不写坏状态",
    )
    win.undo()
    app.processEvents()

    # Delete / Ctrl+Z
    win._select_fragment(find_index(win, uids[2]))
    QTest.keyClick(win, Qt.Key_Delete)
    app.processEvents()
    check(len(win.store) == 2, "Delete 删除片段", f"实际 {len(win.store)}")
    QTest.keyClick(win, Qt.Key_Z, Qt.ControlModifier)
    app.processEvents()
    check(len(win.store) == 3, "Ctrl+Z 恢复删除", f"实际 {len(win.store)}")

    # 11c) 旋转 + 裁剪留白（按 uid 定位 cell）
    win._select_fragment(find_index(win, uids[1]))
    win.chk_trim.setChecked(False)
    app.processEvents()
    off_path = os.path.join(OUT, "gui-trim-off.pdf")
    win.export_to(off_path)
    win.chk_trim.setChecked(True)
    app.processEvents()
    on_path = os.path.join(OUT, "gui-trim-on.pdf")
    win.export_to(on_path)

    loc_rot = win.store.locate(uids[1])
    cell_rot = fitz.Rect(*grid.cell_rect(loc_rot[1], loc_rot[2]))
    off_ink = ink_ratio(off_path, cell_rot)
    on_ink = ink_ratio(on_path, cell_rot)
    off_span = content_span(off_path, cell_rot)
    on_span = content_span(on_path, cell_rot)
    check(on_ink > off_ink * 1.15, "裁剪后内容占比提升", f"off {off_ink:.4f} → on {on_ink:.4f}")
    check(
        on_span[0] * on_span[1] > off_span[0] * off_span[1],
        "裁剪后内容包围盒变大（留白减少）",
        f"{off_span[0]:.0f}×{off_span[1]:.0f} → {on_span[0]:.0f}×{on_span[1]:.0f} pt",
    )
    doc = fitz.open(on_path)
    try:
        text_on = "".join(doc[0].get_text("text", clip=cell_rot).split())
        spans_on = [
            s
            for b in doc[0].get_text("dict", clip=cell_rot)["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
        ]
    finally:
        doc.close()
    tok_on = next((s for s in spans_on if "TOK-B2" in s["text"]), None)
    check("TOK-B2" in text_on and "文字保真" in text_on, "裁剪后旋转片段文字完整")
    check(
        tok_on is not None
        and (tok_on["bbox"][3] - tok_on["bbox"][1]) > (tok_on["bbox"][2] - tok_on["bbox"][0]),
        "裁剪后仍为竖排",
    )

    # 12) 工程保存 → 重置 → 重新打开
    extra_page = win.documents[1].pages[0]
    win.select_page(extra_page)
    win.canvas.set_zoom_scale(1.3)
    app.processEvents()
    project_path = os.path.join(OUT, "gui-smoke.pdfmosaic")
    saved = win.save_project_to(project_path)
    check(os.path.isfile(saved), "工程文件已保存", saved)
    raw = json.load(open(saved, encoding="utf-8"))
    check(raw.get("schemaVersion") == 3, "工程 schemaVersion=3", str(raw.get("schemaVersion")))
    check(isinstance(raw.get("pages"), list) and len(raw["pages"]) == win.store.page_count,
          "工程写入 pages", f"{len(raw.get('pages') or [])} 页")
    check(len(raw.get("sources", [])) == 2, "工程记录 2 个源文件")
    check(raw["sources"][0].get("relative"), "工程包含相对路径")
    check(win.dirty is False, "保存后 dirty=False")
    check(raw.get("snap") is True, "工程保存吸附开关")
    check(
        isinstance(raw.get("view"), dict)
        and abs(float(raw["view"].get("zoom", 0)) - 1.3) < 0.01,
        "工程保存视图状态（缩放）",
    )
    check(any(f.get("trim") for f in raw["fragments"]), "工程保存裁剪选项")

    before = document_key(win)
    layout_before = (
        win.paper_combo.currentText(),
        win.rows_spin.value(),
        win.cols_spin.value(),
        win.margin_spin.value(),
        win.gap_spin.value(),
    )
    win._reset_workspace()
    app.processEvents()
    check(len(win.documents) == 0 and len(win.store) == 0, "重置工作区")
    ok = win.load_project(project_path)
    app.processEvents()
    check(ok and len(win.documents) == 2, "重新打开工程", f"{len(win.documents)} 个文件")
    check(len(win.store) == 3, "片段数量恢复", f"{len(win.store)}")
    check(document_key(win) == before, "页面/格位/片段属性完全恢复", str(before))
    check(win.store.page_count == len(before), "输出页数量恢复", f"{win.store.page_count}")
    layout_after = (
        win.paper_combo.currentText(),
        win.rows_spin.value(),
        win.cols_spin.value(),
        win.margin_spin.value(),
        win.gap_spin.value(),
    )
    check(layout_after == layout_before, "版式恢复", str(layout_after))
    check(
        win.windowTitle().startswith("PDFMosaic V2.3 — 工程 gui-smoke.pdfmosaic"),
        "标题显示工程文件名",
        win.windowTitle(),
    )
    check(win.dirty is False, "打开工程后 dirty=False")
    check(
        win.current_page is not None
        and win._doc_by_uid(win.current_page.doc_uid).path == extra
        and abs(win.canvas.scale_factor() - 1.3) < 0.02,
        "恢复当前页与缩放",
    )
    check(win.act_snap.isChecked(), "恢复吸附开关")

    output2 = os.path.join(OUT, "gui-smoke-reload.pdf")
    stats2 = win.export_to(output2)
    check(stats2["page_count"] == 1, "重开工程后导出 1 页", f"{stats2['page_count']}")

    # 13) 预览
    dirty_before_preview = win.dirty
    plan, conflicts = win._plan_and_conflicts()
    dialog = LayoutPreviewDialog(plan, [d.source for d in win.documents], win)
    app.processEvents()
    check(dialog._page_count() == 1, "预览生成 1 页", str(dialog._page_count()))
    check("拼版预览" in dialog.title.text(), "预览标题", dialog.title.text()[:30])
    check(not dialog.btn_next.isEnabled() and not dialog.btn_prev.isEnabled(), "单页时翻页按钮禁用")
    dialog.close()
    app.processEvents()
    check(win.dirty == dirty_before_preview, "预览不修改工程状态")
    check(len(conflicts) == 0, "无目标格冲突", str(conflicts))

    # 13b) 多页预览：临时补 2 片段（自动到第 2 页）
    snapshot = win.store.snapshot()
    temp_page = win.documents[0].pages[0]
    win.store.add(temp_page, (10, 10, 120, 120))
    win.store.add(temp_page, (10, 130, 120, 240))
    app.processEvents()
    plan2, _ = win._plan_and_conflicts()
    dialog2 = LayoutPreviewDialog(plan2, [d.source for d in win.documents], win)
    app.processEvents()
    check(dialog2._page_count() == 2, "5 片段预览为 2 页", str(dialog2._page_count()))
    dialog2._goto(2)
    app.processEvents()
    check(
        dialog2.page_label.text() == "第 2 / 2 页"
        and dialog2.btn_prev.isEnabled()
        and not dialog2.btn_next.isEnabled(),
        "预览翻页与边界按钮",
        dialog2.page_label.text(),
    )
    dialog2.close()
    app.processEvents()
    win.store.restore(snapshot)
    app.processEvents()
    check(len(win.store) == 3 and win.store.page_count == 1, "恢复 3 片段 1 页")

    # 14) 移除文档 + 撤销
    uid = win.documents[1].uid
    check(win.remove_document(uid, confirm=False), "移除第 2 个文档")
    app.processEvents()
    check(len(win.documents) == 1, "移除后剩 1 个文档", f"{len(win.documents)}")
    win.undo()
    app.processEvents()
    check(
        len(win.documents) == 2 and len(win.store) == 3,
        "撤销移除文档",
        f"{len(win.documents)} 文档 / {len(win.store)} 片段",
    )

    # 15) 缺文件容错
    broken = json.load(open(project_path, encoding="utf-8"))
    broken["sources"][0]["path"] = os.path.join(OUT, "不存在的文件.pdf")
    broken["sources"][0]["relative"] = None
    missing_path = os.path.join(OUT, "gui-missing.pdfmosaic")
    with open(missing_path, "w", encoding="utf-8") as fh:
        json.dump(broken, fh, ensure_ascii=False, indent=2)
    ok = win.load_project(missing_path, relocator=lambda missing: {})
    app.processEvents()
    check(ok, "缺文件时工程仍可打开（不崩溃）")
    check(len(win.documents) == 1, "缺失文档被跳过，剩 1 个", f"{len(win.documents)}")
    check(len(win.store) == 0, "引用缺失文档的片段被清理", f"{len(win.store)}")

    # 16) 真实鼠标拖拽框选
    page2 = win.documents[0].pages[0]
    win.select_page(page2)
    app.processEvents()
    before_count = len(win.store)
    start = view.mapFromScene(QPointF(60, 60))
    end = view.mapFromScene(QPointF(260, 220))
    QTest.mousePress(view.viewport(), Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(view.viewport(), end)
    QTest.mouseRelease(view.viewport(), Qt.LeftButton, Qt.NoModifier, end)
    app.processEvents()
    check(len(win.store) == before_count + 1, "鼠标拖拽框选（真实事件链）", f"{len(win.store)}")

    # 17) 缺文件重新定位
    relocate_path = os.path.join(OUT, "gui-relocate.pdfmosaic")
    broken2 = json.load(open(project_path, encoding="utf-8"))
    broken2["sources"][0]["path"] = os.path.join(OUT, "missing-sample.pdf")
    broken2["sources"][0]["relative"] = None
    with open(relocate_path, "w", encoding="utf-8") as fh:
        json.dump(broken2, fh, ensure_ascii=False, indent=2)
    ok = win.load_project(relocate_path, relocator=lambda missing: {missing[0][0]: sample})
    app.processEvents()
    check(
        ok and len(win.documents) == 2 and len(win.store) == 3,
        "重新定位后恢复文档与片段",
        f"{len(win.documents)} 文档 / {len(win.store)} 片段",
    )
    ok = win.load_project(relocate_path, relocator=lambda missing: {})
    app.processEvents()
    check(
        ok and len(win.documents) == 1 and len(win.store) == 0,
        "取消定位 → 跳过缺失文档并清理片段",
    )

    from pdfmosaic.gui.relocate import match_by_basename  # noqa: PLC0415

    resolved = match_by_basename([(0, "A/sample.pdf"), (1, "C/sample.pdf")], {}, 0, sample)
    check(1 in resolved and resolved[1] == sample, "同 basename 自动匹配其它缺失项")

    # 18) 输出页管理
    ok = win.load_project(project_path)
    app.processEvents()
    check(ok and win.store.page_count == 1 and len(win.store) == 3, "恢复 1 页 3 片段")
    win._refresh_page_panel()
    check(win.page_list.count() == 1, "页面板显示 1 页", str(win.page_list.count()))

    win.page_list.setCurrentRow(0)
    win._duplicate_page_after_current()
    app.processEvents()
    check(
        win.store.page_count == 2 and len(win.store) == 6,
        "复制页 → 2 页 / 6 片段",
        f"{win.store.page_count} 页 / {len(win.store)} 片段",
    )
    check(win.page_list.count() == 2, "页面板刷新为 2 页")
    dup_pdf = os.path.join(OUT, "gui-v17-dup.pdf")
    stats_dup = win.export_to(dup_pdf)
    check(stats_dup["page_count"] == 2, "复制页后导出 2 页", f"{stats_dup['page_count']}")
    texts_dup = page_texts(dup_pdf)
    check(texts_dup[0] == texts_dup[1] and len(texts_dup[0]) > 0, "复制页内容一致")
    win.undo()
    app.processEvents()
    check(win.store.page_count == 1 and len(win.store) == 3, "撤销复制页")

    win.page_list.setCurrentRow(0)
    win._insert_blank_page()
    app.processEvents()
    check(
        win.store.page_count == 2 and win.store.pages[1].is_blank,
        "插入空白页",
        [len(p.cells) for p in win.store.pages],
    )
    check("空白页" in win.page_list.item(1).text(), "页面板标记空白页")
    blank_pdf = os.path.join(OUT, "gui-v17-blank.pdf")
    stats_blank = win.export_to(blank_pdf)
    check(stats_blank["page_count"] == 2, "空白页导出为第 2 页")
    texts_blank = page_texts(blank_pdf)
    check(len(texts_blank[1]) == 0 and len(texts_blank[0]) > 0, "第 2 页是真正的空白纸")
    win.undo()
    app.processEvents()

    # 三页：复制 + 空白（空白插到第 1 页之后），然后删除中间页
    win.page_list.setCurrentRow(0)
    win._duplicate_page_after_current()
    win.page_list.setCurrentRow(0)
    win._insert_blank_page()
    app.processEvents()
    check([len(p.cells) for p in win.store.pages] == [3, 0, 3], "构造 3 页 [A, 空白, A]")
    win.page_list.setCurrentRow(1)
    win._delete_current_page(False)
    app.processEvents()
    check(win.store.page_count == 2, "删除中间页 → 2 页")
    check([len(p.cells) for p in win.store.pages] == [3, 3], "删除的是空白页")
    win.undo()
    app.processEvents()
    check(win.store.page_count == 3, "撤销删除页")
    check([len(p.cells) for p in win.store.pages] == [3, 0, 3], "撤销后空白页回来")

    # 页面排序：把第 1 页移到最后
    win._move_output_page_to(0, 2)
    app.processEvents()
    check(
        [len(p.cells) for p in win.store.pages] == [0, 3, 3],
        "拖动排序改变页面序列",
        [len(p.cells) for p in win.store.pages],
    )
    order_pdf = os.path.join(OUT, "gui-v17-order.pdf")
    stats_order = win.export_to(order_pdf)
    texts_order = page_texts(order_pdf)
    check(len(texts_order[0]) == 0, "排序后第 1 页是空白页")
    check(len(texts_order[2]) > 0, "排序后第 3 页有内容")
    win.undo()
    app.processEvents()
    check([len(p.cells) for p in win.store.pages] == [3, 0, 3], "撤销页面排序")

    # 片段换页
    target_uid = win.store.fragments[0].uid
    ok, message = win.store.move_fragment_to_page(
        find_index(win, target_uid), 2, 1, 0
    )
    app.processEvents()
    loc = win.store.locate(target_uid)
    check(ok and loc[0] == 2 and loc[1:] == (1, 0), "片段移动到第 3 页指定格", str(loc))
    move_pdf = os.path.join(OUT, "gui-v17-move.pdf")
    win.export_to(move_pdf)
    grid = win._layout_grid
    cell = fitz.Rect(*grid.cell_rect(1, 0))
    doc = fitz.open(move_pdf)
    try:
        text_move = "".join(doc[2].get_text("text", clip=cell).split())
    finally:
        doc.close()
    check(len(text_move) > 0, "换页片段在第 3 页目标格内", text_move[:24])
    win.undo()
    app.processEvents()
    check(win.store.locate(target_uid)[0] == 0, "撤销片段换页")

    # 无页时插入空白页并导出
    win.store.clear()
    win._refresh_page_panel()
    app.processEvents()
    check(win.store.page_count == 0, "清空后 0 页")
    win._insert_blank_page()
    app.processEvents()
    check(win.store.page_count == 1 and win.store.pages[0].is_blank, "空工作区插入空白页")
    only_blank = os.path.join(OUT, "gui-v17-only-blank.pdf")
    stats_only = win.export_to(only_blank)
    check(stats_only["page_count"] == 1, "仅空白页也能导出 1 页")
    check(page_texts(only_blank)[0] == "", "仅空白页导出为空白")

    # 19) 源页拖动排序（片段仍绑定原页码）
    win.load_project(project_path)
    app.processEvents()
    doc_a = win.documents[0]
    pages_before = [p.page_index for p in doc_a.pages]
    rot_page_index = win.store.fragments[find_index(win, uids[1])].page.page_index if uids[1] in [f.uid for f in win.store.fragments] else None
    win._on_source_page_moved(doc_a.uid, 0, 1)
    app.processEvents()
    pages_after = [p.page_index for p in doc_a.pages]
    check(
        pages_after[0] == pages_before[1] and pages_after[1] == pages_before[0],
        "源页拖动排序",
        f"{pages_before} → {pages_after}",
    )
    check(
        all(p.page_index in pages_before for p in doc_a.pages),
        "源页排序不丢失页",
    )
    check(
        all(f.page.page_index >= 0 for f in win.store.fragments),
        "片段仍绑定原页码",
    )

    # 20) schema 1 旧工程兼容（无 pages）
    legacy = json.load(open(project_path, encoding="utf-8"))
    legacy["schemaVersion"] = 1
    legacy.pop("pages", None)
    legacy_path = os.path.join(OUT, "gui-legacy.pdfmosaic")
    with open(legacy_path, "w", encoding="utf-8") as fh:
        json.dump(legacy, fh, ensure_ascii=False, indent=2)
    ok = win.load_project(legacy_path, relocator=lambda missing: {})
    app.processEvents()
    check(
        ok and win.store.page_count == 1 and len(win.store) == 3,
        "schema 1 旧工程自动推导页面",
        f"{win.store.page_count} 页 / {len(win.store)} 片段",
    )

    # 21) 页面板缩略图缓存：未变化不重渲染，修改一页只渲染该页
    win.load_project(project_path)
    app.processEvents()
    win._page_thumb_cache.clear()
    win._page_thumb_render_count = 0
    win._refresh_page_panel()
    base = win._page_thumb_render_count
    check(base == 1, "首次渲染 1 页缩略图", str(base))
    win._refresh_page_panel()
    check(win._page_thumb_render_count == base, "页面未变化不重渲染")
    win.page_list.setCurrentRow(0)
    win._duplicate_page_after_current()
    app.processEvents()
    check(
        win._page_thumb_render_count == base,
        "复制页复用相同内容缓存（不重渲染）",
        f"{base} → {win._page_thumb_render_count}",
    )
    win._select_fragment(0)
    win.rotate_selected()
    app.processEvents()
    check(
        win._page_thumb_render_count == base + 1,
        "修改一页只重渲染该页",
        f"{base} → {win._page_thumb_render_count}",
    )

    # 22) 源页排序纳入撤销
    doc_a = win.documents[0]
    pages_before = [p.page_index for p in doc_a.pages]
    win._on_source_page_moved(doc_a.uid, 0, 1)
    app.processEvents()
    check(
        [p.page_index for p in doc_a.pages] != pages_before,
        "源页排序改变顺序",
        f"{pages_before} → {[p.page_index for p in doc_a.pages]}",
    )
    win.undo()
    app.processEvents()
    check([p.page_index for p in doc_a.pages] == pages_before, "撤销源页排序")

    # 23) 模板：内置与应用、自定义读写
    from pdfmosaic.templates import load_template, save_template  # noqa: PLC0415

    names = {template.name for template in win._templates}
    check(
        {"a4-2x2", "a4-3x3", "a4-2x1", "a3-4x4", "a4-10up"} <= names,
        "内置模板齐全",
        ", ".join(sorted(names)),
    )
    idx3 = next(i for i, t in enumerate(win._templates) if t.name == "a4-3x3")
    win.template_combo.setCurrentIndex(idx3 + 1)  # 0 是"（当前版式）"占位
    win._on_template_activated(idx3 + 1)
    app.processEvents()
    check(
        win.rows_spin.value() == 3 and win.cols_spin.value() == 3
        and win._layout_grid is not None,
        "应用 a4-3x3 立即重排",
        win.cell_label.text(),
    )
    custom = os.path.join(OUT, "tmpl-custom.json")
    save_template(
        custom, name="tmpl-custom", paper="A4", rows=2, cols=1,
        margin=30, gap=12, trim=True, snap=False, cut="2x1",
    )
    template = load_template(custom)
    check(
        template.rows == 2 and template.cols == 1 and template.margin == 30
        and template.cut == (2, 1) and template.trim and not template.snap,
        "自定义模板读写",
        f"{template.rows}x{template.cols} cut={template.cut}",
    )
    win.apply_layout(template.paper, template.rows, template.cols, template.margin, template.gap)
    app.processEvents()
    check(
        win.rows_spin.value() == 2 and win.cols_spin.value() == 1
        and abs(win.margin_spin.value() - 30) < 0.01,
        "应用自定义模板参数",
    )

    # 24) GUI 批量对话框（2 成功 / 2 失败）
    from pdfmosaic.gui.batch_dialog import BatchDialog  # noqa: PLC0415

    dialog = BatchDialog(win._templates, win._layout_grid, (2, 2), win)
    dialog.add_paths(
        [sample, extra, os.path.join(SAMPLES, "locked.pdf"), os.path.join(OUT, "nope.pdf")]
    )
    batch_dir = os.path.join(OUT, "gui-batch")
    dialog.output_edit.setText(batch_dir)
    for i in range(dialog.template_combo.count()):
        if dialog.template_combo.itemText(i) == "a4-2x2":
            dialog.template_combo.setCurrentIndex(i)
            break
    dialog.cut_edit.setText("2x2")
    batch_result = dialog.run()
    app.processEvents()
    check(
        batch_result is not None
        and len(batch_result.succeeded) == 2
        and len(batch_result.failed) == 2,
        "GUI 批量：2 成功 / 2 失败",
        batch_result.summary() if batch_result else "None",
    )
    check(
        os.path.isfile(os.path.join(batch_dir, "sample-cut.pdf"))
        and os.path.isfile(os.path.join(batch_dir, "extra-cut.pdf")),
        "GUI 批量输出文件",
    )
    dialog.close()

    # 25) 片段偏移/缩放属性 + 导出 bbox + 越界裁剪
    from pdfmosaic.geometry import target_rect  # noqa: PLC0415
    from pdfmosaic.gui.export import overflow_count  # noqa: PLC0415

    win.load_project(project_path)
    app.processEvents()
    win._select_fragment(0)
    win.spin_dx.setValue(30.0)
    win.spin_dy.setValue(20.0)
    win.spin_scale.setValue(0.8)
    win._apply_transform_from_spins()
    app.processEvents()
    frag0 = win.store.fragments[0]
    check(
        (frag0.offset_dx, frag0.offset_dy, frag0.scale) == (30.0, 20.0, 0.8),
        "属性设置偏移/缩放",
        f"{frag0.offset_dx},{frag0.offset_dy},{frag0.scale}",
    )

    win._select_fragment(2)
    win.spin_scale.setValue(1.2)
    win._apply_transform_from_spins()
    app.processEvents()
    plan, _ = win._plan_and_conflicts()
    over = overflow_count(plan)
    check(over >= 1, "放大后片段超出页面", str(over))

    tpdf = os.path.join(OUT, "gui-v19-transform.pdf")
    win.export_to(tpdf)
    grid = win._layout_grid
    loc0 = win.store.locate(win.store.fragments[0].uid)
    cell0 = grid.cell_rect(loc0[1], loc0[2])
    expected = target_rect(cell0, 30.0, 20.0, 0.8)
    doc = fitz.open(tpdf)
    try:
        text_in_target = "".join(
            doc[0].get_text("text", clip=fitz.Rect(*expected)).split()
        )
        check(
            len(text_in_target) > 0,
            "导出片段内容位于偏移/缩放后的目标矩形内",
            f"target={[round(v,1) for v in expected]} text={text_in_target[:20]}",
        )
        page_text = "".join(doc[0].get_text().split())
        check("TOK-B2" in page_text, "越界片段内容仍导出（已裁切）")
        spill = [
            s["bbox"]
            for b in doc[0].get_text("dict")["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
            if s["bbox"][0] < -0.5
            or s["bbox"][1] < -0.5
            or s["bbox"][2] > 595.78
            or s["bbox"][3] > 842.39
        ]
        check(not spill, "导出内容不越出纸张页边（已裁切）", f"{len(spill)} 处越界")
    finally:
        doc.close()

    # 26) 预览可编辑：拖动 / 方向键 / 角缩放 / 双击重置 / 撤销 / 还原
    win.load_project(project_path)
    app.processEvents()
    win._select_fragment(0)
    plan, _ = win._plan_and_conflicts()
    editor = LayoutPreviewDialog(
        plan,
        [d.source for d in win.documents],
        win,
        store=win.store,
        documents=win.documents,
        host=win,
    )
    app.processEvents()
    check(editor._page_count() == 1, "可编辑预览：1 页")
    editor.view.set_selected(0)
    editor._on_selection(0)
    check("片段 1" in editor.info.text(), "预览显示选中片段信息", editor.info.text()[:30])

    # 真实鼠标拖动预览片段
    editor.show()
    app.processEvents()
    pv = editor.view
    center = pv.item_rect(0).center()
    p_start = pv.mapFromScene(center)
    p_end = pv.mapFromScene(center + QPointF(14.0, 8.0))
    editor._on_edit_started()
    QTest.mousePress(pv.viewport(), Qt.LeftButton, Qt.NoModifier, p_start)
    QTest.mouseMove(pv.viewport(), p_end)
    QTest.mouseRelease(pv.viewport(), Qt.LeftButton, Qt.NoModifier, p_end)
    editor._on_edit_finished()
    frag = win.store.fragments[0]
    check(
        frag.offset_dx != 0.0 or frag.offset_dy != 0.0,
        "预览真实鼠标拖动写回 offset",
        f"{frag.offset_dx:.1f},{frag.offset_dy:.1f}",
    )

    # 内容必须与选框一起移动（不是只动外框）
    ir = editor.view.item_rect(0)
    cr = editor.view.content_rect(0)
    cell, dx, dy, scale = editor.view.state(0)
    expected = target_rect(cell, dx, dy, scale)
    check(
        abs(ir.x() - expected[0]) < 0.5
        and abs(ir.y() - expected[1]) < 0.5
        and abs(ir.x() + ir.width() - expected[2]) < 0.5
        and abs(ir.y() + ir.height() - expected[3]) < 0.5,
        "预览选框与目标矩形一致",
        f"{[round(v,1) for v in (ir.x(), ir.y(), ir.x()+ir.width(), ir.y()+ir.height())]}",
    )
    check(
        abs(cr.center().x() - ir.center().x()) < 0.6
        and abs(cr.center().y() - ir.center().y()) < 0.6,
        "预览内容随选框移动（中心一致）",
        f"item {ir.center()} content {cr.center()}",
    )
    check(
        cr.width() <= ir.width() + 0.6
        and cr.height() <= ir.height() + 0.6
        and (
            abs(cr.width() - ir.width()) < 0.6
            or abs(cr.height() - ir.height()) < 0.6
        ),
        "预览内容等比填充选框（一边贴满）",
        f"{cr.width():.1f}×{cr.height():.1f} in {ir.width():.1f}×{ir.height():.1f}",
    )

    editor._on_edit_started()
    editor.view.drag_transform(0, "move", (20.0, 10.0))
    editor._on_edit_finished()
    frag = win.store.fragments[0]
    check(
        abs(frag.offset_dx) > 1 or abs(frag.offset_dy) > 1,
        "预览拖动写回 offset",
        f"{frag.offset_dx:.1f},{frag.offset_dy:.1f}",
    )

    before = win.store.fragments[0].offset_dx
    editor._on_nudge(0, 1.0, 0.0)
    check(
        abs(win.store.fragments[0].offset_dx - (before + 1.0)) < 0.01,
        "预览方向键微调 1pt",
    )

    before_scale = win.store.fragments[0].scale
    editor._on_edit_started()
    editor.view.drag_transform(0, "resize", (60.0, 60.0))
    editor._on_edit_finished()
    check(
        abs(win.store.fragments[0].scale - before_scale) > 0.01,
        "预览角手柄缩放",
        f"{before_scale:.2f} → {win.store.fragments[0].scale:.2f}",
    )
    ir = editor.view.item_rect(0)
    cr = editor.view.content_rect(0)
    check(
        abs(cr.center().x() - ir.center().x()) < 0.6
        and abs(cr.center().y() - ir.center().y()) < 0.6
        and cr.width() <= ir.width() + 0.6
        and cr.height() <= ir.height() + 0.6,
        "预览缩放时内容同步缩放并居中",
        f"content {cr.width():.1f}×{cr.height():.1f} / item {ir.width():.1f}×{ir.height():.1f}",
    )

    editor._on_reset(0)
    check(
        win.store.fragments[0].offset_dx == 0.0
        and win.store.fragments[0].offset_dy == 0.0
        and win.store.fragments[0].scale == 1.0,
        "预览双击重置",
    )
    win.undo()
    app.processEvents()
    check(
        (win.store.fragments[0].offset_dx, win.store.fragments[0].scale) != (0.0, 1.0),
        "预览编辑进入统一撤销栈",
    )
    editor._restore()
    app.processEvents()
    check(
        win.store.fragments[0].offset_dx == 0.0
        and win.store.fragments[0].scale == 1.0,
        "还原到打开预览时",
    )
    editor.close()

    # 27) 预览吸附页面左边
    win.load_project(project_path)
    app.processEvents()
    win._select_fragment(0)
    plan, _ = win._plan_and_conflicts()
    editor2 = LayoutPreviewDialog(
        plan,
        [d.source for d in win.documents],
        win,
        store=win.store,
        documents=win.documents,
        host=win,
    )
    app.processEvents()
    editor2._on_edit_started()
    editor2.view.drag_transform(0, "move", (-21.0, 0.0))
    editor2._on_edit_finished()
    cell, dx, dy, scale = editor2.view.state(0)
    rect = target_rect(cell, dx, dy, scale)
    check(abs(rect[0]) < 0.6, "预览吸附到页面左边", f"left={rect[0]:.2f}")
    editor2._restore()
    editor2.close()

    # 28) 工程往返：offset/scale（schema 3），schema 2 默认 0/1
    win.load_project(project_path)
    app.processEvents()
    win._select_fragment(0)
    win.spin_dx.setValue(30.0)
    win.spin_dy.setValue(20.0)
    win.spin_scale.setValue(0.8)
    win._apply_transform_from_spins()
    win._select_fragment(1)
    win.spin_scale.setValue(1.2)
    win._apply_transform_from_spins()
    app.processEvents()
    v19_project = os.path.join(OUT, "gui-v19.pdfmosaic")
    win.save_project_to(v19_project)
    raw_v3 = json.load(open(v19_project, encoding="utf-8"))
    check(raw_v3["schemaVersion"] == 3, "工程 schemaVersion=3", str(raw_v3["schemaVersion"]))
    check(
        abs(raw_v3["fragments"][0]["offset_dx"] - 30.0) < 0.01
        and abs(raw_v3["fragments"][0]["scale"] - 0.8) < 0.001,
        "工程写入 offset/scale",
    )
    win._reset_workspace()
    app.processEvents()
    win.load_project(v19_project)
    app.processEvents()
    check(
        abs(win.store.fragments[0].offset_dx - 30.0) < 0.01
        and abs(win.store.fragments[0].offset_dy - 20.0) < 0.01
        and abs(win.store.fragments[0].scale - 0.8) < 0.001,
        "工程恢复偏移/缩放",
    )
    check(
        abs(win.store.fragments[1].scale - 1.2) < 0.001,
        "工程恢复第二片段缩放",
    )

    legacy2 = json.load(open(v19_project, encoding="utf-8"))
    legacy2["schemaVersion"] = 2
    for entry in legacy2["fragments"]:
        entry.pop("offset_dx", None)
        entry.pop("offset_dy", None)
        entry.pop("scale", None)
    legacy2_path = os.path.join(OUT, "gui-v19-legacy2.pdfmosaic")
    with open(legacy2_path, "w", encoding="utf-8") as fh:
        json.dump(legacy2, fh, ensure_ascii=False, indent=2)
    win.load_project(legacy2_path, relocator=lambda missing: {})
    app.processEvents()
    check(
        all(
            f.offset_dx == 0.0 and f.offset_dy == 0.0 and f.scale == 1.0
            for f in win.store.fragments
        ),
        "schema 2 旧工程默认 offset=0 / scale=1",
    )

    # 29) B1：旋转页归一化后 work 页 / 缩略图 / 画布内容完整
    win._reset_workspace()
    app.processEvents()
    win.load_files([os.path.join(SAMPLES, "rotated-corners.pdf")])
    app.processEvents()
    corners_doc = win.documents[0]
    check(len(corners_doc.pages) == 4, "四角旋转样例 4 页", str(len(corners_doc.pages)))
    source = corners_doc.source
    expected_words = {"TOPLEFT", "TOPRIGHT", "BOTLEFT", "BOTRIGHT"}
    for index, rot in enumerate((0, 90, 180, 270)):
        page = corners_doc.pages[index]
        work_page = source.work[page.work_page_no]
        words = set(work_page.get_text().split())
        check(
            expected_words <= words,
            f"rot={rot} work 页四条文字完整",
            f"缺 {sorted(expected_words - words)}" if words else "无文字",
        )
        thumb = page_pixmap(source, page, dpi=72)
        check(
            thumb.width() > 0
            and thumb.height() > 0
            and (thumb.height() > thumb.width()) == (rot in (90, 270)),
            f"rot={rot} 缩略图尺寸按显示方向",
            f"{thumb.width()}x{thumb.height()}",
        )
    # 画布显示 rot=90 页时，位图是归一化后的竖长页（200x400）
    win.select_page(corners_doc.pages[1])
    app.processEvents()
    item = win.canvas._page_item
    canvas_pixmap = item.pixmap() if item is not None else None
    check(
        win.canvas.page is not None
        and win.canvas.page.work_page_no == corners_doc.pages[1].work_page_no,
        "画布切到 rot=90 页的 work 页",
    )
    check(
        canvas_pixmap is not None
        and not canvas_pixmap.isNull()
        and canvas_pixmap.height() > canvas_pixmap.width(),
        "画布位图为竖长（rot=90 归一化后 200x400）",
        f"{canvas_pixmap.width()}x{canvas_pixmap.height()}" if canvas_pixmap else "无位图",
    )
    win._reset_workspace()
    app.processEvents()

    # 30) H1：版式纳入撤销/重做历史；恢复后无越界片段，导出不丢片段
    win.load_files([os.path.join(SAMPLES, "sample.pdf")])
    app.processEvents()
    win.apply_layout("A4", 3, 3, 24, 8)
    app.processEvents()
    h1_page = win.documents[0].pages[0]
    for i in range(9):
        win.store.add(h1_page, (20 + i, 20 + i, 200 + i, 150 + i))
    app.processEvents()
    check(
        win.store.grid == (3, 3) and len(win.store) == 9 and win.store.page_count == 1,
        "H1 初始 3×3 / 9 片段 / 1 页",
        f"grid={win.store.grid} frags={len(win.store)} pages={win.store.page_count}",
    )

    # 用户把 3×3 改成 2×2（rows/cols 两次改动合并为一个撤销步）
    win.dirty = False
    win.rows_spin.setValue(2)
    app.processEvents()
    win.cols_spin.setValue(2)
    app.processEvents()
    check(
        win.store.grid == (2, 2) and len(win.store) == 9 and not out_of_grid(win.store),
        "H1 改 2×2 后片段未丢失且无越界",
        f"grid={win.store.grid} frags={len(win.store)} out={out_of_grid(win.store)}",
    )
    check(win.dirty, "H1 改版式置 dirty")
    check(len(win._history) == 1, "H1 连续改 rows/cols 合并为一次历史", str(len(win._history)))

    # 用例 A：撤销 → 版式回 3×3，9 片段都在网格内，导出 1 页
    win.undo()
    app.processEvents()
    check(
        win.store.grid == (3, 3)
        and (win.rows_spin.value(), win.cols_spin.value()) == (3, 3),
        "H1 撤销恢复 3×3 版式与控件",
        f"grid={win.store.grid} spin=({win.rows_spin.value()},{win.cols_spin.value()})",
    )
    check(
        len(win.store) == 9 and not out_of_grid(win.store),
        "H1 撤销后 9 个片段全在网格内",
        f"frags={len(win.store)} out={out_of_grid(win.store)}",
    )
    plan, conflicts = win._plan_and_conflicts()
    check(
        not conflicts and plan.page_count == 1 and plan.fragment_count == 9,
        "H1 撤销后规划 1 页 / 9 片段 / 无冲突",
        f"pages={plan.page_count} frags={plan.fragment_count} conflicts={conflicts}",
    )
    h1_undo_pdf = os.path.join(OUT, "gui-h1-undo.pdf")
    stats = win.export_to(h1_undo_pdf)
    check(stats["page_count"] == 1, "H1 撤销后导出 1 页", str(stats["page_count"]))
    undo_doc = fitz.open(h1_undo_pdf)
    try:
        undo_pdf_pages = undo_doc.page_count
    finally:
        undo_doc.close()
    check(undo_pdf_pages == 1, "H1 撤销后导出文件 1 页", str(undo_pdf_pages))

    # 用例 B：重做 → 版式回 2×2，无越界；逐页格位核对
    win.redo()
    app.processEvents()
    check(
        win.store.grid == (2, 2) and win.cols_spin.value() == 2,
        "H1 重做恢复 2×2 版式与控件",
        f"grid={win.store.grid} spin=({win.rows_spin.value()},{win.cols_spin.value()})",
    )
    check(
        len(win.store) == 9 and not out_of_grid(win.store),
        "H1 重做后无越界片段",
        f"frags={len(win.store)} out={out_of_grid(win.store)}",
    )
    plan, conflicts = win._plan_and_conflicts()
    cells_total = sum(len(p.cells) for p in win.store.pages)
    plan_frags = sum(len(p) for p in plan.pages)
    check(
        not conflicts and plan.page_count == 3 and plan.fragment_count == 9,
        "H1 重做后规划 3 页 / 9 片段 / 无冲突",
        f"pages={plan.page_count} frags={plan.fragment_count} conflicts={conflicts}",
    )
    check(
        cells_total == len(win.store) == plan_frags == 9,
        "H1 逐页格位数 == 片段数 == 计划片段数",
        f"cells={cells_total} frags={len(win.store)} plan={plan_frags}",
    )
    h1_redo_pdf = os.path.join(OUT, "gui-h1-redo.pdf")
    stats = win.export_to(h1_redo_pdf)
    check(stats["page_count"] == 3, "H1 重做后导出 3 页", str(stats["page_count"]))

    # 用例 C：只改纸张 A4→A3，片段不变也要 dirty，并在关闭前提示保存
    win.dirty = False
    index = win.paper_combo.findText("A3")
    check(index >= 0, "纸张列表包含 A3")
    win.paper_combo.setCurrentIndex(index)
    app.processEvents()
    check(
        win.dirty and win.store.grid == (2, 2) and len(win.store) == 9,
        "H1 只改纸张 A4→A3 置 dirty 且片段不变",
        f"dirty={win.dirty} frags={len(win.store)}",
    )
    check(win.windowTitle().endswith("未保存 *"), "H1 标题显示未保存 *", win.windowTitle())
    messages: list[str] = []
    original_warning = QMessageBox.warning
    QMessageBox.warning = staticmethod(
        lambda *args, **kwargs: messages.append(args[2]) or QMessageBox.Discard
    )
    try:
        allow_close = win._confirm_discard("退出")
    finally:
        QMessageBox.warning = original_warning
    check(
        allow_close and messages and "未保存" in messages[0],
        "H1 dirty 时关闭前弹出保存提示",
        messages[0] if messages else "未提示",
    )
    win.dirty = False
    win._reset_workspace()
    app.processEvents()

    # 31) H2：超大页面安全渲染（预算限幅 / 降级 / 占位图 / 异常不逃出 Qt 槽）
    huge_pdf = os.path.join(OUT, "gui-h2-huge.pdf")
    make_huge_pdf(huge_pdf)
    win.load_files([huge_pdf])
    app.processEvents()
    huge_doc = win.documents[0]
    check(len(huge_doc.pages) == 3, "H2 超大样例加载 3 页", str(len(huge_doc.pages)))

    huge_page, wide_page, normal_page = huge_doc.pages[:3]
    huge_info = safe_render_page(
        huge_doc.source.work[huge_page.work_page_no], dpi=win.PAGE_DPI
    )
    wide_info = safe_render_page(
        huge_doc.source.work[wide_page.work_page_no], dpi=win.PAGE_DPI
    )
    check(
        huge_info.ok and huge_info.pixels <= MAX_PIXELS,
        "H2 20000×20000 页按预算渲染",
        f"dpi={huge_info.dpi:.1f} px={huge_info.width}×{huge_info.height} "
        f"{huge_info.pixels / 1e6:.1f}MP {huge_info.pixels * 3 / 1024 / 1024:.0f}MB",
    )
    check(
        wide_info.ok and wide_info.pixels <= MAX_PIXELS,
        "H2 8000×4000 页按预算渲染",
        f"dpi={wide_info.dpi:.1f} px={wide_info.width}×{wide_info.height} "
        f"{wide_info.pixels / 1e6:.1f}MP {wide_info.pixels * 3 / 1024 / 1024:.0f}MB",
    )

    # 点击 20000×20000 页：不崩溃，有提示，画布有占位/位图
    huge_item = tree_item_for_page(win, huge_page)
    check(huge_item is not None, "H2 树中存在超大页项")
    win._on_tree_clicked(huge_item, 0)
    app.processEvents()
    check(
        win.current_page == huge_page and win.canvas.page == huge_page,
        "H2 点击超大页后仍可选中并有画布",
    )
    huge_canvas = win.canvas._page_item.pixmap() if win.canvas._page_item else None
    check(
        huge_canvas is not None and not huge_canvas.isNull(),
        "H2 超大页画布位图非空",
        f"{huge_canvas.width()}x{huge_canvas.height()}" if huge_canvas else "无",
    )
    # 提示由 _show_temporary 保护：等事件循环跑完后再读，仍应可见
    QTest.qWait(150)
    app.processEvents()
    status_message = win.statusBar().currentMessage()
    check(
        ("dpi" in status_message or "页面过大" in status_message)
        and "工程：" not in status_message,
        "H2 超大页状态栏提示未被常驻状态覆盖",
        status_message,
    )

    # 切回正常页：程序可继续操作
    normal_item = tree_item_for_page(win, normal_page)
    win._on_tree_clicked(normal_item, 0)
    app.processEvents()
    check(
        win.current_page == normal_page,
        "H2 可从超大页切回正常页",
        f"current={win.current_page.page_index if win.current_page else None}",
    )
    normal_canvas = win.canvas._page_item.pixmap() if win.canvas._page_item else None
    check(
        normal_canvas is not None and not normal_canvas.isNull(),
        "H2 正常页画布位图非空",
    )

    # 左侧页缩略图也走同一保护
    huge_thumb = win._page_thumb(huge_doc, huge_page)
    check(
        huge_thumb is not None and not huge_thumb.isNull() and huge_thumb.width() <= 96,
        "H2 超大页缩略图在保护下生成",
        f"{huge_thumb.width()}x{huge_thumb.height()}" if huge_thumb else "无",
    )

    # 片段缩略图：在超大页上取一块，仍能安全渲染
    huge_frag = win.store.add(huge_page, (100, 100, 6000, 6000))
    app.processEvents()
    check(huge_frag is not None, "H2 超大页可创建片段")
    frag_thumb = win._fragment_thumb(huge_frag) if huge_frag else None
    check(
        frag_thumb is not None and not frag_thumb.isNull(),
        "H2 超大页片段缩略图非空",
        f"{frag_thumb.width()}x{frag_thumb.height()}" if frag_thumb else "无",
    )

    # 渲染全失败 → 占位图 + 错误信息（模拟 FzErrorLimit）
    class _FailingPage:
        rect = fitz.Rect(0, 0, 20000, 20000)

        def get_pixmap(self, dpi=150):
            raise RuntimeError("FzErrorLimit: Overly large image (simulated)")

    failed = safe_render_page(_FailingPage(), dpi=150)
    check(
        not failed.ok
        and not failed.pixmap.isNull()
        and failed.pixmap.width() > 0
        and "FzErrorLimit" in failed.message,
        "H2 渲染失败返回占位图并保留错误",
        f"{failed.pixmap.width()}x{failed.pixmap.height()} {failed.message}",
    )

    # 即使 select_page 抛异常，_on_tree_clicked 也不能让异常进入 Qt 事件循环
    original_select = win.select_page

    def _boom(_page):
        raise RuntimeError("boom-render")

    win.select_page = _boom
    try:
        win._on_tree_clicked(huge_item, 0)  # 不应抛出
        raised = False
    except Exception:  # noqa: BLE001
        raised = True
    finally:
        win.select_page = original_select
    check(not raised, "H2 渲染异常被 _on_tree_clicked 捕获")
    check(
        "无法显示页面" in win.statusBar().currentMessage(),
        "H2 异常路径有状态栏提示",
        win.statusBar().currentMessage(),
    )

    win.dirty = False
    win._reset_workspace()
    app.processEvents()

    # 32) V2.2 更名：旧 .pdfcut 工程可读，保存时另存为 .pdfmosaic 且不覆盖原文件
    from pdfmosaic.gui.mainwindow import _as_project_path  # noqa: PLC0415

    old_raw = json.load(open(project_path, encoding="utf-8"))
    old_raw["app"] = "pdfcut"
    old_raw["appVersion"] = "2.0.0"
    legacy_project = os.path.join(OUT, "gui-smoke.pdfcut")
    with open(legacy_project, "w", encoding="utf-8") as fh:
        json.dump(old_raw, fh, ensure_ascii=False, indent=2)
    legacy_size = os.path.getsize(legacy_project)
    ok = win.load_project(legacy_project)
    app.processEvents()
    check(ok, "V2.2 打开旧 .pdfcut 工程")
    check(len(win.store) > 0, "V2.2 旧工程片段已恢复", str(len(win.store)))
    check(
        "旧版 .pdfcut" in win.statusBar().currentMessage(),
        "V2.2 旧工程状态栏提示另存",
        win.statusBar().currentMessage(),
    )
    legacy_state = document_key(win)

    migrated = _as_project_path(legacy_project)
    check(
        migrated.lower().endswith(".pdfmosaic")
        and migrated.lower().endswith("gui-smoke.pdfmosaic"),
        "V2.2 保存路径规范为 .pdfmosaic",
        migrated,
    )
    win.save_project_to(migrated)
    check(
        os.path.getsize(legacy_project) == legacy_size,
        "V2.2 旧 .pdfcut 未被覆盖",
    )
    new_raw = json.load(open(migrated, encoding="utf-8"))
    check(
        new_raw.get("app") == "pdfmosaic" and new_raw.get("appVersion") == "2.3.0",
        "V2.2 工程写 app=pdfmosaic / appVersion=2.3.0",
        f"app={new_raw.get('app')} ver={new_raw.get('appVersion')}",
    )
    ok = win.load_project(migrated)
    app.processEvents()
    check(
        ok and document_key(win) == legacy_state,
        "V2.2 重开 .pdfmosaic 后状态一致",
    )

    win.dirty = False
    win._reset_workspace()
    app.processEvents()

    win.dirty = False
    win.close()
    app.processEvents()

    print(f"\n{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
