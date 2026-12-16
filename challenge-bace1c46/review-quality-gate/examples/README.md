# 完全合成双通道复核示例

本示例的论文、DOI、检索结果、两个评价通道和裁决全部虚构，仅用于测试 review-quality-gate，
不是正式案例或真实人类双人评审。A 与 B 在 `doc01.bias` 上故意给出 `low` 与
`some_concerns`；裁决通道重新引用方法和讨论原文，最终判为 `some_concerns`。原始两份
评价不被覆盖，最终报告同时保留分歧、裁决理由和质量门。

## 运行

在 bundle 根目录执行：

```bash
B="$PWD"
W=$(mktemp -d)
O=$(mktemp -d)
python3 "$B/scripts/compare_reviews.py" \
  --case "$B/examples/input/case.json" \
  --review-a "$B/examples/review_a.json" --review-b "$B/examples/review_b.json" \
  --workdir "$W" --output-dir "$O"
python3 "$B/scripts/finalize_review.py" \
  --case "$B/examples/input/case.json" --comparison "$W/comparison.json" \
  --adjudication "$B/examples/adjudication.json" --output-dir "$O"
python3 -m json.tool "$O/result.json" >/dev/null
```

两条脚本均应返回 0。合成示例预期为 `success`，表示两次记录、一处显式裁决、证据引用和
检索说明均通过内部质量门；不代表虚构论文的真实质量。可检查：

- `$W/comparison.json`：5 个配对条目、4 个初始一致、1 个分歧、观察一致率 0.8；
- `$O/result.json`：最终总体 `some_concerns`，保留 A/B 原标签与裁决记录；
- `$O/review_report.md`：质量门和逐条目审计表。

`examples/output/` 保存一次真实本地运行后复制的合成输出。修改任何输入后需重新执行命令。

## 负例自检

将 `adjudication.json` 的 `decisions` 改为 `[]` 再运行第二条命令，结果应为 `partial`，
`doc01.bias` 的 `resolution=unresolved`，且 `all_disagreements_resolved=false`。这验证脚本
不会把两通道标签取平均或默认采用 A。
