# SUBMISSION — layout-native-slides / deep-r2

## 好任务：局部修改不该变成全稿重写

学术汇报最常见的返工不是“从零做一份”，而是改一个结果、替换一个数字、挪动一个文本框、补一段备注。普通重建流程会把这些请求放大为全稿再生：后续页漂移、模板对象丢失、别人刚改过的内容被覆盖，而且很难回到上一版。

本作品把问题定义为**对象指纹约束的局部编辑事务**：Agent 必须先解剖真实 starting/template PPTX，再用页内稳定 shape 标识和 expected-before 编写显式事务。事务同时校验当前二进制 base、规范化 deck 指纹、每个目标的文本/对象/备注指纹以及 source/page/quote；任一条件过期，整批不发布。交付的不只是 PPTX，还有可执行回退、逐页精确视觉 diff 和未目标页零变化证据。

这一边界直接对应多轮演示稿迭代中的变更半径、并发覆盖和可逆性，不把作品扩张成通用论文摘要器或原子论断编译器。

## 好作品：可运行、可拒绝、可恢复

### 调用

```bash
S=/skills/weekly-skill
python3 $S/scripts/slide_tx.py inspect --input /input --work /app/work --output /app/output
# Agent 根据 inspection/source_text 和真实任务编写 /app/work/operations.json
python3 $S/scripts/slide_tx.py apply --input /input --work /app/work --output /app/output --operations /app/work/operations.json
# 可选：按 transaction/rollback_command.txt 恢复真实快照
python3 $S/scripts/slide_tx.py rollback --work /app/work --output /app/output --version v001_before
```

- **Inspect**：立即写类型正确的 partial result；读取真实 case/task、PPTX 和 PDF 文本层；记录每页 shape id/key、placeholder、layout/master、bbox、文本 hash、样式/几何/图片指纹、notes 和 relationships。
- **Template integrity**：对原有母版、版式、主题、字体和模板属性做 canonical-XML part 指纹；发布前任何改变或缺失都拒绝，备注创建合法新增的 notes theme 不误报。
- **Author**：create 支持 `add_slide/add_text/add_image/set_notes`；edit/adapt 支持 `update_text/move_or_resize/replace_text_in_shape/set_notes`。每个操作有 op_id、目标、expected_before、reason 和可在声明源页验证的 quote。
- **Apply/render**：先整批 preflight，再改隐藏 candidate；段落内替换保留未受影响 run 的字体/颜色/粗斜体，跨段替换明确拒绝；新增可见数字必须在已验证 source quote 中命中。候选 PPTX 使用固定 ZIP 元数据保存。LibreOffice 分别导出 baseline/final PDF，pdftoppm 生成逐页 PNG；输出精确 RGB 变化比例、MSE、红色 diff、目标/未目标页对照。另查模板完整性、形状出界、重叠例外、文本容量估算、PDF 页数与预期文本。
- **Rollback**：保存 before/after 快照和版本索引；恢复后用规范化对象、文本、样式、关系与几何指纹验证，不依赖二进制 hash 相同。
- **诚实异常**：stale guard、坏 quote、缺失目标均带 JSON 路径并非零退出；Office 不可用则保留可编辑 partial，不伪造 PDF/预览；未目标页非零变化明确失败。

完整 schema 和审计边界见 `references/transactions.md`、`references/visual-audit.md`。`examples/run_example.sh` 是现场生成材料的合成端到端示例，bundle 不含 PPTX/PDF/PNG 等二进制、正式答案或预生成测试输出。

## 好效果：本地真实合成运行证据

以下数据来自本作品 `examples/run_example.sh` 的真实运行（Python 3.12.14、python-pptx 1.0.2、LibreOffice 26.2.5.2、pdftoppm，120 dpi，1601×900 PNG）。**它们只是合成夹具的工程验证，不是官方 baseline、固定案例结果、相对比较或 benchmark score。未运行朴素全稿重建对照，因此不声称质量/效率相对增益。**

### 5 页 edit：只改第 2–5 页指定对象

第 1 页为未目标控制；操作依次为第 2 页 update_text、第 3 页 replace_text_in_shape、第 4 页 move_or_resize、第 5 页 set_notes。

