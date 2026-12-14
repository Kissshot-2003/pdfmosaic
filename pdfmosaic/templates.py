"""版式模板：内置 + 用户模板的读取/保存，供 CLI 与 GUI 共用。

模板文件是 JSON，字段与 schema::

    {
      "schemaVersion": 1,
      "name": "a4-2x2",
      "paper": "A4",
      "rows": 2,
      "cols": 2,
      "margin": 24,
      "gap": 8,
      "trim": false,
      "snap": true,
      "cut": "2x2"        // 可选：批量/切割网格，缺省 = rows x cols
    }
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

from .geometry import Grid, ParameterError, parse_dimension, parse_grid, resolve_paper

SCHEMA_VERSION = 1


def builtin_dir() -> str:
    """项目根下的 templates/（随仓库分发）。"""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "templates")


def user_dir() -> str:
    """用户模板目录：%APPDATA%\\pdfmosaic\\templates 或 ~/.pdfmosaic/templates。"""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "pdfmosaic", "templates")


@dataclass(frozen=True)
class Template:
    name: str
    path: str
    paper: str
    rows: int
    cols: int
    margin: float
    gap: float
    trim: bool = False
    snap: bool = True
    cut_rows: int | None = None
    cut_cols: int | None = None

    @property
    def cut(self) -> tuple[int, int]:
        return (self.cut_rows or self.rows, self.cut_cols or self.cols)

    def to_grid(self, paper=None, rows=None, cols=None, margin=None, gap=None) -> Grid:
        """按模板构建版式；显式参数优先（None 表示沿用模板）。"""
        name, width, height = resolve_paper(paper or self.paper)
        grid = Grid(
            paper_name=name,
            paper_w=width,
            paper_h=height,
            margin=parse_dimension(margin if margin is not None else self.margin, "margin"),
            gap=parse_dimension(gap if gap is not None else self.gap, "gap"),
            rows=int(rows if rows is not None else self.rows),
            cols=int(cols if cols is not None else self.cols),
        )
        grid.validate()
        return grid


def _lookup(name_or_path: str) -> str:
    path = os.path.abspath(name_or_path)
    if os.path.isfile(path):
        return path
    for directory in (builtin_dir(), user_dir()):
        for candidate in (
            os.path.join(directory, name_or_path),
            os.path.join(directory, name_or_path + ".json"),
        ):
            if os.path.isfile(candidate):
                return candidate
    names = ", ".join(t.name for t in list_templates()) or "（无）"
    raise ParameterError(f"找不到模板 {name_or_path!r}；可用模板：{names}")


def load_template(name_or_path: str) -> Template:
    path = _lookup(name_or_path)
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise ParameterError(f"模板 JSON 解析失败（{path} 第 {exc.lineno} 行）：{exc.msg}") from exc
    if not isinstance(data, dict):
        raise ParameterError(f"模板顶层必须是对象：{path}")

    version = data.get("schemaVersion", SCHEMA_VERSION)
    if version not in (1, SCHEMA_VERSION):
        raise ParameterError(f"不支持的模板版本 schemaVersion={version!r}：{path}")

    name = str(data.get("name") or os.path.splitext(os.path.basename(path))[0])
    paper = str(data.get("paper") or "A4")
    try:
        rows = int(data.get("rows") or 2)
        cols = int(data.get("cols") or 2)
        margin = parse_dimension(data.get("margin", 24), f"{path} margin")
        gap = parse_dimension(data.get("gap", 8), f"{path} gap")
    except (TypeError, ValueError) as exc:
        raise ParameterError(f"模板字段无效（{path}）：{exc}") from exc
    if rows < 1 or cols < 1:
        raise ParameterError(f"模板行列必须 >= 1（{path}）：{rows}x{cols}")

    cut_rows = cut_cols = None
    if data.get("cut"):
        cut_rows, cut_cols = parse_grid(data["cut"], f"{path} cut")

    template = Template(
        name=name,
        path=path,
        paper=paper,
        rows=rows,
        cols=cols,
        margin=margin,
        gap=gap,
        trim=bool(data.get("trim", False)),
        snap=bool(data.get("snap", True)),
        cut_rows=cut_rows,
        cut_cols=cut_cols,
    )
    template.to_grid()  # 立即校验纸张/边距/网格是否可用
    return template


def list_templates() -> list[Template]:
    """内置 + 用户模板（同名时用户覆盖），按名称排序。"""
    found: dict[str, Template] = {}
    for directory in (builtin_dir(), user_dir()):
        if not os.path.isdir(directory):
            continue
        for filename in sorted(os.listdir(directory)):
            if not filename.lower().endswith(".json"):
                continue
            try:
                template = load_template(os.path.join(directory, filename))
            except (ParameterError, OSError):
                continue
            found[template.name] = template
    return [found[key] for key in sorted(found)]


def save_template(
    target: str,
    *,
    name: str | None = None,
    paper: str,
    rows: int,
    cols: int,
    margin: float,
    gap: float,
    trim: bool = False,
    snap: bool = True,
    cut: str | None = None,
) -> str:
    """保存模板；``target`` 不含路径时写入用户模板目录。"""
    target = str(target).strip()
    if not target:
        raise ParameterError("模板名称不能为空")
    if not target.lower().endswith(".json"):
        directory = user_dir()
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, target + ".json")
    else:
        path = os.path.abspath(target)
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)

    template_name = name or os.path.splitext(os.path.basename(path))[0]
    data = {
        "schemaVersion": SCHEMA_VERSION,
        "name": template_name,
        "paper": paper,
        "rows": int(rows),
        "cols": int(cols),
        "margin": round(float(margin), 4),
        "gap": round(float(gap), 4),
        "trim": bool(trim),
        "snap": bool(snap),
    }
    if cut:
        data["cut"] = cut
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
    except OSError as exc:
        raise ParameterError(f"写入模板失败：{path}（{exc}）") from exc
    return path
