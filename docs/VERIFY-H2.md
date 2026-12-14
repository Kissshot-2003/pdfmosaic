# H2 修复验证：超大页面渲染保护

- 项目根：`D:\通用项目\pdf-cut-layout`
- 基线提交：`100b4b8`（H1 已修）
- 环境：Windows win32 64-bit / Python 3.14.8 / PySide6 6.11.1 / PyMuPDF 1.28.0
- 结论：已修复。页面位图渲染统一走 `safe_render_page()`，按 32 MP / 单边 16000 px 预算自动降 DPI；
  渲染异常梯度降级后返回灰底占位图，`select_page` / `_on_tree_clicked` 捕获全部异常，
  点击超大页不崩溃、有提示，可继续切换到其它页。导出路径未变（矢量）。

---

## 1. 问题（实测）

- 20000×20000 pt 页，`page.get_pixmap(dpi=150)` 抛
  `FzErrorLimit: Overly large image`；`select_page()` 只捕获 `PdfCutError`，
  异常从 `_on_tree_clicked` 逃出进入 Qt 事件循环 → 点击页面无反应、无提示。
- 8000×4000 pt 页在 150 dpi 下约 139 MP，RGB 约 417 MB；6000×3000 约 223 MB。图纸类页面接近风险区。
- 另发现 `fitz.Page.get_pixmap(dpi=...)` 只接受 `int`，传 float 会抛 `TypeError`。

---

## 2. 修复内容

### 2.1 统一安全渲染（`pdfcut/gui/thumbs.py`）

- `MAX_PIXELS = 32_000_000`、`MAX_SIDE = 16_000`；
- `fit_dpi()` 按页面宽高把请求 DPI 压到预算内（像素总数 + 单边）；
- `safe_render_page(page, dpi)`：
  1. 先按预算降 DPI（例如请求 150 → 实际 20/72）；
  2. `get_pixmap` 失败（含 `MemoryError` / `FzErrorLimit`）按 `96/72/48/24/12` 梯度降级；
  3. 全部失败返回按页面比例生成的 640px 灰底占位图「页面过大」，`RenderInfo.ok=False` 并保留错误信息；
- `QPixmap` 由 `pix.samples_mv` 零拷贝构造 `QImage` 再 `fromImage`，避免多复制一份像素
  （32 MP 时额外省约 96 MB）。
- `page_pixmap()` 与 `fragment_pixmap()` 内部都走 `safe_render_page()`；
  超大页/异常 clip 的片段缩略图回退占位图。

### 2.2 调用方

- `MainWindow.select_page()`：改用 `safe_render_page`，外层再 `try/except Exception` 兜底；
  - 成功但降级：状态栏提示实际 DPI、像素数、内存估算；
  - 全失败：显示占位图并提示「页面过大…已显示占位图」；
  - 页面不存在：状态栏提示，不弹阻塞对话框。
- `_on_tree_clicked()`：`try/except Exception`，异常只转成状态栏提示，绝不逃出 Qt 槽。
- `_page_thumb()`：直接调用 `safe_render_page`，失败返回 `None`（不抛异常）。
- `_fragment_thumb()`：捕获 `Exception`（原只捕获 `PdfCutError`）。
- 导出路径未改动：仍是 `show_pdf_page` 矢量复制，不做栅格化。

---

## 3. 实测数据

### 3.1 渲染结果

| 页面 | 请求 DPI | 实际 DPI | 像素 | 像素数 | 内存估算（RGB） | 耗时 |
|---|---|---|---|---|---|---|
| 20000×20000 pt | 150 | **20.0** | 5556×5556 | **30.9 MP** | 约 88 MB | 0.11 s |
| 8000×4000 pt | 150 | **72.0** | 8000×4000 | **32.0 MP** | 约 92 MB | 0.12 s |

- 20000 页：积分上限后约 20 dpi，四角大字可辨；细线/小字会明显模糊。
- 8000×4000 页：72 dpi，A4 大小文字清晰可读；单张位图 32.0 MP = 预算上限。
- 模拟 `FzErrorLimit`（假页面全部抛异常）：`ok=False`，返回 640×640 占位图，
  `message = "RuntimeError: FzErrorLimit: Overly large image (simulated)"`。

### 3.2 GUI 行为

```
H2 20000×20000 页按预算渲染：dpi=20.0 px=5556×5556 30.9MP 88MB
H2 8000×4000 页按预算渲染：dpi=72.0 px=8000×4000 32.0MP 92MB
H2 点击超大页后仍可选中并有画布
H2 超大页状态栏提示：页面较大，已按 20.0 dpi 渲染（5556×5556 像素，约 88 MB）
H2 可从超大页切回正常页：current=2
H2 超大页缩略图在保护下生成：96x96
H2 超大页片段缩略图非空：72x82
H2 渲染失败返回占位图并保留错误：640x640 RuntimeError: FzErrorLimit: ...
H2 渲染异常被 _on_tree_clicked 捕获
H2 异常路径有状态栏提示：无法显示页面：boom-render
```

---

## 4. 新增回归用例（`tests/gui_smoke.py` 第 31 组）

- 自造 `20000×20000 / 8000×4000 / A4` 三页 PDF；
- 断言两页渲染 `ok` 且 `pixels <= MAX_PIXELS`，记录实际 DPI/像素；
- 通过 `_on_tree_clicked` 点击超大页：`current_page`/`canvas.page` 正确、位图非空、状态栏有提示；
- 切回正常页仍可正常显示；
- `_page_thumb` 与 `_fragment_thumb` 在超大页上可用；
- 模拟全部渲染失败：占位图 640×640、错误信息保留；
- 模拟 `select_page` 抛异常：`_on_tree_clicked` 不抛出且状态栏有提示。

## 5. 测试结果

| 测试 | 结果 |
|---|---|
| `python tests\gui_smoke.py` | **203 项 PASS**，0 失败（原 188 + 15） |
| `python tests\smoke.py` | **25/25** 用例通过 |
| `python tests\verify.py ...` | **23 项**通过 |

---

## 6. 已知限制

- 32 MP 预算下，20000×20000 pt 页只有约 20 dpi，画布可读性有限；需要更高清晰度时要放大查看（当前无按视口分块渲染）。
- 画布是整页缩放的位图，超大页缩放后局部仍模糊；缩略图按 96px 宽渲染不受影响。
- 渲染失败时显示占位图，用户仍可在该页创建片段（clip 按显示坐标），但无法据此精确对准内容。
- `dist\PDFCut.exe` 未重建，仍含 H2 修复前的行为。
