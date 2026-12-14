"""吸附：把拖动中的片段边/中心线对齐到页面与其它片段的参考线。

纯函数实现，阈值由视图换算（屏幕 4px → 文档 pt），便于单独测试。
"""

from __future__ import annotations

SNAP_PIXELS = 4.0

MOVE = "move"
# 缩放模式：l/r/t/b 为边中点，tl/tr/bl/br 为四角
HANDLES = ("tl", "t", "tr", "r", "br", "b", "bl", "l")


def reference_lines(page_w: float, page_h: float, others, exclude: int | None = None):
    """返回 (x 参考线, y 参考线)。

    others: 可迭代的 (index, clip) —— 其它片段矩形。
    """
    xs = [0.0, page_w / 2.0, page_w]
    ys = [0.0, page_h / 2.0, page_h]
    for index, clip in others:
        if exclude is not None and index == exclude:
            continue
        x0, y0, x1, y1 = clip
        xs.extend((x0, x1, (x0 + x1) / 2.0))
        ys.extend((y0, y1, (y0 + y1) / 2.0))
    return xs, ys


def _best_delta(values, targets, threshold: float) -> float:
    best: float | None = None
    for value in values:
        for target in targets:
            delta = target - value
            if abs(delta) <= threshold and (best is None or abs(delta) < abs(best)):
                best = delta
    return best or 0.0


def snap_rect(
    rect: tuple[float, float, float, float],
    mode: str,
    targets_x,
    targets_y,
    threshold: float,
) -> tuple[float, float, float, float]:
    """按拖动模式吸附矩形；返回修正后的矩形（未命中时原样返回）。"""
    x0, y0, x1, y1 = (float(v) for v in rect)
    if threshold <= 0:
        return (x0, y0, x1, y1)

    if mode == MOVE:
        dx = _best_delta([x0, x1, (x0 + x1) / 2.0], targets_x, threshold)
        dy = _best_delta([y0, y1, (y0 + y1) / 2.0], targets_y, threshold)
        return (x0 + dx, y0 + dy, x1 + dx, y1 + dy)

    if mode in ("l", "tl", "bl"):
        x0 += _best_delta([x0], targets_x, threshold)
    if mode in ("r", "tr", "br"):
        x1 += _best_delta([x1], targets_x, threshold)
    if mode in ("t", "tl", "tr"):
        y0 += _best_delta([y0], targets_y, threshold)
    if mode in ("b", "bl", "br"):
        y1 += _best_delta([y1], targets_y, threshold)
    return (x0, y0, x1, y1)
