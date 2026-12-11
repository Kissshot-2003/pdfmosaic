# V1.5 验证记录（VERIFY-V1.5）

V1.5 在 V1（`1b4dd5b`）基础上补齐体验缺口：**工程文件、移除文档、片段旋转、手动目标格、拼版预览**。
导出仍复用 V0 的 `planning` / `engine`。

- 系统：Windows（win32 64-bit）
- Python：3.14.8
- PyMuPDF：1.28.0
- PySide6：6.11.1 / Qt 6.11.1
- 项目根：`D:\通用项目\pdf-cut-layout`
- 控制台编码：`PYTHONIOENCODING=utf-8`

---

## 1. 本轮改动

| # | 需求 | 实现 |
| --- | --- | --- |
| 1 | 工程文件保存/打开 | `pdfcut/gui/project.py`（`.pdfcut`，JSON + `schemaVersion`）；菜单 文件→打开工程/保存工程/工程另存为；标题显示工程文件名；关闭前提示保存 |
| 2 | 单文档移除 + 撤销 | 左侧树右键「移除文档…」；文档用稳定 `doc_uid`，片段引用不失效；文档 + 片段进统一撤销快照 |
| 3 | 片段旋转 0/90/180/270 | 列表下方「旋转 90°」按钮、`R` 快捷键、右键菜单；缩略图与导出都传 `rotate` 给 `show_pdf_page` |
| 4 | 手动目标格 | 「自动填格」复选框 + 行/列 spin（0-based）；冲突按"后者优先"并在版式面板提示 |
| 5 | 拼版预览 | `pdfcut/gui/layout_preview.py`：生成临时 PDF，逐页缩略图 + 上一页/下一页，确认后进入导出 |

统一撤销：`MainWindow._history` 保存 `(documents, fragments)` 快照（最多 100 步），
覆盖框选、删除、移动、旋转、目标格、移除文档。

---

## 2. 运行与测试命令

```powershell
python -m pdfcut gui samples\sample.pdf samples\extra.pdf   # 真实启动

$env:QT_QPA_PLATFORM="offscreen"
python tests\gui_smoke.py     # 58 项 GUI 冒烟（含工程往返/缺文件/旋转/预览）
python tests\smoke.py         # V0 CLI 18/18
python -m pdfcut cut samples\sample.pdf --cut 2x2 --layout 2x2 --paper A4 `
    -o out\sample-2x2-A4.pdf --dump-plan out\sample-2x2-A4.plan.json
