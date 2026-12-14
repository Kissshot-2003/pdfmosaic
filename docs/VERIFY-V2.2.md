# V2.2 验证记录（VERIFY-V2.2）

V2.2：PDFCut 更名为 **PDFMosaic**，版本 2.2.0，工程扩展名改为 `.pdfmosaic`（兼容旧 `.pdfcut`），
重建 exe 并用真实程序验证。

- 系统：Windows（win32 64-bit）
- Python：3.14.8 / PyMuPDF：1.28.0（MuPDF 1.29.0）/ PySide6：6.11.1
- PyInstaller：6.22.3
- 项目根：`D:\通用项目\pdf-cut-layout`（目录名保持不变）
- 基线提交：`e6b6a02`

---

## 1. 包名与入口

| 项 | 值 |
|---|---|
| 包名 | `pdfmosaic`（原 `pdfcut`） |
| 模块入口 | `python -m pdfmosaic`、`python pdfmosaic.py` |
| 旧入口 shim | `pdfcut.py`：打印「PDFCut 已更名为 PDFMosaic，请改用 python -m pdfmosaic」后转发 |
| 图标 | `assets/PDFMosaic.ico`（原 `PDFCut.ico`，PNG 同步改名） |
| spec | `PDFMosaic.spec`（入口 `pdfmosaic.py`，name/icon 已更新） |
| 版本 | 包 `__version__` = GUI `APP_VERSION` = 2.2.0；窗口标题 `PDFMosaic V2.2` |

`--version` 输出：

```
pdfmosaic 2.2.0
```

### 残留搜索

```powershell
Select-String -Path *.py,*.spec,*.md,tests\*.py,pdfmosaic\*.py,pdfmosaic\gui\*.py,assets\* `
    -Pattern "pdfcut|PDFCut" -CaseSensitive:$false
```

结果仅剩：

- `pdfcut.py`（兼容 shim，允许）；
- `docs/` 下的历史 VERIFY 文档（允许保留历史名）；
- `docs/MIGRATION.md`（允许）；
- `project.py` 的 `LEGACY_EXTENSION` / `LEGACY_APP_IDS`、`mainwindow.py` 的旧扩展名兼容与提示文案
  （功能所需）；
- `tests/gui_smoke.py` 的旧工程兼容用例（功能所需）；
- README / USER-GUIDE 的历史版本说明与迁移提示（说明历史与兼容，非产品名残留）。

---

## 2. 旧工程兼容

- `.pdfcut` 工程可直接打开（`app: "pdfcut"` 亦接受），状态栏提示
  「已打开旧版 .pdfcut 工程（保存时将另存为 .pdfmosaic，原文件不变）」。
- 保存时弹「旧工程另存为」提示，路径自动换成同目录 `*.pdfmosaic`，**原 `.pdfcut` 不覆盖**。
- 新工程写 `app: "pdfmosaic"`、`appVersion: "2.2.0"`。
- gui_smoke 新增用例：
  - 用 `out/gui-smoke.pdfcut` 打开成功（片段恢复）；
  - `_as_project_path()` 把旧路径规范为 `gui-smoke.pdfmosaic`；
  - 保存后原 `.pdfcut` 大小不变；重开 `.pdfmosaic` 后 `document_key` 与打开旧工程时一致；
  - 新工程 `app=pdfmosaic`、`appVersion=2.2.0`。

GUI 截图 `docs/gui-v22-legacy-save.png` 可见「旧工程另存为」提示与另存文件名。

---

## 3. 重建

```powershell
Remove-Item -Recurse -Force build, dist
pyinstaller --noconfirm PDFMosaic.spec
```

```
65295 INFO: Build complete! The results are available in: D:\通用项目\pdf-cut-layout\dist
```

| 项 | 值 |
|---|---|
| 产物 | `dist\PDFMosaic.exe` |
| 体积 | **76,368,208 字节（约 72.83 MiB）** |
| 模式 | onefile + windowed |
| 构建耗时 | **65.8 秒** |

首次启动（onefile 解压）：

| 场景 | 耗时 |
|---|---|
| `PDFMosaic.exe --version` | **2.22 s** |
| 首次 `batch`（含解压） | **3.07 s** |
| GUI 主窗口出现 | **3.9 s** |

---

## 4. exe 实测

### 4.1 版本

```powershell
cmd /c "dist\PDFMosaic.exe --version > out\v22-version.txt 2>&1"
```

```
pdfmosaic 2.2.0   (exit 0)
```

### 4.2 旋转页四角文字（B1 回归）

```powershell
Start-Process .\dist\PDFMosaic.exe -ArgumentList 'batch','samples\rotated-corners.pdf',
    '--cut','1x1','-o','out\v22-rot' -Wait -PassThru
