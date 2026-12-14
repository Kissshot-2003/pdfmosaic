"""引擎：打开源文档、归一化旋转页、按 Plan 组装并导出 PDF（全程矢量复制）。"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field

import fitz

from .geometry import clip_rect_to_visible, target_rect
from .model import Plan
from .planning import SourceInfo


class PdfMosaicError(RuntimeError):
    """可预期的处理错误（参数之外），CLI 会打印成一行中文错误。"""


class Reporter:
    """统一输出：info 仅 verbose，warn 到 stderr，note 到 stdout。"""

    def __init__(self, quiet: bool = False, verbose: bool = False) -> None:
        self.quiet = quiet
        self.verbose = verbose
        self.warnings: list[str] = []

    def info(self, msg: str) -> None:
        if self.verbose and not self.quiet:
            print(f"  · {msg}")

    def note(self, msg: str) -> None:
        if not self.quiet:
            print(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)
        if not self.quiet:
            print(f"[警告] {msg}", file=sys.stderr)


@dataclass
class SourceDoc:
    """一个已打开并（可选）归一化的源文档。"""

    path: str
    doc: fitz.Document
    work: fitz.Document                 # 归一化副本；raw 策略下与 doc 同一对象
    display_sizes: list[tuple[float, float]] = field(default_factory=list)
    rotations: list[int] = field(default_factory=list)
    # 源页号 → work 页号；-1 表示该页不可用（长度恒等于 page_count）
    work_index: list[int] = field(default_factory=list)
    unusable: dict[int, str] = field(default_factory=dict)
    annot_pages: list[int] = field(default_factory=list)

    @property
    def usable_count(self) -> int:
        return sum(1 for i in self.work_index if i >= 0)

    def work_page_no(self, pno: int) -> int:
        """返回源页对应的 work 页号，不可用时返回 -1。"""
        if 0 <= pno < len(self.work_index):
            return self.work_index[pno]
        return -1

    def info(self) -> SourceInfo:
        return SourceInfo(
            path=self.path,
            display_sizes=self.display_sizes,
            rotations=self.rotations,
            unusable=self.unusable,
        )

    def close(self) -> None:
        if self.work is not self.doc:
            self.work.close()
        self.doc.close()


def _open_document(path: str) -> fitz.Document:
    if not os.path.isfile(path):
        raise PdfMosaicError(f"文件不存在：{path}")
    try:
        doc = fitz.open(path)
    except Exception as exc:  # noqa: BLE001 - 底层异常统一转成可读错误
        raise PdfMosaicError(f"无法打开 PDF（可能损坏或不是 PDF）：{path}（{exc}）") from exc
    if doc.needs_pass:
        if not doc.authenticate(""):
            doc.close()
            raise PdfMosaicError(f"PDF 需要密码，V0 不支持加密文档：{path}")
    if doc.page_count == 0:
        doc.close()
        raise PdfMosaicError(f"PDF 没有任何页面：{path}")
    return doc


def open_source(path: str, rotation: str = "normalize", reporter: Reporter | None = None) -> SourceDoc:
    """打开一个源文档，并按策略建立归一化副本。

    rotation:
      - ``normalize``（默认）：把 rotation != 0 的页复制成 rotation=0 的等尺寸页
      - ``skip``：跳过旋转页并提示
      - ``raw``：不做归一化（排查用，可能错位）

    归一化用 ``insert_pdf`` 整本复制后逐页 ``remove_rotation()``：内容按显示方向物理重排，
    与源页 ``get_pixmap()`` 逐像素一致。**不能**用 ``show_pdf_page`` 做归一化 ——
    源页 /Rotate 90/270 时它按未旋转坐标取矩形，只会复制出半页（B1）。
    """
    rep = reporter or Reporter()
    doc = _open_document(path)
    work = doc if rotation == "raw" else fitz.open()

    src = SourceDoc(path=path, doc=doc, work=work)
    src.work_index = [-1] * doc.page_count

    if rotation != "raw":
        try:
            # 整本复制：work 页号与源页号一一对应（work_index[pno] = pno 成立），
            # 比逐页 insert_pdf 快，也不会改变页序。
            work.insert_pdf(doc)
        except Exception as exc:  # noqa: BLE001
            doc.close()
            work.close()
            raise PdfMosaicError(f"归一化复制失败：{path}（{exc}）") from exc

    for pno in range(doc.page_count):
        page = doc[pno]
        rect = page.rect
        src.display_sizes.append((rect.width, rect.height))
        src.rotations.append(page.rotation)

        if rect.width <= 1 or rect.height <= 1:
            src.unusable[pno] = f"页面尺寸异常 {rect.width:.2f}x{rect.height:.2f}pt"
            rep.warn(f"{path} 第{pno + 1}页尺寸异常，已跳过")
            continue

        try:
            if page.first_annot is not None:
                src.annot_pages.append(pno)
        except Exception:  # noqa: BLE001 - 有些文档取 annots 会失败，不影响输出
            pass

        if page.rotation % 360 != 0:
            if rotation == "skip":
                src.unusable[pno] = f"旋转页（rotation={page.rotation}），按 --skip-rotated 跳过"
                rep.warn(
                    f"{path} 第{pno + 1}页 rotation={page.rotation}，已跳过（--skip-rotated）"
                )
                continue
            if rotation == "raw":
                rep.warn(
                    f"{path} 第{pno + 1}页 rotation={page.rotation}："
                    "按原始坐标处理（--no-normalize-rotation），裁切结果可能错位"
                )

        if rotation == "raw":
            src.work_index[pno] = pno
            continue

        work_page = work[pno]
        try:
            if work_page.rotation % 360:
                work_page.remove_rotation()
        except Exception as exc:  # noqa: BLE001
            src.unusable[pno] = f"归一化失败：{exc}"
            rep.warn(f"{path} 第{pno + 1}页归一化失败，已跳过：{exc}")
            continue

        src.work_index[pno] = pno
        if page.rotation % 360:
            rep.note(
                f"{path} 第{pno + 1}页 rotation={page.rotation} → 归一化为 "
                f"{work_page.rect.width:.1f}x{work_page.rect.height:.1f}pt（rotation=0）"
            )

    if rotation != "raw" and src.usable_count == 0:
        doc.close()
        work.close()
        raise PdfMosaicError(f"没有任何页可以处理（全部跳过或归一化失败）：{path}")

    if src.annot_pages and rep:
        pages = "、".join(str(p + 1) for p in src.annot_pages[:8])
        more = " 等" if len(src.annot_pages) > 8 else ""
        rep.warn(
            f"{path} 的第 {pages}{more} 页含注释/表单，"
            "V0 不会复制 annotations（已知限制，见 docs/PLAN.md §7）"
        )
    return src


def close_sources(sources: list[SourceDoc]) -> None:
    for src in sources:
        try:
            src.close()
        except Exception:  # noqa: BLE001
            pass


def compose(plan: Plan, sources: list[SourceDoc], on_overflow=None) -> fitz.Document:
    """按 Plan 生成输出文档（纯矢量复制）。

    ``on_overflow(spec, page_no)` 会在片段超出纸张页边时回调（仍按页面裁剪后放置）。
    """
    out = fitz.open()
    grid = plan.grid
    page_rect = fitz.Rect(0, 0, grid.paper_w, grid.paper_h)
    for page_no, frags in enumerate(plan.pages):
        page = out.new_page(width=grid.paper_w, height=grid.paper_h)
        for frag in frags:
            spec = frag.spec
            src = sources[spec.doc_index]
            work_pno = src.work_page_no(spec.page_index)
            if work_pno < 0:
                raise PdfMosaicError(f"片段引用了不可用的页面：{spec.label()}")
            cell = grid.cell_rect(frag.row, frag.col)
            target = target_rect(
                cell,
                getattr(spec, "offset_dx", 0.0),
                getattr(spec, "offset_dy", 0.0),
                getattr(spec, "user_scale", 1.0),
            )
            target_r = fitz.Rect(*target)
            visible = target_r & page_rect
            clip = fitz.Rect(*spec.clip)
            if visible.is_empty:
                if on_overflow is not None:
                    on_overflow(spec, page_no)
                continue
            if visible != target_r:
                if on_overflow is not None:
                    on_overflow(spec, page_no)
                clip = fitz.Rect(
                    *clip_rect_to_visible(
                        spec.clip,
                        (target_r.x0, target_r.y0, target_r.x1, target_r.y1),
                        (visible.x0, visible.y0, visible.x1, visible.y1),
                    )
                )
                target_r = visible
            try:
                page.show_pdf_page(
                    target_r,
                    src.work,
                    work_pno,
                    clip=clip,
                    keep_proportion=(spec.scale == "fit"),
                    rotate=spec.rotate,
                )
            except Exception as exc:  # noqa: BLE001
                raise PdfMosaicError(
                    f"放置片段失败（输出第{page_no + 1}页 单元格 "
                    f"({frag.row},{frag.col})，{spec.label()}）：{exc}"
                ) from exc
    out.set_metadata(
        {
            "title": "PDFMosaic output",
            "producer": "PDFMosaic V0 (PyMuPDF)",
            "creator": "PDFMosaic V0",
        }
    )
    return out


def save_document(doc: fitz.Document, output: str) -> None:
    out_dir = os.path.dirname(os.path.abspath(output))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    try:
        doc.save(output, garbage=4, deflate=True)
    except Exception as exc:  # noqa: BLE001
        raise PdfMosaicError(f"写入输出文件失败：{output}（{exc}）") from exc


def document_stats(path: str, text_preview: int = 80) -> dict:
    """读回 PDF 做自检：页数、每页尺寸、可提取文字、图片数。"""
    doc = _open_document(path)
    try:
        pages = []
        for pno in range(doc.page_count):
            page = doc[pno]
            text = page.get_text("text")
            pages.append(
                {
                    "page": pno + 1,
                    "width": round(page.rect.width, 2),
                    "height": round(page.rect.height, 2),
                    "rotation": page.rotation,
                    "text_len": len(text.strip()),
                    "text_head": " ".join(text.split())[:text_preview],
                    "images": len(page.get_images(full=True)),
                    "drawings": len(page.get_drawings()),
                }
            )
        return {
            "path": path,
            "size_bytes": os.path.getsize(path),
            "page_count": doc.page_count,
            "pages": pages,
        }
    finally:
        doc.close()


def render_preview(pdf_path: str, out_png: str, pages: list[int] | None = None, dpi: int = 96) -> list[str]:
    """把指定页渲染成 PNG，返回生成的路径列表。"""
    doc = _open_document(pdf_path)
    written: list[str] = []
    try:
        targets = pages or [1]
        base, ext = os.path.splitext(out_png)
        ext = ext or ".png"
        for pno in targets:
            if not (1 <= pno <= doc.page_count):
                raise PdfMosaicError(
                    f"预览页码 {pno} 超出范围：{pdf_path} 共 {doc.page_count} 页"
                )
            page = doc[pno - 1]
            pix = page.get_pixmap(dpi=dpi)
            path = out_png if len(targets) == 1 else f"{base}-p{pno}{ext}"
            out_dir = os.path.dirname(os.path.abspath(path))
            if out_dir and not os.path.isdir(out_dir):
                os.makedirs(out_dir, exist_ok=True)
            pix.save(path)
            written.append(path)
    finally:
        doc.close()
    return written


__all__ = [
    "PdfMosaicError",
    "Reporter",
    "SourceDoc",
    "open_source",
    "close_sources",
    "compose",
    "save_document",
    "document_stats",
    "render_preview",
]
