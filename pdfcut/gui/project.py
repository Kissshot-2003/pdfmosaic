"""工程文件（.pdfcut）：JSON 读写与结构校验。

只负责"磁盘 ↔ 数据"，不碰 Qt、不打开 PDF；打开文档与恢复片段由
:class:`pdfcut.gui.mainwindow.MainWindow` 完成。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime

SCHEMA_VERSION = 1
SUPPORTED_VERSIONS = {1}
EXTENSION = ".pdfcut"


class ProjectError(RuntimeError):
    """工程文件无法读取/格式不正确。"""


@dataclass
class SourceEntry:
    path: str                 # 绝对路径（保存时写入）
    relative: str | None = None


@dataclass
class FragmentEntry:
    source: int               # sources 下标
    page: int                 # 1-based 页码
    clip: tuple[float, float, float, float]
    rotate: int = 0
    cell: tuple[int, int] | None = None
    trim: bool = False


@dataclass
class Project:
    path: str
    layout: dict
    sources: list[SourceEntry] = field(default_factory=list)
    fragments: list[FragmentEntry] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    snap: bool = True
    view: dict | None = None


def _relative_to_source(path: str, base_dir: str) -> str | None:
    try:
        rel = os.path.relpath(path, base_dir)
    except ValueError:  # Windows 跨盘符
        return None
    return rel.replace("\\", "/")


def build_project(
    path: str,
    documents,
    fragments,
    grid,
    snap: bool = True,
    view: dict | None = None,
) -> dict:
    """把当前工作区序列化成 JSON 结构（不落盘）。"""
    base_dir = os.path.dirname(os.path.abspath(path))
    index_by_uid = {doc.uid: i for i, doc in enumerate(documents)}
    sources = []
    for doc in documents:
        sources.append(
            {
                "path": os.path.abspath(doc.path),
                "relative": _relative_to_source(os.path.abspath(doc.path), base_dir),
            }
        )

    frags = []
    for fragment in fragments:
        index = index_by_uid.get(fragment.page.doc_uid)
        if index is None:
            continue
        frags.append(
            {
                "source": index,
                "page": fragment.page.page_index + 1,
                "clip": [round(v, 4) for v in fragment.clip],
                "rotate": fragment.rotate % 360,
                "cell": list(fragment.cell) if fragment.cell is not None else None,
                "trim": bool(fragment.trim),
            }
        )

    return {
        "schemaVersion": SCHEMA_VERSION,
        "app": "pdfcut",
        "appVersion": "1.6.0",
        "savedAt": datetime.now().isoformat(timespec="seconds"),
        "layout": {
            "paper": grid.paper_name,
            "rows": grid.rows,
            "cols": grid.cols,
            "margin": round(grid.margin, 4),
            "gap": round(grid.gap, 4),
        },
        "snap": bool(snap),
        "view": view,
        "sources": sources,
        "fragments": frags,
    }


def write_project(path: str, data: dict) -> None:
    out_dir = os.path.dirname(os.path.abspath(path))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError as exc:
        raise ProjectError(f"写入工程文件失败：{path}（{exc}）") from exc
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _as_int(value, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProjectError(f"{what} 必须是整数：{value!r}")
    return value


def _as_float(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProjectError(f"{what} 必须是数字：{value!r}")
    return float(value)


def read_project(path: str) -> Project:
    """解析并校验工程文件；结构性错误抛 ProjectError。"""
    if not os.path.isfile(path):
        raise ProjectError(f"工程文件不存在：{path}")
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise ProjectError(
            f"工程文件解析失败（第 {exc.lineno} 行）：{exc.msg}"
        ) from exc
    except OSError as exc:
        raise ProjectError(f"无法读取工程文件：{path}（{exc}）") from exc

    if not isinstance(data, dict):
        raise ProjectError("工程文件顶层必须是 JSON 对象")
    version = data.get("schemaVersion")
    if not isinstance(version, int) or version not in SUPPORTED_VERSIONS:
        raise ProjectError(
            f"不支持的工程版本 schemaVersion={version!r}（当前支持 "
            f"{sorted(SUPPORTED_VERSIONS)}）"
        )

    project = Project(path=os.path.abspath(path), layout=data.get("layout") or {})

    raw_sources = data.get("sources")
    if not isinstance(raw_sources, list):
        raise ProjectError("工程文件缺少 sources 数组")
    base_dir = os.path.dirname(project.path)
    for idx, item in enumerate(raw_sources):
        if not isinstance(item, dict):
            raise ProjectError(f"sources[{idx}] 必须是对象")
        abs_path = item.get("path")
        if not isinstance(abs_path, str) or not abs_path:
            raise ProjectError(f"sources[{idx}] 缺少 path")
        rel = item.get("relative")
        if not isinstance(rel, str):
            rel = None
        resolved = abs_path
        if rel:
            candidate = os.path.normpath(os.path.join(base_dir, rel))
            if os.path.isfile(candidate):
                resolved = candidate
        project.sources.append(SourceEntry(path=resolved, relative=rel))

    raw_frags = data.get("fragments")
    if raw_frags is None:
        raw_frags = []
    if not isinstance(raw_frags, list):
        raise ProjectError("fragments 必须是数组")

    for idx, item in enumerate(raw_frags):
        where = f"fragments[{idx}]"
        if not isinstance(item, dict):
            raise ProjectError(f"{where} 必须是对象")
        source = _as_int(item.get("source"), f"{where}.source")
        page = _as_int(item.get("page"), f"{where}.page")
        clip_raw = item.get("clip")
        if (
            not isinstance(clip_raw, (list, tuple))
            or len(clip_raw) != 4
        ):
            raise ProjectError(f"{where}.clip 必须是 [x0,y0,x1,y1]")
        clip = tuple(_as_float(v, f"{where}.clip") for v in clip_raw)
        rotate = _as_int(item.get("rotate", 0), f"{where}.rotate") % 360
        if rotate not in (0, 90, 180, 270):
            project.warnings.append(f"{where}.rotate={rotate} 不是 90 的倍数，已置 0")
            rotate = 0
        cell = item.get("cell")
        if cell is not None:
            if (
                not isinstance(cell, (list, tuple))
                or len(cell) != 2
                or any(isinstance(v, bool) or not isinstance(v, int) for v in cell)
            ):
                project.warnings.append(f"{where}.cell 格式不正确，已改为自动填充")
                cell = None
            else:
                cell = (int(cell[0]), int(cell[1]))
        trim = bool(item.get("trim", False))
        project.fragments.append(
            FragmentEntry(
                source=source,
                page=page,
                clip=clip,
                rotate=rotate,
                cell=cell,
                trim=trim,
            )
        )

    snap = data.get("snap", True)
    project.snap = bool(snap) if isinstance(snap, bool) else True
    view = data.get("view")
    project.view = view if isinstance(view, dict) else None

    return project
