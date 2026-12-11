# V1 方案：GUI MVP（固定网格 + 框选多区域）

> 前置：V0 CLI 已验收（`git 7abe90b`）。V1 不重写 `pdfcut` 核心，只做交互层。
> 环境实测：PySide6 6.11.1 / Qt 6.11.1 / Python 3.14.8（可正常导入，无需换 Python）。

---

## 1. 范围

### 本轮做

1. 打开多个 PDF（文件对话框 + 拖拽），左侧文件/页面缩略图树；
2. 中间页面画布：缩放（Ctrl+滚轮）、适应窗口、在当前页拖拽框选任意多个矩形；
3. 每次框选生成一个片段（源文件 + 页码 + clip 矩形）；
4. 片段列表：缩略图 + 来源页 + 尺寸（pt），支持删除、上移、下移、清空；
5. 版式：纸张 A4/A3/Letter（另含 A5/B5/Legal）、rows×cols、margin、gap，实时显示单元格尺寸与预计页数；
6. 导出：可选保存路径 → 调 `planning.paginate` + `engine.compose`/`save_document` → 显示第一页预览与统计；
7. 撤销最近一次片段增删/移动（Ctrl+Z，快照栈）；状态栏提示；窗口标题（文件名 + 片段数 + 未导出标记）；关闭前未导出提醒。

### 本轮不做（V1.1/V2）

- 片段自由拖动/缩放/旋转（V1 只按列表顺序自动排版，固定网格）；
- 跨页片段、按内容边界吸附、自动检测页眉页脚；
- 工程文件（JSON）保存/加载 —— 数据结构已兼容，后续接 `plan_to_dict`；
- 单文档关闭（只支持清空工作区，避免 doc_index 重排）；
- 注释/表单迁移（继承 V0 限制）。

## 2. 窗口布局

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ 文件  编辑  帮助                                              [打开] [导出]    │
├────────────────┬───────────────────────────────────────────┬─────────────────┤
│ 文档 / 页面     │  第 1/2 页   [适应窗口] [100%] [-][+]     │ 片段 (3)        │
│                │                                           │ ┌─────────────┐ │
│ ▾ sample.pdf   │  ┌─────────────────────────────────────┐  │ │[缩略] p1    │ │
│   □ 第1页 595×842│ │                                     │  │ │120×80 pt   │ │
│   □ 第2页      │  │        页面渲染（QGraphicsView）      │  │ ├─────────────┤ │
│ ▾ extra.pdf    │  │        蓝虚线框 = 拖动框选            │  │ │[缩略] p2    │ │
│   □ 第1页 842×595│ │        实线框 = 已有片段（带序号）    │  │ └─────────────┘ │
│                │  └─────────────────────────────────────┘  │ [↑][↓][删除][清空]│
│                │                                           ├─────────────────┤
│                │                                           │ 版式             │
│                │                                           │ 纸张 [A4   ▾]    │
│                │                                           │ 网格 [2]×[2]     │
│                │                                           │ 边距 [24] pt     │
│                │                                           │ 间距 [ 8] pt     │
│                │                                           │ 单元格 269×393   │
│                │                                           │ 预计 1 页        │
│                │                                           │ [导出 PDF]       │
├────────────────┴───────────────────────────────────────────┴─────────────────┤
│ 已打开 2 个文件 / 3 页；3 个片段；版式 A4 2x2（每页 4 格）        [就绪]        │
└──────────────────────────────────────────────────────────────────────────────┘
```

- 左：`QTreeWidget`，顶层 = 文件（显示可用页数），子项 = 页（96px 缩略图 + 尺寸）。
- 中：`PageView(QGraphicsView)`，场景坐标**就是 pt**（1 场景单位 = 1pt，左上原点），所以框选矩形无需二次换算。
- 右：`QListWidget`（缩略图 72px）+ 片段操作按钮 + 版式表单 + 导出按钮。
- 底：`QStatusBar`。

## 3. 交互流程

1. `打开` 或把 PDF 拖进窗口 → 逐个 `engine.open_source(path, "normalize")`（复用 V0 归一化），失败的文件弹提示并跳过；
2. 点击左侧某页 → 中间画布渲染该页（150 dpi 位图，仅用于显示；导出永远走矢量）；
3. 在画布上按住左键拖动 → 蓝虚线框实时跟随 → 松开且尺寸 > 4pt → `FragmentStore.add(page, clip)`；
4. 片段出现在右侧列表（缩略图由 `show_pdf_page(clip)` 渲染，与导出一致）；列表顺序 = 排版顺序；
5. 调整版式 → 实时重算 `cell_w/cell_h` 与预计页数（`planning.paginate().page_count`），非法参数（边距过大/单元格过小）在面板上红字提示并禁用导出；
6. `导出 PDF` → 保存对话框 → 组装 `Plan` → `engine.compose` → `save_document` → `document_stats` 校验页数 → 弹出预览对话框（`engine.render_preview` 渲染第 1 页）+ 统计；
7. `Ctrl+Z` 撤销最近一次片段增删/移动/清空（快照栈，最多 100 步）；
8. 关闭窗口时若「有片段且未导出」→ 询问是否退出。

## 4. 状态模型

```python
@dataclass(frozen=True)
class PageRef:            # 一个可用的源页（已归一化）
    doc_index: int        # 在 documents 列表中的下标 → FragmentSpec.doc_index
    page_index: int       # 源页号 0-based → FragmentSpec.page_index
    width: float          # 归一化显示宽（pt）
    height: float
    work_page_no: int     # SourceDoc.work 中的页号（旋转页归一化后）

@dataclass(frozen=True)
class ClipFragment:
    page: PageRef
    clip: tuple[float, float, float, float]   # 归一化显示坐标，左上原点

