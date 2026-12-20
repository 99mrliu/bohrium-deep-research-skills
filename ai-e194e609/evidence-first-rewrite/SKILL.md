---
name: evidence-first-rewrite
description: 对科研 Word 稿件中已编号且黄色高亮的句段做证据约束的保真改写；先建立命题与引文台账，再生成可直接替换稿和逐段核对表。适用于清理套话、重复、机械铺陈和抽象拔高，同时保护研究状态、数字、比较方向、证据关系及外推边界。不用于重排全文、补写研究、核验外部文献真实性或处理未圈定段落。
---

# 证据约束的保真改写

把每次改写视为一次受约束的命题变换：语言形式可以变化，原文已表达的命题集合、证据归属和论断力度不得漂移。最终交付是逐段可粘贴的成稿，不是修改建议、问题清单或泛泛评价。

## 1. 范围与运行契约

- 技能安装位置：`/skills/weekly-skill`；所有资源以该目录为根解析，不依赖当前工作目录。
- 只读输入：`/input/` 中的完整 `.docx`、`input.json`、逐案说明和可选配置。先列出目录并读取实际 `input.json`；其中案例 ID、任务说明、锁定范围和 `output_contract` 优先于下面的通用示例。完整原稿用于理解上下文；只有同时含 `E01` 一类编号和黄色高亮的段落可改。未编号段、仅编号但未高亮段、未圈定文字均只读。
- 工作区：`/app/work/` 保存 `case.json`、命题台账和草稿，不作为最终答案。
- 交付区：`/app/output/result.json` 必须存在，并含 `case_id`、`result`、`evidence`、`status`、`uncertainties`。`result.rewrites` 覆盖全部目标，每项含 `target_id`、逐字复制的 `original`、`replacement`、`fidelity_checklist`；`evidence` 逐段记录目标 ID、段落索引和批注 ID。可另交 `audit.json` 和 `run_record.json`。
- 固定案例通常有 8 个目标，公开开发案例有 9 个；始终以实际提取的目标集合为准，不补号、不猜缺失段。
- `status` 只用 `success`、`partial`、`failed`、`unable_to_determine`。目标缺失、定位歧义或审计未决时写 `partial`，在 `uncertainties` 指明具体对象和原因；输入不可读且无法形成结果时写 `failed`。不得用完整字段外观掩盖未完成内容。
- 只使用 Python 3 标准库。记录实际 Python、模型、 harness、随机设置和输入 SHA-256；未知项写 `not_reported`，不得编造。

## 2. 先锁定输入，再改写

### 2.1 提取目标与只读上下文

```bash
python3 /skills/weekly-skill/scripts/intake_docx.py \
  --input-dir /input --output /app/work/case.json
```

该命令要求 `/input` 下只有一个非临时 DOCX，并自动读取唯一的 `input.json`。存在多个候选文件时不得猜测：用 `--input /input/实际文件.docx --config /input/实际说明.json` 显式指定。只有输入说明未提供案例 ID 时才追加 `--case-id`。配置支持 `task_instruction`、`output_contract`、`language`、`genre`、`author_requirements`、`locked_strings`、`allow_unchanged`。`locked_strings` 可为全局数组，或以 `*` 和目标 ID 为键的对象；只有题面或作者明确允许原样保留时才把 ID 加入 `allow_unchanged`。

脚本记录原稿 SHA-256、全部段落、目标段原文、高亮文字及定位异常，并解析 `word/comments.xml`、`commentRangeStart` 和 `commentReference`：每条目标对应的 `editorial_comments` 是编辑要求的直接证据，优先用于确定 `editor_goal`。未锚定批注、缺失批注正文和编号／高亮异常均进入 `diagnostics`，不得静默忽略。

`intake_status=needs_review` 时，先核对段落索引、批注和随案说明：编号与高亮未同时出现时不得自动扩权编辑；可将明确可定位的目标继续处理，但必须把其余目标列为未完成并交付 `partial`。不要把脚本的高亮识别当作编辑目标诊断，也不要把全文批注错误归入某一目标。

### 2.2 建立逐段命题台账

对每段先读 [保护规则](references/protection-ledger.md)，在工作稿中列出：

1. 编辑目标：套话、重复、机械结构、抽象表态或节奏问题；必要复现不算无效重复。
2. 独有命题：研究对象、活动、方法、数据、比较基准、方向、条件和结论。
3. 认识状态：已完成观测、参与者自述、互动序列、方案、拟验证事项、构造示例或机制解释。
4. 证据锚点：数字与单位、引文原文及所支持的具体主张、否定范围、限定语和锁定文本。
5. 可自由变化项：语序、句界、重复措辞、无信息量的评价语和连接方式。

不得为了填台账引入外部知识。原文未提供机制、数值、引文或原因时，改写也不得补出。

建立台账后读取 [固定案例公开保护闸门](references/case-checkpoints.md)。C01 重点保护方案／待验证／待冻结状态与阶段顺序，E01 清楚时可按公开例外保留；C02 逐项核对性状方向、种子质量例外、零模型与解释力度；C03 用英文成稿并区分自述、互动序列、构造示例、引文归属和外推边界。这些闸门补充而非替代实际批注。

