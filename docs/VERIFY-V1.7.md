# V1.7 验证记录（VERIFY-V1.7）

V1.7 把输出页变成可选、可排序、可复制/插入/删除的对象；导出严格按页面列表，
空白页导出为真正的空白纸张。工程 `schemaVersion` 升到 2，同时兼容 schema 1。

- 系统：Windows（win32 64-bit）
- Python：3.14.8
- PyMuPDF：1.28.0／PySide6：6.11.1 / Qt 6.11.1
- 项目根：`D:\通用项目\pdf-cut-layout`
- 默认 GBK 控制台，未设置 `PYTHONIOENCODING`

---

## 1. 本轮改动

| 需求 | 实现 |
| --- | --- |
| 输出页数据模型 | `state.OutputPage.cells = {(row,col): fragment uid}`；`FragmentStore.pages` 为显式页面列表；片段按页面顺序（页序 + 行优先）暴露 |
| 旧工程兼容 | 无 `pages` 的 schema 1 工程用 `export.pages_from_placements`（V1.6 自动填充规则）推导页面 |
| 页面板 | 右侧 `QTabWidget`：片段 / 页面；每页缩略图（临时 PDF 渲染）、页码、片段数、空白标记；当前页高亮 |
| 页面操作 | 按钮 + 右键：复制页（当前页后/末尾）、插入空白页、删除页、上移/下移；拖动缩略图排序 |
| 片段换页 | 右键「移动到页…」（页 + 行 + 列）；目标格空则移入，被占则**与占位片段交换** |
| 新框选 | 追加到最后一页第一个空格；无页或已满时新建页 |
| 源页排序 | 左侧树拖动页项；只改显示/遍历顺序，片段仍绑定原页码（PageRef 不变） |
| 导出 | `build_plan` 按页面列表构造 `Plan.pages`，空页保留为空白纸张页 |
| 撤销 | 快照升级为 `(documents, StoreSnapshot{fragments, pages, next_uid})`；复制/空白/删除/排序/换页都可 Ctrl+Z |
| 工程 | `schemaVersion: 2`，新增 `pages: [{cells: [[row,col,fragmentIndex], ...]}]`；仍可读 1 |

---

## 2. 验收数据（gui_smoke 关键断言）

```
[PASS] 框选生成 3 个片段：实际 3
[PASS] 3 片段落在 1 个输出页：1 页
[PASS] 复制页 → 2 页 / 6 片段：2 页 / 6 片段
[PASS] 页面板刷新为 2 页
[PASS] 复制页后导出 2 页：2
[PASS] 复制页内容一致
[PASS] 撤销复制页
[PASS] 插入空白页：[3, 0]
[PASS] 页面板标记空白页
[PASS] 空白页导出为第 2 页
[PASS] 第 2 页是真正的空白纸
[PASS] 构造 3 页 [A, 空白, A]
[PASS] 删除中间页 → 2 页
[PASS] 删除的是空白页
[PASS] 撤销删除页
[PASS] 撤销后空白页回来
[PASS] 拖动排序改变页面序列：[0, 3, 3]
[PASS] 排序后第 1 页是空白页
[PASS] 排序后第 3 页有内容
[PASS] 撤销页面排序
[PASS] 片段移动到第 3 页指定格：(2, 1, 0)
[PASS] 换页片段在第 3 页目标格内：第1页·图片中文提取验证…TOK-D4
[PASS] 撤销片段换页
[PASS] 清空后 0 页
[PASS] 空工作区插入空白页
[PASS] 仅空白页也能导出 1 页
[PASS] 仅空白页导出为空白
[PASS] 源页拖动排序：[0, 1] → [1, 0]
[PASS] 片段仍绑定原页码
[PASS] schema 1 旧工程自动推导页面：1 页 / 3 片段
[PASS] 工程 schemaVersion=2：2
[PASS] 工程写入 pages：1 页
[PASS] 页面/格位/片段属性完全恢复
[PASS] 输出页数量恢复：1
```

产物：

