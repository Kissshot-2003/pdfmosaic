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