## 3. 生成真正可用的替换稿

按 [改写协议](references/rewrite-protocol.md) 操作。优先使用拆句、合句、主语显化、信息重排和冗余合并，而不是近义词轮换。每段至少完成一次“编辑目标 → 具体文本变化”的因果核对：若声称删除重复，应指出合并了哪两处；若声称具体化，应指出原文中哪一事实被前置，而不是添加新事实。

保留原稿语言、体裁、术语和引文格式。目标段在论证中的功能保持不变：方法段不得改成结果段， limitation 不得改成结论，方案不得写成已验证系统。句段已经清楚且题面允许保留时，可原样保留，但须在核对表中说明它为何无需改动；其他情况下原样返回会被审计标记。

## 4. 双向保真复核

完成草稿后逐段做两遍检查：

- **正向追踪**：台账中的每个独有命题、条件、引文和数字，在替换稿中有何对应文字？引文是否仍附着于同一主张？
- **反向追踪**：替换稿的每个事实性表述能否在原文找到依据？重点查找新增因果、完成的 research activity、比较对象变化、范围扩大和语气增强。

删去重复后重新读整段，确认被删文字不承载独有例外或共同前提。语义核对必须由模型依据原文完成；脚本的数字与字符串检查不能证明等义，也不能替代对论断力度的判断。

## 5. 写出草稿并运行审计

将草稿保存为 `/app/work/draft_result.json`，结构如下；核对表各字段用一条具体短句或 `not_applicable` 及理由，不用空泛的“已保留”，也不把命题台账全文复制进输出。常规流程只做一次全量提取、一次完整草稿和一次全量审计，发现项局部修复后再审计；不为每段反复读取全文。优先保证全部目标及五个外层字段完整，避免因冗长分析或输出截断漏段。

```json
{
  "case_id": "C01",
  "result": {
    "rewrites": [
      {
        "target_id": "E01",
        "original": "从 case.json 逐字复制的目标段原文",
        "replacement": "可直接替换目标段的成稿",
        "fidelity_checklist": {
          "editor_goal": "本次解决的指定表达问题",
          "facts": "对象、活动、方法、数据的对应情况",
          "research_status": "方案/观测/自述/示例/解释等状态",
          "numbers_units": "数字与单位逐项对应",
          "comparisons": "比较基准与方向",
          "citation_attribution": "引文及其附着主张",
          "evidence_relation": "观测、解释与因果边界",
          "claim_strength": "限定、不确定性和结论力度",
          "scope_conditions": "适用条件、例外、否定范围",
          "locked_text": "逐字保留项或 not_applicable",
          "changes": "实际拆句、重排、合并和删除",
          "residual_risks": "未决风险；无则写 none",
          "status": "success"
        }
      }
    ]
  },
  "evidence": [{"source": "case.docx", "target_id": "E01", "paragraph_index": 0, "editorial_comment_ids": ["0"], "basis": "原目标段、只读上下文与对应批注"}],
  "status": "success",
  "uncertainties": []
}
```

运行：

```bash
python3 /skills/weekly-skill/scripts/audit_result.py \
  --case /app/work/case.json --draft /app/work/draft_result.json \
  --output /app/output/result.json --report /app/output/audit.json
```

如 `input.json` 的 `output_contract` 要求额外字段或更具体的证据定位，原样补齐，不用上述通用示例覆盖逐案契约。

审计覆盖目标集合、越界 ID、原文逐字对应、空替换、未授权原样返回、数字、可识别引文、锁定字符串和核对表字段。作者—年份引文按首作者与年份归一化，百分号前空格不影响数值比较，避免把等义格式变化误报为缺失。退出码 `0` 表示这些确定性项目通过；`2` 表示仍有发现项，已写出结果和报告。修复所有可定位问题后重跑；无法修复时保留 `partial` 和具体 `uncertainties`，不要删报告或伪称通过。语义保真在报告中始终为 `not_determined_by_this_script`。

## 6. 完成前的交付检查

- 目标 ID 与输入完全一致，顺序按原稿；每段替换稿是正文，不含“修改后”“建议”等元话语。
- 数字、单位、引文、比较方向、研究状态和适用边界均经语义复核，而非仅依赖字符串命中。
- 未编号段未改写；上下文仅用于消除歧义，不被合并进目标段。
- 核对表能回指具体原文与改文，未完成项有状态、原因和影响。
- `result.json` 可解析且五个外层字段齐全；记录输入哈希、脚本命令和实际限制。

## 7. 可复现合成示例

`examples/synthetic/` 是**合成示例**，不是 P01 或固定案例答案。运行：

```bash
cd /skills/weekly-skill
PYTHONDONTWRITEBYTECODE=1 python3 scripts/run_synthetic.py
```

该命令真实调用审计器处理 3 段合成草稿，并在临时目录运行缺段失败测试；文本结果写入 `examples/synthetic/output/`。它验证交付与表层保护检查，不宣称验证真实稿件的语义等义或外部文献真实性。
