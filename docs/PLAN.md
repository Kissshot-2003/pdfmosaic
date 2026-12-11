# PDF 块级切割重组工具 · 项目方案（PLAN）

> 版本：V0 原型
> 技术栈：Python 3.14 + PyMuPDF 1.28（MuPDF 1.29）

---

## 1. 定位与目标

把任意 PDF 的一页「切成若干矩形块」，再把这些块按网格重新排布到新的纸张页面上，输出新的 PDF。

核心约束：**不栅格化**。所有片段通过 `Page.show_pdf_page()` 以内容流/XObject 的方式复制，文字仍是文字（可搜索、可复制），线条仍是矢量路径，嵌入图片仍是原始图片对象。

典型用途：

- 把一份大页面（工程图纸、超宽表格、海报）等分切成 A4 小页打印；
- 把多份文档的局部拼到同一张纸上（省纸打印、讲义拼版）；
- 只用页面的一块区域作为素材，重新组版成新的文档。

## 2. 非目标（V0 明确不做）

| 不做 | 说明 |
| --- | --- |
| 图形界面 | V0 只有 CLI，GUI 见 §10 |
| 注释 / 表单 / 书签迁移 | `show_pdf_page` 只复制页面内容流，不复制 annotations / AcroForm / links / outline，见 §7 |
| 跨页裁切 | 一个片段的裁剪矩形必须落在单个源页内；跨页拼合需要更复杂的分片模型，V0 不做 |
| 自动内容感知（避开页眉页脚、识别分栏） | V0 只按几何均分或 JSON 指定矩形 |
| 内容重排（文字重排、refry） | 这是「重排版」，不是「块重排」 |
| 加密/签名 PDF 处理 | 需要密码的文档直接报错退出 |

## 3. 数据模型

### 3.1 概念

```
源文档 SourceDoc ──┬── 页 Page (0-based index)
                   └── 归一化副本 NormalizedDoc（rotation=0，尺寸 = 显示尺寸）

片段 FragmentSpec
  ├── source       : 源文件路径
  ├── doc_index    : 在其所属源文档集合中的序号
  ├── page_index   : 源页码（0-based）
  ├── clip         : 源页裁剪矩形（归一化显示坐标系，pt，左上原点）
  ├── cell         : 目标页单元格 (row, col)，None 表示自动填充
  ├── rotate       : 0 / 90 / 180 / 270（顺时针）
  ├── scale        : "fit"（等比缩放，居中）| "stretch"（拉伸填满）
  └── new_page     : 是否强制从新输出页开始

布局 Plan
  ├── paper        : 纸张名 + (width, height) pt
  ├── margin       : 页边距 pt（四边相同）
  ├── gap          : 单元格间距 pt
  ├── rows, cols   : 每页网格
  └── pages        : [[Fragment, ...], ...]  已分配 page/row/col
```

### 3.2 片段的目标矩形

目标矩形不存绝对坐标，只存 `(row, col)`，由布局参数现算，这样改动 margin/gap/paper 不需要重新规划：

```
usable_w = paper_w - 2*margin
cell_w   = (usable_w - (cols-1)*gap) / cols
cell_h   = (usable_h - (rows-1)*gap) / rows
target   = Rect(margin + col*(cell_w+gap),
                margin + row*(cell_h+gap),
                margin + col*(cell_w+gap) + cell_w,
                margin + row*(cell_h+gap) + cell_h)
```

## 4. 坐标系统

这是本项目最容易出错的地方，必须写清楚。

### 4.1 PDF 用户空间（native）

- 原点在页面**左下角**，y 轴**向上**，单位 1/72 英寸（pt）。
- `MediaBox` / `CropBox` 是设备空间矩形；`/Rotate` 是 0/90/180/270 的显示旋转（顺时针），**不改变内容坐标**。

### 4.2 PyMuPDF 坐标

- `page.rect` 原点在**左上角**，y 轴**向下**，并且**已经应用了 `/Rotate`**（即返回的是「用户看到的尺寸」）。
- `page.mediabox` / `page.cropbox` 保持未旋转的设备坐标。
- 文字坐标、`get_text("dict")` 的 bbox、`SearchFor` 结果都在 `page.rect` 这套显示坐标里。

换算（未旋转页，高度 H）：

```
y_pymupdf = H - y_pdf
y_pdf     = H - y_pymupdf
```

旋转页**不能**简单做一次翻转，因为旋转把宽高对调了。

### 4.3 归一化（本项目采用的做法）

对每个源文档建一个临时 `NormalizedDoc`：

```python
norm_page = norm.new_page(width=src_page.rect.width, height=src_page.rect.height)
norm_page.show_pdf_page(norm_page.rect, src_doc, pno)   # 显示效果整页复制
```

