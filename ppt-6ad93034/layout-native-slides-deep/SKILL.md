---
name: layout-native-slides-deep
description: Template-faithful, source-grounded transactional editing for academic PPTX. Use when a real template or starting deck must be created from or edited locally without collateral slide/master changes, with stale-edit rejection, claim-local source guards, reversible versions, LibreOffice PDF/PNG rendering and exact per-page diff. Supports create/edit/adapt under /input, /app/work and /app/output; not a general paper summarizer or deck beautifier.
---

# Layout-native slides deep：模板继承与来源约束的局部编辑事务

核心问题不是“重新生成一份更像模板的 PPT”，而是**只改被请求的页和对象，保留真实母版/布局/主题，证明没改坏别处、能拒绝过期或无来源编辑、能真实回退**。事务以 inspect 得到的页内 `shape_key`、placeholder/layout、bbox、文本/对象指纹和页面关系为条件；任何 guard、source quote 或 grounding 不匹配，整批不发布。不要绕开事务直接重建全稿。

## 适用与不适用

适用：真实 template + create；真实 starting deck + edit/adapt；多轮局部文字、位置/尺寸、图片、占位符和备注修改；需要 before/after、版本回退、未目标页零视觉变化的场景。

不适用：无材料自由创作、论文精读/综述、科研绘图算法、复杂动画/视频/SmartArt 内部编辑、PowerPoint 专有渲染认证、批量删除或重排。扫描 PDF 无文本层时 quote 无法验证，应 partial，不得编造来源。

## 环境与预算

Python 3，已安装的 `python-pptx`、`pymupdf`、Pillow；真实导出需 LibreOffice，PNG 首选 `pdftoppm`。脚本从 `SOFFICE`、`PATH` 和平台标准应用位置动态发现工具，不联网、不自动 pip install。缺工具时诚实 partial；没有 PDF 就绝不写渲染成功。

官方环境只使用 `/input`、`/app/work`、`/app/output`，Skill 位于 `/skills/weekly-skill`。总预算 **900 秒 / 64 model requests**：正常路径控制在 inspect 1 次、读摘要和写 operations 1–2 次、apply 1 次、读审计/目检 1–2 次、必要时 rollback 1 次。先保存 partial，再完善，不消耗预算做全稿重建对照。

## 标准调用

```bash
S=/skills/weekly-skill
python3 $S/scripts/slide_tx.py inspect \
  --input /input --work /app/work --output /app/output
# Agent 阅读 inspection.json、source_text.json 和真实 workorder，编写 operations.json
python3 $S/scripts/slide_tx.py apply \
  --input /input --work /app/work --output /app/output \
  --operations /app/work/operations.json
# 仅在需要回到某版本时：
python3 $S/scripts/slide_tx.py rollback \
  --work /app/work --output /app/output --version v001_before
```

`inspect` 先写合法 `status=partial` 的 result，再读取真实 `/input/case.json`、`/input/task.md`、`material.json` 与 `artifacts/slide-workorder.json`（存在时），并解析 PPTX/PDF。模式、材料和页数优先来自 workorder，文件名发现只是兜底。Create 会从真实 template 包中移除示例页，但保留全部 master/layout/theme；edit/adapt 保留 starting deck。每页记录 shape key/id、placeholder、layout/master part、bbox（EMU/inch）、文本 hash、对象指纹、图片 hash、notes、relationships；`authoring_base` 是下一轮事务唯一合法基线。

## Agent 如何编写事务

先读 `references/transactions.md`，再读 `/app/work/inspection.json` 和 `/app/work/source_text.json`。从真实论文页抽取短 quote；不要使用标签或想象内容。一个最小编辑操作：

```json
{
  "schema_version": "slide-transaction-v1",
  "transaction_id": "round-2-local-fix",
  "base": {"source_sha256": "COPY_INSPECTION", "deck_fingerprint": "COPY_INSPECTION"},
  "operations": [{
    "op_id": "p2-result",
    "op": "update_text",
    "slide_index": 2,
    "shape_key": "slide-2:shape-4",
    "expected_before": "Baseline: 42 ms",
    "text": "Observed: 37 ms",
    "reason": "Update only the requested result object.",
    "source_refs": [{"source": "paper.pdf", "page": 2, "quote": "Observed: 37 ms"}],
    "grounding": {"kind": "verbatim", "text": "Observed: 37 ms", "source_ref_index": 0,
                  "required_terms": ["37 ms"], "number_policy": "subset"}
  }]
}
```

这是接口片段，不是正式答案；实际 shape key、base、quote 必须来自本次 inspect/source。支持 create 的 `add_slide/add_text/add_image/set_notes/fill_placeholder`，edit/adapt 的 `update_text/move_or_resize/replace_text_in_shape/set_notes/fill_placeholder`。所有操作都需要 `op_id/reason/expected_before/source_refs`；create 用显式 absent guard。目标页和 shape 标识不可省略。不要绕过 stale guard；冲突时重新 inspect、理解别人的后续修改，再写新事务。

