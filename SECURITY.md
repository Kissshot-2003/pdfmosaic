# 安全策略（SECURITY）

## 报告漏洞

请**不要**在公开 issue 中报告安全问题。优先使用 GitHub 的
[Private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
（仓库 **Security → Report a vulnerability**），或通过仓库维护者公开的联系方式私下联系。

报告中请包含：

- 受影响的版本（`PDFMosaic.exe --version` 或 `python -m pdfmosaic --version`）；
- 操作系统与 Python/PyMuPDF/PySide6 版本；
- 复现步骤、最小样例 PDF（如可分享）与影响说明；
- 是否已在公开渠道披露。

## 支持范围

| 版本 | 支持 |
|---|---|
| 2.2.x | ✅ 接收并修复安全报告 |
| ≤ 2.1.x | ❌ 仅建议升级到最新版本 |

## 已知边界

- 本项目处理不受信任的 PDF 时依赖 PyMuPDF / MuPDF。请保持依赖更新，
  并在隔离环境处理来源不明的文件。
- 单文件 exe 未签名，可能触发 SmartScreen/杀软提示；请从本仓库 Releases 获取，
  并核对发布说明中的体积/哈希。
- 程序不联网、不上传文件；工程文件仅保存本地路径。

修复发布后会在 Release Notes 与 CHANGELOG 中说明（必要时延迟披露细节）。
