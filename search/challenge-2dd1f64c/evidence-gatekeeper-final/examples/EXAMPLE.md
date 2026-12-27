# 合成最小示例

**SYNTHETIC EXAMPLE ONLY。** `input/case.json` 中全部论文、DOI、摘要与判定均为接口演示而虚构，不是真实文献、平台固定案例、人工标注白板或效果证明。

## 文件

- `input/case.json`：8 条合成候选，覆盖直接证据、明确不匹配、间接机制证据、信息不足、错误干预、精确 DOI+标题重复导出、同分直接证据和标题/摘要冲突。
- `input/assessments.json`：按同一问题手工构造的语义判定输入，用于测试脚本，不是脚本自动生成的“真值”。
- `run/bootstrap/`：省略 assessments 的真实运行结果，所有候选 pending，状态 partial。
- `run/work/` 与 `run/output/`：提供 assessments 后真实生成的模板、最终 JSON、判据账和可读审计报告。

## 从本目录运行

```bash
python3 ../scripts/criterion_gate.py \
  --case input/case.json --work run/bootstrap/work --output run/bootstrap/output

python3 ../scripts/criterion_gate.py \
  --case input/case.json --assessments input/assessments.json \
  --work run/work --output run/output

python3 ../scripts/criterion_gate.py \
  --case input/case.json --work run/work --output run/output --validate
python3 ../scripts/selftest.py
```

预期：保底为 8 records / partial；提供判定后为 8 records / partial（因为 G8 的源字段冲突未决）；最后显示 VALIDATION PASS，14 项测试全部通过。完整示例的 top-k 为 G1、G7；G6 是 G1 的重复版本导出，保留可见但不占名额；G3 为 indirect keep；G4 信息不足 pending；G8 未决冲突 pending；G2 与 G5 因明确人群/干预不匹配 exclude。G1 与 G7 的同分由公开 tie-break 处理。

该结果只证明代码路径、输出契约、回链、冲突与确定性规则得到执行，不证明正式案例准确率或相对基础 Agent 的增益。
