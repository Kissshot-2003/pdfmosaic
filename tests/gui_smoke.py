"""GUI offscreen 冒烟（V1.5）：框选、旋转、目标格、工程往返、缺文件容错、预览、导出。

用法：
    python tests/gui_smoke.py

强制使用 offscreen 平台。产物：
    out/gui-smoke.pdf             3 片段（含 1 个旋转）→ A4 2x2 → 1 页
    out/gui-smoke-5frag.pdf       5 片段 → 2 页
    out/gui-smoke.pdfcut          验收工程文件
    out/gui-missing.pdfcut        缺文件容错用例工程
    out/gui-main.png             主窗口截图
"""

from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def setup_console() -> None:
    """让 GBK 控制台也能完整跑完测试。

    Windows 默认 PowerShell 是代码页 936，打印 ``↻``（U+21BB）等字符会抛
    ``UnicodeEncodeError``。这里把输出流改成 UTF-8 + ``errors="replace"``；
    若直接连真实控制台（isatty），同时把控制台代码页切到 65001，中文和符号都正常。
    """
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
        except Exception:  # noqa: BLE001 - 改代码页失败不影响功能
            pass


setup_console()

import fitz  # noqa: E402
from PySide6.QtCore import QMimeData, QPoint, QPointF, QRectF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDropEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from pdfcut.gui.app import create_window  # noqa: E402
from pdfcut.gui.layout_preview import LayoutPreviewDialog  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
SAMPLES = os.path.join(ROOT, "samples")

failures: list[str] = []


def check(ok: bool, name: str, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"：{detail}" if detail else ""))
    if not ok:
        failures.append(name)


def silence_dialogs() -> None:
    """offscreen 下避免模态框阻塞。"""
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)


