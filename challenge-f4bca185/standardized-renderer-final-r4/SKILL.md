---
name: standardized-renderer
description: >-
   对已经结构化的科研抽取记录执行确定性字段/属性/类型/单位标准化、缺值与异常标记、上下文安全重复候选标记，并由同一最终结果对象事务式渲染 CSV、Markdown、JSON 和机器可读质量门。输入是 case.json、嵌套记录表、columns/headers 声明的列表行、独立 JSON 材料或 CSV/制表符 TXT，支持 case 显式 rules、表头默认单位、能量/时间/压力换算、布尔/允许值类别、编码恢复、来源覆盖与严格 output_contract 类型门；需要保留全部行、原值、规则公式和来源时使用。不要用于 PDF/OCR 证据抽取、科学冲突裁决、跨实验条件合并或通用 lineage 重建。
---

# Standardized Renderer

## 何时触发

满足以下任一情形且材料已经是结构化记录时使用：

- 不同抽取表存在字段别名、属性同义写法、显式单位或数字区间，需要统一到规则化字段和目标单位。
- 需要保留每一行及原值，同时给出缺值、异常、未知字段/单位和精确重复候选的可复核队列。
- 需要区分 `exact duplicate candidate` 与 `same_core_different_context`，且不同来源、条件、方法或定位不能合并。
- 需要从同一结果对象交付 `cleaned_rows.csv/json`、变更记录、质量报告和满足 `output_contract` 的 `result.json`。

## 何时不触发

- 只有 PDF、扫描件、图片或全文，需要先 OCR、阅读、定位或抽取数值时。本 Skill **不做上游 PDF 证据抽取**，不能依据文件名或领域标签编造记录；应先返回 honest partial，并说明缺少结构化输入。
- 需要判断两条冲突实验值谁正确、推断未报告单位、给区间补中点、插补缺值或自动删除/合并实验时。
- 需要通用文献血缘图谱、PDF 页面渲染或上游阅读证据链重建时。

单位对齐只表示字面换算成功，不表示科学等价或实验条件相同。

## 默认运行契约

Harbor 默认路径为 `/input/case.json`、`/input/task.md`、`/app/work`、`/app/output`。在 Skill 安装目录执行：

```bash
cd /app/work
python3 /skills/weekly-skill/scripts/render.py \
  --case /input/case.json \
  --task /input/task.md \
  --work-dir /app/work \
  --output-dir /app/output
```

`--rules` 默认指向安装目录的 `references/rules.json`；`--material-dir` 默认是 `case.json` 所在目录。也可显式指定：

```bash
python3 /skills/weekly-skill/scripts/render.py \
  --case /input/case.json --task /input/task.md \
  --material-dir /input --rules /skills/weekly-skill/references/rules.json \
  --work-dir /app/work --output-dir /app/output
```

只依赖 Python 3 标准库；无安装、无网络、无随机数、无时间戳。参数均为显式 CLI。退出码：`0` 表示全部必需 gates 通过且无输入/契约处理错误；`2` 表示已写出 honest partial（gate 失败、无行、材料读取错误或未知契约字段等）；`1` 表示致命错误并尽力写出 partial。不要吞掉非零退出码，也不要把 partial 改述为 success。

脚本在读取和清洗之前即写出一套 `status=partial` 的应急产物；成功后由最终产物覆盖。若运行中断，保留的 partial 会标明未完成原因。

## 输入发现与保守处理

