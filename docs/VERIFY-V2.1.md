# V2.1 验证记录（VERIFY-V2.1）

V2.1 收尾：把 B1（旋转页归一化）、H1（版式撤销/重做）、H2（超大页面渲染保护）
带进 `PDFCut.exe`，版本升到 2.1.0，并用真实 exe 验证。

- 系统：Windows（win32 64-bit）
- Python：3.14.8 / PyMuPDF：1.28.0（MuPDF 1.29.0）/ PySide6：6.11.1
- PyInstaller：6.22.3
- 项目根：`D:\通用项目\pdf-cut-layout`
- 基线提交：`6b807c2`

---

## 1. 版本与文档

| 位置 | 值 |
|---|---|
| `pdfcut/__init__.py` `__version__` | `2.1.0` |
| `pdfcut/gui/mainwindow.py` `APP_VERSION` | `2.1.0` |
| 窗口标题 `WINDOW_TITLE` | `pdfcut V2.1` |
| `pdfcut/gui/app.py` `setApplicationVersion` | `2.1.0` |
| 关于对话框 | 使用同一个 `APP_VERSION`（2.1.0） |

文档更新：

- README：标题 V2.1、版本历史新增 V2.1 一行、快捷键表补重做、版式进入撤销栈、
  超大页显示降级、目录结构补 `VERIFY-V2.1.md` / `gui-v21*.png` / `rotated-corners.pdf`。
- `docs/USER-GUIDE.md`：标题与适用版本 2.1.0；补 `Ctrl+Shift+Z` / `Ctrl+Y` 重做；
  版式改动会提示保存且可撤销；超大页自动降清晰度并提示；旋转页修复说明。

---

## 2. 重建

```powershell
Remove-Item -Recurse -Force build, dist
pyinstaller --noconfirm PDFCut.spec
```

```
69818 INFO: Build complete! The results are available in: D:\通用项目\pdf-cut-layout\dist
```

| 项 | 值 |
|---|---|
| 产物 | `dist\PDFCut.exe` |
| 体积 | **76,368,442 字节（约 72.83 MiB）** |
| 模式 | onefile + windowed（无控制台） |
| 构建耗时 | **70.6 秒** |
| spec | `PDFCut.spec`（图标 / datas / excludes，未改） |

首次启动（onefile 解压）：

| 场景 | 耗时 |
|---|---|
| `PDFCut.exe --version`（冷启动到退出） | **3.09 s** |
| 无参数启动 GUI，到主窗口出现 | **2.87 s** |
| 首次 `batch` 调用（含解压） | **3.16 s** |

---

## 3. exe 实测

### 3.1 B1：旋转页四角文字（exe batch）

```powershell
Start-Process .\dist\PDFCut.exe -ArgumentList 'batch','samples\rotated-corners.pdf',
    '--cut','1x1','-o','out\v21-rot' -Wait -PassThru
```

```
exit=0   first_run=3.16s
rotated-corners-cut.pdf  3778 bytes
pages 4
p1 missing [] text TOPLEFTTOPRIGHTBOTLEFTBOTRIGHT
p2 missing [] text TOPLEFTTOPRIGHTBOTLEFTBOTRIGHT
p3 missing [] text TOPLEFTTOPRIGHTBOTLEFTBOTRIGHT
p4 missing [] text TOPLEFTTOPRIGHTBOTLEFTBOTRIGHT
```

4 页、每页四条角标文字齐全 → **B1 修复已进入 exe**。

### 3.2 常规批量（exe batch）

```powershell
Start-Process .\dist\PDFCut.exe -ArgumentList 'batch','samples\sample.pdf',
    'samples\extra.pdf','--template','a4-2x2','-o','out\v21-batch' -Wait -PassThru
```

```
exit=0
sample-cut.pdf pages 2  A4 595.28 x 841.89
extra-cut.pdf  pages 1  A4 595.28 x 841.89
```

页数 = `ceil(片段数 / 每页 4 格)`：8→2、4→1 ✓；内置模板随包可用。

### 3.3 版本输出

```powershell
cmd /c "dist\PDFCut.exe --version > out\v21-version.txt 2>&1"
```

```
pdfcut 2.1.0   (exit 0)
```

### 3.4 GUI 截图

```powershell
Start-Process .\dist\PDFCut.exe
```

```
标题：pdfcut V2.1 — 未打开文件
窗口：1476×959
截图：docs\gui-v21.png（69,036 字节）
```

用 exe 打开旋转样例并点击第 2 页（200×400，rot=90）：

```
标题：pdfcut V2.1 — 1 个文件 / 4 页 — 0 个片段 — 0 个输出页
画布：rotated-corners.pdf · 第 2 页 · 200×400 pt
截图：docs\gui-v21-rot90.png（103,133 字节）
```

截图中画布显示完整四角文字 `TOPLEFT / TOPRIGHT / BOTLEFT / BOTRIGHT` 与红框，
不再是半页 → **B1 在 GUI 中同样生效**。

> 关于对话框未单独截图：其内容来自 `mainwindow.APP_VERSION`，与窗口标题、
> `--version` 同源；三者分别为 `pdfcut V2.1`、`pdfcut 2.1.0`、`2.1.0`。

---

## 4. 测试（源码）

| 测试 | 结果 |
|---|---|
| `python tests\smoke.py` | **25/25** |
| `python tests\verify.py --output out\smoke-2x2.pdf --plan out\smoke-2x2.plan.json` | **23 项，rc=0** |
| `python tests\gui_smoke.py` | **203 项 PASS，0 失败** |

---

## 5. 已知限制

- 继承 V2.0 / H1 / H2 的限制（见对应 VERIFY 文档）。
- exe 未签名，可能触发 SmartScreen/杀软提示。
- onefile 每次启动都要解压约 73 MiB：冷启动约 3 秒；常驻使用无影响。
- `dist/`、`build/` 不入库（`.gitignore`），需用 `PDFCut.spec` 复现构建。
- 关于对话框未做自动化截图（UIA 对 Qt 菜单弹出支持有限），以版本常量与标题/`--version` 交叉验证。