结果：归一化页 `rotation == 0`，尺寸等于显示尺寸，内容和用户看到的完全一致（矢量复制，不栅格化）。

之后所有裁剪、切片、JSON 坐标都基于**归一化显示坐标**（左上原点、y 向下），与 `page.get_text()` 的坐标完全一致 —— 用户可以在 JSON 里直接用从任何 PDF 工具读到的 bbox 值。

对外展示/导出到其他工具时，可用 `display_to_pdf_rect(rect, page_height)` 换算回 PDF 原生坐标。

### 4.4 `show_pdf_page(clip=...)` 的语义

`clip` 是**源页显示矩形**（`page.rect` 空间）的子矩形。PyMuPDF 内部会按 `/Rotate` 处理，但对 `rotation != 0` 的页直接给 clip 极易产生偏移。因此本项目**先归一化、再 clip**，保证 clip 永远是未旋转页的显示坐标，语义单一、可验证（见 `docs/VERIFY.md` 中「旋转页」用例）。

## 5. 切割算法

`--cut ROWSxCOLS`：把每个源页按「行优先」均分成 `ROWS × COLS` 个矩形。

- 边界用浮点均分，不做取整，避免累积误差；
- 最后一列/最后一行的右/下边**吸附到页边**（`x1 = page.width`），避免因浮点误差留下 0.001pt 白边；
- 顺序：`行 0 列 0 → 行 0 列 1 → ... → 行 1 列 0 ...`（row-major）。

片段在输出里的填充顺序：**文件顺序 → 页顺序 → 切割行优先**，逐页填满 `rows × cols` 个格子；最后一页不足则留空（不补白页）。

## 6. 布局与分页

- 纸张：`A4 / A3 / A5 / B5 / Letter / Legal`，或直接写 `WIDTHxHEIGHT`（pt）。
- `--margin`、`--gap` 支持单位后缀 `pt`（默认）/`mm`/`cm`/`in`。
- 校验：`2*margin < 短边`、`cell_w > 1`、`cell_h > 1`，否则给出可读错误和实际算出的数值。
- 每页格数 `cells = rows * cols`；输出页数 = `ceil(片段数 / cells)`。
- `scale=fit` → `keep_proportion=True`（等比缩放并在单元格内居中）；`scale=stretch` → `keep_proportion=False`（按单元格拉伸，会变形）。
- `rotate` 直接传给 `show_pdf_page(rotate=...)`，与 `keep_proportion` 可组合。

## 7. 旋转页、表单与注释

### 旋转页

| rotation | 处理 |
| --- | --- |
| 0 | 直接使用 |
| 90 / 180 / 270 | 归一化为 rotation=0 的副本后使用（默认，透明处理） |

另外提供两种策略开关：

- `--skip-rotated`：跳过旋转页并打印提示，便于先确认文档；
- `--no-normalize-rotation`：不做归一化，按原始坐标处理（保留给排查问题用；会给警告，结果可能错位）。

归一化失败（页尺寸为 0、加密页等）时，**该页整体跳过并明确打印页码与原因**，不会静默产出错位结果；如果所有页都失败，命令以非 0 退出。

### 表单 / 注释 / 链接 / 书签

`show_pdf_page` 只复制**页面内容流**（文字、路径、图片、Form XObject），**不复制**：

- `Annots`（高亮、批注、图章、表单控件 Widget）
- AcroForm 字段值与外观（合并到内容流的静态外观可能丢失）
- 链接注释、大纲/书签、页面标签、OCG 图层状态

V0 的处理方式：检测到源页含 `Annots` 时打印警告（`--quiet` 可关闭），并在输出时保持原样、不做补救。填好的表单域在输出 PDF 中会消失 —— 这是已知限制。

## 8. JSON 布局文件（可选）

```json
{
  "paper": "A4",
  "margin": "10mm",
  "gap": "4mm",
  "rows": 2,
  "columns": 2,
  "sources": ["samples/sample.pdf"],
  "fragments": [
    {
      "source": "samples/sample.pdf",
      "page": 1,
      "clip": [0, 0, 297.64, 420.94],
      "cell": [0, 0],
      "rotate": 0,
      "scale": "fit"
    },
    {
      "source": 0,
      "page": 2,
      "clip": [297.64, 420.94, 595.28, 841.89],
      "cell": [0, 1],
      "scale": "stretch"
    }
  ]
}
```

字段说明：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `source` | 是 | 路径字符串，或命令行输入文件的下标（0-based） |
| `page` | 是 | **1-based** 显示页码（与阅读器一致） |
| `clip` | 是 | `[x0, y0, x1, y1]`，pt，归一化显示坐标（左上原点） |
| `cell` | 否 | `[row, col]`，0-based；省略则按行优先自动填下一个空格 |
| `rotate` | 否 | 0/90/180/270，默认 0 |
| `scale` | 否 | `fit`（默认）/ `stretch` |
| `new_page` | 否 | `true` 时该片段从新输出页开始 |

