# B1 修复验证：旋转页归一化丢内容

- 项目根：`D:\通用项目\pdf-cut-layout`
- 基线提交：`231aa9d`
- 环境：Windows win32 64-bit / Python 3.14.8 / PyMuPDF 1.28.0（MuPDF 1.29.0）
- 结论：已修复。`/Rotate` 90/270 的页归一化后与源页 `get_pixmap()` 逐像素一致（diff = 0），
  四角文字全部保留。

---

## 1. 问题

`pdfcut/engine.py` 的 `open_source()` 用下面的方式生成归一化副本：

```python
new_page = work.new_page(width=rect.width, height=rect.height)
new_page.show_pdf_page(new_page.rect, doc, pno)
```

`rect` 是**显示尺寸**（已含 `/Rotate`），但 `show_pdf_page` 的源矩形按**未旋转坐标**解释。
源页 `/Rotate` 为 90/270 时，取到的只是原页面的一部分，归一化页因此只剩半页内容。

### 复现数据（修复前）

自造 400×200、四角文字 `TOPLEFT / TOPRIGHT / BOTLEFT / BOTRIGHT` + 红框，`rotation=90`：

```
four-corner rot90: rot=90 disp=200x400
  show_pdf_page      diff=24609 / 240000   text=['TOPLEFT', 'BOTLEFT']       ← 丢 2 条
  insert+remove      diff=0                text=[4 条全在]
samples/rotated.pdf p2: rot=90 disp=200x400
  show_pdf_page      diff=18252            text=['ROTATED', '旋转页第2页']
  insert+remove      diff=0                text=['ROTATED', '旋转页第2页']
samples/rotated.pdf p1: rot=0
  show_pdf_page      diff=0                （正常页不受影响）
```

`diff` 为两张同尺寸 pixmap 逐字节比较时不同的字节数（RGB，72dpi）。

---

## 2. 修复

`open_source()` 改为整本 `insert_pdf` 复制，再对 work 页 `remove_rotation()`：

```python
work = doc if rotation == "raw" else fitz.open()
if rotation != "raw":
    work.insert_pdf(doc)

# ... 逐页登记 display_sizes / rotations / unusable ...

work_page = work[pno]
if work_page.rotation % 360:
    work_page.remove_rotation()
src.work_index[pno] = pno
```

要点：

- `insert_pdf(doc)` 保持页序，`work` 页号与源页号一一对应，`work_index[pno] = pno` 仍然成立；
  不可用页（尺寸异常/归一化失败）继续记 `-1`，语义不变。
- `remove_rotation()` 把旋转物理重排进页面内容并清零 `/Rotate`，显示尺寸不变，
  归一化后的坐标仍是**左上原点显示坐标**，`compose()`、GUI 画布/缩略图/片段渲染无需改动。
- `rotation="skip"`：旋转页不进入 `work_index`（-1），行为与原先一致。
- `rotation="raw"`：完全不复制，`work is doc`，行为与原先一致。
- 归一化失败（异常）仍按页记 `unusable` 并提示，不中断其它页。

**不能**用 `show_pdf_page` 做归一化：它对 `/Rotate` 90/270 的源页取错矩形，是 B1 的根因。

---

## 3. 修复后数据

工作页 vs 源页 `get_pixmap()`，逐字节 diff（0 = 完全一致）：

| 样例 | 页 | rotation | 显示尺寸 | 像素 diff | 文字 |
|---|---|---|---|---|---|
| `samples/rotated.pdf` | 1 | 0 | 595.28×841.89 | **0** / 596×842 | 一致（4 词） |
| `samples/rotated.pdf` | 2 | 90 | 200×400 | **0** / 200×400 | 一致（2 词） |
| `samples/rotated-corners.pdf` | 1 | 0 | 400×200 | **0** / 400×200 | 一致（4 词） |
| `samples/rotated-corners.pdf` | 2 | 90 | 200×400 | **0** / 200×400 | 一致（4 词） |
| `samples/rotated-corners.pdf` | 3 | 180 | 400×200 | **0** / 400×200 | 一致（4 词） |
| `samples/rotated-corners.pdf` | 4 | 270 | 200×400 | **0** / 200×400 | 一致（4 词） |

CLI 端到端：`python -m pdfcut cut samples/rotated-corners.pdf --cut 1x1 --layout 1x1`
输出 4 页，全文包含 `TOPLEFT / TOPRIGHT / BOTLEFT / BOTRIGHT` 四条文字。

---

## 4. 新增回归用例

- `tests/make_sample.py`
  - 新增 `build_rotated_corners()` → `samples/rotated-corners.pdf`：
    4 页 400×200，rotation = 0/90/180/270，四角文字 + 红框。
- `tests/verify.py`
  - 新增 `pixmap_diff()` 与 `check_rotation_normalize()`，检查项 **G**：
    work 页与源页 `get_pixmap()` 逐字节 diff 必须为 0，且词频一致；
    覆盖 `rotated.pdf` 全 2 页与 `rotated-corners.pdf` 全 4 页（共 6 项）。
- `tests/smoke.py`
  - 新增用例 `cut-rotated-corners-1x1`：`--cut 1x1 --layout 1x1` 导出 4 页，
    断言输出包含四条角标文字，并跑 `verify.py` 全套（含 G）。
  - `Case` 增加 `text_required` 字段，在 `main()` 中打开输出 PDF 校验必需文字。
- `tests/gui_smoke.py`
  - 新增第 29 组：加载 `rotated-corners.pdf`，逐页检查
    `source.work[work_page_no]` 的四条文字完整、`page_pixmap()` 缩略图尺寸按显示方向
    （rot 0/180 → 400×200，rot 90/270 → 200×400）；
    选中 rot=90 页后检查画布切到同一 work 页，且画布位图为竖长。

---

## 5. 测试结果

| 测试 | 结果 |
|---|---|
| `python tests\smoke.py` | **25/25** 用例通过（原 24 + 1） |
| `python tests\verify.py ...` | **23 项**通过（原 17 + 6 项 G） |
| `python tests\gui_smoke.py` | **170 项** PASS，0 失败（原 159 + 11） |

GUI 中画布与左侧页面缩略图都直接用 `source.work[work_page_no]`，
片段缩略图/导出也基于归一化 `work` 页，因此修复后这些路径同时恢复完整内容。

---

## 6. 仍存在的限制

- 归一化采用整本复制，打开大文档时峰值内存约为源文档的 2 倍（原先也是副本，差别不大）；
  逐页复制可进一步优化，但需额外维护 `work_index` 映射，暂未做。
- `--no-normalize-rotation`（`raw`）仍是**排查选项**：旋转页按原始坐标处理会错位，属已知限制，
  未改变。
- `dist\PDFCut.exe`（V2.0 打包产物）未随本次修复重建，仍含旧行为；需重新打包才会生效。
- 加密/损坏文档、异常页面尺寸的处理逻辑未变。
