# 合成示例，非正式案例结果

本目录只用于端到端验证，不是任何正式案例的答案。四条曲线共享 x=0…10；`curve_D` 在 x=4、5、6 人为增加 5 个 response_unit。paired.csv 含 5 个 split、2 个 estimator，五个差值均为正。

## 运行

把 `$SKILL_DIR` 设为 bundle 根目录，并把 `/path/to/writable/run` 换成调用者显式选择的可写目录：

```bash
SKILL_DIR=/path/to/skill
RUN=/path/to/writable/run
mkdir -p "$RUN/input" "$RUN/work" "$RUN/output"
cp "$SKILL_DIR"/example/{case.json,task.md,observations.csv,paired.csv,conclusions.json} "$RUN/input/"

python3 "$SKILL_DIR/scripts/signal_audit.py" init \
  --case "$RUN/input/case.json" --task "$RUN/input/task.md" \
  --work "$RUN/work" --output "$RUN/output/result.json"

python3 "$SKILL_DIR/scripts/signal_audit.py" analyze \
  --case "$RUN/input/case.json" --task "$RUN/input/task.md" \
  --work "$RUN/work" --output "$RUN/output/result.json" \
  --observations "$RUN/input/observations.csv" --paired "$RUN/input/paired.csv"

python3 "$SKILL_DIR/scripts/signal_audit.py" finalize \
  --case "$RUN/input/case.json" --task "$RUN/input/task.md" \
  --work "$RUN/work" --output "$RUN/output/result.json" \
  --conclusions "$RUN/input/conclusions.json"
```

## 应检查的结果

- init 后 status 为 partial；finalize 成功后才为 success，case_id 为 `synthetic-signal-audit-demo`，原 output_contract 的 format/notes 等字段仍在。
- 结果同时包含非空五段 `trends/anomalies/cause_candidates/recheck_steps/next_experiments` 以及 `experimental_plan/evidence_and_risks/confirmations`；这些内容仅描述合成示例。
- curve_D 留一结果在 x=4 的最大绝对偏离为 5；其余 A/B/C 在该点给 median=18、MAD=1，筛查界为 3，因此越界。x=5、6 也为 5 的人为偏移。
- 所有 peak_x 都是 10，留一 MAD=0；对应 scaled_deviation 必须是 null，不能出现 Infinity/NaN。
- estimator_a 减 estimator_b 的差值为 0.06、0.06、0.03、0.06、0.04，均值差为 0.05。32 个符号翻转中 2 个达到同样绝对极端，双侧精确 p=2/32=0.0625。
- QC 明确 saturation 未评估、replication 不可评估；脚本没有猜测饱和限或把四条曲线当成四个 replicate_id。
- `verification` 核验两条 claims：curve_D 在 x=4 的绝对偏离 5，以及配对 p=0.0625、均值差 0.05、5 个 split；全部为 verified。
- 结论文本只描述合成观测及检验分辨率，不断言设备故障或真实因果机制。

可把 conclusions.json 的 `contract_fields.summary` 删除后运行 finalize 做负例：结果应保持 partial，`validation_errors` 指出 summary 空缺，进程退出码非零。
