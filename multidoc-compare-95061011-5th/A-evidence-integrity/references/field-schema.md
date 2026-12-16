# 字段与文件 Schema 参考

## 1. 输入声明

`comparison-workorder.json` 的文档声明至少包含：

```json
{
  "documents": [
    {"source_document_id": "publisher-or-case-exact-id", "path": "corpus/paper.pdf"}
  ]
}
```

`path` 是 `/input` 内相对路径；也接受 `/input/...` 绝对运行时路径。脚本还识别 `file`、`file_path`、`filename`、`relative_path`、`source_path`、`document_path`，但每个含 `source_document_id` 的声明对象至多选取一个显式路径。不会用 basename 猜匹配，不会规范化、改写或自动生成 ID。case.json 可补充相同声明；冲突会报错。

根目录 `case.json`、`task.md`、`comparison-workorder.json` 以及 `resources.yaml`、`environment/resources.yaml` 是控制元数据；其他递归发现的论文文件都必须有声明。支持 `.pdf`、`.txt`、`.md`、`.markdown`；其他类型和未声明论文会进入诊断并使准备状态为 partial。

## 2. `/app/work/prepared-sources.json`

```json
{
  "schema_version": "evidence-integrity-sources-v1",
  "status": "success | partial",
  "documents": [
    {
      "source_document_id": "精确声明值",
      "source_path": "输入根目录内相对路径",
      "declared_paths": ["原声明路径"],
      "media_type": "pdf | txt | md | markdown",
      "sha256": "64个小写十六进制字符",
      "status": "extracted | failed",
      "paragraphs": [
        {
          "paragraph_id": "p0001-b0002-contenthash 或 a0003-contenthash",
          "page": 1,
          "text": "保留该页/空行块内原始抽取文本"
        }
      ],
      "errors": [],
      "extraction": {
        "tool": "pdftotext -layout | utf8-blank-line-blocks",
        "status": "extracted | failed",
        "page_count": 12,
        "empty_pages": [],
        "paragraph_count": 80
      }
    }
  ],
  "unbound_files": [],
  "missing_declared_files": [],
  "unsupported_files": [],
  "errors": []
}
```

文本/Markdown 无 `page` 键。PDF `page` 是从 1 开始的物理 PDF 页序，段落 ID 同时含物理页、页内块序和内容哈希。相同文件、ID 和文本重复运行时锚点稳定；内容变化会因 SHA256/哈希变化而显式失效。`prepare-report.json` 是计数与错误摘要，不包含语义答案。

扫描件经 Agent OCR/渲染转录后，`recover_source.py` 将段落锚点改为 `pPPPP-rBBBB-hash`。文档保留 `initial_extraction`、`initial_errors`、原文件 SHA256，并增加 `recovery.transcript_sha256` 与 `requires_original_page_check: true`；恢复层不会被描述成直接 PDF 抽取。只有所有其他准备错误也已解除时，清单才可回到 success。

## 3. Agent 语义 ledger 完整结构

顶层：

```json
{
  "schema_version": "evidence-integrity-agent-ledger-v1",
  "case_id": "必须与case.json完全相同",
  "documents": [],
  "relations": [],
  "comparability": {}
}
```

`documents` 必须恰好覆盖清单内每个来源，且不得重复。每篇：

```json
{
  "source_document_id": "精确声明值",
  "identity": {
    "title": {"status": "reported", "value": "原文标题", "evidence": []},
    "doi": {"status": "unknown", "value": null, "search_scope": "检索范围"},
    "version_relation": {"status": "reported | unknown", "value": "关系或null", "evidence": [], "search_scope": "unknown时必填"}
  },
  "fields": {
    "research_object": {"status": "reported | not_reported", "value": "对象、字符串、数组或null", "evidence": [], "search_scope": "not_reported时必填"},
    "data_source": {"status": "reported | not_reported", "value": null, "evidence": [], "search_scope": "..."},
    "method": {"status": "reported | not_reported", "value": null, "evidence": [], "search_scope": "..."},
    "conditions": {"status": "reported | not_reported", "value": null, "evidence": [], "search_scope": "..."},
    "metrics": {"status": "reported | not_reported", "value": null, "evidence": [], "search_scope": "..."},
    "conclusions": {"status": "reported | not_reported", "value": null, "evidence": [], "search_scope": "..."},
    "limitations": {"status": "reported | not_reported", "value": null, "evidence": [], "search_scope": "..."}
  }
}
```

每个 evidence 对象：

