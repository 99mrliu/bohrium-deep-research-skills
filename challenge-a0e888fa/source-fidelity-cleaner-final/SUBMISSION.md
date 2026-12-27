# Source Fidelity Cleaner 提交说明

## 好任务

已发表汇总表转录件的缺失哨兵、单位/编码差异和重复记录会改变下游分析输入；直接均值填补、静默转型或多数票去重会把存储问题误当作科学现象。本作品解决“按正式字典和工单清洗，同时能逐字段还原原值、量纲和记录身份”的可复核问题：规则外置、原列不动、每个处理单元有 raw→action→派生值→QC/review 台账，质量数字由产物机器重算，并有独立 verifier 回读。

## 好作品

Agent 先读真实 `/input/case.json`、`task.md`、数据字典、unit/QC 规则和 workorder，按以下最短路径执行：

1. `scripts/inspect_case.py` 只读侦察 `/input`，输出 `input_scan.json`（文件 SHA-256/前 16 字节、编码候选、分隔符、`repr(header)`、每列缺失/非数值样例、实际行数），避免猜表名、列名、单位或哨兵。
2. 将正式规则逐项转录为 `/app/work/rules.json`（schema 见 `references/rule-schema.md`）。
3. `scripts/check_rules.py` 先校验规则（未知键、缺列、缺 `unit_column` 直接失败），再在 work 内预跑，列出未配置列、每个已见单位是否有显式换算、未列出的非数值 token（可能漏掉的缺失哨兵）和预计 review；不写最终输出。
4. `scripts/fidelity_clean.py` 正式清洗到 `/app/output`。
5. `scripts/verify_fidelity.py` 独立回读检查；PASS 只表示产物内部一致，不替代科学判断。

执行器保留所有原列原字面，追加 Decimal 数值、目标单位、缺失/LOD/QC、有效位、区间/pm 和重复状态派生列，输出 cleaned、archive、quarantine、逐单元 ledger、质量报告、分析准备度、chart spec、manifest 与 `result.json`。r2 的关键补充：

- 缺失/异常：`missing_tokens` 逐字段精确分类，空白需显式 `blank_missing`；数值 0 且单位缺失/哨兵进入 review；`<0.25` 换算限值另存、`<LOD` 保留符号限值且不生成 0 或 LOD/2；QC 只 flag 不盖帽。
- 单位/类型：`unit_column` 不存在直接结构失败，不回退成目标单位；绝对量与区间端点应用 offset，`±`/difference 宽度只乘 scale 并留痕；`integer` 拒绝非整数值；未知单位、非有限数、倒置区间、负 pm、无声舍入转 review。
- 重复：按规范化主键分组；缺主键不互相去重；精确或工单允许的规范化等价（Decimal 数值规范化、单位列按派生目标单位、缺失按 status/reason、LOD 按限值）才归档，其他冲突组全部保留并 quarantine；代表按原始 payload 哈希选择，组 ID 与行序无关；`dedupe_report.json` 逐组记录成员、保留行、差异列、容差、payload SHA-256 和依据。
- 可追溯：`source_row` 是原始 CSV 记录序号（表头=1），空记录计数；所有 cleaned/archive/quarantine 原列与源快照逐单元一致；manifest 记录输入/规则/脚本哈希、编码/换行/表头/空记录证据；`result.json` 含 summary、provenance、sources、uncertainties、changes、artifacts、scripts。
- 失败/结果复核：所有失败路径（含规则 JSON 损坏、未知规则键、缺 unit_column、哈希不符）退出 2、写 failed result 并清除旧成功产物；verifier 从 17 项扩展到 28 项，独立重算行血缘、原文保持、仿射算术、LOD/QC、单位类型一致性、规范化等价与冲突处置、质量计数、Markdown 报告、analysis/chart、change log 和哈希。

脚本只用 Python 3 标准库，无随机性、无网络、不安装依赖，运行时遵循 `/input`、`/app/work`、`/app/output` 契约。

## 好效果

本地合成示例真实执行，修复了规范化/近似/冲突/缺主键重复、缺单位零、整数类型、倒置区间/负 pm、未知规则键、缺 unit_column、规则 JSON 损坏、失败重跑陈旧产物等问题。当前证据：`tests/test_regression.py` 的 21 组回归全部通过，覆盖 UTF-16、前导零、缺失/LOD（含符号与数值限值）、科学计数法、千分位、单位/fixed unit、温度仿射、区间/difference、精确/规范化/近似/冲突/缺主键重复、文本 unit 列规范等价、整数类型、空表失败、错误哈希、规则 typo/损坏、失败清理、空记录序号、候选篡改、跨目录 10 个核心产物逐字节确定性、行重排科学不变性，显式 GB18030 解码记录、未声明主键时不伪造冲突组，以及 inspect/preflight 工具；合成端到端 verifier 28/28 通过（示例是有意包含冲突组的 partial，不把内部 PASS 当作科学正确性或平台分数）。

这些是本地合成输入上的可复现工程证据，不是官方三个固定案例的评分或基础 Agent 对照结果；本次未宣称任何官方 benchmark 得分。平台固定案例的实际效果由正式评测产生。公开代码、规则 schema、保真协议、合成示例和预检工具均可复跑用于复核；GitHub 链接见 `GITHUB_URL.txt`。
