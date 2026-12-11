# V0 验证记录（VERIFY）

本文件记录 V0 原型在本机的**实际运行命令与输出**，可作为回归基线。

- 系统：Windows（win32 64-bit）
- Python：3.14.8
- PyMuPDF：1.28.0（MuPDF 1.29.0）
- 项目根：`D:\通用项目\pdf-cut-layout`
- 控制台编码：`PYTHONIOENCODING=utf-8`

---

## 1. 生成测试 PDF

```powershell
python tests\make_sample.py
```

```
sample.pdf: 2 页, 首页 595.3x841.9pt
extra.pdf: 1 页, 首页 841.9x595.3pt
rotated.pdf: 2 页, 首页 595.3x841.9pt
```

`sample.pdf` 每页含：

- 中文标题 + 中文说明（PyMuPDF 内置 CJK 字体 `china-s`），四个象限分别有 `左上 Q1 / 右上 Q2 / 左下 Q3 / 右下 Q4` 与唯一标记 `TOK-A1 ... TOK-D4`；
- 红色矩形 + 蓝色对角线（矢量路径）、绿色网格线（矢量）；
- 一张 180×120 的 PNG 图片；
- 整页外框（便于肉眼判断裁切边界）。

`rotated.pdf` 第 2 页 mediabox 为 400×200 且 `rotation=90`（显示为 200×400）。
`extra.pdf` 为 A4 横向，用于多文件顺序测试。

---

## 2. 主用例：`--cut 2x2 --layout 2x2 --paper A4`

```powershell
python -m pdfcut cut samples\sample.pdf --cut 2x2 --layout 2x2 --paper A4 `
    --margin 24 --gap 8 -o out\sample-2x2-A4.pdf `
    --dump-plan out\sample-2x2-A4.plan.json --preview out\preview-2x2-A4-p1.png
```

```
输入：1 个文件，共 2 页
布局：A4 595.28x841.89pt, margin 24pt, gap 8pt, grid 2x2, cell 269.64x392.94pt
规划：切割 2x2，8 个片段 / 每页 4 格 → 2 页
规划已写入：D:\通用项目\pdf-cut-layout\out\sample-2x2-A4.plan.json
输出：D:\通用项目\pdf-cut-layout\out\sample-2x2-A4.pdf（11767 字节，2 页）
  第1页 595.28x841.89pt 文字 167 字符 / 图片 1 / 矢量 36
  第2页 595.28x841.89pt 文字 167 字符 / 图片 1 / 矢量 36
合计：8 个片段 → 2 页（每页 4 格，期望 2 页）
预览图：D:\通用项目\pdf-cut-layout\out\preview-2x2-A4-p1.png
```

**页数校验**：片段数 8 / 每页 4 格 = 2 页，与 `ceil(8/4)=2` 一致。

### 2.1 输出自检

```powershell
python tests\verify.py --output out\sample-2x2-A4.pdf --plan out\sample-2x2-A4.plan.json
```

```
检查对象：D:\通用项目\pdf-cut-layout\out\sample-2x2-A4.pdf
规划：8 个片段 / 2 页 / 网格 2x2
[PASS] A 页数：输出 2 页，规划 2 页
[PASS] B 尺寸 p1：595.28x841.89pt（期望 595.28x841.89）
[PASS] C 文字 p1：可提取 138 个非空白字符
[PASS] F 非栅格 p1：无覆盖 >60% 页面的位图
[PASS] B 尺寸 p2：595.28x841.89pt（期望 595.28x841.89）
[PASS] C 文字 p2：可提取 138 个非空白字符
[PASS] F 非栅格 p2：无覆盖 >60% 页面的位图
[PASS] D 文字映射 #0：源 33 字符 / 输出 33 字符，相似度 1.000（阈值 0.95）
[PASS] D 文字映射 #1：源 31 字符 / 输出 31 字符，相似度 1.000（阈值 0.95）
[PASS] D 文字映射 #2：源 31 字符 / 输出 31 字符，相似度 1.000（阈值 0.95）
[PASS] D 文字映射 #3：源 43 字符 / 输出 43 字符，相似度 1.000（阈值 0.95）
[PASS] D 文字映射 #4：源 33 字符 / 输出 33 字符，相似度 1.000（阈值 0.95）
[PASS] D 文字映射 #5：源 31 字符 / 输出 31 字符，相似度 1.000（阈值 0.95）
[PASS] D 文字映射 #6：源 31 字符 / 输出 31 字符，相似度 1.000（阈值 0.95）
[PASS] D 文字映射 #7：源 43 字符 / 输出 43 字符，相似度 1.000（阈值 0.95）
[PASS] E 边界空白 p1：间隙/边距无内容溢出
[PASS] E 边界空白 p2：间隙/边距无内容溢出

结果：全部 17 项通过
```