| 文件 | 说明 |
| --- | --- |
| `out\gui-smoke.pdf` | 3 片段（含旋转 + 裁剪）→ 1 页 A4 |
| `out\gui-v17-dup.pdf` | 复制页 → 2 页，两页内容一致 |
| `out\gui-v17-blank.pdf` | 插入空白页 → 2 页，第 2 页无任何文字 |
| `out\gui-v17-order.pdf` | 页面排序后导出：第 1 页空白、第 3 页有内容 |
| `out\gui-v17-move.pdf` | 片段换页后导出：第 3 页目标格有内容 |
| `out\gui-v17-only-blank.pdf` | 仅空白页 → 1 页空白 |
| `out\gui-smoke.pdfcut` | 验收工程（schema 2，含 pages） |
| `out\gui-legacy.pdfcut` | 模拟 schema 1 旧工程（无 pages） |

### 判定方式

- 页数：`document_stats` / `page_count` 与 `win.store.page_count`；
- 空白页：`page_texts()` 该页字符串长度为 0；
- 页面顺序：`[len(cells) for cells in pages]` 序列，如 `[3,0,3]`、`[0,3,3]`；
- 换页：`store.locate(uid)` 返回的 (页, 行, 列)，并用导出 PDF 对应格子的 `get_text` 复核；
- 复制页：导出后两页文本完全相同；
- 撤销：`win.undo()` 后页数与格位序列恢复。

---

## 3. GUI 自动冒烟（123 项全部通过）

```powershell
python tests\gui_smoke.py
```

```
[PASS] 窗口标题：pdfcut V1.7 — 2 个文件 / 3 页 — 0 个片段 — 0 个输出页
[PASS] 旋转片段 90°：rotate=90
[PASS] 手动目标格 (1,0)：(0, 1, 0)
[PASS] 同格冲突时两片段交换位置：(0, 0, 1) / (0, 1, 0)
[PASS] 交换提示：与目标格片段交换
[PASS] 自动填格移到页内第一个空格：(0, 1, 1)
[PASS] 下移交换片段位置
[PASS] 撤销恢复顺序
[PASS] 导出页数 = 1
[PASS] 旋转后文字为竖排（bbox 高>宽）
[PASS] 第 1 个片段位于其目标格
[PASS] 鼠标拖右手柄缩放 clip
[PASS] 鼠标拖动内部移动 clip
[PASS] 吸附到页面左边：(0.0, 20.0, 240.0, 220.0)
[PASS] 吸附到页面中心线：(57.64, 20.0, 297.64, 220.0)
[PASS] 吸附到其它片段左边：(60.0, 20.0, 300.0, 220.0)
[PASS] 方向键微调 1pt
[PASS] Shift+方向键微调 10pt
[PASS] 属性数值编辑生效
[PASS] 非法数值被拒绝且不写坏状态
[PASS] 裁剪后内容占比提升：off 0.0217 → on 0.0885
[PASS] 裁剪后内容包围盒变大（留白减少）：66×161 → 155×382 pt
[PASS] 工程保存吸附开关
[PASS] 工程保存视图状态（缩放）
[PASS] 工程保存裁剪选项
[PASS] 页面/格位/片段属性完全恢复
[PASS] 预览生成 1 页
[PASS] 5 片段预览为 2 页
[PASS] 撤销移除文档
[PASS] 缺文件时工程仍可打开（不崩溃）
[PASS] 重新定位后恢复文档与片段：2 文档 / 3 片段
[PASS] 取消定位 → 跳过缺失文档并清理片段
[PASS] 复制页 → 2 页 / 6 片段
[PASS] 插入空白页：[3, 0]
[PASS] 删除中间页 → 2 页
[PASS] 拖动排序改变页面序列：[0, 3, 3]
[PASS] 片段移动到第 3 页指定格：(2, 1, 0)
[PASS] 空工作区插入空白页
[PASS] schema 1 旧工程自动推导页面：1 页 / 3 片段

全部通过（123 项）
```

