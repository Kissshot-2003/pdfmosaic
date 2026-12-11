# V1 验证记录（VERIFY-V1）

V1 = PySide6 GUI MVP（固定网格 + 框选多区域），导出复用 V0 的 `planning` / `engine`。

- 系统：Windows（win32 64-bit）
- Python：3.14.8
- PyMuPDF：1.28.0
- **PySide6：6.11.1 / Qt 6.11.1**（`import PySide6` 正常，无需更换 Python 版本）
- 项目根：`D:\通用项目\pdf-cut-layout`
- 控制台编码：`PYTHONIOENCODING=utf-8`

---

## 1. 启动方式

```powershell
python -m pdfcut gui                                    # 空白启动
python -m pdfcut gui samples\sample.pdf samples\extra.pdf   # 直接加载
python -m pdfcut.gui                                    # 等价入口
```

`gui` 子命令内部延迟导入 PySide6：未安装时只影响 GUI，`cut/preview/info` 不受影响。

---

## 2. GUI 自动冒烟（offscreen）

```powershell
$env:QT_QPA_PLATFORM="offscreen"
python tests\gui_smoke.py
```

```
[PASS] 拖拽 PDF 到窗口后加载：实际 2
[PASS] 加载 2 个文件：实际 2
[PASS] 可用页数 3：实际 3
[PASS] 窗口标题：pdfcut V1 — 2 个文件 / 3 页 · 0 个片段
[PASS] 画布已切换到首页
[PASS] 框选生成 3 个片段：实际 3
[PASS] clip 等于框选矩形（pt，左上原点）：(20.0, 20.0, 260.0, 220.0)
[PASS] Ctrl+Z 撤销后剩 2 个：实际 2
[PASS] 补回第 3 个片段：实际 3
[PASS] 版式有效：269.6 × 392.9 pt
[PASS] 预计 1 页：1 页（3 片段 / 每页 4 格）
[PASS] 窗口截图成功：1440x900
[PASS] 截图已保存：D:\通用项目\pdf-cut-layout\out\gui-main.png
[PASS] 边距过大被拦截并提示：边距过大：2×margin=600pt 已超过纸张短边 595.28pt（A4）
[PASS] 非法版式时导出按钮禁用
[PASS] 恢复合法版式
[PASS] 下移改变片段顺序
[PASS] 撤销恢复原顺序
[PASS] 删除片段：实际 2
[PASS] 撤销删除：实际 3
[PASS] 导出文件存在：D:\通用项目\pdf-cut-layout\out\gui-smoke.pdf
[PASS] 导出页数 = ceil(3/4) = 1：实际 1
[PASS] 页面尺寸 A4：595.28x841.89pt
[PASS] 可提取文字：113 字符
[PASS] 输出包含各片段独有文字：TOK-A1、TOK-B2
[PASS] 片段增至 5 个：实际 5
[PASS] 5 片段 / 2x2 → 2 页：实际 2
[PASS] 鼠标拖拽框选（真实事件链）：实际 6
[PASS] 框选片段绑定到当前页（第 2 页）：page_index=1

全部通过
```

覆盖内容：

| 分组 | 验证点 |
| --- | --- |
| 加载 | 拖拽 `QDropEvent` 进入窗口、文件对话框路径共用 `load_files`、页数统计 |
| 坐标 | 框选矩形 `(20,20,240,200)` → clip `(20.0,20.0,260.0,220.0)`，单位 pt、左上原点 |
| 交互 | `QTest` 真实鼠标 press→move→release 生成片段；片段绑定当前页 |
| 撤销 | 撤销框选、撤销删除、撤销移动 |
| 版式 | margin=400 被拦截并显示原因、导出按钮禁用；恢复后可用 |
| 导出 | 3 片段 / 2x2 → 1 页；尺寸 A4；可提取文字；含各片段独有标记 |
| 分页 | 5 片段 / 2x2 → 2 页 |

产物：

- `out\gui-smoke.pdf`：3 片段 → 1 页
- `out\gui-smoke-5frag.pdf`：5 片段 → 2 页
- `out\gui-main.png`：窗口截图（offscreen）

---

## 3. 验收用例：两文件、3 片段、A4 2x2

操作（与 `tests\gui_smoke.py` 第 2–8 步一致，等价于手工操作）：

1. 打开 `samples\sample.pdf`（2 页）与 `samples\extra.pdf`（1 页）；
2. 选中 `sample.pdf` 第 1 页；
3. 框选 3 个矩形：`(20,20)-(260,220)`、`(320,60)-(520,300)`、`(60,480)-(260,780)`；
4. 版式 A4、网格 2×2、margin 24pt、gap 8pt；
5. 导出。

导出结果（`python -m pdfcut info out\gui-smoke.pdf`）：