class DocumentItem:
    path: str
    doc_index: int
    source: engine.SourceDoc      # 复用 V0：含 work 归一化文档、work_index
    pages: list[PageRef]

class FragmentStore(QObject):
    changed = Signal()
    fragments: list[ClipFragment]
    undo_stack: list[list[ClipFragment]]   # 每次变更前压栈
    add/remove/move_up/move_down/clear/undo
    can_undo() -> bool
```

- `documents` 是 `list[DocumentItem]`，**顺序即 doc_index**；V1 不做单文件关闭，避免重排。
- 片段是值对象（不可变），移动/删除都生成新列表，撤销即恢复旧列表，简单可靠。
- `dirty` 标记：任何变更置 True，导出成功置 False，用于标题 `*` 与关闭提醒。

## 5. 坐标约定（与 V0 完全一致）

- GUI 只使用 **PyMuPDF 归一化显示坐标**：左上原点、y 向下、单位 pt、已应用源页 `/Rotate`。
- 归一化由 `engine.open_source(path, "normalize")` 完成；旋转页在 GUI 里同样以 rotation=0 的副本显示和裁剪。
- 画布场景以 pt 为单位（`pixmap_item.setScale(page_width / pixmap_width)`），框选坐标 = `mapToScene()` 结果，**不做任何换算**。
- 片段矩形与 `fitz.Rect(*clip)` 一一对应，直接写入 `FragmentSpec.clip`。
- 缩略图渲染复用同一 `clip`：`tmp.show_pdf_page(tmp.rect, source.work, work_page_no, clip=clip)`，与导出一致。

## 6. 与 V0 核心的接口

| GUI 动作 | 复用（不新写） |
| --- | --- |
| 打开文件/归一化旋转页 | `engine.open_source(path, "normalize", Reporter(quiet=True))` |
| 页面/片段缩略图 | `SourceDoc.work` 页 + `show_pdf_page(clip=...)`（与导出同路径） |
| 纸张/网格/边距 | `geometry.resolve_paper`、`geometry.Grid`、`Grid.validate()`、`cell_rect` |
| 自动填格 | `planning.paginate(specs, grid)` |
| 组装计划 | `model.FragmentSpec` / `model.Plan` |
| 导出 | `engine.compose(plan, sources)` + `engine.save_document(doc, path)` |
| 导出后校验 | `engine.document_stats(path)`（页数/尺寸/文字量） |
| 第一页预览 | `engine.render_preview(path, png, [1], dpi)` |
| 错误类型 | `geometry.ParameterError`、`engine.PdfCutError` |

导出组装代码（`pdfcut/gui/export.py`）：

```python
specs = [FragmentSpec(source=doc.path, doc_index=f.page.doc_index,
                      page_index=f.page.page_index, clip=f.clip, scale="fit")
         for f in store.fragments]
pages = paginate(specs, grid)
plan = Plan(grid=grid, pages=pages, source_paths=[d.path for d in documents])
doc = compose(plan, sources)
```

`engine.compose` 用 `spec.doc_index` 索引 `sources`，所以 `sources == [d.source for d in documents]` 顺序必须一致。

## 7. 模块划分

```
pdfcut/gui/
├─ __init__.py
├─ __main__.py       python -m pdfcut.gui
├─ app.py            run(paths)：QApplication + MainWindow 生命周期
├─ state.py          PageRef / ClipFragment / DocumentItem / FragmentStore（撤销栈）
├─ thumbs.py         fitz.Pixmap → QPixmap；页面/片段缩略图
├─ canvas.py         PageView（缩放、适应窗口、框选、片段框绘制）
├─ export.py         build_plan / export_pdf（调 V0 planning+engine）
├─ preview.py        ExportPreviewDialog（第 1 页预览 + 统计）
└─ mainwindow.py     布局、菜单/工具栏、拖拽、片段列表、版式面板、关闭提醒
```

`pdfcut/cli.py` 增加 `gui` 子命令（内部延迟导入 PySide6，保证无 GUI 环境下 CLI 仍可用）：

```
python -m pdfcut gui [文件 ...]
```

## 8. 测试策略

1. **offscreen 自动冒烟** `tests/gui_smoke.py`（`QT_QPA_PLATFORM=offscreen`）：
   - 构建 `MainWindow`；
   - 加载 `samples/sample.pdf` + `samples/extra.pdf`；
   - 用画布同一条框选路径添加 3 个片段（跨 2 个文件）；
   - 撤销一次 → 2 个 → 再补 1 个；
   - A4 2x2 导出 → 断言页数 `ceil(3/4)=1`、尺寸 595.28×841.89pt、可提取文字；
   - 保存主窗口截图 `out/gui-main.png`。
2. **V0 无回归**：`tests/smoke.py`（18 例）、`tests/verify.py`（17 项）。
3. **手工验收**：真实启动 GUI，用两个样例文件框选 3 块导出 A4 2x2。

## 9. 风险

| 风险 | 缓解 |
| --- | --- |
| Qt 与 Python 3.14 兼容性 | 已实测 PySide6 6.11.1 导入成功；若失败则报告并给替代（PySide6 6.8 / 独立进程） |
| 高位图内存（大页 150dpi） | 只渲染当前页；切页释放上一张 QPixmap |
| 画布坐标漂移 | 场景单位固定为 pt，pixmap 仅缩放显示；框选不做换算 |
| 旋转页 | 全部走 `open_source` 归一化，GUI 不单独处理 |
| 导出与预览不一致 | 缩略图与导出都用 `show_pdf_page(clip)` 同一路径 |
| offscreen 下字体/尺寸差异 | 截图仅用于交付说明，不参与像素断言 |
