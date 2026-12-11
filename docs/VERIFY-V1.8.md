# V1.8 验证记录（VERIFY-V1.8）

V1.8 加入**版式模板**与**批量处理**：模板让参数可复用，批量让工具能成批干活。
同时补了页面板缩略图缓存、拖动插入指示线与源页排序撤销。

- 系统：Windows（win32 64-bit）
- Python：3.14.8／PyMuPDF 1.28.0／PySide6 6.11.1
- 项目根：`D:\通用项目\pdf-cut-layout`
- 默认 GBK 控制台

---

## 1. 本轮改动

| 需求 | 实现 |
| --- | --- |
| 版式模板 | `pdfcut/templates.py`：JSON（schemaVersion 1，paper/rows/cols/margin/gap/trim/snap/cut）；内置 `templates/` 5 个；支持按名称或路径加载 |
| GUI 模板 | 版式面板顶部下拉 +「另存为模板…」；选择后立即应用纸张/网格/边距/间距/吸附/默认裁剪 |
| CLI 模板 | `cut --template`、`batch --template`；显式 `--paper/--margin/--gap/--layout/--cut` 覆盖模板 |
| 批量核心 | `pdfcut/batch.py`：逐文件切页排版，失败不中断；`--merge` 合并；输出 `<原名>-cut.pdf` |
| GUI 批量 | 文件 → 批量处理…（Ctrl+B）：多文件、输出目录、模板、合并、遇错停止、进度与汇总、打开输出目录 |
| CLI 批量 | `python -m pdfcut batch ... -o outdir [--merge] [--cut RxC]` |
| 缩略图缓存 | 页面内容签名缓存；只渲染签名变化的页（新增页/同内容页复用） |
| 拖动指示线 | `PageListWidget` 自绘蓝色插入线，跟随拖动位置 |
| 源页排序撤销 | 历史快照增加 `pages_order`，拖动排序可 Ctrl+Z |

---

## 2. 批量实测

### 2.1 三个文件（CLI）

```powershell
python -m pdfcut batch samples/sample.pdf samples/extra.pdf samples/rotated.pdf `
    --template a4-2x2 -o out/v18-batch
```

```
批量：3 个文件：成功 3，失败 0；切割 2x2，布局 A4 595.28x841.89pt, margin 24pt, gap 8pt, grid 2x2, cell 269.64x392.94pt
  [OK]   samples/sample.pdf → out\v18-batch\sample-cut.pdf（2 页，8 片段）
  [OK]   samples/extra.pdf → out\v18-batch\extra-cut.pdf（1 页，4 片段）
  [OK]   samples/rotated.pdf → out\v18-batch\rotated-cut.pdf（2 页，8 片段）
```

页数 = `ceil(片段数 / 每页 4 格)`：8→2、4→1、8→2 ✓

### 2.2 合并

```powershell
python -m pdfcut batch samples/sample.pdf samples/extra.pdf --template a4-2x2 `
    --merge -o out/v18-merge
```

```
批量：2 个文件：成功 2，失败 0；切割 2x2，布局 A4 …grid 2x2
  [OK]   samples/sample.pdf → out\v18-merge\merged-cut.pdf（2 页，8 片段）
  [OK]   samples/extra.pdf → out\v18-merge\merged-cut.pdf（1 页，4 片段）
合并输出：out\v18-merge\merged-cut.pdf（3 页）
```

8 + 4 = 12 片段 → 3 页 ✓

### 2.3 加密 / 缺失文件不中断

```powershell
python -m pdfcut batch samples/sample.pdf samples/locked.pdf out/nope.pdf `
    --template a4-2x2 -o out/v18-partial
```

```
批量：3 个文件：成功 1，失败 2；切割 2x2，布局 A4 …grid 2x2
  [OK]   samples/sample.pdf → out\v18-partial\sample-cut.pdf（2 页，8 片段）
  [FAIL] samples/locked.pdf：PDF 需要密码，V0 不支持加密文档：…\samples\locked.pdf
  [FAIL] out/nope.pdf：文件不存在
