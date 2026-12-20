# 完全合成最小示例

本目录的论文、DOI、元数据、查询和评价均为虚构，仅用于验证 evidence-anchor-calibrated 的接口与脚本；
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

- `$W/evidence_index.json`：一个 `src01` 文档和逐行 `passage_id`；
- `$O/result.json`：逐检查点评价、候选/查询记录、七条以上证据定位、总体 `some_concerns`；
- `$O/quality_report.md`：可人工阅读的“维度—判断—位置—理由”表。

`examples/output/result.json` 与 `quality_report.md` 是一次真实本地运行后复制的**合成示例
输出**，便于不运行脚本时查看格式。它们不是预先写好的正式答案。若修改输入，必须重新运行
命令，不要手工把输出改成看似合理的结果。

## 负例自检

将 `appraisal.json` 中任一 `quote` 改为原文没有的词，再运行第二条命令，脚本仍返回 0 但
最终 `status=partial`，`validation.errors` 会指出对应条目；这用于确认错误不会被静默吞掉。
