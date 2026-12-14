"""位图渲染：fitz.Pixmap → QPixmap，带超大页面保护。

页面缩略图、画布与片段缩略图都经过 :func:`safe_render_page`：
先按像素预算/单边上限压低 DPI，渲染失败再梯度降级，最终回退占位图。
导出路径不受影响（始终是 ``show_pdf_page`` 矢量复制）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import fitz
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

from ..engine import SourceDoc, PdfMosaicError
from .content import effective_clip
from .state import ClipFragment, PageRef

# 单张位图的像素预算：32 MP（RGB 约 96 MB；配合无拷贝 QImage 构造，峰值约 192 MB）。
MAX_PIXELS = 32_000_000
# MuPDF 单边上限约 32768，留余量。
MAX_SIDE = 16_000
# 渲染失败时的梯度降级 DPI。
FALLBACK_DPIS = (96.0, 72.0, 48.0, 24.0, 12.0)


@dataclass(frozen=True)
class RenderInfo:
    """安全渲染结果（含实际 DPI 与像素尺寸，便于提示和测试）。"""

    pixmap: QPixmap
    dpi: float
    width: int
    height: int
    ok: bool
    message: str = ""

    @property
    def pixels(self) -> int:
        return self.width * self.height


def pixmap_from_fitz(pix: fitz.Pixmap) -> QPixmap:
    """零拷贝构造 QImage 再转 QPixmap（QPixmap.fromImage 会复制一次）。"""
    fmt = QImage.Format_RGBA8888 if pix.alpha else QImage.Format_RGB888
    # samples_mv 是 MuPDF 缓冲区的 memoryview，避免 samples 再复制一份像素
    image = QImage(pix.samples_mv, pix.width, pix.height, pix.stride, fmt)
    return QPixmap.fromImage(image)


def fit_dpi(
    width_pt: float,
    height_pt: float,
    dpi: float,
    max_pixels: int = MAX_PIXELS,
    max_side: int = MAX_SIDE,
) -> float:
    """把请求 DPI 压到像素预算与单边上限之内；页面尺寸异常时返回 0。"""
    if width_pt <= 0 or height_pt <= 0 or dpi <= 0:
        return 0.0
    scale = dpi / 72.0
    px_w, px_h = width_pt * scale, height_pt * scale
    limit = 1.0
    if px_w * px_h > max_pixels:
        limit = min(limit, math.sqrt(max_pixels / (px_w * px_h)))
    if max(px_w, px_h) > max_side:
        limit = min(limit, max_side / max(px_w, px_h))
    return dpi * limit


def _placeholder(width_pt: float, height_pt: float, text: str = "页面过大") -> QPixmap:
    """按页面比例生成灰底占位图（避免被画布拉伸变形）。"""
    long_side = 640
    if width_pt >= height_pt:
        w = long_side
        h = max(1, round(long_side * height_pt / max(width_pt, 1e-6)))
    else:
        h = long_side
        w = max(1, round(long_side * width_pt / max(height_pt, 1e-6)))
    pix = QPixmap(w, h)
    pix.fill(QColor("#e5e7eb"))
    painter = QPainter(pix)
    try:
        painter.setPen(QColor("#6b7280"))
        font = painter.font()
        font.setPointSize(max(10, min(20, long_side // 24)))
        painter.setFont(font)
        painter.drawText(pix.rect(), Qt.AlignCenter, text)
    finally:
        painter.end()
    return pix


def safe_render_page(
    page,
    dpi: float = 150.0,
    max_pixels: int = MAX_PIXELS,
    max_side: int = MAX_SIDE,
) -> RenderInfo:
    """渲染页面的安全入口：预算限幅 + 梯度降级 + 占位图，永不抛渲染异常。

    ``page`` 只需提供 ``rect`` 与 ``get_pixmap(dpi=...)``（fitz.Page 或测试替身）。
    """
    try:
        rect = page.rect
        width_pt, height_pt = float(rect.width), float(rect.height)
    except Exception as exc:  # noqa: BLE001 - 异常页面元数据也不应中断界面
        return RenderInfo(
            _placeholder(480, 320), 0.0, 0, 0, False, f"{type(exc).__name__}: {exc}"
        )

    requested = max(1.0, min(float(dpi), 600.0))
    attempts: list[float] = []
    for step in (requested, *FALLBACK_DPIS):
        candidate = fit_dpi(width_pt, height_pt, step, max_pixels, max_side)
        if candidate < 1.0:
            continue
        if any(abs(candidate - old) < 0.5 for old in attempts):
            continue
        attempts.append(candidate)

    last_error = ""
    for candidate in attempts:
        actual = max(1, int(round(candidate)))
        try:
            # fitz 的 dpi 参数只接受 int；预算已由 fit_dpi 控制
            pix = page.get_pixmap(dpi=actual)
        except Exception as exc:  # noqa: BLE001 - 含 MemoryError / FzErrorLimit
            last_error = f"{type(exc).__name__}: {exc}"
            continue
        if pix.width * pix.height > max_pixels * 1.05:
            last_error = f"像素超预算 {pix.width}×{pix.height}"
            continue
        return RenderInfo(
            pixmap_from_fitz(pix), float(actual), pix.width, pix.height, True
        )

    return RenderInfo(
        _placeholder(width_pt, height_pt),
        0.0,
        0,
        0,
        False,
        last_error or "无法渲染该页",
    )


def page_pixmap(source: SourceDoc, page: PageRef, dpi: int = 150) -> QPixmap:
    """把归一化页渲染成位图（仅用于显示；失败时返回占位图）。"""
    work = source.work
    if not (0 <= page.work_page_no < work.page_count):
        raise PdfMosaicError(f"页面不存在：{source.path} 第{page.page_index + 1}页")
    return safe_render_page(work[page.work_page_no], dpi=dpi).pixmap


def fragment_pixmap(
    source: SourceDoc, fragment: ClipFragment, width: int = 72
) -> QPixmap:
    """渲染片段缩略图（与导出的 clip/rotate 语义一致）。

    用一个临时单页文档承载 clip 内容，按与导出相同的 keep_proportion + rotate
    参数放置，再按目标像素宽度缩放渲染；渲染同样受安全预算约束。
    """
    x0, y0, x1, y1 = effective_clip(source, fragment)
    clip = fitz.Rect(x0, y0, x1, y1)
    if clip.is_empty:
        return QPixmap()

    work_pno = fragment.page.work_page_no
    scale = width / max(clip.width, 1e-6)
    tmp = fitz.open()
    try:
        page = tmp.new_page(width=clip.width, height=clip.height)
        try:
            page.show_pdf_page(
                page.rect,
                source.work,
                work_pno,
                clip=clip,
                keep_proportion=True,
                rotate=fragment.rotate % 360,
            )
        except Exception:  # noqa: BLE001 - 超大页/异常 clip 用占位图代替
            return _placeholder(clip.width, clip.height)
        return safe_render_page(page, dpi=72.0 * scale).pixmap
    finally:
        tmp.close()
