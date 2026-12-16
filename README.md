# PDFMosaic

**PDF 块级切割重组工具**：把页面切成若干矩形块，再按网格重新排到新的纸张上。
全程**矢量复制、不栅格化**：文字仍可提取/搜索，线条仍是矢量路径，图片保持原始对象。

![PDFMosaic 主界面](docs/gui-main.png)

**下载**：从本仓库的 **Releases** 页面下载 `PDFMosaic.exe`（Windows x64 单文件，无需安装）。
发布包同时提供 [`LICENSE`](LICENSE) 与 [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md)；
也可从源码运行（见下方快速开始）。

- **框选 + 网格排版**：任意矩形切割，2x2 / 3x3 等模板，实时预览与导出；
- **矢量保真**：输出文字可搜索、线条仍是矢量、图片保留原始对象；
- **工程与批量**：`.pdfmosaic` 工程、批量切割/合并、页内偏移/缩放、撤销/重做。

## 快速开始（源码）

```powershell
python -m pip install -r requirements.txt
python -m pdfmosaic gui      # 图形界面
python -m pdfmosaic cut samples\sample.pdf --cut 2x2 --layout 2x2 -o out.pdf
```

- 平台：Windows 10/11 x64（Linux/macOS 源码同样可用）
- Python：3.14（实测 3.14.8；最低 3.10）
- 许可：**AGPL-3.0-or-later**（见 [§14](#14-许可与合规)）；已知限制见 [§11](#11-已知限制)

## 目录

- [1. 解决什么问题](#1-解决什么问题)
- [2. 环境与安装](#2-环境与安装)
- [3. 快速开始](#3-快速开始)
- [4. 图形界面](#4-图形界面)
- [5. 命令行参考](#5-命令行参考)
- [6. JSON 布局文件](#6-json-布局文件)
- [7. 内置模板](#7-内置模板)
- [8. 坐标约定](#8-坐标约定重要)
- [9. 目录结构](#9-目录结构)
- [10. 验证](#10-验证)
- [11. 已知限制](#11-已知限制)
- [12. 下一步](#12-下一步)
- [13. 打包为 Windows 程序](#13-打包为-windows-程序pdfmosaicexe)
- [14. 许可与合规](#14-许可与合规)

另见：[用户指南](docs/USER-GUIDE.md) · [迁移说明](docs/MIGRATION.md) · [变更记录](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md) · [安全策略](SECURITY.md)

```
输入：A 页 + B 页           框选/切割               按 2x2 网格重排到 A4
┌─────────────┐          ┌─────┬─────┐            ┌─────┬─────┐
│   a │   b   │          │ a11 │ a12 │            │ a11 │ a12 │
│─────┼─────  │   ───►   │─────┼─────│    ───►    │─────┼─────│
│   c │   d   │          │ a21 │ a22 │            │ a21 │ a22 │
└─────────────┘          └─────┴─────┘            └─────┴─────┘
                                                   b11  b12 ...（下一页）
```

---

## 1. 解决什么问题

| 场景 | 做法 |
| --- | --- |
| A3/超宽图纸只有 A4 打印机 | 把大页按 `2x2` 切开，排到多张 A4 上 |
| 一份 PDF 每页内容太少，浪费纸 | `--layout 2x2` 把 4 页拼到 1 张纸上 |
| 只要页面某一块区域做素材 | 用 JSON 指定任意 `clip` 矩形，重排成新文档 |
| 批量拼版后还要能搜文字 | 输出保持矢量/字体嵌入，而不是截图 |

V0 CLI 只做「几何块切割 + 网格重排」，不做内容理解、不做重排版；V1 GUI 在此之上提供框选交互。

## 2. 环境与安装

- Windows 10/11（代码不依赖 Windows，Linux/macOS 同样可用）
- Python 3.10+（实测 3.14.8）
- PyMuPDF ≥ 1.28（实测 1.28.0 / MuPDF 1.29）
- PySide6 ≥ 6.6（仅 GUI 需要，实测 6.11.1 / Qt 6.11.1）

```powershell
python -m pip install -r requirements.txt
# 或分别安装
python -m pip install "PyMuPDF>=1.28.0"
python -m pip install "PySide6>=6.6"     # 只用 CLI 时不需要
```

本项目不需要安装成包：在项目根目录直接 `python -m pdfmosaic ...` 或 `python pdfmosaic.py ...`。
`python -m pdfmosaic gui` 会延迟导入 PySide6，未安装时 CLI 其它子命令照常可用。

> `dist\PDFMosaic.exe` 是 GUI 子系统程序：`cmd /c` 下可直接看到输出、重定向到文件；
> PowerShell 直调 `--version`/错误命令也能显示，但 PowerShell 的 `> 文件` 重定向对 GUI 程序不可靠，
> 脚本请用 `cmd /c` 或 `Start-Process -Wait -RedirectStandardOutput`。

## 3. 快速开始

```powershell
# 0) 生成测试 PDF（中文文字 + 矩形/线条 + 图片，2 页；另有横向页和旋转页样例）
python tests/make_sample.py

# 1) 每页切成 2x2，再按 2x2 排到 A4（8 个片段 → 2 页）
python -m pdfmosaic cut samples\sample.pdf --cut 2x2 --layout 2x2 --paper A4 `
    --margin 24 --gap 8 -o out\sample-2x2-A4.pdf `
    --dump-plan out\sample-2x2-A4.plan.json --preview out\preview-2x2-A4-p1.png

# 2) 自检输出（页数/尺寸/文字保真/边界/未栅格化）
python tests\verify.py --output out\sample-2x2-A4.pdf --plan out\sample-2x2-A4.plan.json

# 3) 把第 1 页渲染成 PNG 看效果
python -m pdfmosaic preview out\sample-2x2-A4.pdf -o out\preview.png --dpi 110

# 4) 查看 PDF 概况
python -m pdfmosaic info out\sample-2x2-A4.pdf
```

实际输出（本机实测）：

```
输入：1 个文件，共 2 页
布局：A4 595.28x841.89pt, margin 24pt, gap 8pt, grid 2x2, cell 269.64x392.94pt
规划：切割 2x2，8 个片段 / 每页 4 格 → 2 页
输出：D:\通用项目\pdfmosaic\out\sample-2x2-A4.pdf（11767 字节，2 页）
  第1页 595.28x841.89pt 文字 167 字符 / 图片 1 / 矢量 36
  第2页 595.28x841.89pt 文字 167 字符 / 图片 1 / 矢量 36
合计：8 个片段 → 2 页（每页 4 格，期望 2 页）
预览图：D:\通用项目\pdfmosaic\out\preview-2x2-A4-p1.png
```

完整验证数据见 [`docs/VERIFY.md`](docs/VERIFY.md)。

## 4. 图形界面

```powershell
python -m pdfmosaic gui                          # 空白启动
python -m pdfmosaic gui samples\sample.pdf samples\extra.pdf   # 直接加载
```

![V1.9 主窗口](docs/gui-main.png)

### 界面分区

| 区域 | 内容 |
| --- | --- |
| 左 | 文档 / 页面树：每个文件下列出可用页（96px 缩略图 + 尺寸），点击切页；拖动可排序；右键可移除整份文档 |
| 中 | 页面画布：框选、选中片段（8 手柄）、拖动/缩放、滚轮缩放、空格平移 |
| 右 | **Tab「片段」**：片段列表、上移/下移/删除/清空、旋转与目标格、x0/y0/x1/y1、裁剪留白、**dx/dy/×scale**；**Tab「页面」**：输出页缩略图与页面操作；下方为版式（含模板）、预览与导出 |

![页面板](docs/gui-pages.png)

### 操作流程

1. `打开 PDF…`（Ctrl+O）或把 PDF **拖进窗口**；多个文件按打开顺序拼接；
2. 点左侧某页 → 中间显示该页；拖动左侧页项可调整源页顺序（片段仍绑定原页码，可 Ctrl+Z）；
3. 在页面上**按住左键拖出矩形** → 松开即生成一个片段，自动追加到最后一页的第一个空格；
4. 点击片段选中（蓝框 + 8 个手柄）：拖内部移动、拖边/角缩放；方向键 1pt、Shift+方向键 10pt 微调；
5. 右侧 `x0/y0/x1/y1` 可直接输入数值（回车生效），非法值会被拒绝并提示；
6. `吸附`（默认开，Ctrl+Shift+A）吸附到页面四边、中心线、其它片段的边与中心线；
7. 选中片段后可 `旋转 90°`（R）、取消「自动填格」指定页内行/列（冲突时交换）、右键`移动到页…`；
8. 旋转片段可勾选「旋转后裁剪留白」（内容包围盒 + 2pt），`应用到全部` 批量设置；
9. **页内微调**：属性区 `dx / dy` 调整相对单元格中心的偏移（pt），`×scale` 调整缩放（0.2–3.0）；`重置位置/缩放` 归零；
10. **页面 Tab**：复制页 / 插入空白页 / 删除页 / 上移 / 下移；拖动缩略图排序（蓝色插入线）；右键同功能；
11. **模板**：版式面板顶部下拉选择模板立即应用；`另存为模板…` 保存当前版式；
12. **批量**：`文件 → 批量处理…`（Ctrl+B）选多个 PDF、输出目录、模板，可合并为一个文件；
13. 选纸张、网格行列、边距、间距 —— 面板实时显示单元格尺寸、预计页数与页面数；版式改动同样进入撤销栈，
    `Ctrl+Z` 会连同片段一起回到改动前的版式（连续调整合并为一步），`Ctrl+Shift+Z` 重做；
14. `预览拼版`（Ctrl+P）→ **可编辑预览**（拖动/缩放/重置），确认后导出；`导出 PDF`（Ctrl+E）→ 第 1 页预览与统计；
15. `保存工程`（Ctrl+S）/`打开工程`（Ctrl+Shift+O）→ `.pdfmosaic`；缺文件时可逐个重新定位。

### 快捷键

| 按键 | 功能 |
| --- | --- |
| `Ctrl+O` | 打开 PDF |
| `Ctrl+B` | 批量处理 |
| `Ctrl+Shift+O` | 打开工程（`.pdfmosaic`） |
| `Ctrl+S` / `Ctrl+Shift+S` | 保存工程 / 工程另存为 |
| `Ctrl+E` | 导出 PDF |
| `Ctrl+P` | 预览拼版（可编辑） |
| `Ctrl+Z` | 撤销（片段增删/移动/缩放/旋转/目标格/裁剪/偏移缩放/页面操作/源页排序/版式） |
| `Ctrl+Shift+Z` / `Ctrl+Y` | 重做 |
| `R` | 旋转选中片段 90° |
| `Delete` / `Backspace` | 删除选中片段 |
| `方向键` / `Shift+方向键` | 移动片段 1pt / 10pt（预览中调整偏移） |
| `空格 + 拖拽` | 平移画布 |
| `滚轮` / `Ctrl+滚轮` | 以鼠标为中心缩放 |
| `Ctrl+Shift+A` | 切换吸附 |
| 拖动（画布） | 框选片段（小于 4pt 的拖动会被忽略） |
| 拖动（左侧页 / 页面板） | 源页排序 / 输出页排序 |
| 双击（预览片段） | 重置 offset=0、scale=1 |

### 模板

![批量处理](docs/gui-batch.png)

内置模板（`templates/`）：

| 名称 | 纸张 | 网格（行×列） | 切割默认 |
| --- | --- | --- | --- |
| `a4-2x2` | A4 | 2×2 | 2x2 |
| `a4-3x3` | A4 | 3×3 | 3x3 |
| `a4-2x1` | A4 | 2×1 | 2x1 |
| `a3-4x4` | A3 | 4×4 | 4x4 |
| `a4-10up` | A4 | 5×2（10 格） | 2x5 |

模板是 JSON：

```json
{
  "schemaVersion": 1, "name": "a4-2x2", "paper": "A4",
  "rows": 2, "cols": 2, "margin": 24, "gap": 8,
  "trim": false, "snap": true, "cut": "2x2"
}
```

- `cut` 可选，缺省 = `rows × cols`；
- `trim` / `snap` 作为 GUI 的默认值（`trim` 只影响新建片段）；
- 用户模板保存在 `%APPDATA%\pdfmosaic\templates`；同名时用户模板覆盖内置。

### 批量处理

- 逐文件按「模板/参数」把每页切成 N×M 并排到新页，输出 `<原名>-cut.pdf`；同名文件自动加 `-2`；
- 选项：合并为一个 PDF（`merged-cut.pdf`）、遇到加密/损坏时停止（默认跳过并继续）、完成后打开输出目录；
- 单个文件失败不中断；汇总列出成功/失败与原因；
- 批量在 UI 线程同步执行，文件很多时窗口会短暂无响应。

### 输出页规则

- 输出页是显式列表：每页持有 `(行, 列) → 片段`，导出的页序、空白页、格位与页面板完全一致；
- 新框选片段追加到**最后一页的第一个空格**；没有页面或已满时自动新建一页；
- 复制页：深拷贝该页所有片段（源文件、页码、clip、旋转、格位、裁剪），片段彼此独立；
- 插入空白页：导出一张真正的空白纸张页（无任何内容）；
- 删除页：连同其片段一起删除，可 Ctrl+Z 撤销；
- 页面排序：上移/下移、拖动缩略图；撤销覆盖复制/空白/删除/排序；
- 片段换页（右键「移动到页…」）：目标格为空则移入，**被占用则与占位片段交换**；
- 改小网格时，越界片段自动移到该页空格或新页，并提示。

### 源页排序

左侧文档树中拖动页项可改变缩略图与遍历顺序。**片段仍绑定原页码**（PageRef 不变），
因此排序不会移动任何内容，只影响显示顺序与后续浏览。

### 吸附规则

- 参考线：页面四边（0 / W / H）、页面中心线（W/2、H/2）、其它片段的左右/上下边与中心线；
- 阈值：屏幕 **4px** 按当前缩放换算成 pt（例如 fit 时约 4.4pt），缩放后手感一致；
- 吸附只影响被拖动的边/角或整体位移，不改变片段尺寸（缩放时例外）；
- 开关状态保存在工程 `snap` 字段。

### 旋转后裁剪留白

- 内容 = 文字 span + 图形 rect + 图片 bbox 的并集（面积 ≥95% 的整页图形视为背景忽略）；
- 合并后向内夹回原 clip，四周留 2pt 余量；内容为空或计算失败 → 回退整块旋转，不报错；
- 裁剪结果只用于缩略图/预览/导出（`effective_clip`），画布上仍显示原始框选矩形。

### 拼版预览（可编辑）

![可编辑拼版预览](docs/gui-preview-edit.png)

按当前页面列表显示每页的拼版效果（片段缩略图按目标矩形摆放），编辑直接写回工程：

- 拖动片段移动 offset；方向键 1pt、Shift+方向键 10pt；
- 选中片段显示 4 角手柄，拖动等比缩放 scale（以片段中心为基准）；
- 双击片段重置 `offset=0、scale=1`；
- 吸附：页面四边、页面中心线、其它片段边/中心（屏幕 4px 换算）；
- 顶部显示选中片段的 `rect / offset / scale`；翻页保留编辑；
- 编辑进入统一撤销栈（`Ctrl+Z`）；`还原到打开预览时` 恢复打开时快照；
- 编辑立即写回工程（`dirty=True`），关闭对话框不询问；导出仍走「导出 PDF…」按钮；
- **内容实时跟随**：片段内容作为 `QGraphicsPixmapItem` 子项随选框等比缩放居中（拖动用 180px 缓存图，
  松手换 380px 高清图），不会出现“框动内容不动”。

### 页内微调规则

- 目标矩形 = 单元格矩形先平移 `(dx, dy)`（相对单元格中心），再以中心为基准按 `scale` 缩放；
- `cell` 语义不变（仍表示在网格中的位置）；`offset/scale` 只是额外变换，向后兼容；
- 片段可移出纸张：导出时按纸张裁剪（只放可见部分，源 clip 按比例裁剪），
  状态栏显示「超出页面 N 个（导出时裁切）」，预览顶部也会提示；
- 偏移/缩放的编辑进入撤销栈；属性区「重置位置/缩放」归零。

### 实现要点

- 画布场景坐标**就是 pt**（左上原点），框选与拖动结果直接作为 `clip`，不做二次换算；
- 手柄尺寸按 `7pt / 视图缩放` 计算，屏幕上恒定约 14px，缩放后命中仍精确；
- 源页旋转统一走 `engine.open_source(path, "normalize")`，GUI 与 CLI 使用同一份归一化逻辑；
- 页面位图统一走 `gui/thumbs.py::safe_render_page`：32 MP / 单边 16000 px 预算内自动降 DPI，
  渲染异常按 `96/72/48/24/12` 梯度降级，仍失败返回灰底「页面过大」占位图；异常不会进入 Qt 事件循环（H2）；
- 导出把页面列表翻译成 `Plan.pages`：每页片段按格位构造 `Fragment`，空页保留为 `[]`，
  由 `engine.compose` 生成空白纸张页；`save_document` 与 CLI 完全同一条代码路径；
- 片段的 `rotate` 与缩略图/导出共用 `show_pdf_page(rotate=...)`；
- 目标矩形由 `geometry.target_rect(cell, dx, dy, scale)` 统一计算，导出与预览共用；
  越界时 `compose` 用 `clip_rect_to_visible` 按比例裁剪源 clip；
- 裁剪（trim）在 `content.effective_clip` 中统一计算，缩略图与导出共用，且有缓存；
- 目标格由 `OutputPage.cells` 决定；`export.assign_placements` 仅用于 schema 1 旧工程迁移。

详细设计见 [`docs/V1-PLAN.md`](docs/V1-PLAN.md)，实测记录见
[`docs/VERIFY-V1.md`](docs/VERIFY-V1.md)、[`docs/VERIFY-V1.5.md`](docs/VERIFY-V1.5.md)、
[`docs/VERIFY-V1.6.md`](docs/VERIFY-V1.6.md)、[`docs/VERIFY-V1.7.md`](docs/VERIFY-V1.7.md)、
[`docs/VERIFY-V1.8.md`](docs/VERIFY-V1.8.md)、[`docs/VERIFY-V1.9.md`](docs/VERIFY-V1.9.md)。

### 工程文件（`.pdfmosaic`）

```json
{
  "schemaVersion": 3,
  "app": "pdfmosaic",
  "appVersion": "2.3.0",
  "layout": {"paper": "A4", "rows": 2, "cols": 2, "margin": 24.0, "gap": 8.0},
  "snap": true,
  "view": {"path": "D:\\work\\a.pdf", "page": 1, "zoom": 1.3},
  "sources": [
    {"path": "D:\\work\\a.pdf", "relative": "../samples/a.pdf"}
  ],
  "fragments": [
    {"source": 0, "page": 1, "clip": [20, 20, 260, 220], "rotate": 90, "cell": [1, 0],
     "trim": true, "offset_dx": 30.0, "offset_dy": 20.0, "scale": 0.8}
  ],
  "pages": [
    {"cells": [[0, 0, 0], [1, 0, 1]]},
    {"cells": []}
  ]
}
```

- `sources`：绝对路径 + 相对工程目录的路径（跨盘符时为 `null`）；打开时优先相对路径；
- `fragments`：`source` 为 `sources` 下标，`page` 1-based，`clip` 为 pt 显示坐标，`rotate` 0/90/180/270，
  `trim` 是否裁剪留白，`offset_dx/offset_dy` 页内偏移（pt），`scale` 片段缩放（0.2–3.0）；
  `cell` 保留为兼容字段（实际位置以 `pages` 为准）；
- `pages`：显式输出页列表，每页 `cells` 为 `[row, col, fragment 下标]`；空数组表示空白页；
- `snap`：吸附开关；`view`：当前页与缩放（可缺省）；
- **版本迁移**：schema 1/2 缺少 `offset_dx/offset_dy/scale` → 默认 `0/0/1`；scale 越界置 1 并提示；
  保存统一写 schema 3；
- 源文件缺失/损坏 → 弹出重新定位对话框（可跳过）；片段引用失效、格越界、同格重复 → 跳过并提示；
  `schemaVersion` 不支持则直接报错。
- **V2.2 兼容**：旧 `.pdfcut` 工程（`app` 为 `pdfcut`）可直接打开；保存时另存为 `.pdfmosaic`，
  不覆盖原文件。迁移说明见 [`docs/MIGRATION.md`](docs/MIGRATION.md)。

### 目标格规则

- 目标格由显式输出页决定（`pages[i].cells`），页数不再由片段数量自动推算；
- 「自动填格」= 移到该片段所在页的第一个空格；手动行/列与占用者**交换位置**；
- 右键「移动到页…」可把片段放到任意页的指定格，冲突同样交换；
- 改小网格后越界格自动迁移并提示；schema 1 旧工程仍按 V1.6 的自动填充规则推导页面。

## 5. 命令参考

### 5.1 `cut`：切割并重排

```
python -m pdfmosaic cut [输入PDF ...] [选项] -o 输出.pdf
```

| 参数 | 说明 |
| --- | --- |
| `inputs...` | 输入 PDF，可多个，**按命令行顺序**处理 |
| `-o, --output` | 输出 PDF（必填，已存在则覆盖） |
| `--cut RxC` | 把每个源页均分成 R 行 × C 列，如 `2x2`、`1x3`（不写 `--json` 时必填） |
| `--layout RxC` | 每张输出纸的网格，默认 `2x2` |
| `--paper` | `A3/A4/A5/A6/B4/B5/Letter/Legal/Tabloid`，或 `WIDTHxHEIGHT`（pt，如 `400x600`）；默认 A4 |
| `--margin` | 页边距，四边相同；`24`（pt）/`10mm`/`1cm`/`0.4in`；默认 24pt |
| `--gap` | 单元格间距；同上单位；默认 8pt |
| `--scale` | 片段默认缩放：`fit`（等比居中，默认）/`stretch`（拉伸填满） |
| `--json PATH` | 使用 JSON 布局文件（见 §6） |
| `--template NAME\|PATH` | 版式模板名（内置 `templates/`）或 JSON 路径；命令行参数优先于模板 |
| `--skip-rotated` | 跳过 `rotation != 0` 的页并提示 |
| `--no-normalize-rotation` | 不归一化旋转页（排查用，可能错位） |
| `--dry-run` | 只打印规划，不写 PDF |
| `--no-annotations` | 不复制注释/链接/表单/书签（默认复制落在片段内的对象） |
| `--span PAGE:X0,Y0,X1,Y1` | 只输出一个**跨页条带**：起始页（1-based）+ 连续裁剪矩形（pt）；y 超过页高后接下一页顶部，超出文档末尾截断并警告（只能单个输入） |
| `--dump-plan PATH` | 把实际规划写成 JSON（便于复查/GUI 复用） |
| `--preview PNG` | 导出后把第 1 页渲染成 PNG |
| `--dpi N` | 预览分辨率，默认 96 |
| `-v / -q` | 输出规划细节 / 只输出错误 |

### 5.2 `batch`：批量切割并排版

```
python -m pdfmosaic batch a.pdf b.pdf --template a4-2x2 -o outdir
python -m pdfmosaic batch a.pdf b.pdf --template a4-2x2 --merge -o outdir
python -m pdfmosaic batch a.pdf b.pdf --template a4-2x2 --jobs 4 -o outdir
python -m pdfmosaic batch a.pdf --cut 2x2 --layout 3x3 --paper A4 -o outdir
```

| 参数 | 说明 |
| --- | --- |
| `inputs...` | 输入 PDF（可多个，按顺序处理） |
| `-o, --output-dir` | 输出目录（必填，不存在会创建） |
| `--template NAME\|PATH` | 版式模板；提供时纸张/网格/边距/间距/切割默认取模板 |
| `--cut RxC` | 覆盖切割网格（默认取模板 `cut`） |
| `--layout RxC` | 覆盖输出网格（默认取模板 `rows×cols`） |
| `--paper/--margin/--gap` | 覆盖模板对应值 |
| `--merge` | 合并为一个 `merged-cut.pdf`（默认每个文件输出 `<原名>-cut.pdf`） |
| `--no-annotations` | 不复制注释/链接/表单/书签（默认复制） |
| `--jobs N` | 并行处理的文件数（默认 `min(文件数, CPU 数)`；`--jobs 1` 串行）。`--merge` 与单文件时忽略；每个文件独立打开/写出，输出名预先分配不覆盖，结果按输入顺序汇总 |
| `-q/-v` | 只输出错误 / 输出更多细节 |

- 单个文件不存在、加密或损坏 → 记入失败列表，**不中断整批**；
- 有成功即退出码 0，全部失败为 1；
- 输出重名时自动追加 `-2`、`-3`。

> **注释/链接/表单/书签（默认开启）**：落在片段裁剪区域内的 highlight、文本注释、
> FreeText、方形/圆形/线条、Stamp 等注释，URI/文件/内部跳转链接，以及表单控件会复制到
> 输出页对应位置并随裁剪/缩放/旋转映射坐标；区域外的丢弃。书签保留指向被切割页的条目，
> 重映射到包含该源页的第一个输出页，无法映射的丢弃并给出警告。`--no-annotations` 可关闭。
> 跨页条带片段暂不复制注释。

### 5.3 `preview`：PDF 页面转 PNG

```
python -m pdfmosaic preview out.pdf -o preview.png --pages 1 --dpi 110
python -m pdfmosaic preview out.pdf -o preview.png --pages 1,3-4
```

### 5.4 `info`：查看 PDF 概况

```
python -m pdfmosaic info out.pdf
```

输出每页尺寸、`rotation`、可提取文字数、图片数、矢量路径数，以及每页开头文字。

### 5.5 退出码

| 码 | 含义 |
| --- | --- |
| 0 | 成功（批量时至少一个文件成功） |
| 1 | 处理失败（文件不存在/损坏/加密/写入失败，或批量全部失败），stderr 有中文原因 |
| 2 | 参数错误（`--cut` 缺失、模板不存在、纸张未知、边距过大、单元格太小、JSON 语法错误等） |

## 6. JSON 布局文件

用 JSON 精确控制「取源页哪个矩形 → 放到目标页哪个格子」。

```json
{
  "paper": "A4",
  "margin": "12mm",
  "gap": "6mm",
  "rows": 1,
  "columns": 2,
  "sources": ["samples/sample.pdf", "samples/extra.pdf"],
  "fragments": [
    {
      "source": 0,
      "page": 1,
      "clip": [30, 20, 280, 320],
      "cell": [0, 0],
      "rotate": 0,
      "scale": "fit"
    },
    {
      "source": "samples/extra.pdf",
      "page": 1,
      "clip": [20, 20, 560, 200],
      "cell": [0, 1],
      "rotate": 90,
      "scale": "fit"
    }
  ]
}
```

```
python -m pdfmosaic cut --json samples\layout-demo.json -o out\json-demo.pdf
```

### 字段

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `source` | 是 | 文件路径字符串，或**命令行输入/`sources` 列表里的下标**（0 开始） |
| `page` | 是 | 源页码，**1 开始**（与阅读器一致） |
| `clip` | 是 | `[x0, y0, x1, y1]`，单位 pt，**归一化显示坐标**（左上原点、y 向下，见 §7）。**跨页条带**：y 坐标从 `page` 顶部连续累加，`y1` 超过该页高度时继续取下一页顶部，垂直拼接到同一输出块；超出文档末尾会截断并警告 |
| `cell` | 否 | `[row, col]`，0 开始；省略则按行优先填下一个空格 |
| `rotate` | 否 | `0/90/180/270`（顺时针），默认 0 |
| `scale` | 否 | `fit`（默认，等比居中）/`stretch`（拉伸） |
| `new_page` | 否 | `true` 表示该片段从新的输出页开始 |

顶层可选：`paper`、`margin`、`gap`、`rows` + `columns`（或 `layout: "2x2"`）、`sources`。
**命令行显式给出的 `--paper/--margin/--gap/--layout` 优先于 JSON**。

便利写法：若没有 `fragments`，但有 `sources` + `cut: "2x2"`（或命令行 `--cut`），会按均分规则自动生成片段。

### 规划回读（`--dump-plan`）

`--dump-plan` 写出的 JSON 是实际执行的规划，额外包含只读字段 `paper_size`（pt）和每个片段的 `out_page`（1 开始）。可以直接作为下一次 `--json` 的输入复现同样结果（这两个字段会被忽略）。跨页片段的 `spans` 字段列出各段 `[页号, clip]`（只读，用于复查/verify）。

### 跨页条带

- 语义：`clip` 的 y 坐标从起始页顶部连续累加，跨过页边界后接着下一页顶部继续，依次取各页
  对应片段并**垂直拼接**到同一个输出块（只支持纵向跨页）。
- CLI 两种入口：JSON 中让 `clip` 的 `y1` 超过页高（或直接用 `--span PAGE:X0,Y0,X1,Y1`）。
- 例：3 页 400×600 的 PDF，`--span 1:40,500,360,800 --layout 1x1` 取第 1 页 y=500..600
  （100pt）+ 第 2 页 y=0..200（200pt），输出块高 300pt。
- 边界：`y1` 正好等于页高按单页处理；`y1` 超过文档末尾截断并警告；`y0 < 0` 夹到 0。
- GUI：目前仅在 CLI/JSON 提供跨页条带；计划中的 GUI 入口是在画布上拖出跨页条带并序列化为
  连续 `clip`/`spans`，在拼版预览中按单块显示（本轮未实现）。
- 跨页片段暂不复制注释/链接/表单/书签。

## 7. 输出规则

- **片段顺序**：文件顺序 → 页顺序 → 切割行优先（`(0,0) (0,1) ... (1,0) ...`）。
- **分页**：每页按 `rows × cols` 顺序填格；最后一页不足则留空，**补白页会省略**。
- **页数** = `ceil(片段数 / 每页格数)`（显式 `cell` / `new_page` 可能引入额外页）。
- **等比缩放**：`fit` 时按单元格与裁剪块的宽高比取较小缩放，居中；宽高比不同会在单元格内留下白边（可用 `stretch` 拉伸，代价是变形）。
- **目标矩形**：`x0 = margin + col*(cell_w+gap)`，`cell_w = (paper_w - 2*margin - (cols-1)*gap) / cols`。

## 8. 坐标约定

- 对外（CLI 提示、JSON `clip`、`info`）一律用 **PyMuPDF 显示坐标**：左上原点、y 向下、单位 pt，且**已应用源页的 `/Rotate`**。
- 这与 `page.get_text()` 返回的 bbox 完全一致，可以直接拿任何 PyMuPDF 脚本算出的矩形来用。
- 内部流程：先给每个源文档建一份 **rotation=0 的归一化副本**（`insert_pdf` 复制后逐页 `remove_rotation()`，旋转物理重排、与原页显示像素一致），再在归一化副本上裁剪。因此 `clip` 永远作用于「用户看到的页面」。
- 需要 id 原生 PDF 坐标（左下原点）时用 `pdfmosaic.geometry.display_to_pdf_rect()` / `pdf_to_display_rect()` 换算。详见 [`docs/PLAN.md`](docs/PLAN.md) §4。

## 9. 目录结构

```
pdfmosaic/               项目根（2026-12 由 pdf-cut-layout 改名，见 docs/RENAME-CHECKLIST.md）
├─ README.md                 本文
├─ LICENSE                   **AGPL-3.0 全文（项目许可）**
├─ THIRD-PARTY-NOTICES.md    **第三方组件与许可声明**
├─ requirements.txt          PyMuPDF（必需）+ PySide6（GUI）
├─ pdfmosaic.py              脚本入口（= python -m pdfmosaic）
├─ pdfcut.py                 旧入口兼容 shim（提示更名后转发到 pdfmosaic）
├─ pdfmosaic/
│  ├─ __main__.py            python -m pdfmosaic
│  ├─ cli.py                 子命令 cut/preview/info/gui、参数与错误处理
│  ├─ geometry.py            纸张尺寸、单位解析、网格/单元格几何
│  ├─ model.py               Fragment / Plan 数据模型
│  ├─ planning.py            均分切割、JSON 解析、分页填充
│  ├─ engine.py              打开/归一化源文档、组装输出、自检、预览
│  ├─ templates.py           版式模板加载/保存（内置 + 用户目录）
│  ├─ batch.py               批量切割核心（逐文件、合并、失败不中断）
│  └─ gui/                   V1.8 图形界面（只做交互，导出复用上面模块）
│     ├─ app.py              QApplication / 主窗口生命周期、中文字体
│     ├─ mainwindow.py       三栏布局、片段/页面两个 Tab、模板、批量入口、工程、导出
│     ├─ canvas.py           PageView + FragmentItem：框选、选中、8 手柄缩放、拖动、缩放/平移
│     ├─ snap.py             吸附参考线与阈值换算（纯函数）
│     ├─ content.py          内容包围盒 → effective_clip（裁剪留白，带缓存）
│     ├─ state.py            PageRef / ClipFragment / OutputPage / FragmentStore（快照撤销）
│     ├─ thumbs.py           页面与片段缩略图（show_pdf_page(clip, rotate) 渲染）
│     ├─ export.py           显式页面 → Plan（保留空白页）→ engine 导出；旧工程页面推导
│     ├─ project.py          .pdfmosaic 工程文件 JSON 读写与校验（schema 3）
│     ├─ relocate.py         缺文件重新定位对话框与同名匹配
│     ├─ batch_dialog.py     批量处理对话框（文件/模板/进度/汇总）
│     ├─ layout_preview.py   可编辑拼版预览（内容跟随选框、吸附、撤销）
│     └─ preview.py          导出后第 1 页预览对话框
├─ assets/                  应用图标（PDFMosaic.ico / PNG）与生成脚本 make_icon.py
├─ templates/                内置版式模板（a4-2x2 / a4-3x3 / a4-2x1 / a3-4x4 / a4-10up）
├─ PDFMosaic.spec               PyInstaller 打包配置（onefile / windowed / 图标 / 数据）
├─ docs/
│  ├─ PLAN.md                数据模型、坐标系统、旋转页、限制、路线、风险（V0 设计）
│  ├─ V1-PLAN.md             GUI 布局、交互、状态模型、与 V0 接口（V1 设计）
│  ├─ USER-GUIDE.md          **用户指南**（安装/流程/批量/工程/快捷键/FAQ）
│  ├─ VERIFY.md              V0 实测记录（命令 + 输出 + 预览图）
│  ├─ VERIFY-V1.md           V1 实测记录（命令 + 截图 + 测试结果）
│  ├─ VERIFY-V1.5.md         V1.5 实测记录（工程往返/旋转/预览/缺文件）
│  ├─ VERIFY-V1.6.md         V1.6 实测记录（编辑/吸附/裁剪留白/重定位）
│  ├─ VERIFY-V1.7.md         V1.7 实测记录（输出页管理/换页/排序/迁移）
│  ├─ VERIFY-V1.8.md         V1.8 实测记录（模板/批量/缩略图缓存/插入线）
│  ├─ VERIFY-V1.9.md         V1.9 实测记录（偏移/缩放/可编辑预览/越界裁剪）
│  ├─ VERIFY-V2.0.md         V2.0 实测记录（打包/子命令/用户指南）
│  ├─ VERIFY-V2.1.md         V2.1 实测记录（B1/H1/H2 + exe 重建）
│  ├─ VERIFY-V2.2.md         V2.2 实测记录（更名/工程兼容/exe 重建）
│  ├─ MIGRATION.md           升级迁移说明（旧工程/旧命令/旧 exe）
│  ├─ RENAME-CHECKLIST.md    目录改名前的路径调查与移动后验证清单
│  ├─ VERIFY-B1.md           B1 旋转页归一化修复记录
│  ├─ VERIFY-H1.md           H1 版式撤销/重做修复记录
│  ├─ VERIFY-H2.md           H2 超大页面渲染保护记录
│  ├─ gui-main.png           V1.9 主窗口截图（偏移/缩放属性行）
│  ├─ gui-pages.png          页面板截图（复制/空白/排序）
│  ├─ gui-batch.png          批量处理对话框截图
│  ├─ gui-preview.png        拼版预览对话框截图（旧只读版）
│  ├─ gui-preview-edit.png   可编辑拼版预览截图
│  ├─ gui-v2.png             **PDFCut.exe 实际运行截图（V2.0）**
│  ├─ gui-v21.png            **PDFCut.exe 实际运行截图（V2.1）**
│  ├─ gui-v21-rot90.png      **exe 打开旋转页（rot=90）画布截图（B1 验证）**
│  └─ gui-v22.png            **PDFMosaic.exe 实际运行截图（V2.2）**
├─ samples/                  测试 PDF 与 JSON 示例
│  ├─ sample.pdf             2 页 A4：中文/矩形/线条/图片，四象限标记
│  ├─ extra.pdf              1 页横向，用于多文件测试
│  ├─ rotated.pdf            第 2 页 rotation=90，用于旋转归一化测试
│  ├─ rotated-corners.pdf    4 页 rotation=0/90/180/270，四角文字（B1）
│  ├─ locked.pdf             加密 PDF，用于错误路径
│  ├─ logo.png               测试图片
│  └─ layout-demo.json       JSON 布局示例
├─ tests/
│  ├─ make_sample.py         生成测试 PDF
│  ├─ verify.py              输出自检（页数/尺寸/文字/边界/未栅格化）
│  ├─ smoke.py               25 个端到端用例（成功 + 错误 + batch/模板）
│  └─ gui_smoke.py           210 项 GUI offscreen 冒烟（编辑/吸附/页面/模板/批量/页内微调/撤销/超大页/工程兼容）
├─ dist/                     PDFMosaic.exe 构建产物（.gitignore 排除，需自行构建）
└─ out/                      运行产物（可随时删除）
```

## 10. 验证

```powershell
python tests\smoke.py       # V0 CLI + batch/模板：25/25
python tests\gui_smoke.py   # V2.3 GUI（offscreen）：210/210，输出 out/gui-smoke*.pdf / *.pdfmosaic
python -m pdfmosaic cut samples\sample.pdf --cut 2x2 --layout 2x2 --paper A4 `
    -o out\sample-2x2-A4.pdf --dump-plan out\sample-2x2-A4.plan.json
python tests\verify.py --output out\sample-2x2-A4.pdf --plan out\sample-2x2-A4.plan.json
```

`tests/verify.py` 会独立检查：

| 项 | 内容 |
| --- | --- |
| A | 输出页数 == 规划页数 |
| B | 每页尺寸 ≈ 规划纸张（±0.5pt） |
| C | 每页都有可提取文字 |
| D | 片段文字 == 源 clip 文字（相似度 ≥ 0.95） |
| E | 单元格间隙/页边距未被内容占据 |
| F | 没有覆盖大半页的位图（未整页栅格化） |
| G | 旋转页归一化后与源页逐像素一致（B1） |

实测结果与截图见 [`docs/VERIFY.md`](docs/VERIFY.md)、[`docs/VERIFY-V1.md`](docs/VERIFY-V1.md)、[`docs/VERIFY-V1.5.md`](docs/VERIFY-V1.5.md)、[`docs/VERIFY-V1.6.md`](docs/VERIFY-V1.6.md)、[`docs/VERIFY-V1.7.md`](docs/VERIFY-V1.7.md)、[`docs/VERIFY-V1.8.md`](docs/VERIFY-V1.8.md)、[`docs/VERIFY-V1.9.md`](docs/VERIFY-V1.9.md)、[`docs/VERIFY-V2.0.md`](docs/VERIFY-V2.0.md)、[`docs/VERIFY-V2.1.md`](docs/VERIFY-V2.1.md)。

## 11. 已知限制

| 限制 | 表现 | 后续 |
| --- | --- | --- |
| 注释/表单/链接/书签不复制 | 输出丢失高亮、批注、表单外观、超链接、大纲；命令会打印警告 | V2 用 `copy_annot` + `insert_link` 手工迁移 |
| 跨页裁切不支持 | 一个 `clip` 必须落在单页内 | V2 支持自动拆片 |
| 切割线是硬切 | 线/文字正好穿过切线时会被截断，边缘字符判定可能差 1 个 | 按内容边界吸附（V1.7 已完成） |
| 旋转页被归一化 | 输出页 `rotation` 都是 0，视觉与原页一致但不保留 `/Rotate` 标记 | 可加「保留旋转标记」选项 |
| 单元格与块比例不同会留白 | `fit` 等比缩放，上下或左右有白边；「裁剪留白」可显著减少 | 用 `stretch` 或调整 `margin/gap/纸张` |
| 裁剪是内容并集 | 不做分栏/多块内容分离；面积 ≥95% 的整页图形视为背景忽略 | V2 内容分析 |
| 裁剪后仍等比 | 一边贴满，另一边仍留白（等比约束） | 可加「拉伸填满」 |
| 吸附无参考线 | 只有吸附动作，没有临时对齐线 | V2.0 |
| 越界裁剪是线性近似 | 按 visible 占 target 的比例裁剪源 clip，忽略等比居中留白偏差（通常 <1pt） | 可精确映射 |
| 预览内容为缩略图 | 拖动用 180px 缓存图、松手换 380px，超大缩放时仍略糊 | 可提高到 600px 或按页重绘 |
| 预览缩放以中心为基准 | 四角手柄等比缩放，不支持非等比拉伸 | 视需要扩展 |
| 画布不显示偏移/缩放 | 主画布显示源页框选，偏移/缩放在预览与导出中体现 | 可加虚线预览 |
| 批量同步执行 | 批量在 UI 线程内完成，文件多/大时窗口短暂无响应（进度条靠 processEvents 刷新） | 可改为后台线程 |
| 批量不读写工程 | 只按模板/参数切页排版，不含片段编辑与页面列表 | 视需要扩展 |
| 批量单模板 | 每个文件共用同一模板，不支持逐文件不同模板 | 视需要扩展 |
| 模板只存版式 | 不含片段/页面结构；`trim` 仅作 GUI 新片段默认值 | 视需要扩展 |
| 换页冲突只交换 | 目标格被占时与占位片段交换，不做"插入推移" | 视需要扩展 |
| 片段换页无拖拽 | 通过右键「移动到页…」，未实现跨控件拖拽 | 视需要扩展 |
| 缩略图缓存按内容签名 | 内容相同的页共用缩略图（复制页即如此） | 已有缓存，页多仍受内存限制 |
| 源页排序不入工程 | 工程只保存文档路径，不保存源页显示顺序 | 视需要扩展 |
| 超大/超多页文档内存翻倍 | 归一化副本常驻内存；被移除文档保留到关闭工作区（为了撤销） | 后续按页惰性归一化 + 撤销栈淘汰时释放 |
| 加密 PDF | 直接报错退出（退出码 1） | 可加密码参数 |
| 覆盖输出 | 导出/`-o` 指向已存在文件会直接覆盖（GUI 保存对话框会二次确认） | 需要 `--force` 语义再加 |
| 视图状态只存缩放 | 不保存滚动位置 | 视需要扩展 |
| 超大页面显示分辨率 | 位图渲染有 32 MP / 单边 16000 px 预算，超过会自动降 DPI（20000×20000 pt 约 20 dpi），再失败显示灰底占位图 | 已保护（H2），导出仍是矢量、不受影响 |
| 撤销含版式 | 纸张/网格/边距/间距随撤销栈恢复；连续调整合并为一步 | 已支持（H1） |
| 重定位按 basename 自动匹配 | 同名不同内容的文件会被直接采用 | 需要确认时逐个定位 |

## 12. 下一步

V2.3 完成注释复制、跨页条带与批量并行。下一步：

1. **吸附参考线可视化**：拖动时显示对齐线；预览与画布统一；
2. **自由版式**：脱离网格的任意矩形（保留网格作为吸附参考）；
3. **模板增强**：模板绑定切割/缩放/旋转默认值，逐文件模板；
4. **工程与 CLI 互通**：`.pdfmosaic` 增加 `pdfmosaic cut --project` 子命令，命令行直接复用 GUI 工程；
5. **V2 能力**：跨页拆片、注释/链接迁移、自动检测页眉页脚与分栏、批量作业报告。

详细路线与风险清单见 [`docs/PLAN.md`](docs/PLAN.md) §10–§12、[`docs/V1-PLAN.md`](docs/V1-PLAN.md)。

## 13. 打包为 Windows 程序

```powershell
python -m pip install "pyinstaller>=6.22"
python assets\make_icon.py          # 生成 assets\PDFMosaic.ico（已随仓库提供）
python -m PyInstaller PDFMosaic.spec   # 输出 dist\PDFMosaic.exe
```

- 产物：`dist\PDFMosaic.exe`，**onefile + windowed**，V2.3 当前构建约 **44 MiB**（46,336,500 字节；
  已排除未使用的 Qt 模块/翻译与可选依赖，且不使用 UPX）；
- 无参数双击 → 启动 GUI；`PDFMosaic.exe gui / batch / cut / info / preview …` 子命令透传；
- 非 GUI 子命令在无控制台环境下会尝试 `AttachConsole` 附加当前命令行窗口，输出可见；
- `PDFMosaic.spec` 已固定：图标、`templates/` 与 `assets/` 数据、`pdfmosaic` 全部子模块，
  并排除 `torch/pandas/numpy/matplotlib/scipy/PIL/IPython` 等无关模块
  （避免环境里损坏的第三方库触发 PyInstaller hook 失败）；
- Windows 版本资源由 `version_info.txt` 写入（spec 的 `version=`）：`ProductName=PDFMosaic`、
  `FileVersion`/`ProductVersion=2.3.0`、`FileDescription` 说明用途、`LegalCopyright` 注明 AGPL-3.0-or-later；
  可在 PowerShell 用 `(Get-Item dist\PDFMosaic.exe).VersionInfo` 查看；
- `build/`、`dist/` 已加入 `.gitignore`，spec 保留可复现构建；
- 重新构建前建议删除 `build/`、`dist/`（spec 已带 `--clean` 效果需手动清理）。
- **分发时**：把 `LICENSE` 与 `THIRD-PARTY-NOTICES.md` 复制到 exe 旁边一起交付（不要提交 `dist/` 大文件）。

## 14. 许可与合规

- 项目许可：**AGPL-3.0-or-later**，全文见 [`LICENSE`](LICENSE)；
  SPDX：`AGPL-3.0-or-later`；官方文本：<https://www.gnu.org/licenses/agpl-3.0.txt>。
- 版权：Copyright (C) 2026 PDFMosaic contributors。
- 选择 AGPL-3.0 的原因：本程序使用 **PyMuPDF / MuPDF**，其开源许可为 AGPL-3.0；
  在不单独向 Artifex 购买商业授权时，按 AGPL-3.0 分发是唯一合规方式。
- 第三方组件、版本与义务见 [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md)
  （PyMuPDF / MuPDF、PySide6 / Qt LGPL、Python、PyInstaller 打包例外、自制图标）。

**按使用场景区分**：

1. **个人本机自用**：只在自己电脑上运行、不向他人提供副本，不触发 AGPL 的分发义务；
   仍建议保留 `LICENSE` 与第三方声明。
2. **公开或发给他人**（含公司内部跨人使用、网盘/群文件、随产品附送）：
   - 必须遵守 **AGPL-3.0**：随附 `LICENSE`、`THIRD-PARTY-NOTICES.md`；
   - 提供**对应源码获取方式**：仓库地址，或随附与 exe 完全对应的源码包/构建提交号；
   - 保留版权、许可与无担保声明；你修改后的版本同样按 AGPL-3.0 提供源码；
   - Qt / PySide6 为 LGPL-3.0：不得阻止接收者替换 Qt 库（做法见 THIRD-PARTY-NOTICES 第 3 节）。
3. **闭源商业分发**：
   - 需向 **Artifex** 购买 PyMuPDF / MuPDF 商业授权（<https://artifex.com/licensing/>）；
   - 处理 **Qt / PySide6 LGPL** 合规，或向 The Qt Company 购买商业授权；
   - 保留第三方声明，并按商业授权条款分发；建议正式发布前咨询法律顾问。

> 以上为项目维护者的合规说明，不构成法律意见。
