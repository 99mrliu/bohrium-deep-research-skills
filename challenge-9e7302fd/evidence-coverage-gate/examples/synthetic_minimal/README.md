# 完整合成最小示例

## 目的

该案例只用于验证流程，不是隐藏案例答案。它演示：

- 从 task.md 登记 7 条要求，而非加载预设缺陷；
- 1 条有原文证据支持的论文审查 clean（R-001）和 1 条交付结构 clean（R-007）；
- 6 条 findings 与 requirements 的双向映射；
- M-001 缺方案/分析计划导致 R-002 `partial`、F-001 `unresolved`，最终 `status=partial`；
- 严重度门控为 `major_revision`，与完成状态分离；
- 不进行任何统计数值复算。

## 文件

- `input/case.json`：含 dict 形式的 output_contract。
- `input/task.md`：合成任务要求。
- `input/manuscript.md`：完整合成全文。
- `agent/plan.json`：Agent 阅读任务后完成的登记示例。
- `agent/review.json`：实际证据、findings、缺失材料和降级示例。
- `expected-output/result.json`、`expected-output/review_report.md`：本合成输入真实运行生成的示意输出，不是正式案例结果。

## 端到端运行

设 `SKILL_DIR` 为本 bundle 的 `skill` 目录，`RUN_DIR` 为可写临时运行目录。以下命令使用新的 `$RUN_DIR/work` 和 `$RUN_DIR/output`：

```bash
python3 "$SKILL_DIR/scripts/audit_gate.py" init \
  --input-dir "$SKILL_DIR/examples/synthetic_minimal/input" \
  --work-dir "$RUN_DIR/work" --output-dir "$RUN_DIR/output"

# 此处模拟 Agent 已逐句读 task.md 与全文后写入结构化文件。
cp "$SKILL_DIR/examples/synthetic_minimal/agent/plan.json" "$RUN_DIR/work/plan.json"
cp "$SKILL_DIR/examples/synthetic_minimal/agent/review.json" "$RUN_DIR/work/review.json"

python3 "$SKILL_DIR/scripts/audit_gate.py" checkpoint \
  --work-dir "$RUN_DIR/work" --stage requirements_registered --status completed \
  --note "合成任务要求已登记"
python3 "$SKILL_DIR/scripts/audit_gate.py" checkpoint \
  --work-dir "$RUN_DIR/work" --stage evidence_reviewed --status completed \
  --note "合成全文已审查"
python3 "$SKILL_DIR/scripts/audit_gate.py" checkpoint \
  --work-dir "$RUN_DIR/work" --stage coverage_audited --status completed \
  --note "双向覆盖已通过"
python3 "$SKILL_DIR/scripts/audit_gate.py" render-report --work-dir "$RUN_DIR/work"
python3 "$SKILL_DIR/scripts/audit_gate.py" checkpoint \
  --work-dir "$RUN_DIR/work" --stage review_written --status completed \
  --note "报告已生成并覆盖所有ID"
python3 "$SKILL_DIR/scripts/audit_gate.py" resume --work-dir "$RUN_DIR/work"
python3 "$SKILL_DIR/scripts/audit_gate.py" finalize \
  --work-dir "$RUN_DIR/work" --output-dir "$RUN_DIR/output"
```

预期最终输出：7 条 requirements、6 条 findings、1 条 missing_material；`status=partial`，`severity_gate=major_revision`。`checkpoint.json` 最后应为 finalize completed；`checkpoints.jsonl` 同时保留 init、fallback、四个业务阶段和 finalize 的真实事件。

## 缺 review 失败测试

```bash
python3 "$SKILL_DIR/scripts/audit_gate.py" init \
  --input-dir "$SKILL_DIR/examples/synthetic_minimal/input" \
  --work-dir "$RUN_DIR/failure_work" --output-dir "$RUN_DIR/failure_output"
python3 "$SKILL_DIR/scripts/audit_gate.py" finalize \
  --work-dir "$RUN_DIR/failure_work" --output-dir "$RUN_DIR/failure_output"
# 预期：返回非零；fallback 保持不变；生成 finalize_errors.json 和 failed checkpoint。
```

自动测试还覆盖 list/dict contract、重复 ID、悬挂引用和无证据 checked_clean，见 `skill/tests/test_audit_gate.py`。
