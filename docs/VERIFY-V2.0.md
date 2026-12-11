# V2.0 验证记录（VERIFY-V2.0）

V2.0 收尾：把工具打包成可直接双击运行的 `PDFCut.exe`，并补用户指南。

- 系统：Windows（win32 64-bit）
- Python：3.14.8
- PyMuPDF：1.28.0（MuPDF 1.29.0）
- PySide6：6.11.1 / Qt 6.11.1
- **PyInstaller：6.22.3**
- 项目根：`D:\通用项目\pdf-cut-layout`

---

## 1. 版本与图标

- 版本统一为 **2.0.0**（`pdfcut.__version__`、GUI、`--version`、工程 `appVersion`、窗口标题 `pdfcut V2.0`）。
- 「关于」对话框显示：pdfcut 2.0.0、PyMuPDF 1.28.0（MuPDF 1.29.0）、PySide6 6.11.1 / Qt 6.11.1、Python 3.14.8。
- 图标由 `assets/make_icon.py`（Pillow）生成：纸张 + 橙色切割虚线十字 + 四块内容 + 右下角小页；
  输出 `assets/PDFCut.ico`（16/24/32/48/64/128/256 多尺寸，22,514 字节）与 `assets/PDFCut.png`。
- 窗口与 exe 都使用该图标（`app.setWindowIcon` + spec `icon=`）。

---

## 2. 打包

```powershell
python -m PyInstaller --noconfirm --clean --onefile --windowed --name PDFCut `
    --icon assets\PDFCut.ico `
    --add-data "templates;templates" --add-data "assets;assets" `
    --collect-submodules pdfcut `
    --exclude-module torch --exclude-module torchvision --exclude-module torchaudio `
    --exclude-module tensorflow --exclude-module pandas --exclude-module numpy `
    --exclude-module matplotlib --exclude-module scipy --exclude-module PIL `
    --exclude-module IPython --exclude-module notebook pdfcut.py
```

```
... INFO: Copying icon to EXE
... INFO: Building EXE from EXE-00.toc completed successfully.
... INFO: Build complete! The results are available in: D:\通用项目\pdf-cut-layout\dist
```

| 项 | 值 |
| --- | --- |
| 产物 | `dist\PDFCut.exe` |
| 体积 | **76,362,407 字节（约 72.8 MiB）** |
| 模式 | onefile + windowed（无控制台） |
| spec | `PDFCut.spec`（含图标、datas、excludes，可直接 `pyinstaller PDFCut.spec` 复现） |

---

## 3. 子命令透传实测

### 3.1 批量（两个文件）

```powershell
Start-Process .\dist\PDFCut.exe -ArgumentList 'batch','samples\sample.pdf','samples\extra.pdf',
    '--template','a4-2x2','-o','out\v2-batch' -Wait -PassThru
```

```
exit=0
sample-cut.pdf   11815 bytes
extra-cut.pdf     3607 bytes
```

读回页数：

```
sample-cut.pdf 2 pages 595.28 x 841.89
extra-cut.pdf 1 pages 595.28 x 841.89
```

页数 = `ceil(片段数/每页 4 格)`：8→2、4→1 ✓；内置模板 `templates/` 随包可用（`--template a4-2x2` 生效）。

### 3.2 合并

```powershell
... batch samples\sample.pdf samples\extra.pdf --template a4-2x2 --merge -o out\v2-merge
```

```
merge exit=0
merged-cut.pdf 14031 bytes
merged 3 pages
```

8 + 4 = 12 片段 → 3 页 ✓

### 3.3 子命令列表

`gui`、`batch`、`cut`、`info`、`preview` 均由同一个 exe 透传（无参数默认 `gui`）。
非 GUI 子命令会尝试 `AttachConsole` 附加当前命令行控制台，从 cmd/PowerShell 窗口运行时能看到
“批量：成功 N / 失败 M”等汇总；从无控制台环境（服务/脚本宿主）启动时仅文件输出，退出码仍有效。

---

## 4. GUI 启动与截图

```powershell
Start-Process .\dist\PDFCut.exe
```

进程与窗口：

```
Id     MainWindowHandle  MainWindowTitle
23056  2427726           pdfcut V2.0 — 未打开文件
```

窗口实际尺寸 1476×959（含边框），截图保存为 **`docs\gui-v2.png`**（69 KB），
可见标题栏图标、三栏界面、模板下拉、片段/页面 Tab、预览与导出按钮。

---

## 5. 测试

| 测试 | 结果 |
| --- | --- |
| `tests/gui_smoke.py` | **159/159** |
| `tests/smoke.py` | **24/24** |
| `tests/verify.py` | **17 项，rc=0** |

---

## 6. 打包注意事项

1. **环境里的第三方库会干扰 PyInstaller**：本机 site-packages 中存在 `torch` 与 `pandas`，
   其 hook 的 `collect_submodules` 在 isolated 子进程里崩溃，导致打包失败。
   通过 `--exclude-module`（已写入 spec）排除无关重依赖后构建成功。
2. **onefile 首次启动慢**：运行时需把约 73 MiB 解压到临时目录，通常 5–15 秒，属正常。
3. **windowed 无控制台**：CLI 子命令的输出依赖附加父进程控制台；无控制台时只保证文件与退出码。
4. **未签名**：部分杀软会误报，用户指南给出“添加信任/从源码运行”的建议。
5. **数据路径**：`templates/`、`assets/` 通过 `--add-data` 打包，`templates.py` 基于包路径推导，
   onefile 下解包到 `_MEIPASS/templates`，模板加载正常（已用 `--template a4-2x2` 验证）。
6. `build/`、`dist/` 已在 `.gitignore`，spec 保留复现。

---

## 7. 已知限制

- 继承 V1.9 的功能限制（注释/跨页、预览缩略图精度等）；
- exe 未签名，可能触发 SmartScreen/杀软提示；
- 无自动更新与安装包（green build）；
- 批量仍在界面线程执行，文件很多时会短暂无响应；
- 仅提供 Windows x64 构建（依赖本机 Python 3.14 + PySide6 6.11）。
