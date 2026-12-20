# 输入、裁决与最终输出契约

所有文件均为 UTF-8 JSON。正式原始入口是 `/input/input.json` 与其指向的 DOCX；Agent 先按 `SKILL.md` 读取并规范化为 `/app/work/normalized_case.json`。三个脚本子命令的 `--input` 都只接收这个规范化文件。脚本不搜索 DOCX、不联网、不调用模型，也不代替 Agent 作语义裁决。

## 1. 规范化案例输入

```json
{
  "case_id": "CASE-ID",
  "synthetic": false,
  "run_label": "CASE",
  "input_json_metadata": {
    "path": "/input/input.json",
    "sha256": "原始 input.json 的实际 SHA-256"
  },
  "source_documents": [
    {
      "source_id": "manuscript",
      "path": "/input/manuscript.docx",
      "sha256": "DOCX 的实际 SHA-256",
      "sections": [
        {"locator": "word/document.xml/body/p[1]", "text": "该段完整原文"}
      ]
    }
  ],
  "candidates": [
    {
      "candidate_id": "CASE-ID-1",
      "text": "候选逐字文本",
      "formal_trigger": "上游脚本给出的形式触发",
      "anchor": {
        "source_id": "manuscript",
        "locator": "word/document.xml/body/p[1]",
        "quote": "包含候选的逐字原文"
      },
      "research_context": "可选的研究设计说明",
      "author_scope": "可选的作者编辑范围"
    }
  ],
  "editorial_scope": {
    "candidate_ids_only": true,
    "locked_ranges": [
      {
        "source_id": "manuscript",
        "locator": "word/document.xml/body/p[1]",
        "quote": "锁定的逐字范围",
        "reason": "锁定依据"
      }
    ]
  },
  "output_contract": {
    "required_fields": [
      "case_id",
      "result.judgments",
      "evidence",
      "status",
      "uncertainties",
      "result.case_specific_note"
    ]
  },
  "contract_values": {
    "result.case_specific_note": "原案额外字段的最终值"
  },
  "uncertainties": []
}
```

`source_id + locator` 唯一定位一段原文。`anchor.quote` 可含候选所在整句，但必须包含 `candidate.text`，且本身是该定位原文的逐字子串。候选 ID、形式触发、锁定与研究设计说明来自 `/input/input.json`；段落文本和高亮定位来自 Harness 文档工具或 DOCX XML 读取。不能因上游清单与段落格式不同而丢候选，也不能新造候选。

源文件 SHA-256 必须根据实际文件计算；未读取或无法计算时省略该哈希并记录不确定性，不得虚构。规范化文件保留原文仅供工作阶段审计，最终结果不会完整回抄它。

锁定范围采用同一来源与定位，并检查候选文本是否落在锁定 quote 内。输入也可在候选上标 `locked: true`。任一锁定候选若为 `应修改`，审计报错。

### 原输出契约的额外字段

- 将原案 `output_contract` 原样携带到规范化输入，并保留 `contract_values` 对象。
- 五个基础外层字段及脚本生成的 `result.judgments`、`result.run_metadata` 等不需要在 `contract_values` 重复提供。
- 原 `output_contract.required_fields` 中每个额外路径都必须在 `contract_values` 以完全相同的路径字符串为键提供最终值。支持点分对象路径和 JSON Pointer，可保留嵌套字段或原案额外顶层字段；不支持数组写入，也不能覆盖脚本生成的五基础字段及主结果列表。
- `finalize` 会把这些值深拷贝到对应路径，不能用新契约覆盖原契约。缺值会在审计中产生 `E_CONTRACT_VALUE_MISSING`，最终化失败并保留先落盘的 partial；不会静默删除字段。
- `input` 和 `output_contract` 不是本 Skill 固定增加的必需外层字段；只有原案明确要求的额外路径才按上述机制保留。

## 2. 手工或 Agent 裁决文件

```json
{
  "case_id": "CASE-ID",
  "synthetic": false,
  "run_label": "CASE",
  "judgments": [
    {
      "candidate_id": "CASE-ID-1",
      "observed_feature": "只写观察到的表达特征及其文本单位",
      "formal_trigger": "输入中的形式触发",
      "contextual_function": "候选在当前论证中的具体功能",
      "verdict": "应保留",
      "evidence": [
        {
          "source_id": "manuscript",
          "locator": "word/document.xml/body/p[1]",
          "quote": "逐字引文",
          "supports": "这条引文如何支持本项判断"
        }
      ],
      "handling_direction": "处理方向，不给替换稿",
      "deletion_loss": "应保留必填：删除后具体失去什么；应修改为 null",
      "substantive_defect": "应修改必填：与风格触发无关的缺陷；应保留为 null",
      "cleanup_scope": "应修改必填：只清理什么；应保留为 null",
      "must_preserve": "应修改必填：不可损失的信息；应保留为 null",
      "scope_candidate_ids": ["CASE-ID-1"],
      "uncertainty_ids": []
    }
  ],
  "uncertainties": [
    {
      "uncertainty_id": "UNC-1",
      "description": "不确定事项及影响",
      "candidate_ids": []
    }
  ]
}
```

