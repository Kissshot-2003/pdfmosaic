# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 与
[Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [2.3.0] - 2026-12-16

### Added

- 注释/链接/表单/书签复制（默认开启）：复制落在片段内的注释（Highlight/Text/FreeText/
  Square/Circle/Line/Stamp 等）、URI/文件/内部链接与表单控件，坐标随裁剪/缩放/旋转映射；
  书签重映射到包含源页的第一个输出页，无法映射的丢弃并警告。CLI `--no-annotations` 可关闭。
  smoke 新增 `copy-annotations` / `no-annotations` 用例。
- 跨页裁切（纵向连续条带）：JSON 中 `clip` 的 y 可超过页高（从起始页顶部连续累加，跨页后接
  下一页顶部，垂直拼接到同一输出块）；新增 CLI `--span PAGE:X0,Y0,X1,Y1`；超出文档末尾截断并
  警告，`y1` 恰在页边界按单页处理。`--dump-plan` 写出只读 `spans` 字段，`verify.py` 支持逐段
  核对文字。smoke 新增 `cross-page-json` / `cross-page-boundary` / `cross-page-truncate` /
  `cross-page-span-option`。GUI 暂未提供跨页选择（计划在画布拖出条带）。
- 批量并行：`batch --jobs N`（默认 `min(文件数, CPU 数)`，`--jobs 1` 串行）。进程池并行（PyMuPDF
  受 GIL 限制，线程池难加速；进程池不可用时回退线程池），每个文件独立打开/写出，输出路径预先
  分配避免覆盖，结果按输入顺序汇总，错误文件不影响其它文件；`--merge`/`stop_on_error` 保持串行。
  smoke 新增 `batch-jobs-1` / `batch-jobs-4`（逐页文字+像素一致）与并行下的失败隔离。
- Windows 版本资源（`version_info.txt` + `PDFMosaic.spec` `version=`）：
  `ProductName=PDFMosaic`、`FileVersion`/`ProductVersion=2.3.0`、
  `FileDescription=PDFMosaic - PDF block cut and reflow tool (vector output)`、
  `LegalCopyright` 注明 AGPL-3.0-or-later。
- smoke 新增异常输入用例：损坏 PDF（`error-corrupt-pdf`）与 0 页 PDF（`error-zero-page-pdf`）。

### Changed

- 打包瘦身（`PDFMosaic.spec`）：排除未使用的 Qt 模块（Quick/Qml/Network/Pdf/Svg/
  OpenGL/VirtualKeyboard 及其插件、翻译）、PyMuPDF 可选 Python 依赖
  （lxml/fontTools/brotli/zopfli）与 PATH 误采的 OpenSSL DLL；禁用 UPX。
  exe 由 76,371,990 → 46,264,836 字节（-39.4%），冷启动中位数 2.66s → 1.59s（2.2.0 构建基线对比）。
- 移除 `tests/verify.py` 中未使用的占位函数。

### Fixed

- 加密 PDF 的错误提示由「V0 不支持加密文档」改为「当前不支持加密文档」。

## [2.2.0] - 2026-12-14

### Changed

- 项目更名为 **PDFMosaic**（原 PDFCut）：包名 `pdfmosaic`、`PDFMosaic.exe`、图标
  `assets/PDFMosaic.ico`、窗口标题 `PDFMosaic V2.2`、`--version` 输出 `pdfmosaic 2.2.0`。
- 工程文件默认扩展名改为 `.pdfmosaic`；工程内 `app` 字段写 `pdfmosaic`。
- `gui` 子命令现在也可直接打开 `.pdfmosaic` / `.pdfcut` 工程文件。

### Added

- `LICENSE`（AGPL-3.0）与 `THIRD-PARTY-NOTICES.md`（PyMuPDF/MuPDF、PySide6/Qt LGPL、
  Python、PyInstaller 打包例外、图标来源、onefile 与 Qt 替换限制）。
- 「关于」对话框显示许可与第三方声明位置。
- 旧 `.pdfcut` 工程兼容：可直接打开，保存时提示并另存为 `.pdfmosaic`，不覆盖原文件。
- `pdfcut.py` 兼容入口：打印更名提示后转发到 `pdfmosaic.cli.main`。
- `docs/MIGRATION.md`（旧工程/旧命令/旧 exe 过渡）、`docs/RENAME-CHECKLIST.md`（目录改名清单）。
- `CHANGELOG.md`、`CONTRIBUTING.md`、`SECURITY.md`、`.gitattributes`、GitHub CI 与 issue 模板。

### Fixed

- PowerShell 直调 windowed exe 时 `--version` / 错误输出丢失：改为检查 stdout 句柄，
  无效时 `AttachConsole` 并重开 `CONOUT$`（不破坏 cmd 重定向）。
- 超大页状态栏提示被常驻状态覆盖：新增临时消息保护窗口，超时后恢复。
- 测试不再覆盖受版本控制的 `samples/*.pdf`：样例生成到 `out/test-samples/`。

## [2.1.0] - 2026-12-13

### Added

- `gui/thumbs.py::safe_render_page()`：位图渲染 32 MP / 单边 16000 px 预算，自动降 DPI，
  异常按 96/72/48/24/12 梯度降级，最终返回灰底占位图。
- 撤销/重做：版式（纸张/网格/边距/间距）进入历史；新增 `Ctrl+Shift+Z` / `Ctrl+Y` 重做。
- `tests/verify.py` 检查项 G：旋转页归一化后与源页逐像素一致。

### Fixed

- **B1**：`/Rotate` 90/270 的页在归一化时只复制半页。改用 `insert_pdf` +
  `remove_rotation()`，内容按显示方向物理重排，与源页 `get_pixmap()` 逐像素一致。
- **H1**：改网格后撤销会留下越界片段、导出静默丢弃。版式随历史恢复，恢复后 reflow。
- **H2**：超大页面渲染异常冒到 Qt 槽、点击无反应。统一安全渲染并捕获所有渲染异常。
- 版式变化现在会置 dirty，关闭窗口时提示保存。

## [2.0.0] - 2026-12-11

### Added

- 打包为单文件 `PDFCut.exe`（PyInstaller onefile + windowed，无控制台），支持
  `gui / cut / batch / preview / info` 子命令透传。
- 应用图标（`assets/`）与 `docs/USER-GUIDE.md` 用户指南。
- `PDFCut.spec`：固定图标、`templates/`、`assets/` 数据与排除模块，可复现构建。

## [1.9.0] - 2026-12

### Added

- 页内微调：片段 `offset_dx/offset_dy` 偏移与 `scale` 缩放（0.2–3.0），导出与预览共用。
- 可编辑拼版预览：拖动移动、方向键微调、四角等比缩放、吸附、双击重置。
- 越界片段按纸张裁剪；状态栏与预览提示超出页面数量。

## [1.8.0] - 2026-12

### Added

- 版式模板（内置 `a4-2x2`、`a4-3x3`、`a4-2x1`、`a3-4x4`、`a4-10up`），支持另存自定义模板。
- GUI/CLI 批量切割、合并输出、失败不中断。

## [1.7.0] - 2026-12

### Added

- 显式输出页：复制页、插入空白页、删除、排序、片段换页、源页拖动排序。
- 工程文件（`.pdfcut`）保存显式页面结构（schema 2/3）。

## [1.6.0] - 2026-12

### Added

- 片段拖动与 8 手柄缩放、方向键微调、吸附（页面边/中心线/其它片段）。
- 旋转后裁剪留白、缺文件重新定位对话框。

## [1.5.0] - 2026-12

### Added

- 工程文件（`.pdfcut`）保存/打开、移除文档（可撤销）、片段旋转、手动目标格、拼版预览。

## [1.0.0] - 2026-12

### Added

- PySide6 图形界面：固定网格 + 框选任意矩形，实时预览与矢量导出。
- 多文件输入、撤销栈、页面缩略图。

## [0.1.0] - 2026-12

### Added

- V0 CLI：均分切割、JSON 自定义矩形、批量处理、输出自检
  （页数/尺寸/文字/边界/未栅格化）。