### 2.2 文字与结构（`info`）

```powershell
python -m pdfcut info out\sample-2x2-A4.pdf
```

```
文件：D:\通用项目\pdf-cut-layout\out\sample-2x2-A4.pdf（11767 字节）
页数：2
  第1页 595.28x841.89pt rotation=0 文字 167 字符 图片 1 矢量 36 | 左上 Q1 第1页 · 纵向切块测试 中文提取验证：块级切割重组 TOK-A1 右上 Q2 第1页 · 文字保真 中文提取验证：块级切割重组 TOK-B2 左下
  第2页 595.28x841.89pt rotation=0 文字 167 字符 图片 1 矢量 36 | 左上 Q1 第2页 · 纵向切块测试 中文提取验证：块级切割重组 TOK-A1 右上 Q2 第2页 · 文字保真 中文提取验证：块级切割重组 TOK-B2 左下
```

中文可完整提取，顺序为「左上 Q1 → 右上 Q2 → 左下 Q3 → 右下 Q4」，即切割行优先填充。

### 2.3 未栅格化的直接证据

```powershell
python -c "
import fitz, os
for p in ['samples/sample.pdf','out/sample-2x2-A4.pdf']:
    d=fitz.open(p); print(p, os.path.getsize(p), 'bytes', d.page_count, 'pages')
    fonts=set()
    for pg in d:
        for f in pg.get_fonts(): fonts.add((f[2], f[3]))
    print('  fonts:', sorted(fonts)); d.close()
"
```

```
samples/sample.pdf 12305 bytes 2 pages
  fonts: [('Type0', 'Heiti'), ('Type1', 'Helvetica')]
out/sample-2x2-A4.pdf 11767 bytes 2 pages
  fonts: [('Type0', 'Heiti'), ('Type1', 'Helvetica')]
```

- 输出字体表与源文档一致（Type0 Heiti + Type1 Helvetica），文字是真实文本对象；
- 输出体积（11.7 KB）小于源文件（12.3 KB），不存在"整页转图片"导致的体积膨胀；
- `verify.py` 的 F 项确认页面中没有覆盖 >60% 的位图。

### 2.4 预览图

`out\preview-2x2-A4-p1.png`（96 dpi，595×842pt 页面）肉眼检查结果：

- 四块按 (0,0)(0,1)(1,0)(1,1) 排布，块与块之间 8pt 间隙、页边 24pt；
- 红框 + 蓝对角线在左上块，绿色线条在左下块，PNG 图片在右下块，与源页象限一一对应；
- 每块外侧可看到源页外框线被一起搬过来，切块边界与源页边界一致，无明显空白/错位；
- 等比缩放（`fit`）导致每块上下各有约 5.8pt 留白，属预期（单元格 269.64×392.94pt 与块 297.64×420.94pt 的宽高比略有差异）。

---

## 3. 非整除分页：8 片段 / 每页 6 格 → 2 页

证明 `页数 = ceil(片段数 / 每页格数)`，且第二轮按行优先继续填充。

```powershell
python -m pdfcut cut samples\sample.pdf --cut 2x2 --layout 3x2 --paper A4 `
    --margin 20 --gap 6 -o out\sample-2x2-layout3x2-A4.pdf `
    --dump-plan out\sample-2x2-layout3x2-A4.plan.json -v
```