python tests\verify.py --output out\sample-2x2-A4.pdf --plan out\sample-2x2-A4.plan.json
```

---

## 3. GUI 自动冒烟输出（58 项全部通过）

```
[PASS] 拖拽 PDF 到窗口后加载：1 个文件
[PASS] 加载 2 个文件：实际 2
[PASS] 可用页数 3：实际 3
[PASS] 窗口标题：pdfcut V1.5 — 2 个文件 / 3 页 — 0 个片段
[PASS] 框选生成 3 个片段：实际 3
[PASS] clip 等于框选矩形（pt，左上原点）：(20.0, 20.0, 260.0, 220.0)
[PASS] 撤销框选后剩 2 个：实际 2
[PASS] 补回第 3 个片段：实际 3
[PASS] 版式有效：269.6 × 392.9 pt
[PASS] 旋转片段 90°：rotate=90
[PASS] 列表显示旋转标记：200×240 pt · ↻90°
[PASS] 片段缩略图跟随旋转
[PASS] 手动目标格 (1,0)：(1, 0)
[PASS] 冲突提示可见：片段 1 与片段 2 争用格 (1,0)，靠后的片段优先，前者改为自动填充
[PASS] 改回自动后冲突提示消失
[PASS] 窗口截图成功：1440x900
[PASS] 截图已保存：D:\通用项目\pdf-cut-layout\out\gui-main.png
[PASS] 边距过大被拦截并提示：边距过大：2×margin=600pt 已超过纸张短边 59
[PASS] 非法版式时导出按钮禁用
[PASS] 恢复合法版式
[PASS] 下移改变片段顺序
[PASS] 撤销恢复原顺序
[PASS] 删除片段：实际 2
[PASS] 撤销删除：实际 3
[PASS] 撤销后旋转/目标格仍在：rot=90 cell=(1, 0)
[PASS] 导出页数 = ceil(3/4) = 1：实际 1
[PASS] 页面尺寸 A4：595.28x841.89pt
[PASS] 可提取文字：113 字符
[PASS] 旋转片段内容完整（TOK-B2 存在）
[PASS] 旋转后文字为竖排（bbox 高>宽）：[84.9, 286.3, 101.8, 331.0]
[PASS] 手动指定格 (1,0) 得到第 1 个片段：左上Q1第1页·纵向切块测试中文提取验证：块级切割重组TOK
[PASS] 工程文件已保存：D:\通用项目\pdf-cut-layout\out\gui-smoke.pdfcut
[PASS] 工程 schemaVersion：1
[PASS] 工程记录 2 个源文件
[PASS] 工程包含相对路径：../samples/sample.pdf
[PASS] 保存后 dirty=False
[PASS] 重置工作区
[PASS] 重新打开工程：2 个文件
[PASS] 片段数量恢复：3
[PASS] 片段状态完全恢复（页/clip/旋转/目标格）：[(0, (20.0, 20.0, 260.0, 220.0), 0, (1, 0)), (0, (320.0, 60.0, 520.0, 300.0), 90, None), (0, (300.0, 500.0, 480.0, 740.0), 0, None)]
[PASS] 版式恢复：('A4', 2, 2, 24.0, 8.0)
[PASS] 标题显示工程文件名：pdfcut V1.5 — 工程 gui-smoke.pdfcut — 2 个文件 / 3 页 — 3 个片段
[PASS] 打开工程后 dirty=False
[PASS] 重开工程后导出 1 页：1
[PASS] 预览生成 1 页：1
[PASS] 预览标题：拼版预览：1 页（3 个片段 / 每页 4 格 · A4 2
[PASS] 单页时翻页按钮禁用
[PASS] 预览不修改工程状态
[PASS] 无目标格冲突：[]
[PASS] 5 片段预览为 2 页：2
[PASS] 预览翻页与边界按钮：第 2 / 2 页
[PASS] 恢复 3 个片段：3
[PASS] 移除第 2 个文档
[PASS] 移除后剩 1 个文档：1
[PASS] 撤销移除文档：2 文档 / 3 片段
[PASS] 缺文件时工程仍可打开（不崩溃）
[PASS] 缺失文档被跳过，剩 1 个：1
[PASS] 引用缺失文档的片段被清理：0
[PASS] 鼠标拖拽框选（真实事件链）：1

全部通过
```

---

## 4. 验收流程实况

操作序列（与冒烟一致，等价于手工操作）：

1. 打开 `samples\sample.pdf`（2 页）+ `samples\extra.pdf`（1 页）；
2. 选 `sample.pdf` 第 1 页，框选 3 个矩形：
   `(20,20)-(260,220)`、`(320,60)-(520,300)`、`(300,500)-(480,740)`；
3. 第 2 个片段旋转 90°；
4. 第 1 个片段手动指定目标格 `(1,0)`；
5. 版式 A4 / 2×2 / margin 24 / gap 8 → 预计 1 页；
6. 保存工程 → `out\gui-smoke.pdfcut`；
7. 关闭工作区（重置）→ 重新打开该工程。

### 4.1 重开后的状态

```
重新打开工程：2 个文件
片段数量恢复：3
片段状态完全恢复（页/clip/旋转/目标格）：
[(0, (20.0, 20.0, 260.0, 220.0), 0, (1, 0)),
 (0, (320.0, 60.0, 520.0, 300.0), 90, None),
 (0, (300.0, 500.0, 480.0, 740.0), 0, None)]
版式恢复：('A4', 2, 2, 24.0, 8.0)
标题显示工程文件名：pdfcut V1.5 — 工程 gui-smoke.pdfcut — 2 个文件 / 3 页 — 3 个片段
```

文档 uid 会重新分配（内部标识），页号 / clip / 旋转 / 目标格 / 版式全部一致。

### 4.2 导出与旋转验证

```
文件：out\gui-smoke.pdf（8968 字节）
页数：1
  第1页 595.28x841.89pt rotation=0 文字 113 字符 图片 1 矢量 27
  | 左上 Q1 … TOK-A1 … 第1页 · 文字保真 … TOK-B2 … 第1页 · 图片
