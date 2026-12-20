# 实际运行总结

自动测试结论：**PASS**；共 16 项，16 通过，0 失败。

## 业务案例

| 案例 | 数据性质 | 结果 | 实际产物 |
|---|---|---|---|
| C01 | synthetic（明确非真实文献） | partial / warning | 1 条正式、1 条 pending；合并去向完整 |
| C02 | real public abstract records | complete / pass | 7 条正式、3 个去重来源、6 条证据、pending 为空 |
| C03 | real public abstract records | complete / pass | 8 条正式、3/3 请求覆盖、pending 为空 |
| 原始 C03 Agent 输出 | real input + flawed agent plan | blocked / fail | 稳定 ID 与 CR-003 漏项；未发布术语或 manifest |

## 真实来源范围

真实公共任务为统计科研写作。实际读取的是 paper_search 返回的三条英文摘要记录全文，不是论文全文：

- Geoff Cumming, *The New Statistics: Why and How*, DOI: https://doi.org/10.1177/0956797613504966
- Greenland et al., *Statistical tests, P values, confidence intervals, and power: a guide to misinterpretations*, DOI: https://doi.org/10.1007/s10654-016-0149-3
- Philip Sedgwick, *Trials and Tribulations of Teaching Null Hypothesis Significance Testing in the Health Sciences*, DOI: https://doi.org/10.1080/09332480.2022.2123159

Cumming 的出版商入口和 DOI 入口按同一论文去重。所有 quote 均由编译器对输入中保存的实际阅读文本作逐字子串复核。定义与使用边界是编写概括，不冒充来源原句。

## 重跑命令

```bash
python3 scripts/release_compiler.py --input examples/synthetic/input.json --plan examples/synthetic/release-plan.json --output-dir outputs/c01
python3 scripts/release_compiler.py --input inputs/c02-input.json --plan inputs/c02-release-plan.json --output-dir outputs/c02
python3 scripts/release_compiler.py --input inputs/c03-input.json --plan inputs/c03-release-plan.json --output-dir outputs/final
python3 scripts/run_cases.py
```

官方 Wenyon 数据未使用；没有 Vouch 凭据，也未声称运行官方案例。脚本仅使用 Python 3 标准库，运行过程离线。

## 逐项断言

| # | 断言 | 结果 | 证据 |
|---|---|---|---|
| 1 | C01 真实执行并为未证实候选保留 pending | pass | status=partial; pending=1 |
| 2 | C01 合并去向与 old/new 字段 diff 同时保留 | pass | LAB-0002 -> LAB-0001; removed diff retained |
| 3 | C02 从真实公开摘要生成七条正式术语 | pass | terms=7; sources=3; pending=0 |
| 4 | C02 同论文不同入口按 DOI 去重并记录 | pass | DOI URL 与出版商摘要入口规范化为同一 DOI 10.1177/0956797613504966；保留一个来源记录，未重复计为两篇论文。 |
| 5 | 真实短引文逐字匹配所供实际阅读文本 | pass | 6 real-source quotations matched against supplied reading text |
| 6 | C03 修订计划完整发布八条真实术语 | pass | release_id=REL-c5272971665586fb593c; terms=8 |
| 7 | C03 三项 change-requests 覆盖率为 3/3 | pass | CR-001、CR-002、CR-003 全部 applied |
| 8 | C03 字段级 diff 精确反映更新与新增 | pass | STAT-0001 usage_boundary；STAT-0006 aliases；STAT-0008 added |
| 9 | result.json 动态保留全部 output_contract 字段 | pass | C01:13 fields; C02:13 fields; C03:13 fields |
| 10 | 发布清单覆盖 input/plan/payload 且 SHA-256 可验证 | pass | 11 payload hashes and byte counts verified \| 11 payload hashes and byte counts verified \| 11 payload hashes and byte counts verified |
| 11 | 同一输入与计划重跑字节级确定 | pass | tree_sha256=15e60a94c8b70e708097c99cbf274a72ed2079873e8392fd0ab2a3393cdd5dd8 |
| 12 | 原始 Agent 输出因稳定 ID 和请求漏项被阻断 | pass | exit=2; terms[7].stable_id is not stable release format (for example STAT-0001): NHST \| uncovered change requests: CR-003 |
| 13 | 失败门禁不发布术语、来源或 manifest | pass | failure files=['release_report.json', 'result.json'] |
| 14 | 失败重入保持 last-known-good 发布不变 | pass | unchanged tree_sha256=15e60a94c8b70e708097c99cbf274a72ed2079873e8392fd0ab2a3393cdd5dd8 |
| 15 | 注入原子换入故障后回滚旧发布 | pass | old release restored=True; backup residue=[] |
| 16 | 暂存、备份及故障注入目录无残留 | pass | residue=[] |
