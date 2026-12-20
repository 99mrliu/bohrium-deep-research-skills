# 好任务

本题适合作为独立竞赛任务，因为难点不止是把中英术语写进表格，而是把 Agent 的不稳定产出变成可重跑、可审计、可拒绝发布的工程流程。本实现明确位于下游发布工程与过程质量控制：上游保留原始 Agent 输出和修订计划，下游门禁检查稳定 ID、引用、DOI 去重、请求覆盖、字段 diff 与 pending，再事务化换入完整发布目录。

三种业务均有真实执行：C01 用明确 synthetic 的旧表审核验证合并与 pending；C02 用实际读取的统计科研写作公开摘要建立七条术语；C03 对同一真实库执行三项维护请求并发布八条术语。没有数量目标，没有为凑数增加无证据条目，也没有把 synthetic fixture 冒充真实来源。

# 好作品

交付包含可独立运行的 `scripts/release_compiler.py`、完整回归 `scripts/run_cases.py`、交付约束检查 `scripts/validate_bundle.py`，以及输入契约和运行手册。编译器只依赖 Python 3 标准库，离线执行。

最终真实发布位于 `outputs/final`：8 条正式术语、3 个去重真实来源、6 条逐字短引文证据、空 pending、3/3 change-request 覆盖。每条 evidence 都有 DOI 来源、真实短引文、摘要具体位置和实际阅读范围；明确只读摘要记录，不声称读论文正文。Cumming 的出版商与 DOI 入口按同一论文去重并记录合并。

`inputs/c03-agent-output.json` 保留原始 Agent 输出，`inputs/c03-release-plan.json` 保留修订版。原始输出中的非法稳定 ID `NHST` 和 CR-003 漏项真实触发 blocked；失败目录只有 report/result，没有术语表或 manifest。修订后 release ID 为 `REL-c5272971665586fb593c`。

合成最小示例及其真实生成产物位于 `examples/synthetic` 与 `outputs/c01`，状态 partial/warning：一条正式合成术语、一条有原因 pending，并记录 `LAB-0002 -> LAB-0001` 的合并去向。最终 bundle 只含 UTF-8 文本，没有 README、缓存、符号链接或二进制文件；C02 发布可由随包输入和计划确定性重建。

# 好效果

实际执行 `python3 scripts/run_cases.py` 得到 **16/16 通过，0 失败**。覆盖三类业务、6 条真实引文逐字复核、全部 output_contract 字段、发布清单 SHA-256、相同输入重跑字节级一致、有意义失败、失败不覆盖 last-known-good、注入换入故障后的旧版恢复及无暂存残留。完整命令、退出码和逐项证据在 `outputs/final/run-log.jsonl` 与 `outputs/final/summary.md`。

实际执行 `python3 scripts/validate_bundle.py` 返回 `status: pass` 且 errors 为空；文件数、总字节数、单文件上限、最终 evidence 的 DOI 关联与短引文均由该脚本重新计算核对。

已对最终术语、sources、evidence、manifest、summary、C01 pending 和失败报告逐行目检，并在 run-log 记录 `manual_visual_inspection: pass`。目检确认正式字段齐全、来源范围诚实、真实与 synthetic 分离、pending 原因充分、失败没有半发布。

官方 Wenyon 数据因无 Vouch 凭据未使用，未声称运行官方案例。真实来源阅读范围限于三条公开摘要记录，这是本成果的明确边界。