1. 读取实际 `case.json`，支持根数组，以及对象内任意深度的 `rows`、`records`、`data`、`entries`、`measurements`、`observations`、`extracted_data`、`extracted_records`、`literature_records`、`items`、`tables` 记录容器。`output_contract`、schema 和规则段不会误作数据；`tables` 中的嵌套表 wrapper 会递归展开。
2. 同时按路径排序发现材料目录中的 `.json` / `.csv` / `.txt`，并排除输出目录和工作目录以防二次读取产物。独立 JSON 材料使用与根案例相同的记录发现规则；任何额外 `case.json` 都视为独立案例入口，不并入当前案例。带 `columns` / `headers` / `fields` 声明的列表行按列映射，但 `raw_input` 仍保存原 JSON 数组，额外单元格不丢失。CSV 用逗号，TXT 按表头识别逗号或制表符；无分隔符的普通 TXT 只作为带 SHA-256 的 provenance 来源，不伪作数据行。UTF-8/UTF-8-SIG 优先；UTF-16 BOM、GB18030、CP1252 仅作无损回退，每次回退都产生 `ENCODING_RECOVERED` 复核项。根案例、独立 JSON 与表格行共同进入结果，不二选一。重复 JSON 键、空列名和重复表格列会非零失败并保留 honest partial。
3. 每条记录获得稳定的 `R000001` 风格内部行号和 `input_index`；原始记录以 canonical JSON 完整保存在 `raw_input`，另有 `raw_sha256` 和 `value_raw`。
4. 字段、属性、单位、missing tokens、重复 core/context 字段均来自独立 `references/rules.json`。除精确别名外，支持 `Value_kJ`、`Measured Value (kJ)` 这类表头默认单位；默认值仅用于字段映射和单位回退，不改写原始表头或单元格。优先级、冲突和维护方式见 `references/RULEBOOK.md`。
5. 缺值变 null；未识别字段保留在 `unmapped_fields` 并复核，已映射的自定义字段完整保存在 `mapped_fields`。未映射属性若是明确数值字面量，仍走数字解析与未知单位检查；若不是数值字面量则保留为文本，不猜测属性语义。未识别单位保留原文且标准数值为 null；无显式单位时不猜目标单位。
6. 单值写入 `value`，区间只写 `value_min` / `value_max`，`value` 保持 null；不造中点。单位来源优先级为值后缀 > 独立 unit 字段 > 表头默认单位。温度使用仿射公式，比例/长度/质量/浓度等使用独立维度规则；能量支持 J/kJ/MJ/eV 到 J，eV 使用 SI 精确常数并以 30 位小数保存，时间支持 ks/ms，压力支持 MPa。所有端点独立复算。单位 alias 按维度作用域解析，因此长度 `m` 与摩尔浓度 `M` 不冲突；Unicode 上下标与 µ/μ 会规范化。值后缀和单位列若指向同一单位规则（如 `°C` 与 `C`）视为等价，只有不同单位才阻断换算并复核。
7. 除数值外，`property_rules[].value_type` 可声明 `categorical`、`boolean` 或 `text`；类别使用 `allowed_values` 的 canonical/aliases 映射，布尔识别 true/false、yes/no、1/0 等明确 token。结果分别写入 `value_text` 和 `data_type`，独立 `verified` 字段规范化为 JSON boolean。
8. `≈`、`<`、`>`、`≤` 等限定符写入 `qualifier` 并复核，不能冒充精确点值。重复检测只标记候选，不删行、不合并。`source_identity` 优先使用 source_id，否则使用来源路径；有 experiment_id 时重复键不采用抽取文件/表定位，使同一实验的跨文件重复可识别，无 source_id 的跨文件记录仍不会错并。无 experiment_id 时保留来源定位参与 context。重复输入行 ID 进入复核；同上下文不同值只有在实体明确时才标记冲突，不作科学裁决。

## 同一最终对象的输出

`/app/output` 至少包含：

| 文件 | 内容 |
|---|---|
| `cleaned_rows.csv` | 全部最终行；嵌套数组/对象单元格为 canonical JSON |
| `cleaned_rows.json` | 与 CSV 相同的最终行对象，含精确十进制字符串和 JSON 数值 |
| `change_records.json` | JSON 数组；每处字段映射、属性归一、数字解析、换算、缺值和重复标记；含规则编号、公式、原值、新值和来源 |
| `review_queue.json` | 缺失、异常、未知字段/单位/属性、冲突和重复候选；均为 `unresolved` |
| `quality_gates.json` | 九个机器可读 postcondition gates、详情和核心 artifact SHA-256 |
| `quality_report.md` | 从同一最终结果对象渲染的 gates、全部行和复核摘要 |
| `result.json` | 最终结构化结果及全部非自身 artifacts 的 SHA-256 |