```json
{
  "source_document_id": "必须属于当前论文；version_relation可另引其他版本但至少含本论文一条",
  "paragraph_id": "该source自己的现有锚点",
  "quote": "该锚点text内的精确连续原文"
}
```

所有七字段的 `reported` 都必须有非空 value 和至少一条本论文 evidence；`not_reported` 必须 value=null 且有 search_scope。title/DOI 的 reported 证据只能来自本论文。版本关系 reported 至少一条本论文证据，可附其他版本证据；unknown 必须检索范围。quote 校验仅将连续空白（含 PDF 换行）归一为单空格，不做大小写、标点、数字、单位或字符替换。

推荐的 value 内容不是受控词表：研究对象可含材料/污染物，data_source 可含数据集版本/样本量/划分，method 可含模型/基线，conditions 可含温度/pH/时间/剂量，metrics 必须随值保留名称/定义/单位，结论保留方向和强度，局限保留作者边界。脚本不把这些语义推断自动化。

## 4. 跨文档 relation

```json
{
  "relation_id": "本地稳定标识",
  "topic": "比较的具体问题",
  "source_document_ids": ["DOC-A", "DOC-B"],
  "relation": "consistent | partially_consistent | conflicting | not_comparable | insufficient_evidence",
  "statement": "方向、强度、条件差异或不能判断的原因",
  "evidence": ["与上方相同结构的evidence对象，每个涉及来源至少一条"],
  "search_scope": "insufficient_evidence时必填"
}
```

至少两个不同的已声明来源。除 `insufficient_evidence` 外，每个涉及来源都必须有引文；后者可缺引文但必须交代检索范围。`not_comparable` 不等于 `conflicting`，`insufficient_evidence` 不等于一致。

## 5. 六维 comparability

`comparability` 必须且分别含 `task`、`metric`、`units`、`material`、`pollutant`、`budget`，每项：

```json
{
  "status": "comparable | partially_comparable | not_comparable | insufficient_evidence",
  "rationale": "此维度的独立判断理由",
  "source_document_ids": ["必须显式、恰好覆盖全部声明论文"],
  "evidence": ["每个来源至少一条；insufficient_evidence例外"],
  "search_scope": "insufficient_evidence时必填"
}
```

六维不可省略、不可互相替代、不可合并成单一分数。task 相同不意味着 pollutant 可比；metric/units 相同也不授权跨 material/budget 汇总。审计器不计算均值、差值、效应量或排名。

## 6. 四个最终输出

- `comparison-matrix.md`：身份表、七字段逐篇矩阵、relation 表和六维表；单元格带来源@段落锚点。
- `source-audit.md`：精确 ID、相对路径、SHA256、抽取状态、段数、准备诊断和逐条验证错误。
- `evidence-ledger.json`：Agent 语义 ledger、来源完整性摘要、验证状态及机器可读错误。
- `result.json`：始终含精确 case_id 和运行字段，且含原 output_contract 的所有键。

直接模板形式的 output_contract 示例：

```json
{
  "case_id": "",
  "status": "",
  "sources": [],
  "uncertainty": [],
  "change_records": [],
  "matrix": {},
  "evidence": [],
  "comparability": {},
  "conflicts": []
}
```

也支持带 `properties` 的 object JSON Schema 或键名列表。键名先忽略大小写、空格、连字符与下划线再映射。显式映射包括 case/status/sources/uncertainty/change_records、matrix/comparison_table/answer/report/synthesis、evidence/source_audit、comparability、conflicts/contradictions 与 artifacts/output_files 等常见别名；完整 token 以 `known_key()` 为准。字符串模板下的 matrix/evidence/source_audit 使用相应产物相对路径，复杂模板保留结构化值。输出始终保留标准运行键，再按模板类型适配契约键。

未识别键：string→`""`、array→`[]`、object→`{}`、boolean→`false`、number/integer/null→`null`，同时记 uncertainty 并令 status=partial。数字未知不使用 0，避免被当成实测值。已知复杂值遇到 string 模板会序列化成 JSON 文本；list 遇 object 模板放入 `items`。验证失败也执行同样的诚实输出规则。

`status` 只有 success/partial；`sources` 含 ID/路径/SHA256/身份；`uncertainty` 含 not_reported、unknown、证据不足、验证错误及未映射键；`change_records` 只记录本次脚本实际执行的加载、审计、渲染动作；`matrix` 保留逐篇值；`evidence` 展平引文；`comparability` 六维原样保留；`conflicts` 收 conflicting relation 和 not_comparable 维度。平台原生 trace、模型预算和官方分数不在此虚构。