每项必要字段始终存在。正式 `verdict` 只能严格为中文 `应保留` 或 `应修改`。`应保留` 时三个修改专用字段使用 `null`；`应修改` 时 `deletion_loss` 使用 `null`。只有 scaffold 和 `--allow-partial` 工作阶段允许 `verdict: null`，严格审计与成功最终结果不允许。

`scope_candidate_ids` 是防越界声明，必须恰好等于当前 ID 的单元素数组。`uncertainty_ids` 引用同文件 `uncertainties` 中的 ID；不能把不确定性当作不裁决的理由。

## 3. 最终 `/app/output/result.json`

五个基础外层字段总是保留：

- `case_id`：与规范化输入一致。
- `result`：含 `judgments` 和 `run_metadata`，不再使用其他主结果列表名。
- `evidence`：只含源文件路径/哈希、段落 locator、候选数、规范化文件路径/哈希、锚点策略和审计报告定位等元数据；不含完整原稿或候选清单回抄。
- `status`：含 `state`、`reason`、`audit_summary`。
- `uncertainties`：携带裁决文件的不确定性数组。

`result.judgments` 逐项至少含 `candidate_id`、`observed_feature`、`verdict`、`contextual_function`、`evidence`、`handling_direction`，并保留双向反证与范围字段。原案额外 required paths 也按契约写入，但五个基础字段不依赖原案是否提供契约。

`run_metadata` 至少显示 `synthetic`、`label`、`judgment_authoring`、`script_role`、`semantic_correctness_validated_by_script: false` 和 `python_version`。合成示例另以 `SYNTHETIC` 标签贯穿输入、裁决、审计、运行元数据和最终结果。

最终化只有严格审计无错误时才覆盖 partial。有警告时可成功，但警告计数进入状态；语义质量仍须 Agent 按协议负责。

## 4. scaffold 与 audit checkpoint 的诚实 partial

`scaffold --result-output /app/output/result.json` 除写出工作裁决脚手架外，还立即在正式结果路径写入五基础字段、`result.judgments` 全空 verdict、`status.state=partial` 和明确未完成原因。已提供的额外契约值也会保留；缺失值会加入不确定性。这个文件不是成功结果，不得把 null verdict 伪装成完成判断。

每批至多 4 项后，使用 `audit --allow-partial --result-output /app/output/result.json` 保存 checkpoint：当前 `judgments`（完成项与余下 null）原样进入 `result.judgments`，本次报告 summary 深拷贝到 `status.audit_summary`，外层 `status.state` 始终为 `partial`。错误和警告计数位于该 summary；若有错误，`uncertainties` 中 `UNC-AUDIT-CHECKPOINT-ERRORS` 的 `errors` 逐项给出 `code` 与 `candidate_id`，另有 `UNC-CHECKPOINT-INCOMPLETE` 标出仍未完成项。审计有错误时先写此 partial 再返回 1，不得伪报成功。

`audit --result-output` 只允许与 `--allow-partial` 同用，否则返回参数使用错误 2。checkpoint 与 scaffold 一样保留已提供的额外 `output_contract` 值；缺少额外 `contract_values` 时加入 `UNC-CONTRACT-VALUES-MISSING` 及具体 paths，不静默丢字段。

后续 `finalize` 只有在所有候选完成中文二元裁决、严格审计无错误且额外契约值齐全时才覆盖它。严格 audit/finalize 失败时保留最后 checkpoint；失败时不得把已有 partial 改成 success。

## 5. 审计报告与失败码

审计报告含 `case_id`、`synthetic`、`run_label`、`mode`、`summary` 和 `checks`。每个检查含 `severity`、`code`、`candidate_id`、`message`。`summary` 至少含候选数、已裁决数、两类中文裁决的内部计数、错误数、警告数、覆盖率及二元完整率。

- 退出码 `0`：审计通过；配合 `--allow-partial` 时也可为无错误的 partial。
- 退出码 `1`：审计发现一项或多项错误；报告仍写出，带 `--result-output` 的 checkpoint 也已先写为 partial，最终化不覆盖结果。
- 退出码 `2`：参数使用错误（包括 audit 单独使用 `--result-output`）、I/O、JSON 解析或输入基本结构无法使用。

脚本是 lint，不是语义裁判。它不会自动决定 `应保留` 或 `应修改`，也不能验证引文解释、科学事实、删除损失或最小边界是否在语义上正确。