| 页 | 操作/角色 | changed pixels | changed pixel ratio | MSE (RGB 0–255) |
|---|---|---:|---:|---:|
| 1 | 未目标控制 | 0 | 0.0000000000 | 0.000000 |
| 2 | 文本更新 | 2,672 / 1,440,900 | 0.0018543966 | 50.033465 |
| 3 | 子串替换 | 606 / 1,440,900 | 0.0004205705 | 9.005546 |
| 4 | 几何移动/缩窄 | 8,003 / 1,440,900 | 0.0055541675 | 133.168177 |
| 5 | 仅备注 | 0 | 0.0000000000 | 0.000000 |

- 目标页最大变化像素比例 **0.005554167534180026（约 0.5554%）**；未目标页最大变化比例 **0.0**，`untargeted_zero_change=true`。
- 第 5 页为 notes-only，视觉 0 是预期行为；事务对象指纹仍变化并保留版本记录。
- Layout audit：出界 0、非例外重叠 0、估算容量风险 0；render audit：PPTX/PDF 均 5 页，预期文本全部在对应 PDF 页找到，状态 pass。
- 目检了第 2/3/4 页 baseline/final、控制页和第 2/4 页红色 diff：文字可读，未见裁切或意外全页重排；第 4 页 diff 的新旧文字红色叠加是变更可视化，不是正式页缺陷。

### Stale expected-before 原子反例

成功 apply 后，反例使用**最新 base**，使第一个操作通过 guard，但第二个操作故意保留旧文本指纹。实际失败位置：

`operations.operations[1].expected_before: stale text fingerprint on slide-3:shape-4`

命令退出码为 2；尽管第一个操作可通过自身 guard，整批仍未发布，失败前后正式 `presentation.pptx` 的 SHA-256 完全一致。`transaction/last_failure.json` 保存了拒绝原因。

### 真实 rollback

回退到 `v001_before` 后：

- expected deck fingerprint：`40089004759b2d15b33d46156be94f2f9a749bf032f37ae4e6c0929c57210429`
- actual deck fingerprint：同上；`normalized_object_text_geometry_match=true`。
- 恢复快照到 current 和正式 PPTX；result 明示旧 final render 仍属于上一事务，避免把旧预览冒充回退后新渲染。

### Create 补充验证

从同一真实 template 现场创建 2 页，覆盖 add_slide、add_text、add_image、set_notes。PPTX/PDF 页数均为 2，预期文本检查 pass，新增页均为目标页，可编辑文本和图片真实存在。最新主流程复跑把 2:1 合成 PNG 放入 2.2:1 声明框，断言交付 picture 仍为 2:1、四个二次 crop offset 均为 0，`create_image_aspect_ratio_preserved_without_crop=true`。目检含文字与合成 PNG 的第 2 页，未见出界、拉伸或裁切；图片和数值均明确标为 synthetic。

### 已知限制

- 文本容量使用平均字宽/行高估算，不是 PowerPoint 实测排版；PDF 文本命中也不等于无视觉裁切，所以保留 PNG 目检步骤。
- LibreOffice 不等同桌面 PowerPoint；字体、动画、视频、SmartArt 内部结构和专有效果不在认证范围。
- 精确像素 diff 对渲染环境变化敏感，这是刻意严格的变更半径门禁，而非感知相似度评分。
- 文本/Markdown/CSV/TSV 来源只有逻辑页 1；扫描 PDF 无文本层时 quote 不能验证。没有 OCR 伪造文本锚点。
- 不支持 delete/reorder/replace_image；不假装提供这些操作的逆操作，回退由真实版本快照完成。

### deep-r2 新增回归证据（synthetic only）

- 先失败复现再修正：首批 7 项中 4 fail + 1 error，分别覆盖模板指纹缺失、富文本 run 压平、24→99 数字漂移和 PPTX 字节不确定；修正后首批 7/7 通过，追加循环替换原子反例后最终 8/8 通过。
- 两次独立完整回归均通过；edit/create 的 after deck fingerprint、after PPTX SHA256、全部 18 张 baseline/final/diff PNG hash 和逐页指标一致。diff JSON 仅运行时绝对路径不同。
- 目检 edit 控制页、目标页、红色 diff 和 create 两页：未见裁切、意外重排、图片拉伸或模板破坏。
- 本版本不引入 workorder、页数门禁或复杂内容管线；保持 69 分基线的 inspect→显式事务→apply/render→rollback 主路径。
