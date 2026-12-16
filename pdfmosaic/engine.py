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
            raise PdfMosaicError(f"PDF 需要密码，当前不支持加密文档：{path}")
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


def _fragment_mapper(
    clip: fitz.Rect, target: fitz.Rect, rotate: int, scale: str
):
    """返回 (point_fn, rect_fn)：源页显示坐标 → 输出页坐标。

    与 ``show_pdf_page(target, ..., clip=clip, keep_proportion=(scale=='fit'),
    rotate=rotate)`` 的放置规则一致（等比居中 / 拉伸 + 旋转）。
    """
    cw, ch = clip.width, clip.height
    tw, th = target.width, target.height
    if cw <= 0 or ch <= 0 or tw <= 0 or th <= 0:
        return None
    r = rotate % 360
    eff_w, eff_h = (ch, cw) if r in (90, 270) else (cw, ch)
    if scale == "fit":
        sx = sy = min(tw / eff_w, th / eff_h)
    else:
        sx, sy = tw / eff_w, th / eff_h
    dw, dh = eff_w * sx, eff_h * sy
    ox = target.x0 + (tw - dw) / 2.0
    oy = target.y0 + (th - dh) / 2.0
    cx = clip.x0 + cw / 2.0
    cy = clip.y0 + ch / 2.0

    def point(x: float, y: float) -> tuple[float, float]:
        u, v = x - cx, y - cy
        if r == 90:
            u, v = -v, u
        elif r == 180:
            u, v = -u, -v
        elif r == 270:
            u, v = v, -u
        return ox + dw / 2.0 + u * sx, oy + dh / 2.0 + v * sy

    def rect(rr: fitz.Rect) -> fitz.Rect:
        pts = [
            point(rr.x0, rr.y0),
            point(rr.x1, rr.y0),
            point(rr.x1, rr.y1),
            point(rr.x0, rr.y1),
        ]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return fitz.Rect(min(xs), min(ys), max(xs), max(ys))

    return point, rect