完整输出共 125 行（123 PASS + 空行 + 汇总），本文件仅摘录与本轮改动相关的断言；
V1.6 的 91 项断言全部包含其中。

---

## 4. 工程文件 schema 2 与迁移

```json
{
  "schemaVersion": 2,
  "appVersion": "1.7.0",
  "layout": {"paper": "A4", "rows": 2, "cols": 2, "margin": 24.0, "gap": 8.0},
  "snap": true,
  "view": {"path": "...", "page": 1, "zoom": 1.3},
  "sources": [{"path": "...", "relative": "..."}],
  "fragments": [
    {"source": 0, "page": 1, "clip": [300,500,480,740], "rotate": 0, "cell": [0,0], "trim": false}
  ],
  "pages": [
    {"cells": [[0, 0, 0], [0, 1, 1], [1, 1, 2]]},
    {"cells": []}
  ]
}
```

- `pages[i].cells`：`[row, col, fragment 下标]`；空数组 = 空白页；页序即导出顺序；
- `fragments[].cell` 保留为兼容字段（实际位置以 pages 为准）；
- **schema 1 → 2 迁移**：读取时若无 `pages`，用 V1.6 规则（页数 = ceil(n/格数)、显式 cell 页内换位）
  推导页面；保存时一律写 schema 2。旧工程可直接打开、另存后升级。
- 校验：片段下标越界、格越界、同格重复都会跳过并给出提示，不崩溃。

---

## 5. 截图

| 文件 | 说明 |
| --- | --- |
| `docs\gui-main.png` | 片段 Tab：选中片段 + 8 手柄、属性数值、状态栏"输出第 1 页 格(0,0)" |
| `docs\gui-pages.png` | 页面 Tab：3 页（第 2 页空白并选中）、缩略图、复制页/空白页/上移/下移/删除页 |
| `out\gui-main.png` | offscreen 冒烟截图 |

---

## 6. V0 / V1.6 无回归

```powershell
python tests\smoke.py
# 18/18 个用例通过

python tests\verify.py --output out\sample-2x2-A4.pdf --plan out\sample-2x2-A4.plan.json
# rc=0，17 项 PASS
```

---

## 7. 已知限制

| 限制 | 说明 |
| --- | --- |
| 页面缩略图整份重渲染 | 每次页面/片段变化会生成一次临时 PDF 渲染所有页缩略图；页数很多时会变慢 |
| 换页只能交换 | 目标格被占时与占位片段交换，不提供"插入推移" |
| 片段不能从页面板拖出 | 换页走右键「移动到页…」，未实现跨控件拖拽 |
| 页面板拖动不是实时预览 | drop 后由 store 重排并重建列表，拖动过程中无插入指示线位置预览 |
| 空白页缩略图 | 纯白纸张，仅靠文字标签区分 |
| 源页排序不入撤销 | 只改变显示/遍历顺序；片段绑定原页码，不影响内容 |
| 导出必须存在页面 | 0 页时不能导出（会提示先框选或插入空白页） |
| 其它 | 沿用 V1.6 的限制（裁剪、吸附、重定位、注释/跨页等） |

---

## 8. 本轮修掉的问题

1. **列表选中按行号失效**：页面顺序变化后 `currentRow` 可能指向别的片段，导致后续旋转/格位操作作用于错误对象。改为按稳定 `selected_uid` 保持选中（列表重建、撤销、交换后都正确）。
2. **行/列 spin 分两步提交导致误移动**：设置 (1,0) 时先经过 (1,1) 中间态，片段被多移一次。改为 0ms 定时器合并一次提交。
3. **空白页在 `paginate` 中丢失**：改为 `build_plan` 直接按 `OutputPage` 列表构造 `Plan.pages`，空列表项由 `engine.compose` 生成空白纸张页。
4. **清空工作区后无法插入空白页**：`add_blank_page` 支持 0 页时从 0 开始，导出空 plan 也能生成 1 页空白。
5. **工程旧版迁移**：schema 1 无 pages 时显式推导，避免直接打开空工作区。