`grounding` 对每个文本/备注操作必填：`kind` 为 `verbatim/paraphrase/navigation`，`text` 必须精确等于本次修改的文本、替换片段或备注；`source_ref_index` 绑定一条已验证 quote；`required_terms` 必须同时出现在新文本和 quote；`number_policy=subset` 要求新文本中的每个数字都来自绑定 quote。`verbatim` 还要求新文本是 quote 的连续逐字片段。导航文字必须显式标为 `navigation` 且不得带数字。该门禁验证来源一致性，不替代科学判断。

Create 时从真实 template 打开 PPTX，用实际 layout 名、layout part 或索引 `add_slide`；随后用 `fill_placeholder` 优先填充模板槽位，或添加可编辑文本、图片、备注。已有 template 示例页不会进入 create 成稿。`add_image` 在声明框内等比适配并居中，不拉伸、不裁切。局部替换优先在现有 run 内完成，保留富文本、段落属性与样式。

## 输出与完成标准

`/app/output` 至少保留：

- `presentation.pptx`：真实可编辑交付稿；
- `render/baseline.pdf`、`render/final.pdf`、`baseline_png/`、`final_png/`、`diff/`；
- `transaction/operations.json`、`transaction.json`、`rollback_command.txt`、失败时的 `last_failure.json`；
- `page_evidence_map.json`：页/操作到已验证 source/page/quote/grounding；
- `inspection.json`、`source_text.json`、`layout_audit.json`、`render_audit.json`、`diff_audit.json`、`template_audit.json`、`editability_audit.json`；
- `versions/index.json` 与 before/after PPTX 快照；rollback 后另有 `transaction/rollback.json`；
- `result.json`：真实 case_id、`output_contract.fields` 的**每个根字段**、`status/sources/uncertainty/change_log`。未知语义字段保持类型正确的 null/空容器并列 uncertainty，不猜测填值。

Edit/adapt 的未目标页 `changed_pixel_ratio` 必须全为 0；否则结果明确失败。目标页应出现与操作相称的变化；notes-only 可为 0。逐页 diff 是无阈值 RGB 比较，MSE 定义见 `references/visual-audit.md`。发布前还会核对 PDF/PNG 页数、相同页尺寸、PNG SHA-256、PDF 字体、文本边界和预期文本；任一关键失败都不替换正式 PPTX。

Workorder 声明 `slide_count`（或 `total_slides/target_slide_count/page_count`）时，候选页数必须精确相等。渲染与审计先在 `/app/work` 的隐藏 staging 目录完成，通过后才整体发布，因此失败候选不会覆盖上一版正式 PDF/PNG。

## 渲染后必做检查

读 `diff_audit.json`、`layout_audit.json`、`render_audit.json`、`template_audit.json`、`editability_audit.json`，并实际打开目标页 baseline/final PNG、至少一页未目标控制和红色 diff。检查出界、非白名单重叠、文本容量风险、字体替换、图片裁切、PDF 页数和预期文本。容量只是 `0.52em/1.2em` 几何估算，不等于实测排版；PDF 文本命中也不证明视觉无裁切。发现明显问题后，基于最新 inspection 写新事务修复，不直接覆盖 PPTX。

## 异常、partial 与回退

- **stale text/object/base/notes**：非零退出，错误带具体 JSON 路径；整批不发布，正式 deck 保持原 hash。
- **quote 不在声明源页、grounding 数字/术语不符、材料/目标缺失、非法 bbox**：非零退出，不静默跳过该 op。
- **LibreOffice 缺失/失败**：可保留 editable PPTX，但 PDF/PNG/diff 为 unavailable，status partial。
- **pdftoppm 缺失**：使用真实 PyMuPDF 栅格并在 uncertainty 声明 fallback。
- **未目标页像素变化、PDF/PNG 不一致、模板 part 被改**：发布前失败，候选不进入正式 presentation。
- **rollback**：恢复快照到 current 和 presentation，比较规范化对象/文本/样式/关系/几何指纹，并重新导出该快照的 PDF/PNG；diff 明确标为 unavailable，不把旧事务 diff 冒充回退结果。
- **预算不足/异常中断**：保留当前诚实 result 与已生成真实产物，uncertainty 写缺项，不伪造完成状态。

## 可运行合成示例

`examples/run_example.sh` 生成 5 页 starting deck + template + 5 页合成论文 PDF，跑 inspect→显式 operations→只改 2–5 页指定对象→apply/render/diff→stale 反例→rollback；另跑 2 页 create（含 add_text/add_image/notes）。

```bash
bash /skills/weekly-skill/examples/run_example.sh /app/work/synthetic-test
python3 /skills/weekly-skill/scripts/deep_self_test.py --root /app/work/deep-test
```

`deep_self_test.py` 覆盖模板示例页隔离、母版/布局/主题字节保留、富文本 run 保留、来源数字漂移拒绝、workorder 驱动与页数门禁、跨页 shape key 拒绝和占位符填充。示例不包含正式案例或官方分数。详见 `examples/README.md`；测试产物是运行期文件，不属于 Skill bundle。
