# 贡献指南（CONTRIBUTING）

感谢参与 PDFMosaic！本项目以 **AGPL-3.0-or-later** 发布，提交贡献即表示你同意以同一许可发布你的修改。

## 环境

- Windows 10/11 x64（Linux/macOS 也可开发，CI 在 Windows 上运行）
- Python 3.14（最低 3.10）
- PyMuPDF ≥ 1.28（实测 1.28.0 / MuPDF 1.29）
- PySide6 ≥ 6.6（仅 GUI 与 gui_smoke 需要，实测 6.11.1 / Qt 6.11.1）

```powershell
python -m pip install -r requirements.txt
python -m pip install "PySide6>=6.6"
```

## 运行

```powershell
python -m pdfmosaic --version        # pdfmosaic 2.3.0
python -m pdfmosaic gui              # 图形界面
python -m pdfmosaic cut samples\sample.pdf --cut 2x2 --layout 2x2 -o out.pdf
```

旧入口 `python pdfcut.py ...` 仍可用（会打印更名提示后转发）。

## 测试

测试把 `samples/` 当作**只读输入**；生成的临时样例在 `out/test-samples/`。

```powershell
python tests\smoke.py        # 25 个端到端用例
python tests\verify.py --output out\smoke-2x2.pdf --plan out\smoke-2x2.plan.json
python tests\gui_smoke.py    # GUI offscreen（Windows 下自动设置 QT_QPA_PLATFORM=offscreen）
```

- `verify.py` 依赖 `smoke.py` 生成的 `out/smoke-2x2.pdf` 与同名 `.plan.json`（先跑 smoke）。
- 非 Windows 或没有图形环境时，`gui_smoke.py` 需要 `QT_QPA_PLATFORM=offscreen`。
- 提交前请确保 `git status` 干净（`out/` 已忽略；测试不应修改 `samples/`）。

## 打包

```powershell
python assets\make_icon.py
python -m PyInstaller PDFMosaic.spec     # 输出 dist\PDFMosaic.exe
```

打包后 `dist/` 与 `build/` 不入库。发布时把 `LICENSE`、`THIRD-PARTY-NOTICES.md`
复制到 exe 旁边。

## 提交规范

- 使用 [Conventional Commits](https://www.conventionalcommits.org/)：
  `feat:`、`fix:`、`docs:`、`test:`、`chore:`、`refactor:`；
- 一个提交只做一件事，消息说明「为什么」而不只是「改了什么」；
- 提交前跑上面的测试；不要提交 `dist/`、`build/`、`out/` 或密钥。

## 代码风格

- 遵循现有模块结构与命名；GUI 逻辑放在 `pdfmosaic/gui/`，引擎/CLI 在包根；
- 代码注释与文档使用中文；技术标识（API、JSON、CLI 参数）保持英文；
- 新增行为请补测试（smoke / verify / gui_smoke 中合适的一层）。

## 许可

- 本项目为 AGPL-3.0-or-later；贡献的代码、文档、图标等均按同一许可发布。
- 提交前请确认你有权提交该内容，且不包含第三方受限代码或素材。
- 若你的贡献需要额外许可安排，请在 PR 中说明。