```
  · 打开 samples\sample.pdf：2 页，可用 2 页，跳过 0 页
输入：1 个文件，共 2 页
布局：A4 595.28x841.89pt, margin 20pt, gap 6pt, grid 3x2, cell 274.64x263.30pt
规划：切割 2x2，8 个片段 / 每页 6 格 → 2 页
  输出第 1 页：6 个片段
    单元格(0,0) ← samples\sample.pdf 第1页 clip=(0.0,0.0,297.6,420.9)  scale=fit rotate=0
    单元格(0,1) ← samples\sample.pdf 第1页 clip=(297.6,0.0,595.3,420.9)  scale=fit rotate=0
    单元格(1,0) ← samples\sample.pdf 第1页 clip=(0.0,420.9,297.6,841.9)  scale=fit rotate=0
    单元格(1,1) ← samples\sample.pdf 第1页 clip=(297.6,420.9,595.3,841.9)  scale=fit rotate=0
    单元格(2,0) ← samples\sample.pdf 第2页 clip=(0.0,0.0,297.6,420.9)  scale=fit rotate=0
    单元格(2,1) ← samples\sample.pdf 第2页 clip=(297.6,0.0,595.3,420.9)  scale=fit rotate=0
  输出第 2 页：2 个片段
    单元格(0,0) ← samples\sample.pdf 第2页 clip=(0.0,420.9,297.6,841.9)  scale=fit rotate=0
    单元格(0,1) ← samples\sample.pdf 第2页 clip=(297.6,420.9,595.3,841.9)  scale=fit rotate=0
规划已写入：D:\通用项目\pdf-cut-layout\out\sample-2x2-layout3x2-A4.plan.json
输出：D:\通用项目\pdf-cut-layout\out\sample-2x2-layout3x2-A4.pdf（12051 字节，2 页）
  第1页 595.28x841.89pt 文字 245 字符 / 图片 2 / 矢量 54
  第2页 595.28x841.89pt 文字 89 字符 / 图片 1 / 矢量 18
合计：8 个片段 → 2 页（每页 6 格，期望 2 页）
```

自检：17/17 通过（`out\sample-2x2-layout3x2-A4.pdf`），第 2 页只有 2 个片段，其余 4 格留空。
预览图 `out\preview-3x2-p2.png` 确认：第 2 页只显示源第 2 页的 Q3、Q4 两块，位于 (0,0)、(0,1)。

---

## 4. 多文件输入（文件顺序生效）

```powershell
python -m pdfcut cut samples\sample.pdf samples\extra.pdf --cut 2x2 --layout 3x2 `
    --paper A4 --margin 10mm --gap 5mm -o out\multi-3x2-A4.pdf `
    --dump-plan out\multi-3x2-A4.plan.json
```

```
输入：2 个文件，共 3 页
布局：A4 595.28x841.89pt, margin 28.3465pt, gap 14.1732pt, grid 3x2, cell 262.21x252.28pt
规划：切割 2x2，12 个片段 / 每页 6 格 → 2 页
输出：D:\通用项目\pdf-cut-layout\out\multi-3x2-A4.pdf（14069 字节，2 页）
  第1页 595.28x841.89pt 文字 245 字符 / 图片 2 / 矢量 54
  第2页 595.28x841.89pt 文字 123 字符 / 图片 1 / 矢量 26
合计：12 个片段 → 2 页（每页 6 格，期望 2 页）
```

3 页 × 4 块 = 12 片段，`ceil(12/6)=2` 页。自检 21/21 通过。
第 2 页第 5、6 格开始出现 `extra.pdf` 的内容（`TOK-*` 与 `横向附加页` 文本），证明「文件顺序 → 页顺序」生效。

（`--margin 10mm` 被正确换算为 28.3465pt，`--gap 5mm` → 14.1732pt。）

---

## 5. 旋转页处理

```powershell
python -m pdfcut cut samples\rotated.pdf --cut 1x2 --layout 1x2 --paper A4 `
    -o out\rotated-1x2-A4.pdf --dump-plan out\rotated-1x2-A4.plan.json `
    --preview out\preview-rotated-p1.png -v
```

