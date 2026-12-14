# 第三方组件与许可声明（THIRD-PARTY-NOTICES）

- 项目：PDFMosaic
- 版本：2.2.0
- 版权：Copyright (C) 2026 PDFMosaic contributors
- 项目许可：GNU Affero General Public License v3.0 或更高版本（AGPL-3.0-or-later），全文见 [`LICENSE`](LICENSE)
- SPDX-License-Identifier: `AGPL-3.0-or-later`

本文件说明 `PDFMosaic.exe`（onefile 打包产物）中包含的第三方组件及其许可义务。
分发 exe 时请把本文件与 `LICENSE` 一起随附。

---

## 1. 组件清单

| 组件 | 本版本使用的版本 | 许可 | 版权/来源 |
|---|---|---|---|
| PyMuPDF（Python 绑定） | 1.28.0 | AGPL-3.0 | Artifex Software, Inc.，<https://pymupdf.readthedocs.io/> |
| MuPDF（PDF 渲染/解析库） | 1.29.0 | AGPL-3.0 | Artifex Software, Inc.，<https://mupdf.com/> |
| PySide6（Qt for Python 绑定） | 6.11.1 | LGPL-3.0（另有 GPL/商业授权可选） | The Qt Company / Qt Project，<https://doc.qt.io/qtforpython-6/> |
| Qt（Qt 6 运行库） | 6.11.1 | LGPL-3.0 | The Qt Company，<https://www.qt.io/> |
| Python 解释器 | 3.14.8 | PSF-2.0 | Python Software Foundation，<https://www.python.org/> |
| PyInstaller（打包工具） | 6.22.3 | GPL-2.0-or-later，附 bootloader 例外 | <https://pyinstaller.org/> |
| 应用图标 | 本项目自制 | 随项目 AGPL-3.0 | 由 `assets/make_icon.py` 生成，未使用第三方素材 |

其他间接依赖（如 PySide6 内的 Qt 插件、OpenSSL、zlib 等）随各自发行包提供，
其许可文本见对应组件的发行说明；它们不改变本项目的 AGPL-3.0 许可。

---

## 2. onefile exe 与分发义务

`dist\PDFMosaic.exe` 由 PyInstaller 以 **onefile** 模式打包，运行时会把以下内容解压到临时目录：

- Python 解释器与标准库；
- `pdfmosaic` 包全部模块；
- PyMuPDF / MuPDF 二进制；
- PySide6 / Qt 运行库与插件；
- `templates/` 与 `assets/` 数据。

因此，**分发该 exe 即同时在分发上述组件**。分发时你必须：

1. 随附本文件 `THIRD-PARTY-NOTICES.md` 与 [`LICENSE`](LICENSE)（AGPL-3.0 全文）；
2. 按 AGPL-3.0 提供**本项目的完整对应源码**（含你修改过的版本），获取方式见第 4 节；
3. 保留版权、许可与无担保声明，不得附加额外限制。

> 说明：本程序自身不含网络服务端功能；AGPL-3.0 第 13 条（远程网络交互）在当前功能下不额外触发，
> 但若你修改后通过网络向用户提供功能，仍需按第 13 条提供对应源码。

---

## 3. Qt / PySide6 的 LGPL 合规

PySide6 与 Qt 以 **LGPL-3.0** 分发（也可向 The Qt Company 购买商业授权）。LGPL 要求：

- 允许接收者**替换或重新链接 Qt 库**；
- 随附 LGPL 文本与 Qt 版权声明（见第 5 节链接）；
- 若修改 Qt 本身，需按 LGPL 公开修改。

**onefile 打包的现实限制（如实说明）**：

- exe 是自解压的单文件，Qt DLL 每次启动解压到临时目录，用户**不能直接替换**其中的 Qt DLL；
- 如需替换 Qt 库，需要：
  1. 使用本项目源码重新构建（`PDFMosaic.spec`），或
  2. 改用 PyInstaller `onedir` 模式分发（Qt DLL 以独立文件存在，可直接替换），或
  3. 使用自定义的 Qt 构建重新打包。
- 因此，onefile 分发时“可替换 Qt 库”的能力依赖于**提供源码与可复现的构建方式**；
  本项目已提供完整源码、`PDFMosaic.spec` 与构建说明（README 第 13 节），接收者可自行重建。
- 本项目的代码以 AGPL-3.0 发布，与 LGPL-3.0 的 Qt 组合分发不冲突；AGPL 的义务（提供本项目源码）
  与 LGPL 的义务（可替换 Qt、随附 LGPL 声明）需要同时满足。

Qt 与 PySide6 的许可文本与源码：

- Qt 许可：<https://www.qt.io/licensing/>
- Qt 源码：<https://code.qt.io/cgit/qt/>
- PySide6 源码：<https://code.qt.io/cgit/pyside/pyside-setup.git/>

---

## 4. 对应源码获取

- 本项目源码：由分发者提供仓库地址或随附源码包（与所分发 exe 完全对应的版本）。
  若你是从源码构建的，请把构建时使用的提交号写入发布说明。
- PyMuPDF / MuPDF 源码：
  - PyMuPDF：<https://github.com/pymupdf/PyMuPDF>
  - MuPDF：<https://git.ghostscript.com/?p=mupdf.git>（或 Artifex 官方发布页）
- Qt / PySide6 源码：见第 3 节链接。
- Python 源码：<https://www.python.org/downloads/source/>
- PyInstaller 源码：<https://github.com/pyinstaller/pyinstaller>

若以二进制分发且不随附源码，可提供**有效期不少于三年的书面报价**，按 AGPL-3.0 第 6(b) 条
向接收者提供对应源码；或按第 6(d) 条提供等价的网络获取方式。

---

## 5. PyInstaller 打包例外

PyInstaller 自身以 GPL-2.0-or-later 发布，但其 **bootloader 带有明确例外**：
允许将用 PyInstaller 打包的程序以任何许可分发（包括专有许可）。
因此使用 PyInstaller 打包不会使本项目被迫采用 GPL；本项目仍按 AGPL-3.0 发布。
例外全文见 PyInstaller 发行包中的 `COPYING.txt`。

---

## 6. 图标与素材

- `assets/PDFMosaic.ico`、`assets/PDFMosaic.png` 由 `assets/make_icon.py`（Pillow 绘制）生成，
  为本项目自制，随项目按 AGPL-3.0 发布，不包含第三方图标素材。
- `samples/` 下的测试 PDF 与图片由 `tests/make_sample.py` 生成，仅用于测试。

---

## 7. 商业授权提示

如果不愿遵守 AGPL-3.0（例如闭源商业分发），必须：

1. 向 **Artifex Software** 购买 PyMuPDF / MuPDF 的商业授权（<https://artifex.com/licensing/>）；
2. 处理 Qt / PySide6 的 LGPL 合规，或向 The Qt Company 购买商业授权；
3. 保留本文件与相应许可声明，并按各商业授权条款分发。

以上不构成法律意见；正式分发前请咨询专业法律顾问。