```

- 页数 `ceil(3/4)=1`、A4 尺寸 ✓；
- 旋转片段位于 `cell(0,0)`：`TOK-B2` 存在（内容完整），其 span bbox 为
  `[84.9, 286.3, 101.8, 331.0]`，宽 16.9 / 高 44.7 → **高大于宽，确认竖排 90°**；
- 手动指定 `cell(1,0)` 的片段文本以 `左上Q1…TOK-A1` 开头，确认落位正确；
- 字体仍为嵌入字体、图片仍是图片对象（未栅格化）。

### 4.3 拼版预览

- `预览生成 1 页`、`预览翻页与边界按钮：第 2 / 2 页`（5 片段用例）；
- `预览不修改工程状态`（预览前后 `dirty` 不变）；
- 预览截图：`docs\gui-preview.png`（真实 windows 平台，显示旋转片段与翻页按钮）。

---

## 5. 截图

| 文件 | 说明 |
| --- | --- |
| `docs\gui-main.png` | 主窗口（真实 windows 平台，1460×920）：工程菜单、片段 `格(1,0)`、`↻90°`、旋转/目标格控件 |
| `docs\gui-preview.png` | 拼版预览对话框：1/1 页、旋转片段竖排、翻页与导出按钮 |
| `out\gui-main.png` | offscreen 同场景截图（冒烟产物） |

---

## 6. V0 无回归

```
python tests\smoke.py
# 18/18 个用例通过

python -m pdfcut cut samples\sample.pdf --cut 2x2 --layout 2x2 --paper A4 --margin 24 --gap 8 `
    -o out\sample-2x2-A4.pdf --dump-plan out\sample-2x2-A4.plan.json
python tests\verify.py --output out\sample-2x2-A4.pdf --plan out\sample-2x2-A4.plan.json
# 结果：全部 17 项通过
```

V0 输出仍为 8 片段 → 2 页 A4，每页 595.28×841.89pt、167 字符、图片 1、矢量 36。

---

## 7. 工程文件格式（`.pdfcut`）

`out\gui-smoke.pdfcut` 实际内容（节选）：

```json
{
  "schemaVersion": 1,
  "app": "pdfcut",
  "appVersion": "1.5.0",
  "savedAt": "2026-12-11T15:36:00",
  "layout": {"paper": "A4", "rows": 2, "cols": 2, "margin": 24.0, "gap": 8.0},
  "sources": [
    {"path": "D:\\通用项目\\pdf-cut-layout\\samples\\sample.pdf", "relative": "../samples/sample.pdf"},
    {"path": "D:\\通用项目\\pdf-cut-layout\\samples\\extra.pdf",  "relative": "../samples/extra.pdf"}
  ],
  "fragments": [
    {"source": 0, "page": 1, "clip": [20.0, 20.0, 260.0, 220.0], "rotate": 0, "cell": [1, 0]},
    {"source": 0, "page": 1, "clip": [320.0, 60.0, 520.0, 300.0], "rotate": 90, "cell": null},
    {"source": 0, "page": 1, "clip": [300.0, 500.0, 480.0, 740.0], "rotate": 0, "cell": null}
  ]
}
```

打开规则：

- 路径解析优先用 `relative`（相对工程文件目录），不存在再用 `path`；
- 源文件缺失或损坏 → 跳过该文档，弹窗列出，其余照常恢复；
- 片段引用的文档缺失 / 页码越界 / clip 无效 → 丢弃该片段并提示；
- `cell` 超出当前网格 → 改为自动填充并提示；
- `schemaVersion` 不是 1 → 明确报错，不猜测。

---

## 8. 行为规则（目标格）

- 页数固定为 `ceil(片段数 / 每页格数)`，**手动目标格不会增加页数**；
- 默认按列表顺序行优先填格；
- 显式 `cell` 在该片段所属页内生效；页由列表顺序决定（第 i 个片段属于第 `i // 每页格数` 页）；
- 同一页两个片段争用同一格 → **列表中靠后的片段占用**，靠前的回退到该页第一个空位，
  版式面板显示橙色提示；
- 目标格超出当前网格（例如把 2×2 改成 1×2 后）→ 视为自动填充并提示。

---

## 9. 已知限制

