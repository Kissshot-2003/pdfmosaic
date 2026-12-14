# 迁移说明：PDFCut → PDFMosaic（V2.2.0）

V2.2 起工具更名为 **PDFMosaic**（原 PDFCut）。功能不变：仍是矢量切割/重组 PDF。
本文件说明旧工程、旧命令、旧 exe 与自定义模板如何过渡。

---

## 1. 工程文件（`.pdfcut` → `.pdfmosaic`）

- 新保存的工程扩展名为 **`.pdfmosaic`**，JSON 内 `app` 字段为 `pdfmosaic`、`appVersion` 为 `2.2.0`。
- 旧 `.pdfcut` 工程**可以直接打开**（`app: "pdfcut"` 也接受，不会报错）。
- 打开旧工程后保存时：
  - 提示「该工程是更名前保存的 .pdfcut 文件」；
  - 默认另存为同目录下的 `原文件名.pdfmosaic`；
  - **不会覆盖原 `.pdfcut` 文件**，可继续保留旧文件。
- 打开对话框与拖拽同时接受 `*.pdfmosaic` 与 `*.pdfcut`。
- 工程 JSON 结构（`schemaVersion: 3`）未变，旧工程无需手工转换。

---

## 2. 命令行

| 旧 | 新 |
|---|---|
| `PDFCut.exe cut ...` | `PDFMosaic.exe cut ...` |
| `python -m pdfcut ...` | `python -m pdfmosaic ...` |
| `python pdfcut.py ...` | `python pdfmosaic.py ...` |
| `python -m pdfcut gui` | `python -m pdfmosaic gui` |

- 根目录的 `pdfcut.py` 保留一个版本的兼容 shim：
  先打印 `PDFCut 已更名为 PDFMosaic，请改用 python -m pdfmosaic`，再把参数转发给 `pdfmosaic.cli.main`；
  不会静默失败。
- `pdfmosaic` 包的 `--version` 输出为 `pdfmosaic 2.2.0`。
- 旧 Python 包名 `pdfcut` 已不存在；请更新脚本里的 `import pdfcut` / `from pdfcut ...` 为 `pdfmosaic`。

---

## 3. 旧 exe

- `dist\PDFCut.exe`（V2.0 / V2.1）不再更新；新版本只发布 `dist\PDFMosaic.exe`。
- 旧 exe 仍能打开并保存 `.pdfcut` 工程；升级后同一工程可用新 exe 打开并另存为 `.pdfmosaic`。
- 快捷方式、批处理脚本中引用 `PDFCut.exe` 的地方请改为 `PDFMosaic.exe`。

---

## 4. 自定义模板

- 用户模板目录由 `%APPDATA%\pdfcut\templates` 改为 `%APPDATA%\pdfmosaic\templates`。
- 如需沿用旧模板，把旧目录中的 `.json` 复制到新目录即可（格式未变）。
- 内置模板（`a4-2x2`、`a4-3x3`、`a4-2x1`、`a3-4x4`、`a4-10up`）随新版本自带。

---

## 5. 兼容期

- `pdfcut.py` shim 与 `.pdfcut` 读取兼容计划保留一个版本（V2.2），后续版本可能移除；
  请尽快把脚本与工程切换到新名称。
- 文档方面，`docs/VERIFY-*.md` 等历史验证记录保留当时的 `pdfcut/PDFCut` 名称，不再回改。
