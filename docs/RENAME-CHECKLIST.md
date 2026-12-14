# 目录改名清单（RENAME-CHECKLIST）

**状态：已完成（2026-12）**

- 旧路径：`D:\通用项目\pdf-cut-layout`
- 新路径：`D:\通用项目\pdfmosaic`
- 旧目录现在只剩 `MOVED-TO.txt`（说明改名与新位置）；等占用旧目录的进程（编辑器/终端/Git 客户端）
  释放后即可删除整个旧目录。会话与新提交都在新目录进行。
- 仓库内的代码、测试、spec 未做路径改动（全部基于 `__file__`/相对路径）；
  README 的示例路径与目录树根名已更新为新路径。
- 以下第 1 节的调查记录保留，作为改名前的历史依据。

---

## 1. 仓库内的绝对路径 / 旧目录名引用（改名前的调查记录）

搜索命令（排除 `out/`、`build/`、`dist/`、`.git/`）：

```powershell
Select-String -Path (Get-ChildItem -Recurse -File -Include *.py,*.md,*.spec,*.json,*.txt,*.ps1,*.toml,*.cfg `
    | Where-Object { $_.FullName -notmatch "\\out\\|\\build\\|\\dist\\|\\.git\\" }) `
    -Pattern "D:\\通用项目\\pdf-cut-layout|pdf-cut-layout"
```

结果（文件:行号）：

| 文件 | 行号 | 内容性质 |
|---|---|---|
| `README.md` | 93 | 示例命令输出中的 `D:\通用项目\pdf-cut-layout\out\...`（展示用） |
| `README.md` | 97 | 同上（预览图路径） |
| `README.md` | 464 | 目录结构树根名 `pdf-cut-layout/` |
| `docs/VERIFY.md` | 8, 49, 50, 54, 66, 96, 165, 166, 189, 220, 223, 247, 265 | V0 历史验证记录（命令输出） |
| `docs/VERIFY-V1.md` | 9, 46, 54, 100, 113 | V1 历史验证记录 |
| `docs/VERIFY-V1.5.md` | 10, 64, 79, 202, 203 | V1.5 历史验证记录（含工程 JSON 示例） |
| `docs/VERIFY-V1.6.md` | 10, 122, 155, 160 | V1.6 历史验证记录 |
| `docs/VERIFY-V1.7.md` | 9 | V1.7 历史验证记录（项目根） |
| `docs/VERIFY-V1.8.md` | 8 | V1.8 历史验证记录（项目根） |
| `docs/VERIFY-V1.9.md` | 8 | V1.9 历史验证记录（项目根） |
| `docs/VERIFY-V2.0.md` | 10, 40 | V2.0 历史验证记录（项目根 / 构建日志） |
| `docs/VERIFY-V2.1.md` | 9, 41 | V2.1 历史验证记录（项目根 / 构建日志） |
| `docs/VERIFY-V2.2.md` | 9, 74 | V2.2 记录（项目根说明 / 构建日志） |
| `docs/VERIFY-B1.md` | 3 | B1 修复记录（项目根） |
| `docs/VERIFY-H1.md` | 3 | H1 修复记录（项目根） |
| `docs/VERIFY-H2.md` | 3 | H2 修复记录（项目根） |

**代码、测试、spec、脚本中没有硬编码绝对路径**：

- `pdfmosaic/` 包只使用相对导入与 `os.getcwd()` / `__file__` 推导；
- `tests/` 使用相对路径（`cwd=ROOT`，ROOT 由 `__file__` 推导）；
- `PDFMosaic.spec` 使用相对路径（`pdfmosaic.py`、`templates`、`assets`）；
- 用户模板目录基于 `%APPDATA%`（`templates.py`），与仓库位置无关。

---

## 2. 移动后哪些必须改

| 类别 | 是否必须改 | 说明 |
|---|---|---|
| 代码 / 测试 / spec | **不需要** | 无绝对路径，全部基于 `__file__` 或相对路径 |
| `README.md` 第 464 行（目录树根名） | **建议改** | 仅展示，但应反映新目录名（可写成新名字或 `<项目根>/`） |
| `README.md` 第 93/97 行（示例输出路径） | 可选 | 历史示例输出，改了更准确，不改也不影响运行 |
| `docs/VERIFY*.md` 历史记录 | **不改** | 历史验证记录，保留当时路径；如需可加一句「当时目录名」 |
| `docs/VERIFY-V2.2.md` 第 9 行 | 可选 | 现写「目录名保持不变」；移动后该说明过时 |
| 工程文件 `.pdfmosaic` | **注意** | 保存的是 PDF 绝对路径；移动**仓库**不影响，移动 **PDF 源文件**才需重新定位 |
| Git 仓库本身 | 不需要 | `.git` 随目录移动，历史与远程不变 |

> 结论：**移动目录不需要改任何代码**；只需（可选）更新 README 目录树与示例路径。

---

## 3. 移动后的验证清单（已在新目录执行）

新目录：`D:\通用项目\pdfmosaic`。

```powershell
# 0) 在新目录打开终端
cd D:\通用项目\pdfmosaic

# 1) Git 状态与历史
git status                # 应为 clean
git log --oneline -3      # 提交历史完整

# 2) 包与入口
python -m pdfmosaic --version      # 期望：pdfmosaic 2.2.0
python pdfmosaic.py --version      # 同上
python pdfcut.py --version         # 期望：先打印更名提示，再输出 pdfmosaic 2.2.0

# 3) 构建产物仍存在（若随目录一起移动）
Get-Item dist\PDFMosaic.exe        # 存在；cmd /c "dist\PDFMosaic.exe --version" → pdfmosaic 2.2.0

# 4) 测试
python tests\smoke.py              # 25/25
python tests\verify.py --output out\sample-2x2-A4.pdf --plan out\sample-2x2-A4.plan.json   # 先按下条生成
python -m pdfmosaic cut samples\sample.pdf --cut 2x2 --layout 2x2 --paper A4 `
    -o out\sample-2x2-A4.pdf --dump-plan out\sample-2x2-A4.plan.json
python tests\gui_smoke.py          # 210/210

# 5) 重新构建（如需要，验证 spec 的相对路径）
Remove-Item -Recurse -Force build, dist
python -m PyInstaller PDFMosaic.spec     # 输出 dist\PDFMosaic.exe
cmd /c "dist\PDFMosaic.exe --version"    # pdfmosaic 2.2.0
```

另外检查：

- `%APPDATA%\pdfmosaic\templates` 仍可读写（与仓库路径无关）；
- 打开一个已有 `.pdfmosaic` 工程，源 PDF 路径不受仓库移动影响；
- 若移动后使用旧快捷方式/脚本指向旧路径，需要更新。