```

```
exit=0  first_run=3.07s
rotated-corners-cut.pdf  3787 bytes
pages 4
p1 missing []
p2 missing []
p3 missing []
p4 missing []
```

### 4.3 常规批量

```powershell
Start-Process .\dist\PDFMosaic.exe -ArgumentList 'batch','samples\sample.pdf',
    'samples\extra.pdf','--template','a4-2x2','-o','out\v22-batch' -Wait -PassThru
```

```
exit=0
sample-cut.pdf pages 2  expect 2
extra-cut.pdf  pages 1  expect 1
```

### 4.4 GUI 截图

```powershell
Start-Process .\dist\PDFMosaic.exe
```

```
标题：PDFMosaic V2.2 — 未打开文件
窗口：1476×959
截图：docs\gui-v22.png（70,868 字节）
```

打开旧工程（`PDFMosaic.exe gui out\gui-smoke.pdfcut`）后点击「保存工程」：

```
标题：PDFMosaic V2.2 — 工程 gui-smoke.pdfcut — 2 个文件 / 3 页 — 3 个片段 — 1 个输出页
提示：旧工程另存为
      该工程是更名前保存的 .pdfcut 文件。
      将另存为：gui-smoke.pdfmosaic（原文件保持不变）
截图：docs\gui-v22-legacy-save.png（119,039 字节）
```

---

## 5. 测试

| 测试 | 结果 |
|---|---|
| `python tests\smoke.py` | **25/25** |
| `python tests\verify.py --output out\smoke-2x2.pdf --plan out\smoke-2x2.plan.json` | **23 项，rc=0** |
| `python tests\gui_smoke.py` | **210 项 PASS，0 失败** |

---

## 6. 已知限制

- `pdfcut.py` shim 与 `.pdfcut` 读取兼容只保留一个版本，后续可能移除。
- 旧 exe（`dist\PDFCut.exe`）不再发布，已从本机构建目录移除。
- 用户自定义模板目录由 `%APPDATA%\pdfcut\templates` 变为 `%APPDATA%\pdfmosaic\templates`，
  旧模板需手动复制（见 `docs/MIGRATION.md`）。
- `dist/`、`build/` 不入库，需用 `PDFMosaic.spec` 复现构建。
- exe 仍未签名，可能触发 SmartScreen/杀软提示。

---

## 7. 验收修复（H2 状态栏 / PowerShell 输出）

### 7.1 H2 状态栏提示间歇被覆盖

**根因**：`select_page()` 用 `statusBar().showMessage(msg, timeout)` 显示超大页提示，
但随后同一调用链里的 `_update_status()` 用**无 timeout** 的 `showMessage(常驻状态)`
把它覆盖；`_update_status` 在 `_sync_tree_selection()` 触发的刷新中随机先/后执行，
所以约一半运行失败。

**修法**：

- 新增 `_show_temporary(message, timeout_ms)`：记录 `_temporary_until`，再 `showMessage`；
- `_update_status()` 在 `_temporary_until` 之前直接返回，不再覆盖临时提示；
  超时后由 `QTimer.singleShot` 恢复常驻文本；
- `select_page()` 的「页面过大 / 已按 N dpi 渲染」改走 `_show_temporary`。
- gui_smoke 的 H2 断言改为：`QTest.qWait(150)` 让事件循环跑完再读取，
  并断言消息含 `dpi`/`页面过大` 且不含 `工程：`（即未被常驻状态覆盖）；
  渲染对象仍由 `safe_render_page()` 的 `RenderInfo` 直接断言。

**连续 5 次 gui_smoke**：

| 运行 | 结果 |
|---|---|
| RUN 1 | EXIT=0，FAILS=0 |
| RUN 2 | EXIT=0，FAILS=0 |
| RUN 3 | EXIT=0，FAILS=0 |
| RUN 4 | EXIT=0，FAILS=0 |
| RUN 5 | EXIT=0，FAILS=0 |

### 7.2 PowerShell 直调 exe 无输出

**根因**：`_ensure_console()` 只在 `sys.stdout is None` 时附加控制台；
PowerShell 直调 windowed exe 时 stdout 可能不是 `None` 而是无效句柄，
于是既不 AttachConsole，也不重开 `CONOUT$`，输出被静默丢弃。

**修法**：

- 新增 `_stdout_handle_ok()`：用 `GetStdHandle(STD_OUTPUT_HANDLE)` 判断句柄有效性；
- 句柄有效（cmd /c、重定向到文件/管道）→ 保持不动；
- 句柄为空/无效（PowerShell 直调）→ `AttachConsole(ATTACH_PARENT_PROCESS)`，
  成功后重开 `CONOUT$` 作为 stdout/stderr。

**四种实测（许可改动后重建的 exe，76,370,725 字节）**：

| 调用方式 | `--version` | 无效子命令 |
|---|---|---|
| PowerShell 直调 `& .\dist\PDFMosaic.exe --version` | `pdfmosaic 2.2.0` | usage + error，exit 2 |
| `cmd /c "dist\PDFMosaic.exe --version"` | `pdfmosaic 2.2.0` | 同上 |
| PowerShell 重定向 `> out\ps-ver2.txt` | 空文件 | 空文件 |
| cmd 重定向 `> out\cmd-ver.txt 2>&1` | `pdfmosaic 2.2.0` | usage + error |

PowerShell 对 GUI 子系统程序的重定向本身不传递 stdout（与本次修改无关），
脚本/重定向请使用 `cmd /c` 或 `Start-Process -Wait -RedirectStandardOutput`，
已写入 README 与用户指南。

### 7.3 重建与回归

许可文本与关于对话框改动后再次重建：

| 项 | 值 |
|---|---|
| 构建 | `pyinstaller --noconfirm PDFMosaic.spec`，**70.0 秒** |
| 体积 | **76,370,725 字节（约 72.83 MiB）** |
| dist 附带 | `LICENSE`（34,836 字节）、`THIRD-PARTY-NOTICES.md`（5,868 字节） |
| `cmd /c "dist\PDFMosaic.exe --version"` | `pdfmosaic 2.2.0`，exit 0 |
| PowerShell 直调 `& .\dist\PDFMosaic.exe --version` | `pdfmosaic 2.2.0` |
| `tests/smoke.py` | 25/25 |
| `tests/verify.py` | 23 项 |
| `tests/gui_smoke.py` | 210/210 |

### 7.4 许可合规（AGPL-3.0）

- 新增根目录 `LICENSE`（AGPL-3.0 官方全文，顶部含项目版权行与 SPDX 标识）；
- 新增 `THIRD-PARTY-NOTICES.md`：PyMuPDF 1.28.0 / MuPDF 1.29.0（AGPL-3.0）、
  PySide6 6.11.1 / Qt 6.11.1（LGPL-3.0）、Python 3.14.8（PSF-2.0）、
  PyInstaller 6.22.3（GPL-2.0-or-later + bootloader 例外）、自制图标；
- 说明 onefile exe 内含组件、分发需随附 `LICENSE` 与声明、源码获取方式、
  Qt LGPL 的替换要求与 onefile 限制；
- 「关于」对话框新增：许可 AGPL-3.0、第三方声明位置；
- 因关于对话框改动，**已重新构建 exe**（上表）；
- 分发时将 `LICENSE`、`THIRD-PARTY-NOTICES.md` 放在 exe 旁边（本次已复制到 `dist/`，不入库）。

目录改名调查见 [`RENAME-CHECKLIST.md`](RENAME-CHECKLIST.md)：代码/测试/spec 无绝对路径，
仅 README 目录树与历史 VERIFY 文档含旧目录名，移动后无需改代码。
