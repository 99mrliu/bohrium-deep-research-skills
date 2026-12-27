# SUBMISSION — layout-native-slides-deep

## 好任务：局部修改不该变成全稿重写

学术汇报最常见的返工不是“从零做一份”，而是改一个结果、替换一个数字、挪动一个文本框、补一段备注。普通重建流程会把这些请求放大为全稿再生：后续页漂移、模板对象丢失、别人刚改过的内容被覆盖，导出后字体或版式变化，而且很难回到上一版。

本作品把问题定义为**模板继承、来源约束和对象指纹共同保护的局部编辑事务**：Agent 先解剖真实 starting/template PPTX，再用页内稳定 shape 标识、placeholder、expected-before、source/page/quote 和 claim-local grounding 编写显式事务。任一条件过期或新文本数字不在绑定 quote 中，整批不发布。交付的不只是 PPTX，还有模板 part 字节审计、可编辑性审计、可执行回退、逐页精确视觉 diff 和 PDF/PNG 一致性证据。

## 好作品：可运行、可拒绝、可恢复

### 调用

```bash
S=/skills/weekly-skill
python3 $S/scripts/slide_tx.py inspect --input /input --work /app/work --output /app/output
# Agent 根据 inspection/source_text/workorder 编写 /app/work/operations.json
python3 $S/scripts/slide_tx.py apply --input /input --work /app/work --output /app/output --operations /app/work/operations.json
python3 $S/scripts/slide_tx.py rollback --work /app/work --output /app/output --version v001_before
```

- **真实契约读取**：读取 `case.json`、`task.md`、`material.json` 和 `artifacts/slide-workorder.json`；workorder 的模式、材料和页数优先于文件名猜测。
- **模板继承**：create 从真实 template 包建立空演示稿，移除模板示例页但保留 master/layout/theme；edit/adapt 保留真实 starting deck。母版、布局、主题和继承 presentation part 在发布前做字节 hash 对比。
- **对象级编辑**：支持 `add_slide/add_text/add_image/fill_placeholder/set_notes/update_text/replace_text_in_shape/move_or_resize`。占位符直接填充继承槽位；子串替换优先发生在原 run 内，保留富文本和段落属性；图片等比适配且不裁切。
- **来源约束**：每个操作有 source/page/quote；每个文本/备注操作还有 `grounding`，精确绑定修改值、quote、required terms 和数字子集。`verbatim` 要求连续逐字片段，`navigation` 不得带数字。
- **原子发布**：先整批 preflight，再改隐藏 candidate；渲染和审计在隐藏 staging 目录完成后才整体发布。未目标页像素变化、PDF/PNG 不一致、文本越界、模板 part 变化或 workorder 页数不符都会阻止发布，且不覆盖上一版正式预览。
- **渲染一致性**：LibreOffice 分别导出 baseline/final PDF，pdftoppm/PyMuPDF 生成逐页 PNG；审计页数、尺寸、SHA-256、预期文本、PDF 字体和文本边界。
- **回退**：保存 before/after 快照和版本索引；恢复后用规范化对象、文本、样式、关系、几何和模板指纹验证，并重新导出回退快照的 PDF/PNG。

完整 schema 和审计边界见 `references/transactions.md`、`references/visual-audit.md`。`examples/run_example.sh` 与 `scripts/deep_self_test.py` 现场生成合成材料，bundle 不含 PPTX/PDF/PNG 等二进制、正式答案或预生成测试输出。

## 好效果：本地真实合成运行证据

本深度版从 attempt **174952（69.00）** 的 `layout-native-slides` 基线恢复；另一候选 `source-grounded-slides` 对应 attempt **174955（64）**，未作为实现基线。以下数据来自深度版合成回归，**不是官方固定案例、官方分数或相对基础 Agent 的 benchmark 结论**。

### 失败复现 → 修复

深度回归先在基线上运行，首批 6 项中 5 项失败：create 保留模板示例页、富文本替换压成单 run、workorder 未驱动 adapt、来源数字漂移仍被发布、占位符填充不支持。修复后首批 6/6 通过；随后扩展 workorder 页数门禁，最终 **7/7 通过**。跨页 shape key 拒绝作为额外回归保持通过。

### 5 页 edit + 2 页 create 完整回归

- edit：第 1 页未目标控制 `changed_pixel_ratio=0`；第 2/3/4 页发生预期文字或几何变化，第 5 页 notes-only 视觉变化 0；`untargeted_zero_change=true`。
- 目标页最大变化像素比例 **0.005554167534180026（约 0.5554%）**；未目标页最大 **0.0**。
- stale expected-before 反例在 `operations.operations[1]` 非零失败，首个操作也未发布，正式 PPTX 二进制 SHA-256 不变。
- rollback 到 `v001_before` 后规范化指纹一致，并重新生成 5 页 PDF/PNG。
- create：PPTX/PDF/PNG 均为 2 页；模板 part 字节不变；2:1 合成图片放入 2.2:1 声明框后仍为 2:1，四个 crop offset 均为 0。
- 两次独立完整回归的 deck fingerprint、template fingerprint、逐页 diff 指标和 diff PNG SHA-256 全部相同。

### 目检

实际打开了 edit 控制页、目标页、几何页、红色 diff、create 两页、占位符页和富文本页：文字可读，未见裁切、意外全页重排、图片拉伸或模板示例页残留。PDF 字体记录为 Carlito，说明 LibreOffice 使用了替代字体；这不等于桌面 PowerPoint 字体认证。

### 已知限制

- 文本容量使用平均字宽/行高估算，不是 PowerPoint 实测排版；PDF 文本命中也不等于无视觉裁切，因此保留 PNG 目检步骤。
- LibreOffice 不等同桌面 PowerPoint；字体、动画、视频、SmartArt 内部结构和专有效果不在认证范围。
- 精确像素 diff 对渲染环境变化敏感，这是刻意严格的变更半径门禁，而非感知相似度评分。
- grounding 验证来源位置、术语和数字一致性，不证明科学因果、 paraphrase 完整性或所有隐含条件均已登记。
- 不支持 delete/reorder/replace_image；回退由真实版本快照完成。
- 公共 GitHub 当前可验证的是 69 分基线提交 `e2d23811c38ca2f21b3d421b83b2407e42839c6e`；本次深度版按约束未推送 GitHub，`GITHUB_URL.txt` 指向负责人统一发布的计划目录 `ppt-6ad93034/layout-native-slides-deep`。
