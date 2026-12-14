# GitHub 发布准备（GITHUB-RELEASE）

本文件记录把仓库整理到「可以 push」状态的做法。**尚未创建远程仓库、未 push、未发布 Release。**

## 1. 仓库基本信息

| 项 | 建议 |
|---|---|
| 仓库名 | `pdfmosaic` |
| 描述 | PDF block cut-and-reflow tool with a PySide6 GUI (AGPL-3.0) |
| 默认分支 | `main`（当前本地为 `master`；push 后可在 GitHub 设置里改默认分支，或先本地重命名） |
| 可见性 | 公开（AGPL-3.0 分发最自然）；私有仓库也可，但对外分发 exe 时仍需履行 AGPL 义务 |
| Topics | `pdf`, `pymupdf`, `pyside6`, `desktop`, `pdf-tools`, `agpl` |

## 2. 首次 push（由维护者执行）

```powershell
# 在项目根目录
git remote add origin https://github.com/<OWNER>/pdfmosaic.git
git push -u origin master        # 或先 git branch -M main 再 push main
```

> 本任务只准备仓库，不创建远程、不 push。

## 3. 本地 tag（已打，未 push）

```powershell
git tag -a v2.2.0 -m "PDFMosaic 2.2.0"
git show v2.2.0 --stat
```

push tag：

```powershell
git push origin v2.2.0
```

## 4. Release 附件清单

从 `dist/` 上传（dist 不入库）：

- `PDFMosaic.exe`（Windows x64，onefile，约 73 MiB）
- `LICENSE`（AGPL-3.0 全文）
- `THIRD-PARTY-NOTICES.md`（第三方组件与许可）
- 可选：`PDFMosaic-2.2.0-win64.zip`（把上述三个文件打成一个压缩包）

Release 说明建议包含：

- 版本与日期（2.2.0 / 2026-12-14）；
- 变更摘要（链接 `CHANGELOG.md` 的 2.2.0 节）；
- 系统要求（Windows x64）、体积与 SHA-256；
- 许可声明与源码获取方式（本仓库地址）；
- 已知限制（未签名、onefile 冷启动约 3 秒等）。

## 5. 公开 / 私有对 AGPL 的影响

- **公开仓库**：源码天然可获取，分发 exe 时随附 `LICENSE` 与
  `THIRD-PARTY-NOTICES.md` 即可满足 AGPL 的源码提供要求（在 Release 说明中指向仓库）。
- **私有仓库**：仍可分发自编译的 exe，但必须按 AGPL-3.0 向接收者提供**对应源码**
  （随附源码包，或提供有效期不少于三年的书面报价）。私有不等于免于 AGPL。
- **闭源商业分发**：需向 Artifex 购买 PyMuPDF/MuPDF 商业授权，并处理 Qt LGPL 合规，
  或购买 Qt 商业授权（详见 `THIRD-PARTY-NOTICES.md` 与 README §14）。
- Qt / PySide6 为 LGPL-3.0：不得阻止接收者替换 Qt 库；onefile 的限制与替代方案
  （源码重建、onedir、Qt 商业授权）见 `THIRD-PARTY-NOTICES.md` 第 3 节。

## 6. push 前检查清单

- [ ] `git status` 干净，未跟踪 `dist/`、`build/`、`out/`
- [ ] `LICENSE`、`THIRD-PARTY-NOTICES.md`、`README.md`、`CHANGELOG.md` 在根目录
- [ ] README 中无 `dist/` 死链，图片路径存在
- [ ] `python tests/smoke.py`、`tests/verify.py`、`tests/gui_smoke.py` 全过
- [ ] 无本机绝对路径 / 用户名 / 密钥
- [ ] `v2.2.0` tag 指向发布提交
- [ ] 仓库名、描述、默认分支、可见性按第 1 节设置