def state_key(win):
    """忽略 uid/doc_index，只比较页、clip、旋转、目标格。"""
    return [
        (f.page.page_index, tuple(round(v, 2) for v in f.clip), f.rotate, f.cell)
        for f in win.store.fragments
    ]


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    silence_dialogs()

    app, win = create_window([], size=(1440, 900))
    win.show()
    app.processEvents()

    # 1) 拖拽加载（QDropEvent → dropEvent）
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
    check(win.windowTitle().startswith("pdfcut V1.5"), "窗口标题", win.windowTitle())

    # 2) 选页 + 框选 3 个片段
    page = win.documents[0].pages[0]
    win.select_page(page)
    app.processEvents()
    for rect in (QRectF(20, 20, 240, 200), QRectF(320, 60, 200, 240), QRectF(60, 480, 200, 300)):
        win.canvas.commit_selection(rect)
    app.processEvents()
    check(len(win.store) == 3, "框选生成 3 个片段", f"实际 {len(win.store)}")
    check(
        win.store.fragments[0].clip == (20.0, 20.0, 260.0, 220.0),
        "clip 等于框选矩形（pt，左上原点）",
        str(win.store.fragments[0].clip),
    )

    # 3) 撤销 / 重加
    win.undo()
    check(len(win.store) == 2, "撤销框选后剩 2 个", f"实际 {len(win.store)}")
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

    # 5) 旋转第 2 个片段 90°
    win.frag_list.setCurrentRow(1)
    win.rotate_selected()
    app.processEvents()
    check(win.store.fragments[1].rotate == 90, "旋转片段 90°", f"rotate={win.store.fragments[1].rotate}")
    check("↻90" in win.frag_list.item(1).text(), "列表显示旋转标记", win.frag_list.item(1).text().splitlines()[-1])

    # 缩略图跟随旋转（同一片段 0°/90° 渲染结果不同）
    from pdfcut.gui.thumbs import fragment_pixmap  # noqa: PLC0415

    frag = win.store.fragments[1]
    doc0 = win.documents[frag.page.doc_uid].source
    thumb0 = fragment_pixmap(doc0, frag.with_rotate(0), width=72)
    thumb90 = fragment_pixmap(doc0, frag.with_rotate(90), width=72)
    check(
        not thumb0.isNull() and not thumb90.isNull() and thumb0.toImage() != thumb90.toImage(),
        "片段缩略图跟随旋转",
    )

    # 6) 手动指定第 1 个片段到 (1,0)
    win.frag_list.setCurrentRow(0)
    win.chk_auto.setChecked(False)
    win.cell_row.setValue(1)
    win.cell_col.setValue(0)
    app.processEvents()
    check(win.store.fragments[0].cell == (1, 0), "手动目标格 (1,0)", str(win.store.fragments[0].cell))

    # 7) 冲突提示：第 2 个也指向 (1,0)
    win.frag_list.setCurrentRow(1)
    win.chk_auto.setChecked(False)
    win.cell_row.setValue(1)
    win.cell_col.setValue(0)
    app.processEvents()
    check(win.conflict_label.isVisible(), "冲突提示可见", win.conflict_label.text()[:40])
    win.chk_auto.setChecked(True)  # 改回自动，避免影响后续导出
    app.processEvents()
    check(not win.conflict_label.isVisible(), "改回自动后冲突提示消失")

    # 8) 截图（3 片段，含旋转 + 目标格）
    win.frag_list.setCurrentRow(0)
    app.processEvents()
    shot = os.path.join(OUT, "gui-main.png")
    pix = win.grab()
    check(not pix.isNull(), "窗口截图成功", f"{pix.width()}x{pix.height()}")
    pix.save(shot)
    check(os.path.isfile(shot), "截图已保存", shot)

    # 9) 非法版式拦截与恢复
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

    # 10) 移动 / 删除 / 撤销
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
    # 撤销后旋转与目标格应保持（快照包含它们）
    check(
        win.store.fragments[1].rotate == 90 and win.store.fragments[0].cell == (1, 0),
        "撤销后旋转/目标格仍在",
        f"rot={win.store.fragments[1].rotate} cell={win.store.fragments[0].cell}",
    )

    # 11) 导出 3 片段 → 1 页
    output = os.path.join(OUT, "gui-smoke.pdf")
    if os.path.exists(output):
        os.remove(output)
    stats = win.export_to(output)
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
        page0 = doc[0]
        grid = win._layout_grid
        cell00 = "".join(page0.get_text("text", clip=fitz.Rect(*grid.cell_rect(0, 0))).split())
        cell10 = "".join(page0.get_text("text", clip=fitz.Rect(*grid.cell_rect(1, 0))).split())
        spans = [
            s
            for b in page0.get_text("dict", clip=fitz.Rect(*grid.cell_rect(0, 0)))["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
        ]
        tok = next((s for s in spans if "TOK-B2" in s["text"]), None)
        rotated = (
            tok is not None
            and (tok["bbox"][3] - tok["bbox"][1]) > (tok["bbox"][2] - tok["bbox"][0])
        )
        check(tok is not None, "旋转片段内容完整（TOK-B2 存在）")
        check(rotated, "旋转后文字为竖排（bbox 高>宽）", str([round(v, 1) for v in tok["bbox"]]) if tok else "")
        check("TOK-A1" in cell10, "手动指定格 (1,0) 得到第 1 个片段", cell10[:30])
    finally:
        doc.close()

    # 12) 工程保存 → 重置 → 重新打开，状态完全一致
    project_path = os.path.join(OUT, "gui-smoke.pdfcut")
    saved = win.save_project_to(project_path)
    check(os.path.isfile(saved), "工程文件已保存", saved)
    raw = json.load(open(saved, encoding="utf-8"))
    check(raw.get("schemaVersion") == 1, "工程 schemaVersion", str(raw.get("schemaVersion")))
    check(len(raw.get("sources", [])) == 2, "工程记录 2 个源文件")
    check(raw["sources"][0].get("relative"), "工程包含相对路径", str(raw["sources"][0].get("relative")))
    check(win.dirty is False, "保存后 dirty=False")

    before = state_key(win)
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
    check(state_key(win) == before, "片段状态完全恢复（页/clip/旋转/目标格）", str(before))
    layout_after = (
        win.paper_combo.currentText(),
        win.rows_spin.value(),
        win.cols_spin.value(),
        win.margin_spin.value(),
        win.gap_spin.value(),
    )
    check(layout_after == layout_before, "版式恢复", str(layout_after))
    check(win.windowTitle().startswith("pdfcut V1.5 — 工程 gui-smoke.pdfcut"),
          "标题显示工程文件名", win.windowTitle())
    check(win.dirty is False, "打开工程后 dirty=False")

    # 重新打开后导出仍正确
    output2 = os.path.join(OUT, "gui-smoke-reload.pdf")
    stats2 = win.export_to(output2)
    check(stats2["page_count"] == 1, "重开工程后导出 1 页", f"{stats2['page_count']}")

    # 13) 拼版预览（不写脏状态）
    dirty_before_preview = win.dirty
    plan, conflicts = win._plan_and_conflicts()
    dialog = LayoutPreviewDialog(plan, [d.source for d in win.documents], win)
    app.processEvents()
    check(dialog._page_count == 1, "预览生成 1 页", str(dialog._page_count))
    check("拼版预览" in dialog.title.text(), "预览标题", dialog.title.text()[:30])
    check(not dialog.btn_next.isEnabled() and not dialog.btn_prev.isEnabled(), "单页时翻页按钮禁用")
    dialog.close()
    app.processEvents()
    check(win.dirty == dirty_before_preview, "预览不修改工程状态")
    check(len(conflicts) == 0, "无目标格冲突", str(conflicts))

    # 13b) 多页预览翻页（临时补 2 个片段，验证后恢复）
    snapshot = win.store.fragments
    temp_page = win.documents[0].pages[0]
    win.store.add(temp_page, (10, 10, 120, 120))
    win.store.add(temp_page, (10, 130, 120, 240))
    plan2, _ = win._plan_and_conflicts()
    dialog2 = LayoutPreviewDialog(plan2, [d.source for d in win.documents], win)
    app.processEvents()
    check(dialog2._page_count == 2, "5 片段预览为 2 页", str(dialog2._page_count))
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
    win.store.set_fragments(snapshot)
    app.processEvents()
    check(len(win.store) == 3, "恢复 3 个片段", f"{len(win.store)}")

    # 14) 移除文档 + 撤销
    uid = win.documents[1].uid
    check(win.remove_document(uid, confirm=False), "移除第 2 个文档")
    app.processEvents()
    check(len(win.documents) == 1, "移除后剩 1 个文档", f"{len(win.documents)}")
    win.undo()
    app.processEvents()
    check(len(win.documents) == 2 and len(win.store) == 3, "撤销移除文档", f"{len(win.documents)} 文档 / {len(win.store)} 片段")

    # 15) 缺文件容错：把 sample.pdf 改成不存在的路径
    broken = json.load(open(project_path, encoding="utf-8"))
    broken["sources"][0]["path"] = os.path.join(OUT, "不存在的文件.pdf")
    broken["sources"][0]["relative"] = None
    missing_path = os.path.join(OUT, "gui-missing.pdfcut")
    with open(missing_path, "w", encoding="utf-8") as fh:
        json.dump(broken, fh, ensure_ascii=False, indent=2)
    ok = win.load_project(missing_path)
    app.processEvents()
    check(ok, "缺文件时工程仍可打开（不崩溃）")
    check(len(win.documents) == 1, "缺失文档被跳过，剩 1 个", f"{len(win.documents)}")
    check(len(win.store) == 0, "引用缺失文档的片段被清理", f"{len(win.store)}")

    # 16) 真实鼠标拖拽框选（在第 2 页上）
    page2 = win.documents[0].pages[0]
    win.select_page(page2)
    app.processEvents()
    before_count = len(win.store)
    view = win.canvas
    start = view.mapFromScene(QPointF(60, 60))
    end = view.mapFromScene(QPointF(260, 220))
    QTest.mousePress(view.viewport(), Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(view.viewport(), end)
    QTest.mouseRelease(view.viewport(), Qt.LeftButton, Qt.NoModifier, end)
    app.processEvents()
    check(len(win.store) == before_count + 1, "鼠标拖拽框选（真实事件链）", f"{len(win.store)}")

    win.dirty = False
    win.close()
    app.processEvents()

    print(f"\n{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
