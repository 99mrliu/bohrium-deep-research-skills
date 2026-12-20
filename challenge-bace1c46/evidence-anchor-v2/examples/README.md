# 完全合成最小示例

本目录的论文、DOI、元数据、查询和评价均为虚构，仅用于验证 evidence-anchor-v2 的接口与脚本；
不是组织方正式案例、白板或真实研究结果。示例刻意包含“随机设计已报告但分配隐藏/盲法不足”
和“未报告置信区间”两类情况，用来演示缺证据不弃权为低风险、引文回查和总体风险重算。

## 运行

在 bundle 根目录执行（`B` 指向本目录；`W` 与 `O` 是临时工作/输出目录）：

```bash
B="$PWD"
W=$(mktemp -d)
O=$(mktemp -d)
python3 "$B/scripts/index_sources.py" \
  --input-dir "$B/examples/input" --case "$B/examples/input/case.json" \
  --workdir "$W" --output-dir "$O"
python3 "$B/scripts/finalize_appraisal.py" \
  --case "$B/examples/input/case.json" --index "$W/evidence_index.json" \
  --appraisal "$B/examples/appraisal.json" --workdir "$W" --output-dir "$O"
python3 -m json.tool "$O/result.json" >/dev/null
```

两条脚本命令均应返回 0；最终状态预期为 `success`，因为合成评价具有完整核心维度且所有
引文都能回查。这个 `success` 只表示示例记录通过结构/引文校验，不表示虚构研究真的可靠。
输出包括：

- `$W/evidence_index.json`：一个 `src01` 文档、逐行 `passage_id` 和带来源 JSON Pointer 的检索台账；
- `$O/result.json`：逐检查点评价、候选/查询记录、9 条有效证据定位、总体 `some_concerns`；
- `$O/quality_report.md`：可人工阅读的查询、候选筛选、“维度—判断—位置—原文—理由”和遗漏表。

`examples/output/result.json` 与 `quality_report.md` 是一次真实本地运行后复制的**合成示例
输出**，便于不运行脚本时查看格式。它们不是预先写好的正式答案。若修改输入，必须重新运行
命令，不要手工把输出改成看似合理的结果。

## 合成回归与负例自检

在 bundle 根目录运行：

```bash
python3 scripts/regression_test.py
```

6 组测试全部使用临时合成输入，覆盖 Crossref/EuropePMC 风格记录去重与冲突、引用边和导入状态、
候选漏筛、非连续引文拼接、已索引全文漏评、候选/搜索字段缺失、报告内容及重复运行字节一致性。
预期 `OK`。这些测试不访问网络，也不使用组织方案例。

手工负例可将 `appraisal.json` 中任一 `quote` 改为原文没有的词，再运行 finalize；脚本仍返回 0，
但最终 `status=partial`，`validation.errors` 会指出对应条目，用于确认错误不会被静默吞掉。
