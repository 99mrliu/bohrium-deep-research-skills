# 合成示例复跑记录

本目录及 `synthetic-input/`、`synthetic-output/` 全部是**合成示例**，不含正式平台案例、白板或预制正式答案。

## 输入设计

- `data/sample_A.txt` 与 `data/alias-renamed.txt`：同内容异名。
- `reports/study_v2.txt` 与 `reports/study_v1.txt`：不同内容，由 `admin/version_notes.md` 的显式 `supersedes` 语句连接。
- `metadata/metadata.csv` 与 `metadata/conflicts.csv`：对 `data/sample_A.txt` 的 `project` 提供 `P-042` 与 `P-043`，用于验证不投票、不猜测。
- `agent_updates.json`：合成检索答案，保留三个源材料行定位。
- `case.json`：六个 output_contract 字段，包括必须由证据补充的字段和应保持未知的冲突字段。

## 命令

```bash
cp /skills/weekly-skill/examples/agent_updates.json /app/work/agent_updates.json
python3 /skills/weekly-skill/scripts/ingest.py --input /skills/weekly-skill/examples/synthetic-input --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/search.py --index /app/output/search_index.jsonl --query 'alpha SIGNAL'
python3 /skills/weekly-skill/scripts/verify.py --input /skills/weekly-skill/examples/synthetic-input --output /app/output
```

实际本地执行还进行了第二次 ingest，并比较稳定证据产物及库对象哈希；见 `synthetic-output/idempotence-check.json`。

## 已观察的合成结果

- 7 条材料记录，6 个不同内容库对象，1 个 `exact_alias`。
- 14 条字段级元数据断言；`project` 的两个竞争值均保留。
- 1 条有行政定位的已证实版本边，另有 1 条明确未证实的文件名/mtime 候选。
- 大小写混合查询 `alpha SIGNAL` 有 3 条材料命中，分别落在两个同内容文件的第 1 行和第二份报告的第 2 行。
- 验证器 6 项全部通过；业务状态仍正确保持 `partial`，因为冲突和 `project_code` 未解决。
- 第二次运行前后均为 6 个库对象；规范化 catalog、metadata、relations、search index 和 issues 一致。

这些只报告本地合成运行，不是平台得分，也不是与基础 Agent 的对照结果。
