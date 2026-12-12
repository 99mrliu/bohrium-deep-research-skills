# 工作文件与输出 Schema

所有文件为 UTF-8 JSON，数组顺序稳定，ID 在各自命名空间唯一。路径参数由调用者显式给出；目录中的 `path` 相对输入根，`extraction.text_path` 相对 work。示例见 `../examples/prefilled/`。

## source_catalog.json

```json
{"schema_version":"1.0","case_id":"...","sources":[{
  "source_id":"S001","path":"paper.txt","role":"material","url":null,
  "sha256":"原始文件 SHA256","bytes":123,
  "extraction":{"status":"success","text_path":"extracted/S001.txt",
    "extracted_sha256":"抽取文本 SHA256","page_map":[{"page":1,"start":0,"end":100}],
    "parser":"direct-utf8","error":null}
}],"errors":[]}
```

`page_map.start/end` 是未规范化抽取文本的 0 基字符区间，页间为 form-feed。纯文本无 form-feed 时 `page_map=[]`。追加外部来源时同样保存真实抽取文本；失败为 `status=error` 且填 `error`，不得猜测内容。

## evidence.json

```json
{"evidence":[{
  "evidence_id":"E01","source_id":"S001","quote":"逐字原文",
  "locator":{"page":1,"paragraph":2,"char_start":20,"char_end":35},
  "applicability":{"population":"...","method":"...","limits":"..."}
}]}
```

只需一种定位，但同时提供的定位都会验证。`paragraph` 按空行分隔后从 1 计数。字符定位针对 `re.sub(r"\s+", " ", raw).strip()` 后的完整来源文本，0 基、左闭右开。`applicability` 可为非空字符串或对象；数组/对象内部不得藏空值。

## claims.json

```json
{"claims":[
 {"claim_id":"C01","kind":"observation","text":"...","evidence_ids":["E01"]},
 {"claim_id":"C02","kind":"inference","text":"...","evidence_ids":["E01","E02"],
  "premises":["第一条可核查前提","第二条可核查前提"]},
 {"claim_id":"C03","kind":"unknown","text":"...","evidence_ids":["E01"],
  "missing":"缺少什么数据、检索或方法信息"}
]}
```

claims 至少一条；即使检索没有可确定结果，也应登记带 `missing` 的 unknown。observation/inference 的 evidence 不得为空；unknown 的 `missing` 不得为空。前提也可以写成含说明的对象，但必须非空，前提对象若含 evidence_ids 也会验链。

## conflicts.json

```json
{"conflicts":[{
 "conflict_id":"X01","claim_ids":["C01","C02"],"evidence_ids":["E01","E02"],
 "dimensions":{
  "population":{"comparability":"same|similar|different|unknown","comparison":"逐项并置"},
  "intervention":{"comparability":"...","comparison":"..."},
  "comparator":{"comparability":"...","comparison":"..."},
  "outcome":{"comparability":"...","comparison":"..."},
  "followup":{"comparability":"...","comparison":"..."},
  "method":{"comparability":"...","comparison":"..."}
 },
 "resolution":"unresolved|conditional_synthesis|methodological_explanation",
 "bounded_conclusion":"只对明确条件成立的综合"
}]}
```

至少两条不同 claim、两条不同 evidence；冲突 evidence 必须属于被并置 claims 的证据集合。不要删除其中一方来制造一致性。

## screening.json

```json
{"records":[
 {"record_id":"R01","source_id":"S001","decision":"include","reason":"符合预设人群与结局",
  "report_family_id":"F01","duplicate_of":null},
 {"record_id":"R02","source_id":"S002","decision":"exclude","reason":"重复报告且本字段用于去重",
  "report_family_id":"F01","duplicate_of":"R01"}
]}
```

`duplicate_of` 必须指向另一真实记录，二者共享 `report_family_id`。多报告关系不意味着排除其独有数据；具体纳排仍以 protocol 为准。外部题录未取全文时 `source_id` 可为 null，但理由须真实。`mode=screening` 时 records 至少一条。

## gaps.json

```json
{"gaps":[
 {"gap_id":"G01","type":"supplied-corpus-not-found","statement":"仅所供语料未覆盖……",
  "missing":"外部数据库与日期范围","basis":{"source_ids":["S001"],"subquestion_id":"Q2"},
  "next_step":"……"},
 {"gap_id":"G02","type":"search-gap","statement":"……","missing":"……",
  "basis":{"actual_log":"……"},"next_step":"……"},
 {"gap_id":"G03","type":"evidence-limitation","statement":"……","missing":"……",
  "basis":{"reason":"……"},"evidence_ids":["E01"],"next_step":"……"}
]}
```

三类均需 statement、missing、basis、next_step；evidence-limitation 另需 evidence_ids。supplied-corpus-not-found 需以 basis.source_ids 标明实际范围，且不得出现全球无研究或首次研究式断言；search-gap 必须在 protocol.search_protocol.actual_log 有真实检索记录。

## protocol.json

```json
{"case_id":"...","mode":"review|screening|trend|proposal|mixed",
 "research_question":"...","scope":{"supplied_corpus":true,"time_range":"..."},
 "prospective":true,
 "subquestions":[{"subquestion_id":"Q1","question":"...","depends_on":[]}],
 "search_protocol":{"sources":["supplied:S001"],"queries":[],
  "inclusion":["..."],"exclusion":["..."],"stopping_rules":["..."],
  "actual_log":[{"action":"enumerate_supplied_files","parameters":{},"returned":2}],
  "deviations":[]}}
```

`queries/actual_log/deviations` 可为空数组，其余检索字段须非空。实际有检索时，每次记录 action、参数、返回/失败、重试；计划改变写入 deviations，而非改写历史。

## answer.json 与 result.json

```json
{"case_id":"原值","contract":{"原字段1":"非空值","原字段2":["非空值"]},
 "claim_ids":["C01","C02","C03"],"conflict_ids":["X01"],"gap_ids":["G01"],
 "change_records":[{"at":"ISO-8601","action":"填写证据并修订结论"}]}
```

`contract` 必须恰好覆盖原 `output_contract` 声明字段；支持对象式 contract，或含 name/field/key 的数组式 contract，也兼容输入的 `outputContract` 别名。声明了 string/array/object/number/integer/boolean 类型时同时验型。最终 result 在顶层保留 `case_id`、诚实的 `status`、每个原字段、`output_contract`，并无条件提供 `research_output`、`sources`、`uncertainty` 和 `change_records`；若这些名称已在 contract 中声明，则保留 answer 的对应类型与值。`provenance` 另存证据矩阵、协议、筛选与完整证据上下文。contract 若声明 `case_id` 或 `status`，最终分别以原 case_id 和审计状态为准。任何 contract 缺失、空字符串、空数组、空对象或 null 都阻止 success。

## 审计边界与退出码

audit 成功为 0；任何错误为 2，仍输出 `result.json`（status=partial）、`audit.json`、`synthesis.md` 和 `evidence_matrix.csv`。页映射缺失只警告，声明页码与映射冲突则报错。机器门不判断科学真假，也不能证明自由正文每句话均已拆成 claim；作者必须做最后语义核查。
