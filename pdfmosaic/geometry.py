"""坐标系、纸张尺寸与尺寸解析工具。

本模块只做纯计算，不依赖 PyMuPDF 的页面对象（Rect 用简单元组/序列表示）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# 1pt = 1/72 inch
_UNIT_TO_PT = {
    "pt": 1.0,
    "in": 72.0,
    "mm": 72.0 / 25.4,
    "cm": 72.0 / 2.54,
}

# 纵向纸张尺寸（pt），来自常见 PDF 规范值
PAPER_SIZES: dict[str, tuple[float, float]] = {
    "A3": (841.89, 1190.55),
    "A4": (595.28, 841.89),
    "A5": (419.53, 595.28),
    "A6": (297.64, 419.53),
    "B4": (708.66, 1000.63),
    "B5": (498.90, 708.66),
    "LETTER": (612.0, 792.0),
    "LEGAL": (612.0, 1008.0),
    "TABLOID": (792.0, 1224.0),
}

_GRID_RE = re.compile(r"^\s*(\d+)\s*[xX*×,]\s*(\d+)\s*$")
_DIM_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(pt|in|mm|cm)?\s*$", re.IGNORECASE)
_SIZE_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*[xX*]\s*([0-9]+(?:\.[0-9]+)?)\s*(?:pt)?\s*$", re.IGNORECASE)


class ParameterError(ValueError):
    """命令行/JSON 参数不合法。"""


def parse_grid(text: str, what: str = "网格") -> tuple[int, int]:
    """把 ``"2x3"`` 解析成 ``(rows=2, cols=3)``。"""
    m = _GRID_RE.match(str(text))
    if not m:
        raise ParameterError(f"{what}格式不正确：{text!r}，应形如 2x2（行x列）")
    rows, cols = int(m.group(1)), int(m.group(2))
    if rows < 1 or cols < 1:
        raise ParameterError(f"{what}的行列数必须 >= 1：{text!r}")
    if rows * cols > 400:
        raise ParameterError(f"{what}格子数过多（{rows*cols}），上限 400：{text!r}")
    return rows, cols


def parse_dimension(value: str | int | float, what: str = "尺寸") -> float:
    """解析带单位的长度，返回 pt。无单位按 pt 处理。"""
    if isinstance(value, bool):
        raise ParameterError(f"{what}必须是数字：{value!r}")
    if isinstance(value, (int, float)):
        if value != value or value < 0:  # NaN 或负数
            raise ParameterError(f"{what}必须是非负数：{value!r}")
        return float(value)
    m = _DIM_RE.match(str(value))
    if not m:
        raise ParameterError(
            f"{what}格式不正确：{value!r}，应形如 24、10mm、1.5cm、0.5in"
        )
    num = float(m.group(1))
    unit = (m.group(2) or "pt").lower()
    return num * _UNIT_TO_PT[unit]


def resolve_paper(text: str) -> tuple[str, float, float]:
    """返回 ``(纸张名, 宽, 高)``，单位 pt。支持 WIDTHxHEIGHT 自定义尺寸。"""
    raw = str(text).strip()
    key = raw.upper().replace(" ", "")
    if key in PAPER_SIZES:
        w, h = PAPER_SIZES[key]
        return key, w, h
    m = _SIZE_RE.match(raw)
    if m:
        w, h = float(m.group(1)), float(m.group(2))
        if w < 10 or h < 10:
            raise ParameterError(f"自定义纸张过小：{raw!r}（单位 pt，建议 >= 10）")
        return f"{w:g}x{h:g}pt", w, h
    names = "、".join(sorted(PAPER_SIZES))
    raise ParameterError(
        f"未知纸张 {raw!r}，支持：{names}，或自定义 WIDTHxHEIGHT（pt），例如 400x600"
    )


@dataclass(frozen=True)
class Grid:
    """输出页网格的几何参数。"""

    paper_name: str
    paper_w: float
    paper_h: float
    margin: float
    gap: float
    rows: int
    cols: int

    @property
    def cells_per_page(self) -> int:
        return self.rows * self.cols

    @property
    def cell_w(self) -> float:
        return (self.paper_w - 2 * self.margin - (self.cols - 1) * self.gap) / self.cols

    @property
    def cell_h(self) -> float:
        return (self.paper_h - 2 * self.margin - (self.rows - 1) * self.gap) / self.rows

    def validate(self) -> None:
        if self.margin < 0 or self.gap < 0:
            raise ParameterError("边距 margin 与间距 gap 不能为负数")
        if 2 * self.margin >= min(self.paper_w, self.paper_h):
            raise ParameterError(
                f"边距过大：2×margin={2*self.margin:g}pt 已超过纸张短边 "
                f"{min(self.paper_w, self.paper_h):g}pt（{self.paper_name}）"
            )
        if self.cell_w <= 1 or self.cell_h <= 1:
            raise ParameterError(
                "单元格太小："
                f"纸宽 {self.paper_w:g}pt, 纸高 {self.paper_h:g}pt, "
                f"margin {self.margin:g}pt, gap {self.gap:g}pt, "
                f"{self.rows}x{self.cols} → "
                f"单元格 {self.cell_w:.2f}x{self.cell_h:.2f}pt。"
                "请减小 margin/gap、换大纸张或减少行列数"
            )

    def cell_rect(self, row: int, col: int) -> tuple[float, float, float, float]:
        """返回单元格矩形 ``(x0, y0, x1, y1)``，左上原点、y 向下。"""
        if not (0 <= row < self.rows and 0 <= col < self.cols):
            raise ParameterError(f"单元格 ({row},{col}) 超出 {self.rows}x{self.cols} 网格")
        x0 = self.margin + col * (self.cell_w + self.gap)
        y0 = self.margin + row * (self.cell_h + self.gap)
        return x0, y0, x0 + self.cell_w, y0 + self.cell_h

    def describe(self) -> str:
        return (
            f"{self.paper_name} {self.paper_w:.2f}x{self.paper_h:.2f}pt, "
            f"margin {self.margin:g}pt, gap {self.gap:g}pt, "
            f"grid {self.rows}x{self.cols}, "
            f"cell {self.cell_w:.2f}x{self.cell_h:.2f}pt"
        )


def grid_clips(page_w: float, page_h: float, rows: int, cols: int) -> list[tuple[float, float, float, float]]:
    """把页面均分成 rows×cols，返回行优先的矩形列表（左上原点）。"""
    if page_w <= 0 or page_h <= 0:
        raise ParameterError(f"页面尺寸异常：{page_w}x{page_h}pt")

    xs = [page_w * i / cols for i in range(cols)] + [page_w]
    ys = [page_h * i / rows for i in range(rows)] + [page_h]
    clips: list[tuple[float, float, float, float]] = []
    for r in range(rows):
        for c in range(cols):
            clips.append((xs[c], ys[r], xs[c + 1], ys[r + 1]))
    return clips


def target_rect(
    cell: tuple[float, float, float, float],
    offset_dx: float = 0.0,
    offset_dy: float = 0.0,
    scale: float = 1.0,
) -> tuple[float, float, float, float]:
    """由单元格矩形 + 偏移 + 缩放得到片段目标矩形（pt，左上原点）。

    先平移（相对单元格中心），再以中心为基准按 ``scale`` 缩放。
    """
    x0, y0, x1, y1 = cell
    cx = (x0 + x1) / 2.0 + offset_dx
    cy = (y0 + y1) / 2.0 + offset_dy
    width = (x1 - x0) * scale
    height = (y1 - y0) * scale
    return (cx - width / 2.0, cy - height / 2.0, cx + width / 2.0, cy + height / 2.0)


def clip_rect_to_visible(
    clip: tuple[float, float, float, float],
    target: tuple[float, float, float, float],
    visible: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """target 被页面裁掉一部分时，按比例裁剪源 clip（保持内容对应关系）。"""
    tw = target[2] - target[0]
    th = target[3] - target[1]
    if tw <= 1e-6 or th <= 1e-6:
        return clip
    fx0 = (visible[0] - target[0]) / tw
    fx1 = (visible[2] - target[0]) / tw
    fy0 = (visible[1] - target[1]) / th
    fy1 = (visible[3] - target[1]) / th
    cw = clip[2] - clip[0]
    ch = clip[3] - clip[1]
    return (
        clip[0] + fx0 * cw,
        clip[1] + fy0 * ch,
        clip[0] + fx1 * cw,
        clip[1] + fy1 * ch,
    )


def display_to_pdf_rect(
    rect: tuple[float, float, float, float], page_h: float
) -> tuple[float, float, float, float]:
    """显示坐标（左上原点）→ PDF 原生坐标（左下原点）。仅对未旋转页成立。"""
    x0, y0, x1, y1 = rect
    return (x0, page_h - y1, x1, page_h - y0)


def pdf_to_display_rect(
    rect: tuple[float, float, float, float], page_h: float
) -> tuple[float, float, float, float]:
    """PDF 原生坐标（左下原点）→ 显示坐标（左上原点）。仅对未旋转页成立。"""
    x0, y0, x1, y1 = rect
    return (x0, page_h - y1, x1, page_h - y0)
