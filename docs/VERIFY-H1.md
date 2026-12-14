# H1 修复验证：版式纳入撤销/重做历史

- 项目根：`D:\通用项目\pdf-cut-layout`
- 基线提交：`620acc8`（B1 已修）
- 环境：Windows win32 64-bit / Python 3.14.8 / PySide6 6.11.1 / PyMuPDF 1.28.0
- 结论：已修复。改网格后 `Ctrl+Z` 会连同版式一起恢复，恢复后按恢复后的网格做一次 reflow，
  不再留下越界片段；`Ctrl+Shift+Z` / `Ctrl+Y` 重做可正常回到改后的版式。

---

## 1. 问题（实测复现）

3×3 网格放 9 个片段 → 把网格改为 2×2（reflow 正常，越界片段移到新页）→ `Ctrl+Z`：

- `_on_layout_changed()` 只 `set_grid + reflow`，不写历史，也不置 dirty；
- `undo()` 只 `store.restore(snapshot)`，网格仍是当前 2×2，也不 reflow；
- 结果：`(0,2)`、`(1,2)` 等格位残留在 2×2 网格外，导出时 `build_plan` 以
  “格 (r,c) 超出 2×2 网格，已跳过” 静默丢弃，导出只剩 1 页。

修复前这些越界格位（3×3 变为 2×2 时的整列与整行）会原样残留。修复后 `out_of_grid()` 检查为 `[]`。

---

## 2. 修复内容

### 2.1 版式进入历史

- 历史条目由 4 元组扩展为
  `(documents, StoreSnapshot, pages_order, layout, kind)`，
  `layout = (paper, rows, cols, margin, gap)`。
- 版式控件信号改连 `_on_layout_edited()`：
  1. 值确实变化时压入历史并 `dirty = True`（M3：只改纸张也会提示保存）；
  2. 再调用 `_on_layout_changed()` 应用网格与 reflow。
- 连续调整 rows/cols（或模板、纸张）合并为**一个**撤销步：
  `_push_layout_history()` 检查历史栈顶 `kind == "layout"`，是则复用，不再新增。
  一次 `Ctrl+Z` 即可回到最初的 3×3。

### 2.2 恢复时做一致性处理

`_restore_state(entry)` 统一处理撤销/重做：

1. 回滚 `documents`、源页顺序、`store.restore(snapshot)`；
2. 用历史里的版式调用 `apply_layout(paper, rows, cols, margin, gap)`，
   它会同步纸张下拉与网格/边距/间距控件，并 `set_grid + reflow()`；
3. `reflow()` 把任何越界格移到空格或新页（不丢弃），返回移动数量，
   状态栏提示「已撤销/重做上一步（N 个越界片段已移到空位）」。

### 2.3 重做

新增 `act_redo`（`Ctrl+Shift+Z`、`Ctrl+Y`，菜单「编辑」与工具栏均可见）：

- `_redo` 栈在每次新的 `_push_history()` 时清空；
- `undo()` 先把当前完整状态（含版式）压入 `_redo`，再恢复历史；
- `redo()` 从 `_redo` 弹出并恢复，同时把当前状态压回 `_history`。

B1 的归一化逻辑（`insert_pdf + remove_rotation`）未改动，自定义纸张/模板范围未扩大。

---

## 3. 实际命令与结果

```powershell
python tests\gui_smoke.py
python tests\smoke.py
python tests\verify.py --output out\smoke-2x2.pdf --plan out\smoke-2x2.plan.json
```

### 3.1 GUI 用例（新增第 30 组，offscreen）

窗口加载 `samples/sample.pdf`，`apply_layout("A4", 3, 3, 24, 8)`，再用 `store.add` 放 9 个片段。

| 步骤 | 版式 | 片段 | 输出页 | 越界格位 | 导出页 |
|---|---|---|---|---|---|
| 初始 | 3×3 | 9 | 1 | 0 | — |
| 改成 2×2 | 2×2 | 9 | 3 | 0 | — |
| `Ctrl+Z`（用例 A） | 3×3（控件 3/3） | 9 | 1 | 0 | 1 页，计划 1 页 / 9 片段 / 0 冲突 |
| `Ctrl+Shift+Z`（用例 B） | 2×2（控件 2/2） | 9 | 3 | 0 | 3 页，计划 3 页 / 9 片段 / 0 冲突 |
| 只改纸张 A4→A3（用例 C） | A3 2×2 | 9 | 3 | 0 | — |

- 逐页格位核对：`sum(len(p.cells)) == len(store) == sum(len(p) for p in plan.pages) == 9`；
- `_plan_and_conflicts()` 的 `conflicts` 为空，导出没有片段被跳过；
- 连续 rows/cols 改动后历史长度 = **1**（合并成功）；
- 只改纸张后 `dirty == True`，标题以 `未保存 *` 结尾；
  `_confirm_discard("退出")` 弹出「当前工作区有未保存的修改。是否在退出前保存工程？」；
- B1 回归项（rot=0/90/180/270 文字、缩略图与画布方向）仍全部通过。

### 3.2 测试通过数

| 测试 | 结果 |
|---|---|
| `python tests\gui_smoke.py` | **188 项 PASS**，0 失败（原 170 + 18） |
| `python tests\smoke.py` | **25/25** 用例通过 |
| `python tests\verify.py ...` | **23 项**通过 |

---

## 4. 已知限制

- 版式历史保存的是「改动前」状态；连续版式调整合并为一步，因此无法逐步回退中间网格
  （例如 3×3 → 2×3 → 2×2 只撤销一次回 3×3）。这是有意的取舍。
- 版式历史不包含源页显示顺序之外的视图状态（缩放、滚动位置）。
- 恢复版式后若片段越界，按现有 `reflow()` 规则移到空格/新页；片段自身的 target cell
  （手动指定行/列）在恢复的 snapshot 中保持原值，不会因 reflow 而丢失。
- `dist\PDFCut.exe` 未重建，仍含 H1 修复前的行为。