```
文件：D:\通用项目\pdf-cut-layout\out\gui-smoke.pdf（8968 字节）
页数：1
  第1页 595.28x841.89pt rotation=0 文字 113 字符 图片 1 矢量 27 | 左上 Q1 第1页 · 纵向切块测试 中文提取验证：块级切割重组 TOK-A1 第1页 · 文字保真 中文提取验证：块级切割重组 TOK-B2 第1页 · 图片
```

- 页数：`ceil(3 / 4) = 1` ✓
- 尺寸：595.28 × 841.89 pt（A4）✓
- 文字仍可提取（含中文），图片仍是图片对象，矢量 27 条 ✓
- 3 个片段按列表顺序填入行优先格子 `(0,0) (0,1) (1,0)` ✓

多页用例（5 片段）：

```
文件：D:\通用项目\pdf-cut-layout\out\gui-smoke-5frag.pdf（9820 字节）
页数：2
  第1页 595.28x841.89pt rotation=0 文字 159 字符 图片 1 矢量 36 | ...
  第2页 595.28x841.89pt rotation=0 文字 0 字符 图片 1 矢量 9
```

（第 2 页只有第 5 个片段——图片区域，所以文字为 0 属正常。）

---

## 4. 截图

| 文件 | 说明 |
| --- | --- |
| `docs\gui-main.png` | **真实 windows 平台**启动后 `win.grab()`，1400×880（已提交到仓库） |
| `out\gui-main.png` | offscreen 平台同一场景截图，1440×900（冒烟产物） |

截图中可见：左侧 2 个文件 / 3 页（含缩略图与尺寸）、中间页面上的 3 个橙框片段（带序号）、右侧片段列表（缩略图 + 来源 + `240×200 pt` 等）、版式面板（A4 / 2×2 / 24pt / 8pt / 单元格 269.6×392.9 / 预计 1 页）、底部状态栏。

真实平台启动命令（无需人工操作，1.2 秒后自动截图退出）：

```powershell
python tests\_tmp_real_gui.py
# saved: True ...\out\gui-main-windows.png platform: windows
```

> 该临时脚本仅用于生成截图，验证后已删除；同一场景可由 `tests\gui_smoke.py` 复现。

---

## 5. V0 无回归

```powershell
python tests\smoke.py
# 18/18 个用例通过

python -m pdfcut cut samples\sample.pdf --cut 2x2 --layout 2x2 --paper A4 --margin 24 --gap 8 `
    -o out\sample-2x2-A4.pdf --dump-plan out\sample-2x2-A4.plan.json
python tests\verify.py --output out\sample-2x2-A4.pdf --plan out\sample-2x2-A4.plan.json
# 结果：全部 17 项通过
```

V0 输出与 V1 前一致：8 片段 → 2 页 A4，每页 595.28×841.89pt、167 字符、图片 1、矢量 36。

---

## 6. 已知限制（V1）

| 限制 | 说明 |
| --- | --- |
| 片段不能拖动/缩放/旋转 | V1 只做框选 + 列表排序，位置由网格决定（`fit` 等比居中） |
| 无工程文件 | 关闭前未导出会提醒，但不能保存/回读片段列表 |
| 不支持单文件关闭 | 只能「关闭全部文档」（避免 `doc_index` 重排） |
| 框选必须完全落在当前页内 | 超出页面的部分被裁剪；小于 4pt 的拖动被忽略 |
| 大数据量 | 页面位图按 150dpi 渲染当前页；片段缩略图有缓存，数千片段时列表刷新会变慢 |
| 注释/表单/链接/书签 | 继承 V0 限制，不随内容复制（导入时提示） |
| 撤销粒度 | 每次增删/移动/清空为一步（快照栈，最多 100 步），不支持重做 |

---

## 7. 实现中修正的问题

1. **offscreen 中文字体缺失**：`QT_QPA_PLATFORM=offscreen` 下默认字体缺中文字形，截图全是方块。改为启动时 `QFontDatabase.addApplicationFont` 加载 `msyh.ttc`（找不到则退回系统字体），真实平台与 offscreen 均正常。
2. **拖拽事件被画布拦截**：`QGraphicsView` 占据大部分窗口，拖拽 PDF 到画布区域时需由主窗口处理。已验证 `QDropEvent` 到 `MainWindow.dropEvent` 的路径（冒烟第 1 项）。
3. **移动/删除后按钮状态不同步**：`_move_fragment` / `_remove_fragment` 之后补调 `_update_actions()`。
4. **切页残留橡皮筋引用**：`show_hint()` 现在同时清空 `_rubber` / `_origin`，避免指向已删除的场景项。
5. **左侧页项文字被截断**：树最小宽度 280、splitter 初始 320，页项文字改为 `第N页 · 宽×高`，并补 tooltip。
