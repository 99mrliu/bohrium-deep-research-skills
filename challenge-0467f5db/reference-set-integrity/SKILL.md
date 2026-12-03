---
name: reference-set-integrity
description: >-
  当任务给出 reference_set、known_references、seed/retained references、参考图、综述/指南清单或本地查询迭代，并要求核对检索覆盖率、去重、身份冲突、撤稿/全文不可用或逐条漏检时触发；特别适合防止用 query hits/candidates 反填分母。仅做主题扩检、没有已知相关参考证据的新颖性检索、一般文献问答、全文系统综述纳排、PDF 内容提取或纯文献计量可视化不要触发；只要求补检轮数优化、边际收益或停止规则也不是本 Skill 的用途。
---

# Reference Set Integrity

先治理“哪些作品本来就知道相关、它们是不是同一作品、证据来自哪里”，再计算覆盖率。核心产物是冻结分母、逐参考逐查询证据和可复算的 before/after，而不是一份看似完整的候选清单。

## 1. 不可违反的判定顺序

1. **先读真实输入**：必须实际读取 `/input/case.json`、`/input/task.md` 和材料内容，检查原始 output_contract、参考上下文、查询/迭代、本地导入状态及响应结构。不得按文件名猜内容，不得使用本 Skill 的合成示例代替正式案例。
2. **分母只来自显式已知相关上下文**：查询 hits、candidates、Crossref/Europe PMC/publisher 响应永不反填分母。相关性不是从“被检索到”反推的。
3. **先冻结身份再匹配**：规范 DOI/PMID/PMCID/arXiv，处理重复和冲突，保存 ledger 与 manifest 后才解释查询候选。
4. **严格命中优先强标识**：规范强标识精确一致；或标题 + 第一作者 + 年规范化后完全一致且无冲突。标题近似、标题单字段、未决身份均只是候选，不能自动算 strict。
5. **冲突优先于覆盖数字**：同 DOI 标题冲突、同标题强标识冲突必须保留双方和 provenance，不得静默合并。preprint/VOR 不擅自合并。Eligible unresolved 留在分母、严格命中为 0，并使结果 partial。
6. **撤稿/全文不可用不等于不相关**：默认只记 usability 标志；只有记录或 case 的显式排除规则才移出 eligible 分母。
7. **补检只认新验证匹配**：只有 baseline 未覆盖、supplemental/local import 中又有严格匹配的参考才 `delta=1`。重复确认和近似候选不计增量。

完整规则见 [references/identity_policy.md](references/identity_policy.md)。

## 2. 运行契约与首选工作流

平台运行目录固定为：

- 输入：`/input`，真实案例通常为 `/input/case.json` 与 `/input/task.md`；材料可嵌套。
- 中间文件：`/app/work`，包括 `source_manifest.json`、本地接口原始响应和必要的工作副本。
- 最终产物：`/app/output`，必须包含下述七个文件。

在预算内**先跑脚本，再人工核阅**，不要先手工编一份覆盖率结论：

```bash
python3 /skills/weekly-skill/scripts/freeze_reference_set.py \
  --input /input --work /app/work --output /app/output
code=$?
```

参数均为显式路径；省略时默认分别是 `/input`、`/app/work`、`/app/output`。只依赖 Python 3 标准库，无安装步骤、无网络调用。退出码：`0=complete`，`2=partial`，`3=无法写契约/输出目录等致命错误`。退出 2 不是可掩盖的运行成功，也不是进程崩溃；读取 uncertainty 并完成可做的复核。

随后按此顺序人工核阅：

1. 打开 `denominator_manifest.json` 和 `reference_ledger.json`，确认每条参考都有已知相关上下文与来源定位，候选没有进入分母。
2. 打开 `identity_decisions.json`，逐条检查冲突、未决、版本和重复合并；重复项的全部 provenance 必须仍在。
3. 在 `hit_matrix.csv` 抽查 strict、candidate 和 no match；特别检查近似标题没有变成 verified hit。
4. 在 `repair_register.json` 核对每条 delta 的 before=false、after=true、query_id、match_rule 和响应定位。
5. 检查 `result.json` 是否覆盖原始 output_contract 的每个字段；未知字段应是 null 并列入 uncertainty，不得删除或猜值。