def _copy_annotations(
    out_page: fitz.Page,
    src_page: fitz.Page,
    clip: fitz.Rect,
    mapper,
    page_map: dict[tuple[int, int], int],
    spec,
    stats: dict,
) -> None:
    """复制落在 clip 内的注释、链接与表单控件（默认行为）。"""
    rect_fn = mapper[1]

    # 1) 注释
    try:
        annots = list(src_page.annots() or [])
    except Exception:  # noqa: BLE001
        annots = []
    for annot in annots:
        try:
            rect = fitz.Rect(annot.rect)
            inter = rect & clip
            if inter.is_empty:
                continue
            mapped = rect_fn(inter)
            if mapped.is_empty:
                continue
            name = annot.type[1]
            content = (annot.info or {}).get("content", "")
            new = None
            if name == "Highlight":
                new = out_page.add_highlight_annot(mapped)
            elif name == "Underline":
                new = out_page.add_underline_annot(mapped)
            elif name == "StrikeOut":
                new = out_page.add_strikeout_annot(mapped)
            elif name == "Squiggly":
                new = out_page.add_squiggly_annot(mapped)
            elif name == "Text":
                new = out_page.add_text_annot(mapped.tl, content)
            elif name == "FreeText":
                new = out_page.add_freetext_annot(mapped, content)
            elif name == "Square":
                new = out_page.add_rect_annot(mapped)
            elif name == "Circle":
                new = out_page.add_circle_annot(mapped)
            elif name == "Line":
                new = out_page.add_line_annot(mapped.tl, mapped.br)
            elif name == "Stamp":
                new = out_page.add_stamp_annot(mapped)
            if new is None:
                stats["annot_skipped"] += 1
                continue
            info = annot.info or {}
            patch = {k: info[k] for k in ("content", "title", "subject") if info.get(k)}
            if patch:
                new.set_info(patch)
            colors = annot.colors or {}
            stroke = colors.get("stroke") or []
            fill = colors.get("fill") or []
            if stroke or fill:
                new.set_colors(stroke=stroke, fill=fill)
            opacity = getattr(annot, "opacity", None)
            if isinstance(opacity, (int, float)) and 0 < opacity < 1:
                new.set_opacity(opacity)
            border = getattr(annot, "border", None) or {}
            if border.get("width"):
                new.set_border(width=border["width"])
            new.update()
            stats["annots"] += 1
        except Exception:  # noqa: BLE001 - 单个注释失败不影响导出
            stats["annot_skipped"] += 1

    # 2) 链接
    try:
        links = list(src_page.get_links() or [])
    except Exception:  # noqa: BLE001
        links = []
    for link in links:
        try:
            rect = fitz.Rect(link.get("from"))
            inter = rect & clip
            if inter.is_empty:
                continue
            mapped = rect_fn(inter)
            kind = link.get("kind")
            new_link: dict = {"kind": kind, "from": mapped}
            if kind == fitz.LINK_GOTO:
                target = link.get("page")
                if target is None:
                    continue
                out_pno = page_map.get((spec.doc_index, int(target)))
                if out_pno is None:
                    stats["links_skipped"] += 1
                    continue
                new_link["page"] = out_pno
            elif kind == fitz.LINK_URI:
                uri = link.get("uri")
                if not uri:
                    continue
                new_link["uri"] = uri
            elif kind == fitz.LINK_LAUNCH:
                file = link.get("file")
                if not file:
                    continue
                new_link["file"] = file
            elif kind == fitz.LINK_NAMED:
                name = link.get("name")
                if not name:
                    continue
                new_link["name"] = name
            else:
                continue
            out_page.insert_link(new_link)
            stats["links"] += 1
        except Exception:  # noqa: BLE001
            stats["links_skipped"] += 1

    # 3) 表单控件（跨页复制后按映射矩形移动并写回）
    try:
        widgets = list(src_page.widgets() or [])
    except Exception:  # noqa: BLE001
        widgets = []
    for widget in widgets:
        try:
            rect = fitz.Rect(widget.rect)
            inter = rect & clip
            if inter.is_empty:
                continue
            mapped = rect_fn(inter)
            if mapped.is_empty:
                continue
            before = {w.xref for w in (out_page.widgets() or [])}
            out_page.add_widget(widget)
            for new_widget in out_page.widgets() or []:
                if new_widget.xref not in before:
                    new_widget.rect = mapped
                    new_widget.update()
                    break
            stats["widgets"] += 1
        except Exception:  # noqa: BLE001
            stats["widgets_skipped"] += 1


def _copy_toc(out: fitz.Document, sources, page_map: dict[tuple[int, int], int], on_warn) -> int:
    """把源书签映射到输出页：目标页未出现在输出中的条目丢弃并提示。"""
    used_docs = {doc_index for doc_index, _ in page_map}
    toc: list[list] = []
    dropped = 0
    for doc_index in sorted(used_docs):
        if not (0 <= doc_index < len(sources)):
            continue
        src = sources[doc_index]
        try:
            src_toc = src.doc.get_toc(simple=True) or []
        except Exception:  # noqa: BLE001
            src_toc = []
        for entry in src_toc:
            if not isinstance(entry, (list, tuple)) or len(entry) < 3:
                continue
            level, title, page = entry[0], entry[1], entry[2]
            out_pno = page_map.get((doc_index, int(page) - 1))
            if out_pno is None:
                dropped += 1
                if on_warn is not None:
                    on_warn(f"书签「{title}」指向第 {page} 页（未被切割），已丢弃")
                continue
            toc.append([int(level), str(title), out_pno + 1])
    if toc:
        try:
            out.set_toc(toc)
        except Exception:  # noqa: BLE001
            pass
    return dropped


