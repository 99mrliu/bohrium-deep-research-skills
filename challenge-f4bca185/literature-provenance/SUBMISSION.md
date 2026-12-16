# 提交说明：literature-provenance

## 好任务

真实文献抽取的常见失误不是“没有单位表”，而是把没有原文支持的规范值当成事实：跨温度/样品/来源合并，因单位相同而忽略科学冲突，给缺值或不可辨认单位补一个貌似合理的数。此类结果很难在成品表中察觉。

本作品选择“原文证据裁决门”这一明确子场景：Agent 必须对每一原始行作确认、纠错、冲突或未报告裁决，脚本再把 quote 存在性、来源 SHA-256、定位、完整原始行身份、raw/normalized value 和 rule id 作为发布门槛。它把语义阅读与可机器复核的证据检查分开，让可统计值和不可裁决值同样清楚。

## 好作品

- `SKILL.md` 给出具体触发/不触发、默认 `/input/case.json` + `task.md`、`/app/work`、`/app/output` 契约，以及先写 honest partial、再逐行裁决、最后重跑门控的流程。
- `scripts/reconcile.py` 是真实可执行的 Python 3 标准库程序，无网络、无安装依赖；支持嵌套 JSON、CSV、TSV、显式 CLI、确定性输出和非零失败。
- `references/` 提供 reconciliation、source registry、逐行 evidence ledger 的 JSON Schema，以及状态/冲突/未报告语义。
- 输出 reconciled_rows.csv/json、evidence_ledger.jsonl、conflict_register.json、review_queue.json、change_records.jsonl、evidence_report.md、validation.json 和 result.json。
- result.json 保留 case_id 与原 output_contract 所有顶层字段，并始终含 status、sources、uncertainty、change_records、artifacts、unresolved；契约可为 dict/list/string，未知字段保持 null 且显式未决。
- 不同实验条件/来源上下文绝不自动合并；换算只检查算术，不能裁决科学冲突；缺值和未知单位不编造。缺失 reconciliation 会产生 partial 和退出 2，而非假成功。

使用：按 `SKILL.md` 先运行脚本取得 input_row_manifest 和 partial 产物，Agent 阅读实际来源并写 reconciliation，再以同一命令重跑。`examples/RUN.md` 给出可复制的相对路径最小示例。

## 好效果

不虚构平台正式分数或基础 Agent 对照提升。当前仅报告提交包内合成示例的实测：

- 4 条输入全部裁决，5 条 evidence ledger 全部 quote_matched=true、valid=true；validation 为 complete、0 issues、退出 0。
- 1 次有依据的精确换算：2.5 h → 150 min，保留原始 2.5、H_TO_MIN_V1、因子 60、公式、精度和来源证据，生成 1 条 applied=true 变更记录。
- 1 个不同温度/图表上下文冲突进入 conflict_register，resolution=null；未平均或错并。
- 2 个 null：一个 scoped 未报告，一个未知单位；后者 raw_value=8 仍保留。仅换算行 include_in_statistics=true。
- 复核队列共 3 项（1 冲突 + 2 未报告），evidence coverage 100%，统计可用行 1。
- 缺失 reconciliation 的负向实测仍写出全部要求的产物，4 行均 missing_reconciliation，validation 共 5 issues，状态 partial、退出 2。

这些数字只证明合成样例的机制可运行、可复核，不代表正式三案例成绩。正式材料若为 PDF/图像，精确文本提取依赖运行环境已有读取/OCR 能力；脚本不内置 PDF/OCR。quote 匹配验证来源存在性而非自动证明科学语义，冲突仍交人工领域复核。
