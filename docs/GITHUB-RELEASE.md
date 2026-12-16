# GitHub 发布准备（GITHUB-RELEASE）

本文件记录仓库的发布设置与维护者操作步骤。**尚未创建远程仓库、未 push、未发布 Release。**

## 1. 仓库信息（已确认）

| 项 | 值 |
|---|---|
| 仓库 | `Kissshot-2003/pdfmosaic` |
| 描述 | PDF block cut-and-reflow tool with a PySide6 GUI (AGPL-3.0) |
| 可见性 | **公开（Public）** |
| 默认分支 | **`main`**（本地已由 `master` 改名） |
| 版本 / tag | `2.3.0` / `v2.3.0`（annotated，指向发布提交） |
| 许可 | AGPL-3.0-or-later |

## 2. 维护者执行：创建远程并 push

```powershell
# 1) 添加远程（本任务未执行）
git remote add origin https://github.com/Kissshot-2003/pdfmosaic.git

# 2) 推送主分支
git push -u origin main

# 3) 推送版本 tag
git push origin v2.3.0
```

可选：用 GitHub CLI 创建公开仓库（**不含 push**，创建后仍需单独执行上面的 push）：

```powershell
gh repo create pdfmosaic --public --source=. --remote=origin --description "PDF block cut-and-reflow tool with a PySide6 GUI (AGPL-3.0)"
```

> 不要在同一条命令里附带 `--push`，避免误触推送；确认远程与分支后再手动 push。

push 后在仓库 **Settings → General → Default branch** 确认为 `main`。

## 3. Release（维护者手动发布）

Tag：`v2.3.0`（本地已打，见第 5 节）。

### 附件清单

| 文件 | 说明 |
|---|---|
| `PDFMosaic.exe` | Windows x64 单文件（onefile，约 73 MiB） |
| `LICENSE` | AGPL-3.0 全文 |
| `THIRD-PARTY-NOTICES.md` | 第三方组件与许可声明 |
| `PDFMosaic-2.3.0-win64.zip` | 上述三个文件的压缩包（推荐上传这个） |
| `SHA256SUMS.txt` | 校验和（可选上传，便于核对） |

以上文件都在本地 `dist/`（不入库）。

### SHA-256

本地生成与核对：

```powershell
cd dist
Get-FileHash PDFMosaic.exe, LICENSE, THIRD-PARTY-NOTICES.md, PDFMosaic-2.3.0-win64.zip -Algorithm SHA256 |
    ForEach-Object { "{0}  {1}" -f $_.Hash.ToLower(), (Split-Path $_.Path -Leaf) } |
    Set-Content SHA256SUMS.txt -Encoding ascii
Get-Content SHA256SUMS.txt
```

接收者核对：

```powershell
Get-FileHash PDFMosaic-2.3.0-win64.zip -Algorithm SHA256
```

（Linux/macOS：`sha256sum -c SHA256SUMS.txt`。）

### Release 说明建议

- 版本 2.3.0，日期 2026-12-16；
- 变更摘要链接 [CHANGELOG.md](../CHANGELOG.md) 的 `2.3.0` 节；
- 系统要求 Windows x64；附上 `SHA256SUMS.txt` 的哈希；
- 许可：AGPL-3.0-or-later，仓库内即对应源码；
- 已知限制：exe 未签名、onefile 冷启动约 3 秒、超大页显示降 DPI 等。

## 4. 公开仓库与 AGPL

- **公开仓库**：源码已在仓库内，`v2.3.0` tag 即对应源码；分发 exe 时随附
  `LICENSE` 与 `THIRD-PARTY-NOTICES.md`，并在 Release 说明中指向仓库即可满足
  AGPL-3.0 的源码提供要求。
- **私有仓库**（若将来改变）：仍须按 AGPL-3.0 向接收者提供对应源码
  （随附源码包或书面报价）。
- **闭源商业分发**：需向 Artifex 购买 PyMuPDF/MuPDF 商业授权，并处理 Qt LGPL 合规，
  或购买 Qt 商业授权（见 `THIRD-PARTY-NOTICES.md` §3 与 README §14）。
- Qt / PySide6 为 LGPL-3.0：不得阻止接收者替换 Qt 库；onefile 的替换限制与替代方案
  （源码重建、onedir）见 `THIRD-PARTY-NOTICES.md`。

## 5. 本地状态（已就绪）

```powershell
git branch                    # * main
git log -1 --oneline          # 发布提交
git log -1 --oneline v2.3.0   # 同一个提交
git status                    # clean
```

- `main` 由 `master` 改名，提交历史不变；
- `v2.3.0` 为 annotated tag，指向与 `main` 相同的提交；
- `dist/` 仍在 `.gitignore` 中，发布材料不入库。

## 6. push 前检查清单

- [x] 分支为 `main`，工作区干净
- [x] `v2.3.0` tag 存在且指向发布提交
- [x] `LICENSE`、`THIRD-PARTY-NOTICES.md`、`CHANGELOG.md` 在根目录
- [x] README 无 `dist/` 死链，图片路径存在
- [x] smoke / verify / gui_smoke 全过
- [x] `dist/PDFMosaic-2.3.0-win64.zip` 与 `SHA256SUMS.txt` 已生成
- [ ] 远程仓库由维护者创建并 push（本任务不执行）