```
  · samples\rotated.pdf 第2页 rotation=90 → 归一化为 200.0x400.0pt（rotation=0）
  · 打开 samples\rotated.pdf：2 页，可用 2 页，跳过 0 页
输入：1 个文件，共 2 页
布局：A4 595.28x841.89pt, margin 24pt, gap 8pt, grid 1x2, cell 269.64x793.89pt
规划：切割 1x2，4 个片段 / 每页 2 格 → 2 页
  ...
  输出第 2 页：2 个片段
    单元格(0,0) ← samples\rotated.pdf 第2页 clip=(0.0,0.0,100.0,400.0)  scale=fit rotate=0
    单元格(0,1) ← samples\rotated.pdf 第2页 clip=(100.0,0.0,200.0,400.0)  scale=fit rotate=0
输出：D:\通用项目\pdf-cut-layout\out\rotated-1x2-A4.pdf（4453 字节，2 页）
  第1页 595.28x841.89pt 文字 22 字符 / 图片 0 / 矢量 2
  第2页 595.28x841.89pt 文字 19 字符 / 图片 0 / 矢量 2
预览图：D:\通用项目\pdf-cut-layout\out\preview-rotated-p1.png
```

关键点：源页 mediabox 是 400×200，`rotation=90` 后**显示尺寸 200×400**，归一化后按显示尺寸切成 100×400 两块（而不是 200×200）。

自检 13/13 通过。第 2 页预览 `out\preview-rotated-p2.png` 显示：

- `ROTATED` 与 `旋转页第2页` 都是**横向正常可读**（说明归一化正确，没有把内容转 90°）；
- 文字在 x=100 的切割线处被切成 `ROTATE|D`、`旋转页第|2 页`（几何切割穿文字的预期行为）；
- 源页红框被切成左右两半，分别位于两个单元格。

跳过旋转页：

```powershell
python -m pdfcut cut samples\rotated.pdf --cut 1x2 --layout 1x2 --skip-rotated `
    -o out\rotated-skip.pdf
```

```
[警告] samples\rotated.pdf 第2页 rotation=90，已跳过（--skip-rotated）
[警告] 跳过 samples\rotated.pdf 第2页：旋转页（rotation=90），按 --skip-rotated 跳过
输入：1 个文件，共 2 页（跳过 1 页）
布局：A4 595.28x841.89pt, margin 24pt, gap 8pt, grid 1x2, cell 269.64x793.89pt
规划：切割 1x2，2 个片段 / 每页 2 格 → 1 页
输出：D:\通用项目\pdf-cut-layout\out\rotated-skip.pdf（2771 字节，1 页）
  第1页 595.28x841.89pt 文字 22 字符 / 图片 0 / 矢量 2
合计：2 个片段 → 1 页（每页 2 格，期望 1 页）
```

---

## 6. JSON 自定义裁剪矩形

```powershell
python -m pdfcut cut --json samples\layout-demo.json -o out\json-demo.pdf `
    --preview out\preview-json-demo-p1.png --dump-plan out\json-demo.plan.json
```

```
输入：2 个文件，共 3 页
布局：A4 595.28x841.89pt, margin 34.0157pt, gap 17.0079pt, grid 1x2, cell 255.12x773.86pt
规划：2 个片段 / 每页 2 格 → 1 页
输出：D:\通用项目\pdf-cut-layout\out\json-demo.pdf（9526 字节，1 页）
  第1页 595.28x841.89pt 文字 70 字符 / 图片 1 / 矢量 11
合计：2 个片段 → 1 页（每页 2 格，期望 1 页）
```

- 左格：`sample.pdf` 第 1 页的自定义矩形 `[30, 20, 280, 320]`；
- 右格：`extra.pdf` 的矩形 `[20, 20, 560, 200]`，并应用 `rotate: 90`（预览中文字变为竖排，证明 rotate 生效）；
- 自检 7/7 通过；预览图 `out\preview-json-demo-p1.png`。

越界 `clip` 会被夹到页边并警告（`tests\smoke.py` 的 `json-clip-clamped` 用例）：

```
[警告] fragments[0]：clip [-50, -50, 400, 300] 超出页面范围，已夹到 [0, 0, 400, 300]
```

---

## 7. 错误与参数校验（退出码）

全部由 `tests\smoke.py` 自动覆盖，实测 18/18 通过：

