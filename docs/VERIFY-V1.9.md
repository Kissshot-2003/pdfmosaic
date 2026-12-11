# V1.9 验证记录（VERIFY-V1.9）

V1.9 在不推翻网格的前提下加入**页内微调**：片段的偏移（offset）与缩放（scale），
并把拼版预览从只读改为可编辑，编辑直接写回工程并进入统一撤销栈。

- 系统：Windows（win32 64-bit）
- Python：3.14.8／PyMuPDF 1.28.0／PySide6 6.11.1
- 项目根：`D:\通用项目\pdf-cut-layout`
- 默认 GBK 控制台

---

## 1. 本轮改动

| 需求 | 实现 |
| --- | --- |
| 数据模型 | `ClipFragment` 增加 `offset_dx / offset_dy（pt）/ scale（0.2–3.0）`；`FragmentSpec` 增加 `offset_dx / offset_dy / user_scale` |
| 目标矩形 | `geometry.target_rect(cell, dx, dy, scale)`：先平移（相对单元格中心），再以中心缩放；cell 语义不变 |
| 越界裁剪 | `engine.compose` 计算 target ∩ 纸张；超出时按比例裁剪源 clip，只放可见部分；`on_overflow` 回调计数 |
| 工程 | `schemaVersion: 3`，片段写 `offset_dx/offset_dy/scale`；读 1/2/3，缺字段默认 0/0/1；scale 越界置 1 |
| 片段属性 | 属性区新增 `dx / dy / ×scale` 三个输入 + 「重置位置/缩放」；非法值范围限制 |
| 预览可编辑 | 预览改为 `QGraphicsView`：拖动改 offset、四角手柄改 scale、双击重置、方向键 1/10pt、吸附（4px） |
| 预览写回 | 拖动中 `notify=False` 静默更新，结束统一 `notify_changed()`；手势开始压入撤销栈；「还原到打开预览时」 |
| 提示 | 状态栏显示「超出页面 N 个（导出时裁切）」；预览信息栏显示 rect/offset/scale |

---

## 2. 导出几何实测

3 片段 A4 2x2（`sample.pdf` 第 1 页）。

### 2.1 移动 + 缩小

片段 `fragments[0]`（cell(0,0)，clip `300,500,480,740`）：`offset=(30,20)`、`scale=0.8`。

| 项 | 值 |
| --- | --- |
| cell(0,0) | `(24, 24, 293.64, 416.94)` |
| 目标矩形（公式） | **`(80.96, 83.29, 296.68, 397.65)`** |
| 导出后该区域文字 | `第1页·图片中文提取验证…TOK-D4`（非空） |
| 导出内容越页 bbox | **0 处** |

```
[PASS] 属性设置偏移/缩放：30.0,20.0,0.8
[PASS] 导出片段内容位于偏移/缩放后的目标矩形内：target=[81.0, 83.3, 296.7, 397.7]
```

### 2.2 放大到 1.2（越界裁剪）

片段 `fragments[1]`（cell(1,1)，旋转 90° + 裁剪，clip `320,60,520,300`）：`scale=1.2`。

| 项 | 值 |
| --- | --- |
| cell(1,1) 中心 | `(451.46, 612.41)` |
| 目标矩形 | `(-2.96, 385.65, 320.60, 857.18)`（左边超出页面、底部超出 841.89） |
| `overflow_count` | **1** |
| 导出后 | 内容完整（`TOK-B2` 存在），文字 bbox 全部在页面内（0 处越界） |

```
[PASS] 放大后片段超出页面：1
[PASS] 越界片段内容仍导出（已裁切）
[PASS] 导出内容不越出纸张页边（已裁切）：0 处越界
```

产物：`out\gui-v19-transform.pdf`。

---

## 3. 可编辑预览实测

```
[PASS] 可编辑预览：1 页
[PASS] 预览显示选中片段信息：片段 1：rect (24,24)-(294,417) · 偏移 (+0,+0) pt · 缩放 ×1.00
[PASS] 预览真实鼠标拖动写回 offset：8.0,8.0
[PASS] 预览拖动写回 offset：28.0,24.0
[PASS] 预览方向键微调 1pt
[PASS] 预览角手柄缩放：1.00 → 1.42
[PASS] 预览双击重置
[PASS] 预览编辑进入统一撤销栈
[PASS] 还原到打开预览时
[PASS] 预览吸附到页面左边：left=0.00
```

- 真实鼠标路径：`QTest.mousePress → mouseMove → mouseRelease`，offset 从 0 变到 `(8,8)`；
- 拖动中吸附到其他片段左边（`28,24` 中的 x 被吸到 34.96 附近）；
- 角手柄缩放 1.00 → 1.42（以片段中心为基准）；
- 双击重置为 `(0,0,1)`；Ctrl+Z 恢复编辑前；「还原到打开预览时」恢复打开时快照；
- 向页面左边拖动时 left 吸附到 **0.00**。

编辑写回规则：拖动开始压入撤销快照；拖动过程静默写 store（`notify=False`）；
松开时 `notify_changed()` 触发主窗口刷新。预览不监听 `store.changed`，避免拖动时重建场景。

---

## 4. 工程（schema 3）与向后兼容

```json
{
  "schemaVersion": 3,
  "fragments": [
    {"source": 0, "page": 1, "clip": [...], "rotate": 0, "cell": [0, 0],
     "trim": false, "offset_dx": 30.0, "offset_dy": 20.0, "scale": 0.8}
  ]
}
```

```
[PASS] 工程 schemaVersion=3：3
[PASS] 工程写入 offset/scale
[PASS] 工程恢复偏移/缩放
[PASS] 工程恢复第二片段缩放
[PASS] schema 2 旧工程默认 offset=0 / scale=1
```

