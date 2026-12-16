"""批量切割：逐文件切页并按版式排版；单个文件失败不中断整批。

GUI 与 CLI 共用：只依赖 engine/planning/geometry，不依赖 Qt。
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from .engine import (
    PdfMosaicError,
    Reporter,
    SourceDoc,
    close_sources,
    compose,
    open_source,
    save_document,
)
from .geometry import Grid, grid_clips
from .model import FragmentSpec, Plan
from .planning import SourceInfo, paginate, plan_from_cut

ProgressHook = Callable[[int, int, str], None]


@dataclass
class BatchItem:
    """一个输入文件的处理结果。"""

    input_path: str
    output_path: str | None = None
    ok: bool = False
    pages: int = 0
    fragments: int = 0
    error: str = ""


@dataclass
class BatchResult:
    items: list[BatchItem] = field(default_factory=list)
    merged_path: str | None = None
    merged_pages: int = 0

    @property
    def succeeded(self) -> list[BatchItem]:
        return [item for item in self.items if item.ok]

    @property
    def failed(self) -> list[BatchItem]:
        return [item for item in self.items if not item.ok]

    def summary(self) -> str:
        return (
            f"{len(self.items)} 个文件：成功 {len(self.succeeded)}，失败 {len(self.failed)}"
        )


def _unique_path(directory: str, filename: str) -> str:
    base, ext = os.path.splitext(filename)
    path = os.path.join(directory, filename)
    index = 2
    while os.path.exists(path):
        path = os.path.join(directory, f"{base}-{index}{ext}")
        index += 1
    return path


def _unique_path_reserved(directory: str, filename: str, reserved: set[str]) -> str:
    base, ext = os.path.splitext(filename)
    path = os.path.join(directory, filename)
    index = 2
    while os.path.exists(path) or os.path.normcase(os.path.abspath(path)) in reserved:
        path = os.path.join(directory, f"{base}-{index}{ext}")
        index += 1
    reserved.add(os.path.normcase(os.path.abspath(path)))
    return path


def _stem(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0] or "output"


def _process_one(
    path: str,
    output_path: str,
    grid: Grid,
    cut_rows: int,
    cut_cols: int,
    copy_annotations: bool,
) -> BatchItem:
    """并行批量的单文件任务：只做计算与写文件，不碰 UI/共享状态。"""
    item = BatchItem(input_path=str(path))
    if not os.path.isfile(path):
        item.error = "文件不存在"
        return item
    src = None
    try:
        src = open_source(os.path.abspath(path), "normalize", Reporter(quiet=True))
        if src.usable_count == 0:
            item.error = "没有可用页面"
            return item
        plan = plan_from_cut([src.info()], grid, cut_rows, cut_cols)
        doc = compose(plan, [src], copy_annotations=copy_annotations)
        try:
            save_document(doc, output_path)
            page_count = doc.page_count
        finally:
            doc.close()
        item.ok = True
        item.pages = page_count
        item.fragments = plan.fragment_count
        item.output_path = output_path
    except Exception as exc:  # noqa: BLE001 - 单文件失败不中断
        item.error = str(exc)
    finally:
        if src is not None:
            try:
                src.close()
            except Exception:  # noqa: BLE001
                pass
    return item


def _run_separate_parallel(
    paths: list[str],
    output_dir: str,
    grid: Grid,
    cut_rows: int,
    cut_cols: int,
    copy_annotations: bool,
    jobs: int,
    progress: ProgressHook | None,
) -> BatchResult:
    """并行逐文件处理（进程池）：输出路径预先分配，结果按输入顺序汇总。

    PyMuPDF 的多数调用在持有 GIL 的路径上，线程池难以加速；进程池可真正并行。
    若进程池不可用（受限环境等）回退到线程池。
    """
    reserved: set[str] = set()
    outputs: list[str] = []
    total = len(paths)
    for index, path in enumerate(paths):
        outputs.append(
            _unique_path_reserved(output_dir, f"{_stem(str(path))}-cut.pdf", reserved)
        )
        if progress is not None:
            progress(index, total, str(path))
    try:
        with ProcessPoolExecutor(max_workers=max(1, jobs)) as pool:
            futures = [
                pool.submit(
                    _process_one,
                    str(path),
                    outputs[index],
                    grid,
                    cut_rows,
                    cut_cols,
                    copy_annotations,
                )
                for index, path in enumerate(paths)
            ]
            items: list[BatchItem] = [
                BatchItem(input_path=str(path)) for path in paths
            ]
            for index, future in enumerate(futures):
                try:
                    items[index] = future.result()
                except Exception as exc:  # noqa: BLE001
                    items[index].error = str(exc)
    except Exception:  # noqa: BLE001 - 进程池不可用时回退线程池
        for out_path in outputs:
            if os.path.exists(out_path):
                try:
                    os.remove(out_path)
                except OSError:
                    pass
        return _run_separate_threads(
            paths, output_dir, grid, cut_rows, cut_cols,
            copy_annotations, jobs, None,
        )
    return BatchResult(items=items)


def _run_separate_threads(
    paths: list[str],
    output_dir: str,
    grid: Grid,
    cut_rows: int,
    cut_cols: int,
    copy_annotations: bool,
    jobs: int,
    progress: ProgressHook | None,
) -> BatchResult:
    """线程池回退实现（结构同进程池：预分配输出、按输入顺序汇总）。"""
    result = BatchResult()
    reserved: set[str] = set()
    outputs: list[str] = []
    total = len(paths)
    for index, path in enumerate(paths):
        outputs.append(
            _unique_path_reserved(output_dir, f"{_stem(str(path))}-cut.pdf", reserved)
        )
        if progress is not None:
            progress(index, total, str(path))
    items: list[BatchItem] = [
        BatchItem(input_path=str(path)) for path in paths
    ]
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futures = [
            pool.submit(
                _process_one,
                str(path),
                outputs[index],
                grid,
                cut_rows,
                cut_cols,
                copy_annotations,
            )
            for index, path in enumerate(paths)
        ]
        for index, future in enumerate(futures):
            try:
                items[index] = future.result()
            except Exception as exc:  # noqa: BLE001
                items[index].error = str(exc)
    result.items = items
    return result


def run_batch(
    paths: list[str],
    output_dir: str,
    grid: Grid,
    cut_rows: int,
    cut_cols: int,
    merge: bool = False,
    progress: ProgressHook | None = None,
    stop_on_error: bool = False,
    copy_annotations: bool = True,
    jobs: int = 1,
) -> BatchResult:
    """批量切割。

    - 每个可读文件输出 ``<原名>-cut.pdf``（merge 时改为 ``merged-cut.pdf``）；
    - 文件不存在 / 加密 / 损坏 → 记入失败列表并继续（``stop_on_error=True`` 时中止）；
    - ``progress(index, total, path)`` 在每个文件开始时回调（index 从 0 开始）；
    - ``jobs > 1`` 且非 merge、非 stop_on_error 时并行处理各文件（每个文件独立打开/写出，
      结果按输入顺序排列；输出文件名预先分配避免互相覆盖）。GUI 批量默认 ``jobs=1``。
    """
    os.makedirs(output_dir, exist_ok=True)
    if not merge and not stop_on_error and jobs > 1 and len(paths) > 1:
        return _run_separate_parallel(
            [str(p) for p in paths],
            output_dir,
            grid,
            cut_rows,
            cut_cols,
            copy_annotations,
            jobs,
            progress,
        )
    result = BatchResult()
    sources: list[SourceDoc] = []
    source_index: dict[int, int] = {}
    infos: list[SourceInfo] = []
    total = len(paths)

    for input_index, path in enumerate(paths):
        item = BatchItem(input_path=str(path))
        result.items.append(item)
        if progress is not None:
            progress(input_index, total, str(path))
        if not os.path.isfile(path):
            item.error = "文件不存在"
        else:
            reporter = Reporter(quiet=True)
            try:
                src = open_source(os.path.abspath(path), "normalize", reporter)
            except PdfMosaicError as exc:
                item.error = str(exc)
            else:
                if src.usable_count == 0:
                    item.error = "没有可用页面"
                    src.close()
                else:
                    sources.append(src)
                    infos.append(src.info())
                    source_index[input_index] = len(sources) - 1
        if item.error and stop_on_error:
            for rest in paths[input_index + 1 :]:
                result.items.append(
                    BatchItem(input_path=str(rest), error="已中止（前一个文件失败）")
                )
            break

    try:
        if merge:
            _run_merge(
                result, sources, infos, source_index, output_dir, grid, cut_rows,
                cut_cols, copy_annotations,
            )
        else:
            _run_separate(
                result, sources, source_index, output_dir, grid, cut_rows, cut_cols,
                copy_annotations,
            )
    finally:
        close_sources(sources)
    return result


def _run_separate(
    result, sources, source_index, output_dir, grid, cut_rows, cut_cols, copy_annotations=True
):
    for input_index, item in enumerate(result.items):
        if item.error:
            continue
        s_index = source_index.get(input_index)
        if s_index is None:
            continue
        src = sources[s_index]
        try:
            plan = plan_from_cut([src.info()], grid, cut_rows, cut_cols)
            output = _unique_path(output_dir, f"{_stem(item.input_path)}-cut.pdf")
            doc = compose(plan, [src], copy_annotations=copy_annotations)
            try:
                save_document(doc, output)
                page_count = doc.page_count
            finally:
                doc.close()
            item.ok = True
            item.pages = page_count
            item.fragments = plan.fragment_count
            item.output_path = output
        except Exception as exc:  # noqa: BLE001 - 单文件失败不中断
            item.error = str(exc)


def _run_merge(
    result, sources, infos, source_index, output_dir, grid, cut_rows, cut_cols,
    copy_annotations=True,
):
    specs: list[FragmentSpec] = []
    per_file_fragments: dict[int, int] = {}
    for input_index, item in enumerate(result.items):
        if item.error:
            continue
        s_index = source_index.get(input_index)
        if s_index is None:
            continue
        src = sources[s_index]
        info = infos[s_index]
        count = 0
        for pno, (width, height) in enumerate(info.display_sizes):
            if pno in info.unusable:
                continue
            for clip in grid_clips(width, height, cut_rows, cut_cols):
                specs.append(
                    FragmentSpec(
                        source=src.path,
                        doc_index=s_index,
                        page_index=pno,
                        clip=clip,
                        scale="fit",
                    )
                )
                count += 1
        per_file_fragments[input_index] = count
        item.pages = info.page_count - len(info.unusable)

    if not specs:
        return

    try:
        pages = paginate(specs, grid)
        plan = Plan(grid=grid, pages=pages, source_paths=[s.path for s in sources])
        output = _unique_path(output_dir, "merged-cut.pdf")
        doc = compose(plan, sources, copy_annotations=copy_annotations)
        try:
            save_document(doc, output)
            page_count = doc.page_count
        finally:
            doc.close()
    except Exception as exc:  # noqa: BLE001
        for input_index, item in enumerate(result.items):
            if input_index in source_index:
                item.error = f"合并导出失败：{exc}"
        return

    result.merged_path = output
    result.merged_pages = page_count
    for input_index, item in enumerate(result.items):
        if input_index not in source_index:
            continue
        item.ok = True
        item.output_path = output
        item.fragments = per_file_fragments.get(input_index, 0)


__all__ = ["BatchItem", "BatchResult", "run_batch"]
