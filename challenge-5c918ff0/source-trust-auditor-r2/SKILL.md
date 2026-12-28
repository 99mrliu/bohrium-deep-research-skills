---
name: query-aware-identity-ledger
description: 离线读取 Crossref、Europe PMC、publisher 授权快照，按查询上下文归并论文身份、保留逐字段原始证据、检测真实标识符冲突并报告输入快照覆盖率；用于多数据库联合检索的上游去重与合并，不执行联网检索或科学相关性裁决。
---

# Query-aware Identity Ledger（方向 A，61 分基线的独立优化）

## 适用边界

处理组织方提供的本地响应，不请求网络、不绕过权限。`coverage.json` 的覆盖范围仅为本次输入快照；`include_candidate` 只是透明词面筛选提示，不是已确认相关性。字段 `selected display value` 由明确的 source priority 选择，所有 alternatives 与 provenance 都保留。

## 运行契约

- 只读 `/input/case.json`、`/input/task.md` 及实际 JSON/JSONL/HTML 快照。
- 中间 observation index 写 `/app/work/observation_index.json`。
- 最终结果写 `/app/output/result.json`，必须含 `case_id` 和原 `output_contract` 的全部字段。
- Python 3 标准库；无安装、凭据或网络依赖。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/identity_ledger.py \
  --input /input --work /app/work --output /app/output
```

## Agent 顺序

1. 读取实际 case 与材料，先运行脚本落 `partial` checkpoint。
2. 查看 `candidates.json`、`conflicts.json`、`review_queue.json`，不要仅按 DOI 不同判定冲突：只有同一作品证据成立时，才把不同 DOI/PMID/PMCID 视为冲突。
3. 对共享标识符、标题相似度 ≥0.92、作者相似度 ≥0.75 且年份兼容的观察做保守归并；跨簇 all-member 检查阻断传递链。
4. 逐字段核对 `records.json[].provenance`，回到原 path/SHA-256/pointer；保留替代值，不把来源优先级冒充事实裁决。
5. 按案例真实标准复核 `screening`。没有依据的条目保持 `pending`。
6. 核对 `coverage.missing_sources`、缺字段、错误文件和未映射契约字段；如实 partial。

## 输出

- `records.json`：稳定 record ID、来源、字段与逐字段 provenance。
- `candidates.json`：所有比较的精确标识符、标题/作者相似度、年份兼容性和理由。
- `conflicts.json` / `review_queue.json`：身份冲突与字段分歧。
- `coverage.json` / `source_only.json`：仅限输入快照的库与字段覆盖。
- `query_ledger.json`：来源文件、SHA-256、观察数、query/request 上下文与错误。
- `report.md`：可读说明；`result.json`：状态、不确定性、change log、全部契约字段。

已知契约别名包括 records/candidates/merged_records、coverage、review_queue、conflicts、query_ledger、source_only、report、status。未知语义若无显式 `contract_map`，保留 `unknown`，不猜测。

## 退出与预算

- `0`：可识别输入、必需来源齐全、无开放复核、契约字段已映射。
- `2`：honest partial；坏文件不阻断其他来源，未映射字段保留 unknown。
- 处理超过 200 个来源文件时显式 partial；超过 400 条观察时省略模糊候选，仅处理精确标识符并声明候选不完备。
- 平台总体预算 64 model requests / 900 秒 / 每响应 16384 tokens；脚本不消耗模型请求。

## 合成示例与测试

`examples/synthetic/` 是明确标注的虚构数据。真实运行得到 5 observations → 4 records、0 open reviews、exit 0；两次输出逐字节一致。

```bash
python3 scripts/identity_ledger.py --input examples/synthetic/input \
  --work examples/synthetic/work --output examples/synthetic/output
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v
```

失败复现和修复证据见 `FAILURE_REPRODUCTION.md`；10 项回归全部使用临时合成夹具。
