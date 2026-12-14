# 合成最小示例

**SYNTHETIC EXAMPLE ONLY。** 所有文献、DOI、版本关系、维度评级与数值均为代码演示而虚构，不是平台案例、真实标注、人类评审或对照实验。

## 示例覆盖

`input/case.json` 含 6 条合成记录：两项直接研究、同一研究的期刊/预印本版本、一项间接方法研究、一条信息不足记录和一项错误传感技术。`input/ratings.json` 指定 k=1、公开权重和 R1/R2 版本家族。

`run/bootstrap/` 是无评级的真实保底输出；`run/work/` 与 `run/output/` 是完整评级的真实运行产物。

## 从本目录运行

```bash
python3 ../scripts/priority_audit.py \
  --case input/case.json --work run/bootstrap/work --output run/bootstrap/output

python3 ../scripts/priority_audit.py \
  --case input/case.json --ratings input/ratings.json \
  --work run/work --output run/output

python3 ../scripts/priority_audit.py \
  --case input/case.json --work run/work --output run/output --validate
```

本次真实执行得到：保底 6 records / k=0 / partial；完整结果 6 records / k=1 / complete；AUDIT PASS。R1 为 baseline top-1，R2 标为 duplicate_version 且不重复占位；删除 question 维的单一情景使 R6 取代 R1，其余四个情景不变，因此五情景 top-k 稳定性为 0.800。R1、R6 进入复核队列。

这些数值只用于复现代码的预期行为，不能外推为正式案例表现。平台的基础 Agent / Skill Agent 对照由组织方运行，本示例不代替该对照。