rc=0
```

有成功即返回 0；全部失败返回 1。输出重名时自动加 `-2` 后缀（首次批量重复运行时可见）。

---

## 3. 模板实测

内置（`templates/`）：

| 模板 | 纸张 | 网格 | 切割默认 |
| --- | --- | --- | --- |
| a4-2x2 | A4 | 2×2 | 2x2 |
| a4-3x3 | A4 | 3×3 | 3x3 |
| a4-2x1 | A4 | 2×1（28/10pt） | 2x1 |
| a3-4x4 | A3 | 4×4 | 4x4 |
| a4-10up | A4 | 5×2（10 格） | 2x5 |

GUI：选中 a4-3x3 → 版式立即变为 3×3（`gui_smoke`：`应用 a4-3x3 立即重排`）；自定义模板两侧 2×1 保存后读回
（`模板 … 2x1 cut=(2,1)`、`应用自定义模板参数`）。

CLI 覆盖顺序（`smoke.py` 用例）：

```
cut-template            --template a4-2x2                    → 2 页
cut-template-override   --template a4-3x3 --cut 2x2 --layout 3x3 → 1 页（8 片段 / 9 格）
error-template-missing  --template no-such-template          → 退出码 2，"找不到模板"
```

模板 JSON：

```json
{
  "schemaVersion": 1, "name": "a4-2x2", "paper": "A4",
  "rows": 2, "cols": 2, "margin": 24, "gap": 8,
  "trim": false, "snap": true, "cut": "2x2"
}
```

- `cut` 可选，缺省 = `rows x cols`；
- `trim` / `snap` 作为 GUI 默认值（批量/CLI 的切割不含旋转，`trim` 在 GUI 才生效）。

---

## 4. 缩略图缓存实测（gui_smoke）

```
[PASS] 首次渲染 1 页缩略图：1
[PASS] 页面未变化不重渲染
[PASS] 复制页复用相同内容缓存（不重渲染）：1 → 1
[PASS] 修改一页只重渲染该页：1 → 2
```

实现：`_page_signature()`（版式 + 每格片段来源/页码/clip/旋转/裁剪）→ 缓存命中直接复用；
未命中只渲染该页的单页临时 PDF，并计数 `_page_thumb_render_count`。

---

## 5. 源页排序撤销

```
[PASS] 源页排序改变顺序：[0, 1] → [1, 0]
[PASS] 撤销源页排序
```

历史快照新增 `pages_order`（每个文档的页顺序），`undo()` 恢复页序并重建树。

---

## 6. GUI 批量对话框（gui_smoke）

```
[PASS] GUI 批量：2 成功 / 2 失败：4 个文件：成功 2，失败 2
[PASS] GUI 批量输出文件
```

输入 `sample.pdf`、`extra.pdf`、`locked.pdf`、不存在的路径；模板 a4-2x2、切割 2x2；
输出 `out\gui-batch\sample-cut.pdf`、`extra-cut.pdf`。

---

## 7. 测试通过数

| 测试 | 结果 |
| --- | --- |
| `tests/gui_smoke.py` | **135/135**（V1.7 的 123 项 + V1.8 的 12 项） |
| `tests/smoke.py` | **24/24**（+6 个 batch/模板用例） |
| `tests/verify.py` | **17 项，rc=0** |

---

## 8. 截图

| 文件 | 说明 |
| --- | --- |
| `docs\gui-main.png` | 版式面板顶部模板下拉与「另存为模板…」、工具栏「批量处理」 |
| `docs\gui-batch.png` | 批量对话框：文件列表、输出目录、模板 a4-2x2、切割 2x2、合并/遇错停止选项 |
| `out\gui-main.png` | offscreen 冒烟截图 |

---

## 9. 已知限制

| 限制 | 说明 |
| --- | --- |
| 批量在 UI 线程同步执行 | 文件很多/很大时窗口会短暂无响应（进度条靠 `processEvents` 刷新） |
| 批量不读写工程 | 只按模板/参数切页排版，不涉及片段编辑与页面列表 |
| 每个文件共用同一模板 | 不支持逐文件不同模板 |
| 模板只存版式 | 不含片段/页面结构；`trim` 仅作为 GUI 新片段默认值 |
| 输出名冲突 | 自动加 `-2`、`-3` 后缀，不覆盖已有文件 |
| 缩略图缓存按内容签名 | 内容相同的页共用同一缩略图（复制页即如此）；不同工程但内容相同也会复用 |
| 插入指示线仅为页面板 | 源页树仍由 Qt 默认指示器处理 |
| 其它 | 沿用 V1.7 的限制（注释/跨页、换页只交换等） |

---

## 10. 本轮修掉的问题

1. **版式模板下拉与实际参数不一致**：模板下拉默认选中第一项但未应用，会误导。加入「（当前版式）」占位项，用户选择后才应用。
2. **批量失败时的编码**：CLI 汇总在 GBK 控制台可读，但管道捕获需按 GBK 解码；测试与文档统一用 `encoding="gbk"` 读取。
3. **页面缩略图整份重渲染**：改为内容签名 + 单页渲染，只更新变化页。
4. **源页排序不可撤销**：历史快照增加页顺序。