def _build_span_page(src: SourceDoc, spec):
    """把跨页条带的各段垂直拼到一个临时页，返回 (整页 clip, 临时页)。"""
    spans = spec.spans or ()
    width = max(clip[2] - clip[0] for _pno, clip in spans)
    height = sum(clip[3] - clip[1] for _pno, clip in spans)
    tmp = fitz.open()
    page = tmp.new_page(width=width, height=height)
    y = 0.0
    for pno, clip in spans:
        work_pno = src.work_page_no(pno)
        if work_pno < 0:
            raise PdfMosaicError(f"跨页片段引用了不可用的页面：{spec.label()}")
        c = fitz.Rect(*clip)
        page.show_pdf_page(
            fitz.Rect(0, y, c.width, y + c.height),
            src.work,
            work_pno,
            clip=c,
            keep_proportion=False,
        )
        y += c.height
    return fitz.Rect(0, 0, width, height), page


def compose(
    plan: Plan,
    sources: list[SourceDoc],
    on_overflow=None,
    copy_annotations: bool = True,
    on_warn=None,
) -> fitz.Document:
    """按 Plan 生成输出文档（纯矢量复制）。

    ``on_overflow(spec, page_no)` 会在片段超出纸张页边时回调（仍按页面裁剪后放置）。
    ``copy_annotations``（默认开启）复制落在片段内的注释/链接/表单控件，
    并把书签重映射到包含源页的第一个输出页；``on_warn(msg)`` 接收丢弃提示。
    """
    out = fitz.open()
    grid = plan.grid
    page_rect = fitz.Rect(0, 0, grid.paper_w, grid.paper_h)
    page_map: dict[tuple[int, int], int] = {}
    for page_no, frags in enumerate(plan.pages):
        for frag in frags:
            spec = frag.spec
            page_map.setdefault((spec.doc_index, spec.page_index), page_no)
            for span in getattr(spec, "spans", None) or ():
                page_map.setdefault((spec.doc_index, span[0]), page_no)

    stats = {
        "annots": 0,
        "annot_skipped": 0,
        "links": 0,
        "links_skipped": 0,
        "widgets": 0,
        "widgets_skipped": 0,
    }
    temp_docs: list[fitz.Document] = []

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
            spans = getattr(spec, "spans", None)
            clip = fitz.Rect(*spec.clip)
            src_page = src.work[work_pno]
            if spans:
                clip, src_page = _build_span_page(src, spec)
                temp_docs.append(src_page.parent)
            if visible.is_empty:
                if on_overflow is not None:
                    on_overflow(spec, page_no)
                continue
            if visible != target_r:
                if on_overflow is not None:
                    on_overflow(spec, page_no)
                clip = fitz.Rect(
                    *clip_rect_to_visible(
                        (clip.x0, clip.y0, clip.x1, clip.y1),
                        (target_r.x0, target_r.y0, target_r.x1, target_r.y1),
                        (visible.x0, visible.y0, visible.x1, visible.y1),
                    )
                )
                target_r = visible
            try:
                if spans:
                    page.show_pdf_page(
                        target_r,
                        src_page.parent,
                        src_page.number,
                        clip=clip,
                        keep_proportion=(spec.scale == "fit"),
                        rotate=spec.rotate,
                    )
                else:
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
            if copy_annotations and not spans:
                mapper = _fragment_mapper(clip, target_r, spec.rotate, spec.scale)
                if mapper is not None:
                    _copy_annotations(
                        page, src_page, clip, mapper, page_map, spec, stats
                    )
        # 跨页片段不按单页注释复制（两阶段拼接，见 docs 说明）

    if copy_annotations:
        _copy_toc(out, sources, page_map, on_warn)
        unsupported = (
            stats["annot_skipped"] + stats["links_skipped"] + stats["widgets_skipped"]
        )
        if unsupported and on_warn is not None:
            on_warn(
                f"有 {unsupported} 个注释/链接/表单无法复制（类型不支持或目标页未映射），已跳过"
            )

    for tmp_doc in temp_docs:
        try:
            tmp_doc.close()
        except Exception:  # noqa: BLE001
            pass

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