### 残余漏检的本地闭环

对 `repair_register.json.residual` 逐条处理：有 DOI 时设计规范 DOI 精确查询；无 DOI 时设计精确标题查询，并要求第一作者和年核对。只能使用平台实际提供的本地接口；不得实时联网、虚构 Crossref 状态或声称远程覆盖。

若平台本地接口返回了新材料，把**真实原始响应**按 canonical query 结构保存到工作副本，例如：

```bash
mkdir -p /app/work/audit_input
cp -R /input/. /app/work/audit_input/
# 将真实本地响应写为 /app/work/audit_input/materials/local_supplemental.json 后再执行：
python3 /skills/weekly-skill/scripts/freeze_reference_set.py \
  --input /app/work/audit_input --work /app/work --output /app/output
```

补充文件应含 `local_import_states` 或 `supplemental_iterations`，每条有 `query_id`、`phase=supplemental`、原始 `query`、`source`、`searched_fields`、`time_window` 和 `hits`。没有本地接口或没有新响应时，保留残余并明确“未执行补检”；不要编造响应来闭环。无补充材料但仍能完成冻结和覆盖计算时可为 complete，同时披露该限制。

## 3. 输入与 canonical schema

递归解析 `.json`、`.jsonl`、`.csv`，每个来源计算 SHA-256。JSON 证据定位使用 `$...` 路径，JSONL 增加行号，CSV 使用含表头的实际行号。支持材料中已有 Crossref `message.items`、Europe PMC `resultList.result`、publisher response、reference graph、queries/iterations 和 local import states；依据内容路径识别，不依据文件名。JSONL 仅是运行时输入兼容能力；为通过 Skill 资源预检，随包示例和脚本生成的 ledger 均使用 `.json`。

推荐的参考记录 canonical 字段：

```json
{
  "reference_id": "本地原始ID",
  "doi": "10.xxxx/...",
  "pmid": "...",
  "pmcid": "PMC...",
  "arxiv": "....v1",
  "title": "...",
  "authors": ["Family Given"],
  "year": "2024",
  "version": "preprint | accepted | vor",
  "inclusion_reason": "为何显式已知相关",
  "eligible": true,
  "exclusion_reason": "仅显式排除时填写",
  "retracted": false,
  "fulltext_available": true
}
```

把这些记录置于 `reference_set`、`known_references`、`seed_references`、`retained_references` 或其他政策列出的显式上下文。JSON/JSONL 可以是记录数组或响应包装。CSV 参考行需显式 `context`/`record_role` 或 `known_relevant=true`；查询 CSV 行需 `query_id`/查询字段和文献身份字段。不要把一个只有候选论文的 CSV 标成参考集。

Canonical query：

```json
{
  "query_id": "q1",
  "phase": "baseline | supplemental",
  "iteration": "0",
  "query": "doi:\"10.xxxx/...\" 或精确标题式",
  "source": "实际本地来源",
  "searched_fields": ["doi", "title"],
  "time_window": "实际窗口，未知则留空",
  "hits": [{"doi": "...", "title": "...", "authors": ["..."], "year": "..."}]
}
```

`output_contract` 支持 `required_fields`/`required`、`fields`、`properties`、`list`/`items` 的数组或字典形式，也支持直接字段字典和字段列表。脚本取这些形式的字段并集，并映射 canonical 结果；不会采用合同中的示例值充当事实。没有合同就不发明合同。无法识别的命名字段保留为 `null`，加入 uncertainty 并置 partial。

PDF 只登记来源哈希；脚本**不解析 PDF、不假装阅读全文**。如平台另给 PDF 工具，Agent 可用它核对身份或可用性，但必须保存真实提取证据；无法读取时明确披露。

## 4. 七个最终产物

