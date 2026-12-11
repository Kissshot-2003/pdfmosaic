"""位图渲染：fitz.Pixmap → QPixmap。

页面与片段的缩略图都走 ``show_pdf_page(clip=...)``，与导出使用同一裁剪语义，
避免"预览好看、导出错位"。
"""

from __future__ import annotations

import fitz
from PySide6.QtGui import QImage, QPixmap

from ..engine import SourceDoc, PdfCutError
from .content import effective_clip
from .state import ClipFragment, PageRef


def _qimage(pix: fitz.Pixmap) -> QImage:
    fmt = QImage.Format_RGBA8888 if pix.alpha else QImage.Format_RGB888
    # QImage 不持有 bytes 的所有权，copy() 保证像素数据独立
    return QImage(pix.samples, pix.width, pix.height, pix.stride, fmt).copy()


def pixmap_from_fitz(pix: fitz.Pixmap) -> QPixmap:
    return QPixmap.fromImage(_qimage(pix))


def page_pixmap(source: SourceDoc, page: PageRef, dpi: int = 150) -> QPixmap:
    """把归一化页渲染成位图（仅用于显示）。"""
    work = source.work
    if not (0 <= page.work_page_no < work.page_count):
        raise PdfCutError(f"页面不存在：{source.path} 第{page.page_index + 1}页")
    pix = work[page.work_page_no].get_pixmap(dpi=dpi)
    return pixmap_from_fitz(pix)


def fragment_pixmap(
    source: SourceDoc, fragment: ClipFragment, width: int = 72
) -> QPixmap:
    """渲染片段缩略图（与导出的 clip/rotate 语义一致）。

    用一个临时单页文档承载 clip 内容，按与导出相同的 keep_proportion + rotate
    参数放置，再按目标像素宽度缩放渲染。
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
        page.show_pdf_page(
            page.rect,
            source.work,
            work_pno,
            clip=clip,
            keep_proportion=True,
            rotate=fragment.rotate % 360,
        )
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale))
        return pixmap_from_fitz(pix)
    finally:
        tmp.close()
