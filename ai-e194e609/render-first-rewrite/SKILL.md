---
name: render-first-rewrite
description: 用于科研 Word 稿件中编号且黄色高亮句段的保真改写与 DOCX 交付：生成逐段替换稿和核对表，并严格验证非目标段不变。适合需要可复现回写、错版防护和范围审计的编辑任务；不用于全文重排、未圈定段落或外部文献真实性核验。
---

# 科研写作保真改写：先完成替换稿，再确定性回写

本 Skill 的重心是下游 DOCX 定位、替换和交付，不是证据台账。只处理同时满足以下条件的 `word/document.xml` 段落：

1. 拼接段内各 run 的文本后，含唯一编号 `E` + 至少两位数字（如 `E01`）；
2. 至少一个 `w:r` 的 `w:rPr/w:highlight` 为 `w:val="yellow"`。

未编号段绝不修改；有编号但无黄色高亮、或有黄色高亮但无编号的段也不修改。目标数由实际提取结果决定，支持任意数量；固定案通常为 8 个、公开案为 9 个，但禁止据此补齐、截断或硬编码。

## 加载与目录契约

从 **`/skills/weekly-skill`** 加载本 Skill，并遵循该入口下的本文件。运行时使用以下契约：

- **`/input`**：只读输入。查找原始 `.docx` 与任务提供的 `case.json`；`case_id` 优先取任务 `case.json`，不得臆造研究内容。
- **`/app/work`**：可写中间目录。保存 `extraction.json` 和完整的 `draft_result.json`；不要在这里直接改原 DOCX。
- **`/app/output`**：最终交付目录。成功时至少有 `result.json`、`revised.docx`、`roundtrip_audit.json`；失败时仍须写 `result.json`，并尽可能写审计文件。
- 原始 `/input` 文件不变。所有路径通过命令参数显式传入，脚本自身不写机器专属绝对路径。

## 标准流程

### 1. 提取并冻结目标集合

在 Skill 目录执行（文件名按实际输入替换）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/docx_rewriter.py extract \
  --input-docx /input/manuscript.docx \
  --output /app/work/extraction.json
```

阅读 `targets` 中每项的 `target_id`、从 0 开始的 `paragraph_index`、`original_text`、`highlighted_text` 和 `unsupported_features`。同时检查 `input_sha256` 与非目标诊断。提取数与预期不符时，先排查高亮、编号、复杂结构，不得用预期数量强行覆盖实际集合。

### 2. 只生成逐段替换稿与保真核对表

为**每一个**提取目标写一项到 `/app/work/draft_result.json`。外层字段必须且只能是：

```json
{
  "case_id": "任务给定ID",
  "result": {
    "rewrites": [
      {
        "target_id": "E01",
        "replacement": "E01 完整替换段文字……",
        "fidelity_checklist": {
          "numbers_preserved": true,
          "required_numbers": ["原文所有关键数字"],
          "citations_preserved": true,
          "required_citations": ["[1]"],
          "research_status_preserved": true,
          "research_status_note": "预实验/正式研究/证据限制等如何保留",
          "core_meaning_preserved": true,
          "ai_repetition_reduced": true,
          "manual_semantic_review_required": true
        }
      }
    ]
  },
  "evidence": {
    "input_sha256": "提取所得SHA256",
    "generation": {
      "model": "实际模型名称与版本；未调用则明确说明",
      "random_settings": {
        "seed": null,
        "temperature": null,
        "top_p": null,
        "note": "记录实际采样/随机设置及未知项"
      }
    }
  },
  "status": "partial",
  "uncertainties": ["仍需人工语义复核的具体事项"]
}
```

逐段对照 `original_text`：保留编号、事实、数字、单位、引文、研究状态、因果强度与限制；主要消除机械重复、空泛评价和过度推断，不添加新证据。`replacement` 是完整段文字并保留原 `target_id`。`fidelity_checklist` 是逐段声明与人工复核依据，**不是脚本自动证明**。

成稿阶段直接执行以下编辑动作，不另建证据台账：

- 删除不承载事实的评价语和元话语；把原文已有的对象、动作、条件或结果前置，不补入新机制。
- 合并同一局部命题的无效重复，但保留比较基准、共同前提、否定范围和例外。趋势重报可压缩，零模型、对照及种子质量一类例外不可随之删除。
- 通过拆句、合句和主语显化调整节奏，不做近义词轮换；保持原段落功能、语言和术语。
- 区分方案、拟验证事项、验收目标、观测、自述、互动序列、构造示例与机制解释。引文仍附着于原来的主张，`may` 等限制词不得升级为因果或普遍结论。
- 写完后分别检查：原文每个独有事实在改文中是否有落点；改文每个事实是否能回指原文。目标已经清楚且随案说明允许保留时可轻改或保留，并在核对表说明理由。

### 3. 严格应用完整草稿

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/docx_rewriter.py apply \
  --input-docx /input/manuscript.docx \
  --draft-result /app/work/draft_result.json \
  --output-dir /app/output
```

`apply` 会重新从原 DOCX 提取目标，要求草稿 ID 集合与其**完全相等**，拒绝缺失、额外、重复 ID、空替换、空核对表、输入 SHA256 不一致及不支持结构。替换仅在目标段进行：首个 `w:t` 放完整 replacement，其余 `w:t` 置空，保留段/run XML 结构。预检失败不会生成 `revised.docx`。

### 4. 独立复审计并交付

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/docx_rewriter.py audit \
  --input-docx /input/manuscript.docx \
  --revised-docx /app/output/revised.docx \
  --draft-result /app/work/draft_result.json \
  --output /app/output/roundtrip_audit.json
```

只有全部确定性检查通过，最终 `result.json` 才标为 `success`。交付前读回三个输出，确认 case ID、全部 replacement、checklist、原输入 SHA256 与审计状态。另需在 Word 中目视检查目标段版式；XML 检查不能替代该步骤。

## 状态与异常

- `success`：完整目标集合已回写，所有回读/不变性检查通过；语义不确定性仍可列于 `uncertainties`。
- `partial`：部分工作可用但校验或审计未完成。脚本处理失败统一写 `partial`、记录错误并非零退出，不得伪报成功。
- `failed`：任务层面无可用的提取或替换产物；说明失败原因。
- `unable_to_determine`：编号/高亮缺失或结构歧义使目标集合无法可靠确定；不得猜测。

复杂域、文本框、修订、锁定段、多 run 和部分完成的处理见 `references/docx_handling.md`。可运行示例与再生命令见 `SUBMISSION.md`。