| 文件 | 内容 |
|---|---|
| `result.json` | `case_id`、`status`、coverage、逐条 missed/unresolved、sources、uncertainty、change_log、查询/候选与原始合同全部字段 |
| `coverage_report.md` | 严格 before/after、raw_naive 对照、逐条状态、补检登记、限制和复核入口 |
| `reference_ledger.json` | JSON 数组，每个元素一个冻结唯一 work；身份、eligibility、usability flags、全部 provenance |
| `denominator_manifest.json` | 输入来源 SHA-256、schema/规则版本、raw/unique/excluded/eligible/countable/unresolved 数量、ledger 哈希 |
| `identity_decisions.json` | 合并、冲突、未决、显式排除和查询—参考身份冲突证据 |
| `hit_matrix.csv` | 每条 eligible 参考 × 每个查询；phase、字段、窗口、verified_hit、match_rule、hit_count、定位和证据 |
| `repair_register.json` | before/after ID 集合、delta=1 修复、delta=0 非增量、逐条 residual 与本地补检建议 |

严格覆盖率：`resolved strict verified unique works / frozen eligible unique works`。Eligible unresolved 包含在分母但不进分子。`raw_naive` 是原始候选观察数（保留重复且纳入近似候选）/ 同一分母的对照，可能高于严格值或大于 1；必须同时报告 `strict_minus_raw_naive`，不得用它替代严格覆盖率。分母为 0 时覆盖率为 `null`。

## 5. 异常、状态与保存

脚本在完整计算前先写早期 partial。运行异常会保留异常类型和说明，并尽力保存当前产物，不将未完成步骤写成完成。

必须 partial 的典型情况：空参考池或 eligible 分母为 0、没有可识别查询、eligible 身份冲突/未决、查询—参考同标题标识冲突、重复来源纳排冲突、输入解析错误、缺真实 case、合同字段无法映射。无补充材料本身不强制 partial，但必须说明未执行补检。

权限或本地接口失败时记录实际错误，不把空响应写成“来源未收录”。元数据不全时保留空值/null 和定位；不生成猜测 DOI、论文、作者、年份或撤稿状态。

## 6. 最小合成示例与自检

**以下均为“合成示例，非正式案例结果”。** 随包输入在 `examples/input/`，真实运行产物在 `examples/run/output/`，来源清单在 `examples/run/work/`。它包含 7 条原始参考、1 个真实重复、6 个 eligible unique works，以及全文不可用、撤稿、近似候选、已有本地补检挽回和残余漏检。

```bash
python3 /skills/weekly-skill/scripts/freeze_reference_set.py \
  --input /skills/weekly-skill/examples/input \
  --work /app/work/example-work --output /app/work/example-output
python3 /skills/weekly-skill/scripts/self_check.py
```

主例预期 strict before `3/6=0.5`，本地补检后 `4/6=0.6666666666666666`，delta=1，residual=2；raw_naive 为 `5/6 -> 6/6`，仅用于显示重复/近似候选造成的虚高。详见 [examples/EXAMPLE.md](examples/EXAMPLE.md)。

自检覆盖：同 DOI 标题冲突不误合并、同标题 DOI/版本冲突、空参考集 partial、异常 PMID 不通过删除字母伪造成严格命中、混合 output_contract 全字段及未知字段 null。所有临时文件位于 bundle 的 `examples/.self_check_tmp`，结束后删除。

## 7. 已知限制

- 通用扫描器覆盖常见响应包装，但不能保证识别所有专有结构；未识别内容应通过 source manifest、实际材料和 partial 不确定性复核。
- 标题相似度只用于发现候选，不做自动身份裁决；精确三元组仍可能受错误元数据影响。
- 没有联网验证、远程覆盖率、全文结论或系统综述正式纳排能力。
- 本地材料没有记录查询字段、时间窗或失败原因时，只能标为未知，不能补写具体归因。
- 合成 DOI/PMID 仅测试规范化和计算，不对应真实文献或真实服务状态。
