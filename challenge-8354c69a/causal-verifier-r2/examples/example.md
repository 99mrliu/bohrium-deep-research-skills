# 合成示例：仪器漂移 vs 批次混杂

> **合成示例，非正式案例结果。** `case.json` 中的仪器、批次、参考件、运行记录和协议全部是虚构文本；`review.json` 的候选、证据和检查只为演示 schema 与算法，不对应任何官方答案，也不代表真实实验结论。

## 示例内容

- 两个互斥的工作候选：`H1` 虚拟仪器参考漂移主导且批次无独立附加效应；`H2` 虚拟批次 B2 的材料/处理差异主导且参考通道在协议带宽内稳定。真实任务若允许机制并存，不应强行写成互斥候选。
- 四条观测：`O1` 参考差值随运行顺序上升（trend）；`O2` B2 的响应偏移较高（anomaly）；`O3` 批次与运行顺序完全交错（context）；`O4` 虚拟协议给出 0.03 mm 重复性带宽（context）。
- 一个共享混杂 `K1`：批次身份与运行顺序相关联且未独立随机化，两个候选共享同一时间安排。
- 两个检查：
  - `Q-HIGH`：在同一批次内对保留参考件做前后测量。两个候选的预测不同，因此区分 **1 个候选对**、涉及 **2 个候选**。
  - `Q-LOW`：条件不变时重复响应测量。两个候选的预测文本相同，因此区分 **0 个候选对**。

`Q-HIGH` 排在前面是因为区分度优先；这不表示它“有更高概率证明 H1”，脚本不计算因果概率。

## 运行成功示例

将 `$SKILL_DIR` 替换为本 bundle 的实际根目录，`$TMP` 替换为可写临时目录：

```bash
export PYTHONDONTWRITEBYTECODE=1
python3 "$SKILL_DIR/scripts/adjudicate.py" init \
  --case "$SKILL_DIR/examples/case.json" \
  --work-dir "$TMP/work" --output-dir "$TMP/output"

cp "$SKILL_DIR/examples/review.json" "$TMP/work/review.json"

python3 "$SKILL_DIR/scripts/adjudicate.py" adjudicate \
  --case "$SKILL_DIR/examples/case.json" \
  --review "$TMP/work/review.json" \
  --input-dir "$SKILL_DIR/examples" \
  --work-dir "$TMP/work" --output-dir "$TMP/output"
```

预期：

- `init` 后 `result.json` 为 `partial`，五段为空。
- `adjudicate` 退出码 `0`，`result.json` 的 `status` 为 `success`。
- `work/adjudication.json` 中 `Q-HIGH` 的 `distinguished_pair_count` 为 `1`，`Q-LOW` 为 `0`。
- `Q-HIGH` 与 `Q-LOW` 都在 `experimental_plan` 中，`Q-HIGH` 排名 1。
- `sources` 中所有 `case.json` 定位都能回到嵌入的合成材料。
- 每个来源都带 SHA-256、字节数和 `json_pointer_resolved`；review 中的 `expected_sha256` 与当前示例文件匹配。
- `confirmations.items` 为空；脚本没有伪造专家确认或安全许可。

## 运行失败示例：缺少 cost

复制 `review.json`，删除 `Q-HIGH` 的 `cost` 字段后运行 `adjudicate`。预期：

- 退出码 `2`，`status` 为 `partial`；
- `adjudication.json` 出现 `missing_cost`；
- 因为唯一有区分度的检查失效，还会出现 `no_discriminating_action`；
- 若合同要求 `recheck_steps`，该字段为空并产生 `empty_contract_field`；
- `limitations` 逐条说明缺失字段和不可完成的判别动作，而不是把失败写成成功。

示例检查：

```bash
python3 - "$TMP/output/result.json" <<'PY'
import json, sys
result = json.load(open(sys.argv[1], encoding="utf-8"))
assert result["status"] in {"success", "partial", "unable_to_determine"}
assert result["case_id"] == "synthetic-causal-verification-001"
assert result["output_contract"]["format"] == "json"
for key in ("trends", "anomalies", "cause_candidates", "recheck_steps",
            "next_experiments", "experimental_plan", "evidence_and_risks",
            "confirmations", "sources", "uncertainty", "change_records", "limitations"):
    assert key in result
assert all(item["id"] != "O2" for item in result["trends"])
assert all(item["id"] != "O1" for item in result["anomalies"])
PY
```

## 引用回查

本示例把材料嵌入 `case.json`，所以 `source.file` 为 `case.json`，`locator` 使用 JSON pointer 风格的范围：

- `$.materials.run_log[0:4].reference_delta_mm`
- `$.materials.run_log[0:4].response_shift_mm`
- `$.materials.batch_manifest[0:2]`
- `$.materials.reference_protocol.repeatability_band_mm`
- `$.materials.reference_protocol.steps[0:4]`

真实任务应把 `source.file` 指向实际材料文件，并把 `locator` 写到具体 sheet/cell/range、PDF 页码/表号、代码 symbol/line 或 JSON pointer。JSON 定位会被实际解析；其他格式只验证文件存在和 locator 非空，并明确标为未做语义验证。文件哈希证明版本一致，不证明文件内容真实；这必须由 Agent 在提交前目检。
