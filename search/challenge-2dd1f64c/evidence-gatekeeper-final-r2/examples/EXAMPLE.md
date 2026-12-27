# 合成最小示例

**SYNTHETIC EXAMPLE ONLY。** `input/case.json` 中全部论文、DOI、摘要与判定均为接口演示而虚构，不是真实文献、平台固定案例、人工标注白板或效果证明。

## 文件

- `input/case.json`：5 条合成候选，覆盖直接证据、明确不匹配、间接机制证据、信息不足和错误干预；显式要求 top-k=2。
- `input/assessments.json`：按同一问题手工构造的语义判定输入，用于测试脚本，不是脚本自动生成的“真值”。
- `run/bootstrap/`：省略 assessments 的真实运行结果，所有候选 pending，状态 partial。
- `run/work/` 与 `run/output/`：提供 assessments 后真实生成的模板、最终 JSON 与判据账。

## 从本目录运行

```bash
python3 ../scripts/criterion_gate.py \
  --case input/case.json --work run/bootstrap/work --output run/bootstrap/output

python3 ../scripts/criterion_gate.py \
  --case input/case.json --assessments input/assessments.json \
  --work run/work --output run/output

python3 ../scripts/criterion_gate.py \
  --case input/case.json --work run/work --output run/output --validate
```

预期命令结果：保底为 5 records / partial；完整判定为 5 records / complete；最后显示 VALIDATION PASS。完整示例的标签为 G1 keep/direct、G3 keep/indirect、G4 pending、G2 与 G5 exclude。G4 的 unknown 不会被误作排除；G2 与 G5 的排除分别锚到人群/疾病类型和干预的明确文本。显式 top-k 为 G1/G3，每条带总体排名、判定依据和匹配 facet 的原文证据。该结果仅证明代码路径与契约得到执行，不证明在正式案例上的准确率或相对基础 Agent 的增益。
