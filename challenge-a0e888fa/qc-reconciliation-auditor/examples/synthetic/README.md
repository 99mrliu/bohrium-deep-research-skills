# 合成示例（非正式案例）

这里的输入、操作工单和 expected 都是**合成示例**，用于演示“候选产物 + 独立断言”的接口，不是正式固定案例、白板或预制答案。与任何其他 Skill 的示例无关。

## 运行

`SKILL_DIR` 指向本 Skill 根目录，在本目录执行：

```bash
TMP=$(mktemp -d)
python3 "$SKILL_DIR/scripts/reconcile_qc.py" \
  --case case.json --table table.csv --rules operations.json \
  --work "$TMP/work" --output "$TMP/output"
python3 "$SKILL_DIR/scripts/audit_assertions.py" \
  --case case.json --table table.csv --rules operations.json --output "$TMP/output"
```

执行器预期为 `partial`：A01 是精确重复，G07 是冲突重复，B02 的数值为 0 但单位 NA 是哨兵。独立审计预期 `all_pass: true`、31 条断言通过；partial 不会因 PASS 被升级为 success。

`expected/` 是一次真实运行的可移植核心产物。目检重点：

- `candidate.csv` 保留原始列和前导零；`excluded_exact_duplicates.csv` 只有 A01 的冗余副本；G07 两行都留在 candidate 且进 quarantine。
- B02 的 `qc__reading__value` 为空并有 review；C03 的 LOD value 为空、limit 为 0.05；D04 为 2.500 mg/L；E05 只有 above_max 标记，没有盖帽。
- F06 的温度中心为 298.15 K、pm 为 0.2 K；temp_window 端点为 291.15/295.15 K；I09 的十进制逗号转为 1.25。
- `quality.json` 与 `quality_report.md` 的 11/10/1/2 和 review 数一致；`audit_verdict.json` 的 expected/observed 来自独立重算。

## 篡改失败演示

复制输出目录后将 candidate 中一个转换值改为 9.9，再运行同一审计命令。应返回非零，`unit_value:reading-convert` 与 `artifact_hashes` 失败，result 被降为 failed。这是审计能力的合成负例，不是正式案例输出。