`result.json` 始终含 `case_id`、`status`、`sources`、`uncertainty`、`change_records`、`artifacts`，并另有 `cleaned_rows`、`review_queue`、`quality_gates`、`summary`、`unresolved`、`source_coverage`、`cleaned_csv`、`cleaned_json`、`audit_report`、`anomalies`、`errors`、`partial`、`success`、`unresolved_contract_fields` 和 `input_fingerprint`。路径字段指向实际产物，状态字段由最终运行状态计算，输入指纹是案例原始字节的 SHA-256。`sources` 区分实际读取文件、case 声明来源和行级定位；每个实际输入文件记录字节 SHA-256 与编码，`source_coverage` 汇总行、类型、数值状态和缺失 source_id；不虚构页码或论文证据。

### output_contract 适配

支持 `output_contract.properties`、`output_contract.fields` / `required_fields`（对象或带 `name`/`field`/`key`/`path` 的数组）、字段到类型的简写对象、字段数组，以及 JSON/换行/逗号/分号分隔的字符串。`fields` 与 `required_fields` 同时出现时取字段并集，已有显式字段定义优先。所有顶层契约字段都会出现在 `result.json`；已知字段按声明的 `dict/object`、`list/array`、`string`、`boolean`、`integer`、`number` 渲染或验证。已知主结果别名包括 `answer/main_result/result`、`rows/records/data/results`、`source_coverage`、`row_count` 和 `change_count`，另支持 `source_files/output_files/report/unresolved_fields` 等语义别名。object 的 required 子字段也会检查。

未知契约字段输出 `null`，同时加入 `unresolved` 与 `review_queue`，运行状态为 partial。缺失 `case_id` 同样为 null、unresolved、partial。不能仅因字段存在就把未知内容写成事实。

## 必须通过的 postcondition gates

1. `row_conservation`：输入/输出行数相等，内部行号唯一，索引连续。
2. `raw_immutable`：每行 `raw_input` 和 hash 与未修改输入记录一致。
3. `conversion_recompute`：按 change record 的 scale、offset、精度和舍入方式复算每个单值/区间端点。
4. `no_cross_context_merge`：`duplicate_of` 只能指向相同 exact/context key 的行，且行守恒。
5. `csv_json_consistency`：逐行逐列比较 CSV 与同一最终行对象及 `cleaned_rows.json`。
6. `output_contract_coverage`：契约和标准顶层字段齐全，dict/list/string/boolean/integer/number 类型正确；未知字段必须 null 且 unresolved，null 不冒充已满足的 boolean/integer。
7. `rulebook_integrity`：规则 ID/alias 唯一，单位 scale/offset 有限，目标单位存在且维度正确，类型与 allowed_values 结构合法。
8. `source_coverage`：每行有不可变来源指针，发现的输入文件字节未改变，所有行均被覆盖。
9. `artifact_hash`：四个核心 artifact 与同一最终对象独立序列化的预期字节及 SHA-256 一致；`result.json` 另记录六个非自身 artifact 的实际 hash。`result.json` 不自哈希，避免循环定义。

任一 gate 失败时 `status=partial` 且退出非零。存在未知单位、缺值或重复候选不自动意味着渲染失败；此时可以是操作上的 success，但 `uncertainty` 和复核队列仍明确保留科学未决项。

## 合成示例与维护

`examples/` 是 **“合成示例，非官方答案”**，含嵌套 JSON、CSV、制表符 TXT 输入及真实脚本生成的完整输出。`input/r2` 覆盖 case 规则、类别/布尔、Unicode 复合单位、负温度区间、限定符、重复 ID 与严格整数契约；独立的 `r4-input` 与 `output-r4` 覆盖扩展 JSON 容器、列表行、表头默认单位、能量精确换算、跨文件同实验候选和新增契约字段。复现命令和关键断言见 `examples/EXAMPLE.md`。正式案例必须重新读取实际输入并运行，禁止把示例或任何预制答案复制为正式结果。

新增/修改规则时先读 `references/RULEBOOK.md`，保持 alias 唯一、规则编号稳定、公式可复算，并用合成样例及目标脏数据重新执行全部 gates。规则只能改善确定性映射，不能把人工科学裁决伪装成自动转换。
