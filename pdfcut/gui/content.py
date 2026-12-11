"""内容边界：为「旋转后裁剪留白」计算片段内文字/图形/图片的真实包围盒。

裁剪结果只缩小、不扩大原 clip，并保留 ``PADDING`` pt 余量；计算失败或内容为空时
调用方回退到原 clip，不抛异常。
"""

from __future__ import annotations

import fitz

from ..engine import SourceDoc
from .state import ClipFragment, PageRef

PADDING = 2.0
_MAX_CACHE = 512

_cache: dict[tuple, tuple[float, float, float, float] | None] = {}


def _union_boxes(boxes: list[fitz.Rect]) -> fitz.Rect | None:
    if not boxes:
        return None
    union = fitz.Rect(boxes[0])
    for box in boxes[1:]:
        union |= box
    return union


def content_bounds(
    source: SourceDoc,
    page: PageRef,
    clip: tuple[float, float, float, float],
    padding: float = PADDING,
) -> tuple[float, float, float, float] | None:
    """返回 clip 内内容的包围盒（已加 padding 并夹回 clip），无内容时返回 None。"""
    key = (
        id(source),
        page.work_page_no,
        tuple(round(float(v), 3) for v in clip),
        round(float(padding), 2),
    )
    if key in _cache:
        return _cache[key]

    result: tuple[float, float, float, float] | None = None
    try:
        work_page = source.work[page.work_page_no]
        area = fitz.Rect(*clip)
        if area.is_empty:
            return None
        area_size = area.width * area.height

        boxes: list[fitz.Rect] = []
        for block in work_page.get_text("dict", clip=area)["blocks"]:
            bbox = fitz.Rect(block["bbox"])
            if not bbox.is_empty:
                boxes.append(bbox)
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    span_box = fitz.Rect(span["bbox"])
                    if not span_box.is_empty:
                        boxes.append(span_box)

        for drawing in work_page.get_drawings():
            rect = fitz.Rect(drawing["rect"])
            if rect.is_empty or not rect.intersects(area):
                continue
            # 整页背景/边框不是"内容"，否则裁剪永远无效
            if rect.width * rect.height >= area_size * 0.95:
                continue
            boxes.append(rect)

        union = _union_boxes(boxes)
        if union is not None:
            union &= area
            if not union.is_empty:
                union = fitz.Rect(
                    union.x0 - padding,
                    union.y0 - padding,
                    union.x1 + padding,
                    union.y1 + padding,
                ) & area
                if not union.is_empty and union.width * union.height >= 1.0:
                    result = (union.x0, union.y0, union.x1, union.y1)
    except Exception:  # noqa: BLE001 - 裁剪是优化项，失败回退
        result = None

    if len(_cache) > _MAX_CACHE:
        _cache.clear()
    _cache[key] = result
    return result


def effective_clip(
    source: SourceDoc, fragment: ClipFragment, padding: float = PADDING
) -> tuple[float, float, float, float]:
    """片段实际使用的裁剪矩形（trim 关闭或计算失败时等于原 clip）。"""
    if not fragment.trim:
        return fragment.clip
    try:
        bounds = content_bounds(source, fragment.page, fragment.clip, padding)
    except Exception:  # noqa: BLE001
        return fragment.clip
    return bounds or fragment.clip


def clear_cache() -> None:
    _cache.clear()
