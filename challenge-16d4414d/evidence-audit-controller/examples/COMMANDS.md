# SYNTHETIC / 合成示例运行命令

> 所有输入、裁决和输出均为虚构计算材料/机器学习论文的合成示例，只验证工作流，非正式论文结果、非 benchmark 分数。

在 bundle 根目录执行，仅使用 Python 3 标准库。

## 正常端到端示例

```bash
WORK="$(mktemp -d)"
python3 scripts/init_audit.py \
  --input examples/synthetic-input \
  --work "$WORK" \
  --output examples/synthetic-output

python3 scripts/adjudicate.py \
  --work "$WORK" \
  --candidates examples/synthetic-agent/candidates.json \
  --coverage examples/synthetic-agent/coverage.json

python3 scripts/finalize.py \
  --work "$WORK" \
  --output examples/synthetic-output
```

预期三条命令退出码均为 `0`。第二条质量门通过；第三条输出 `status=partial`，因为引用全文不可得而保留一个科学 pending。输出要点：

- `examples/synthetic-output/result.json`：1 条正式 finding、1 条 rejected、1 条 pending；原 case_id 与默认契约字段完整。
- `examples/synthetic-output/review_report.md`：confirmed 的同族横跨 train/test 证据、无辜解释排除和 downgrade 替换文本；hypothesis 误报被驳回；引用候选等待全文。
- `examples/synthetic-output/audit_trail.json`：全部候选、反证、质量检查、16/16 逐段通读、六分面与跨章节覆盖。

这些计数是当前合成夹具的实测行为，不是脚本对正式论文的预制裁决。

## 失败回归：错误 quote + 缺 innocent_reading

在 bundle 根目录执行。工作/输出可放系统临时目录；以下使用 `/tmp`：

```bash
python3 scripts/init_audit.py \
  --input examples/synthetic-input \
  --work /tmp/evidence-audit-failure-work \
  --output /tmp/evidence-audit-failure-output

set +e
python3 scripts/adjudicate.py \
  --work /tmp/evidence-audit-failure-work \
  --candidates examples/synthetic-failure-agent/candidates.json \
  --coverage examples/synthetic-failure-agent/coverage.json
code=$?
set -e
test "$code" -eq 2

python3 scripts/finalize.py \
  --work /tmp/evidence-audit-failure-work \
  --output /tmp/evidence-audit-failure-output
```

预期 init=0、adjudicate=2、finalize=0。`gate_summary.json` 至少含 `claim_quote_mismatch` 和 `missing_innocent_reading`；坏候选被自动 pending，最终 `findings=[]`、`status=partial`、`quality_gate.gate_passed=false`。finalize 的 0 表示成功写出诚实 partial，不表示候选通过。