迁移：schema 1/2 缺少 `offset_dx/offset_dy/scale` → 默认 `0/0/1`；`scale` 超出 0.2–3.0 时置 1 并提示；
保存一律写 schema 3。

产物：`out\gui-v19.pdfcut`（schema 3）、`out\gui-v19-legacy2.pdfcut`（模拟 schema 2）。

---

## 5. 测试通过数

| 测试 | 结果 |
| --- | --- |
| `tests/gui_smoke.py` | **155/155**（V1.8 的 135 项 + V1.9 的 20 项） |
| `tests/smoke.py` | **24/24** |
| `tests/verify.py` | **17 项，rc=0** |

---

## 6. 截图

| 文件 | 说明 |
| --- | --- |
| `docs\gui-main.png` | 片段属性 `dx/dy/×scale` 与「重置位置/缩放」、状态栏偏移提示 |
| `docs\gui-preview-edit.png` | 可编辑预览：选中片段 1（蓝框 + 4 角手柄）、顶部 rect/offset/scale、还原/导出按钮 |
| `out\gui-main.png` | offscreen 冒烟截图 |

---

## 7. 已知限制

| 限制 | 说明 |
| --- | --- |
| 越界裁剪是线性近似 | 按 visible 占 target 的比例裁剪源 clip，忽略 keep_proportion 的居中留白偏差（通常 < 1pt） |
| 预览内容不随拖动重绘 | 预览用片段缩略图按目标矩形绘制；拖动只移动框，内容不重新排版（导出结果为准） |
| 预览缩放以中心为基准 | 四角手柄等比缩放，不支持非等比拉伸 |
| 预览编辑不可部分撤销 | 一次手势一个撤销步；关闭对话框不询问，提供「还原到打开预览时」 |
| 画布不显示偏移/缩放 | 主画布仍显示源页框选（clip）；偏移/缩放在预览与导出中体现 |
| 偏移可任意大 | 允许拖出页面，导出时裁切并提示数量 |
| 其它 | 沿用 V1.8 的限制（批量同步、注释/跨页等） |

---

## 8. 本轮修掉的问题

1. **预览 item 缺少 rect 属性**：吸附目标构建时访问 `PreviewItem.rect` 失败，补属性。
2. **预览测试辅助不写回**：`drag_transform` 只改 scene，未发 `transformChanged`，导致 store 不更新；补发信号。
3. **`_on_edit_finished` 的 0 值陷阱**：`selected_index or -1` 会把索引 0 当成 -1，改为显式判断。
4. **旧预览测试调用签名**：`_page_count` 改为方法后更新测试；schemaVersion 断言由 2 改为 3。

---

## 9. 验收反馈修复：预览内容跟随选框

### 9.1 现象

可编辑预览中拖动/缩放片段时，只有边框（含手柄）在动，片段内容停在旧位置；截图里选框与内容明显错位，
“所见即所得”不成立。

### 9.2 根因

1. **`QRectF` 构造参数错误**：预览 item 用 `QRectF(x0, y0, x1, y1)`，而 Qt 的第三、四参数是**宽、高**，
   导致所有预览矩形被放大成 `x1 × y1`，内容与框的尺寸/中心都不对；
2. 内容由父 item 在 `paint()` 里 `drawPixmap(rect)` 绘制，拖动时只更新 rect，缺少独立的跟随项。

### 9.3 修复

- 统一改用 `QRectF(x0, y0, x1 - x0, y1 - y0)` 构造（`PreviewItem.__init__` 与 `set_rect`）；
- 内容改为 `QGraphicsPixmapItem` **子项**（`ItemStacksBehindParent`，画在边框之下）：
  - 拖动/缩放时 `_sync_content()` 以等比缩放居中到当前 rect（`setScale` + `setPos`），
    内容与边框同源、实时跟随；
  - 等比规则 `min(rect.w/pix_w, rect.h/pix_h)`，与导出的 `keep_proportion` 一致；
- 松手（`_on_edit_finished`）后把该片段换成 **380px** 高清缩略图，拖动过程仍用 180px 缓存图保证流畅；
- 内容子项不接收鼠标事件，叠放顺序只由父 item 的 z 值决定，不因选中/拖动闪烁。

### 9.4 修复后数据（预览场景坐标，pt）

| 片段 | item rect | 内容 rect | 说明 |
| --- | --- | --- | --- |
| 1（offset 30/20，×0.8） | `(81.0, 83.3, 296.7, 397.7)` | `(81.0, 150.6, 296.7, 330.4)` | 宽贴满、上下居中 |
| 2 | `(301.6, 24.0, 571.3, 416.9)` | `(301.6, 58.7, 571.3, 382.3)` | 宽贴满 |
| 3 | `(24.0, 424.9, 293.6, 817.9)` | `(27.8, 424.9, 289.8, 817.9)` | 高贴满 |

```
[PASS] 预览选框与目标矩形一致
[PASS] 预览内容随选框移动（中心一致）
[PASS] 预览内容等比填充选框（一边贴满）
[PASS] 预览缩放时内容同步缩放并居中
```

截图已重拍：`docs\gui-preview-edit.png` 中片段 1（偏移 +30/+20、×0.80）的“左上 Q1 / 红框 / 对角线”
完整落在蓝框内，片段 2、3 的内容也与各自选框一致。

### 9.5 重新测试

| 测试 | 结果 |
| --- | --- |
| `tests/gui_smoke.py` | **159/159** |
| `tests/smoke.py` | **24/24** |
| `tests/verify.py` | **17 项，rc=0** |