顶层可选项：`paper`、`margin`、`gap`、`rows`、`columns`、`sources`。命令行显式给出的 `--paper/--margin/--gap/--layout` 优先于 JSON。`sources` 用于在不写重复路径时简化 `fragments`（`source` 写下标）。

如果用 `--json` 且未提供 `fragments`，但提供了 `cut: "2x2"` + `sources`，会按均分规则自动生成片段（等价于 CLI 的 `--cut`，但坐标来自 JSON 里的文档列表）。

## 9. 错误处理

- 参数错误：`argparse` 报错 + 中文提示 + 正确示例，退出码 2。
- 处理错误（文件不存在、损坏、加密、clip 越界、单元格冲突）：捕获后给出**带上下文的单行错误**（文件:页:原因），退出码 1。
- 每个片段在写入前都会校验 `clip` 是否落在源页内（容差 0.01pt），越界时把 clip 夹到页边并打印警告，而不是让 PyMuPDF 抛底层异常。
- `--dry-run` 只打印规划结果（页数、每页片段数、clip），不写文件，便于脚本化测试。

## 10. V1 GUI 路线（PySide6 + QGraphicsView）

目标：所见即所得的拖拽拼版，复用 V0 的 `planning` / `engine`（GUI 只负责产生 `Plan`）。

最小功能集：

1. **源区**：一个 `QGraphicsView` + `QGraphicsScene`，按页渲染源页缩略图（`page.get_pixmap(dpi=72)`），支持缩放/平移；
2. **切块**：在源页上拖出矩形 → 生成片段（`QRubberBand` 风格），选中可移动/缩放/删除，支持「一键 N×M 均分」；
3. **预览区**：另一个 `QGraphicsView` 显示目标纸张 + 网格 + 已放置片段（缩略图），支持拖入、交换、删除、旋转（R 键）；
4. **参数面板**：纸张、边距、间距、行列数、fit/stretch；
5. **导出**：调用 `engine.compose(plan)`，与 CLI 完全同一条代码路径（保证 GUI/CLI 结果一致）；
6. **工程文件**：保存/加载 JSON（就是 V0 的布局格式），保证可回溯、可脚本化。

关键实现点：缩略图与真实坐标的换算必须走同一套 `display coords`；片段缩略图用 `clip` + `show_pdf_page` 直接画到临时页再取 pixmap，确保预览和导出视觉一致。

## 11. V2 路线

- 模版库（名片、讲义 2-up/4-up、书本装订排序 / booklet imposition）；
- 多文档混合 + 每片段独立的缩放/旋转/边距；
- 跨页片段（把跨页表格切成前后两片，自动按 page 拆分 clip）；
- 保留注释/链接（用 `copy_annot` 手工映射坐标，或 `show_pdf_page` + `insert_link`）；
- 自动内容分析：检测页眉页脚/分栏线，推荐切割线（基于 `get_drawings()` / 文字 bbox 聚类）；
- 批量作业 + 报告（JSON/CSV 输出每个片段的来源与落位）；
- 打印集成（直接调用系统打印，纸张/双面/缩放适配）。

## 12. 风险清单

| # | 风险 | 影响 | 缓解 |
| --- | --- | --- | --- |
| 1 | `show_pdf_page` 的 clip 在旋转页上语义不直观 | 切块错位 | 一律先归一化（rotation=0）再 clip；`--no-normalize-rotation` 仅用于排查 |
| 2 | 注释/表单/链接/书签不随内容复制 | 输出缺批注、表单失效 | 检测并警告；V2 手工迁移 |
| 3 | 大文档归一化导致内存翻倍 | 处理超大 PDF 时内存吃紧 | 按文档流式处理、用完即 `close()`；V1 可按页惰性归一化 |
| 4 | 文字被切在字形中间（clip 穿过文字） | 视觉残缺、无法复制 | 均分切割是几何切割，属预期；V1 提供「按内容边界吸附」 |
| 5 | 字体子集化/嵌入异常 | 输出文字提取异常 | 走内容流复制而非重新写文字，字体随 XObject 保留；测试覆盖中文 |
| 6 | 单元格过小 / margin+gap 超出纸张 | 参数无解 | 规划阶段校验并报出实际数值 |
| 7 | 输出页数与预期不符 | 脚本批处理出错 | 打印规划摘要（片段数/格数/页数），提供 `--dry-run` |
| 8 | 中文 CJK 字体在不同阅读器渲染差异 | 预览与打印不一致 | 输出保留原字体嵌入；建议用 A4 实机打印抽检 |