| 限制 | 说明 |
| --- | --- |
| 旋转不支持非 90° 倍数 | 只有 0/90/180/270（PDF 内容旋转的固有约束） |
| 旋转后按旋转后的宽高比等比缩放 | 内容较少时格内仍留白（`fit` 语义），不会拉伸 |
| 目标格不能跨页指定 | `cell` 只描述页内行列，页由列表顺序决定 |
| 移除文档不释放内存 | 为支持撤销，被移除文档的 `SourceDoc` 保留到关闭工作区 |
| 工程不保存当前页/缩放 | 只保存文档、片段、版式 |
| 工程不保存导出路径/预览状态 | 预览是临时文件，关闭即删 |
| 撤销不包含版式参数 | 纸张/网格/边距变更不进撤销栈（改动本身即时生效） |
| 注释/表单/链接/书签 | 继承 V0 限制，不随内容复制 |
| 缺文件工程 | 只提示并跳过，不提供"重新定位文件"对话框（V1.6） |

---

## 10. 实现中修掉的问题

1. **显式目标格把页数撑大**：初版把显式 `cell` 直接交给 `paginate`，与自动片段的占位冲突时会 `flush` 出新页（3 片段变 2 页）。改为先做"页内换位"分配（`export.assign_placements`），页数固定，再把结果交给 `paginate` 执行。
2. **文档移除会让片段引用失效**：`PageRef` 从 `doc_index` 改为稳定 `doc_uid`，移除/恢复文档时片段无需重映射；`doc_index` 只在导出瞬间由列表顺序推导。
3. **工程加载时片段被清空**：`_apply_project` 里多写了一次 `store.reset()`，会在 `set_fragments` 之后清空片段，已删除。
4. **撤销无法覆盖文档移除**：撤销快照升级为 `(documents, fragments)` 二元组，文档与片段在同一个历史栈里。
5. **旋转缩略图缓存未跟随**：缩略图缓存 key 增加 `rotate`，旋转后列表图标即时更新；`thumbs.fragment_pixmap` 也传 `rotate`，与导出同参数。
6. **`rotate` 的定位语义**：用纯色矩形探针确认 `show_pdf_page(rotate=90, keep_proportion=True)` 会按旋转后的宽高比等比缩放并居中，不会裁切（`tests` 里用 bbox 宽高互换断言）。

---

## 11. GBK 控制台兼容性修复

### 11.1 问题复现

在默认中文 Windows PowerShell（代码页 936）中，不设置 `PYTHONIOENCODING` 直接运行：

```powershell
chcp
# 活动代码页: 936
python -c "import sys; print(sys.stdout.encoding)"
# gbk

python tests\gui_smoke.py
```

修复前报错：

```
UnicodeEncodeError: 'gbk' codec can't encode character '\u21bb' in position 29:
illegal multibyte sequence
```

触发点是 `check()` 打印旋转片段详情 `200×240 pt · ↻90°` 中的 `↻`（U+21BB，不在 GBK 字符集）。

### 11.2 修复

`tests/gui_smoke.py`、`tests/smoke.py`、`tests/verify.py` 入口统一调用 `setup_console()`：

```python
for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8", errors="replace")
if os.name == "nt" and sys.stdout.isatty():
    ctypes.windll.kernel32.SetConsoleOutputCP(65001)   # 真实控制台：中文与符号都可读
```

- 管道/重定向时只改编码与错误处理，不碰控制台代码页；
- 直接连控制台时把代码页切到 65001，`↻` 与中文都能正常显示；
- 不依赖用户设置 `PYTHONIOENCODING` / `PYTHONUTF8`。

### 11.3 实测（清除两个环境变量后）

```powershell
Remove-Item Env:PYTHONIOENCODING -ErrorAction SilentlyContinue
Remove-Item Env:PYTHONUTF8 -ErrorAction SilentlyContinue
python tests\gui_smoke.py
```

```
[PASS] 移除后剩 1 个文档：1
[PASS] 撤销移除文档：2 文档 / 3 片段
[PASS] 缺文件时工程仍可打开（不崩溃）
[PASS] 缺失文档被跳过，剩 1 个：1
[PASS] 引用缺失文档的片段被清理：0
[PASS] 鼠标拖拽框选（真实事件链）：1

全部通过
exit=0
```

`↻90°` 一行也正常打印：

```
[PASS] 列表显示旋转标记：200×240 pt · ↻90°
```

另两个脚本同环境重跑：

```
python tests\smoke.py
# 18/18 个用例通过（exit=0）

python tests\verify.py --output out\sample-2x2-A4.pdf --plan out\sample-2x2-A4.plan.json
# 结果：全部 17 项通过（exit=0）
```

脚本自身再次确认环境确为 GBK：`python -c "import sys; print(sys.stdout.encoding)"` → `gbk`。