| 用例 | 命令要点 | 退出码 | 关键提示 |
| --- | --- | --- | --- |
| 缺 `--cut` | `cut sample.pdf -o x.pdf` | 2 | `缺少 --cut（例如 --cut 2x2）` |
| 未知纸张 | `--paper A9` | 2 | `未知纸张 'A9'，支持：A3、A4…` |
| 边距过大 | `--margin 400` | 2 | `边距过大：2×margin=800pt 已超过纸张短边 595.28pt` |
| 网格太密 | `--layout 1x10 --paper A5 --gap 45` | 2 | `单元格太小：… 请减小 margin/gap…` |
| 行列为 0 | `--cut 0x2` | 2 | `行列数必须 >= 1` |
| 文件不存在 | `cut samples/nope.pdf` | 1 | `文件不存在` |
| 加密 PDF | `cut samples/locked.pdf` | 1 | `PDF 需要密码，V0 不支持加密文档` |
| JSON 语法错误 | `--json out/bad.json` | 2 | `JSON 解析失败（… 第 1 行）：…` |
| 预览页码越界 | `preview --pages 9` | 2 | `--pages 没有落在 1..2 范围内` |

```powershell
python tests\smoke.py
```

```
[PASS] cut-2x2-layout-2x2
[PASS] cut-multi-3x2
[PASS] cut-rotated-normalized
[PASS] cut-rotated-skip
[PASS] cut-json-demo
[PASS] cut-1x1
[PASS] dry-run
[PASS] error-missing-cut
[PASS] error-unknown-paper
[PASS] error-margin-too-big
[PASS] error-grid-too-dense
[PASS] error-zero-rows
[PASS] error-missing-file
[PASS] error-locked-pdf
[PASS] error-bad-json
[PASS] json-clip-clamped
[PASS] error-preview-page-range
[PASS] help

18/18 个用例通过
```

---

## 8. 产物清单

| 文件 | 说明 |
| --- | --- |
| `out\sample-2x2-A4.pdf` | 主用例输出，2 页 A4，8 片段 |
| `out\sample-2x2-A4.plan.json` | 主用例规划（含 `out_page` / `paper_size`） |
| `out\preview-2x2-A4-p1.png` | 主用例第 1 页预览（96 dpi） |
| `out\sample-2x2-layout3x2-A4.pdf` | 非整除分页（8 片段 / 6 格） |
| `out\preview-3x2-p2.png` | 上例第 2 页预览（只有 2 块） |
| `out\multi-3x2-A4.pdf` | 多文件输入（12 片段 / 6 格） |
| `out\rotated-1x2-A4.pdf` | 旋转页归一化用例 |
| `out\preview-rotated-p2.png` | 旋转页输出第 2 页预览 |
| `out\rotated-skip.pdf` | `--skip-rotated` 用例（1 页） |
| `out\json-demo.pdf` | JSON 自定义裁剪 + rotate 示例 |
| `out\preview-json-demo-p1.png` | 上例预览 |

---

## 9. 验证中发现并已修复的问题

1. **`--cut` 参数未生效**：初版把 `--layout` 的行列同时用于切割，导致 `--cut 2x2 --layout 3x2` 产出 18 片段（应为 12）。修复后由 `smoke` 的 `cut-multi-3x2` 用例覆盖。
2. **注释误报**：`page.annots()` 返回生成器（永不为 `None`），导致每页都警告"含注释"。改用 `page.first_annot` 判断。
3. **归一化提示不可见**：旋转页归一化信息原本只在 `-v` 下输出，改为默认提示，便于用户确认为何页面尺寸变化。
4. **自检对切割线穿文字过于严格**：文字被切线截断时两侧字符判定可能差 1 个，`verify.py` 的 D 项改为「源块字符多重集包含于目标格」判定；E 项改为「间隙内暗像素成片占比」判定，避免 1px 抗锯齿端点误报。
5. **部分页归一化失败会错位**：初版 `work_index` 用 append，跳过一页后后续页号整体前移，导致引用错误的源页。改为按页号对齐的 `[-1] * page_count` 数组，并用 `work_page_no()` 查询。已用「正常页 + 0.5pt 异常页 + 正常页」的 PDF 验证（跳过中间页后仍能正确输出首尾两页）。
6. **自定义纸张无法回读**：`--paper 400x600` 的 `paper_name` 是 `400x600pt`，回灌 `--json` 时报「未知纸张」。`resolve_paper()` 现允许可选的 `pt` 后缀。
7. **`--dry-run` 强制要求 `-o`**：改为 `-o` 在 `--dry-run` 时可选。
