# 合成示例（非正式案例）

本目录所有输入和 expected 产物都是**合成示例**，只演示接口与计算，不是组织方固定案例、白板或正式答案。`table_utf8.csv` 是可审阅的源 fixture；`make_fixture.py` 在临时目录生成带 UTF-16LE BOM 的等价输入，因此提交包不需要保存非-UTF-8 文件。示例现含 12 条输入行：精确重复、冲突重复、哨兵缺失、空白缺失、数值 `<0.01` LOD、符号 `<LOD`、科学计数法、千分位、单位换算（1000 ug/L）、前导零 ID、温度仿射、`±` 和区间。

## 端到端运行

在本 README 所在目录执行（`SKILL_DIR` 指向本 Skill 根目录）：

```bash
TMP=$(mktemp -d)
python3 make_fixture.py --source table_utf8.csv --destination "$TMP/table_utf16.csv"

# 可选：只读侦察 / work 内预检（不写最终输出）
python3 "$SKILL_DIR/scripts/check_rules.py" \
  --case case.json --table "$TMP/table_utf16.csv" --rules rules.json --work "$TMP/work"

# 正式清洗到最终输出
python3 "$SKILL_DIR/scripts/fidelity_clean.py" \
  --case case.json --table "$TMP/table_utf16.csv" --rules rules.json \
  --work "$TMP/work" --output "$TMP/output"
python3 "$SKILL_DIR/scripts/verify_fidelity.py" \
  --case case.json --table "$TMP/table_utf16.csv" --rules rules.json --output "$TMP/output"
```

预期清洗器返回 `partial`，因为 `sample_id=002` 是有意保留的冲突重复组；这不是运行失败。预期 verifier 返回 `all_pass: true`，当前为 **28 项独立检查**。`expected/` 保存一次真实运行生成的可移植核心产物，供目检：12 条输入、11 条 cleaned、1 条 exact archive、2 条 conflict quarantine；`003` 的 `<0.01` LOD 只保留换算后限值 `0.01`，`010` 的 `<LOD` 只保留符号限值 `LOD` 且数值为空；`004` 的 1000 ug/L 精确转为 1.000 mg/L；`006`/`007` 仅标 QC（`above_max`），不盖帽；`008`/`009` 分类为缺失，不是 0。

重点目检 `expected/cleaned.csv`：原始前缀零 ID 和 raw 字面未变；`temp__value=298.15`、`temp__pm=0.5`，pm 未加 273.15；`temp_range__interval_low/high=293.15/303.15`；缺失 `-999` 与空白没有变成 0；`value__lod_limit` 对数值限值换算、对符号限值保留字面。`expected/quality.json` 的计数来自实际输出，`expected/quality_report.md` 的数字与其一致，`expected/verification.json` 是独立回读结果。

## 回归、失败复现与确定性

```bash
python3 "$SKILL_DIR/tests/test_regression.py"
```

该命令只使用临时合成数据，实际执行 **21 组测试**：基线与行血缘、跨目录 10 个核心产物逐字节确定性、陈旧哈希失败、失败重跑清除陈旧产物、候选篡改检测、缺单位零、规范化/近似/冲突/缺主键重复、倒置区间与负 pm、整数类型、空表失败、输入行重排科学不变性、符号/数值 LOD、区间仿射与 difference、文本 unit 列规范等价、未知规则键拒绝、规则 JSON 损坏清理、缺 `unit_column` 结构失败、空记录计数与原始记录序号、显式 GB18030 解码记录、无主键时不伪去重、inspect/preflight 工具。结果写入 `expected/regression_summary.json`，全部通过才返回 0。

## 前置失败演示

将 rules 中的 `input_sha256` 改成任意其他 64 位十六进制字符串后重跑，清洗器应退出非零（2）并保留 `status=failed` 的 result，不生成看似成功的清洗表；若原有成功产物在同一输出目录，应先被清除。把 `missing_tokens` 拼成 `missing_token` 会得到未知规则键失败；把 `unit_column` 指向表里不存在的列会得到结构失败，不会把 `0` 当作目标单位观测值。不要把失败 fixture 当作正式案例输出。
