---
name: derivation-recompute-lab
description: Check paper-formula derivation graphs with explicit domain guards, exact rational algebra, and honestly labelled approximation or limit witnesses.
---

# Derivation Recompute Lab

## 目标与边界

从 `case.json` 指定的真实论文材料出发，把公式推导整理成**步骤图**，逐步核验精确代数变换、定义域/非零前提、代入，以及近似和极限的数值见证。本 Skill 关注“为什么这一步成立”，不是 SI 单位转换，也不建立数值残差账本。

每个表达式采用**零式约定**：`a-b` 表示 `a=b`。脚本只知道 Agent 交给它的推导，不含任何正式案例答案，也不会从期望结果反推公式。

## 何时触发

- 有 `/input/case.json`、`task.md`，且 artifacts 指向论文 MathML（如 `publisher-source.xml`、`source-formulas.xml`）。
- 需要检查展开、化简、代入、同乘非零因子、同加一项，或需要明确区分精确证明与近似/极限数值证据。
- 需要把缺失前提、除零、定义域违例、依赖断裂和错误 rewrite 明确裁决。

## 不应触发或不得扩展为

- 仅做量纲/SI 换算、单位审计或数值残差汇总。
- 无公式材料时凭常识补公式、补数据、填零，或声称完成复算。
- 把采样、浮点接近或有限极限序列称为恒等式、近似误差界或极限的严格证明。
- 让脚本内置论文答案，或把本地 SYNTHETIC 结果当成官方得分/平台增益。

## 输入与输出

正式路径：`/input/case.json`、`/input/task.md`；中间文件在 `/app/work`；最终文件在 `/app/output`。实际读取的论文材料只由 `case.json.artifacts` 指定。

- `bootstrap.py`：立即创建 work/output，先落 early `result.json`；再登记材料存在性和 MathML 检测，写 `work/bootstrap.json`。没有检测到公式时给 `insufficient_evidence`（枚举不支持则按契约退化到 `partial` 等允许值）。
- `check_derivation.py`：读取 Agent 编写的 derivation JSON，写 `derivation_check.json`、`derivation_report.md`，并无损保留/更新 `result.json` 的契约字段。
- `result.json` 始终含 `case_id`、`output_contract.required_fields` 全部字段，以及诚实的状态、sources、uncertainty、change records。未知数值默认为 `null`，不是零。

完整数据结构见 [derivation_schema.md](references/derivation_schema.md)，证明边界见 [method_boundaries.md](references/method_boundaries.md)。

## 调用步骤

### 1. 建立早期结果

```bash
python3 scripts/bootstrap.py \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

先读 early result 和材料清单。如果无 MathML，停止科学推导；保留缺证据状态，不编造 derivation。

### 2. Agent 根据真实材料编写推导

将文件写到 `/app/work/derivation.json`。必须包含：

- `variables`：定义、来源定位、`origin=explicit|inferred|missing`；单位/范围只在原文明示时填写。
- `assumptions`：来源、陈述、`kind=explicit|inferred|missing`。
- `steps`：稳定 ID、operation、零式 expression、前步 `depends_on`、逐步 source formula ID/page/section、guards。
- `samples`：有理数优先用字符串（如 `"1/2"`），只作中间值见证。

`multiply_nonzero` 和含非常量除数的零式需要与因子/除数直接匹配的显式 `!=` 前提，例如 `A1: "K+S != 0"`。采样非零不能替代全称非零证明。无法严格证明时标为 `blocked` 或 `numeric_witness`，不得伪装为 `exact_verified`。

### 3. 运行检查并读回报告

```bash
python3 scripts/check_derivation.py \
  --case /input/case.json --task /input/task.md \
  --derivation /app/work/derivation.json \
  --work /app/work --output /app/output
```

必须读回 `derivation_report.md` 和 `result.json`，确认 VIOLATED/BLOCKED、缺失前提、sources 和 uncertainty 均在最终答复中如实呈现。

## 状态律与异常

逐步结论只有四类：

- `exact_verified`：在保留前提下，稀疏多项式/有理式精确相等；`given` 仅表示源声明零式通过内部检查，不证明转录无误。
- `numeric_witness`：采样、近似容差或有限逼近序列支持该步，但不是严格证明。
- `blocked`：缺前提、缺数值、依赖未验证或操作不支持。
- `violated`：精确式不同、guard/定义域为假、除零，或声明容差失败。

整体仅在所有步骤均 `exact_verified` 时为 `complete`；存在 witness/blocked/violated 时为 `partial`；无公式材料为 `insufficient_evidence`。科学上的 `violated` 是有效检查结果，命令可退出 0；文件不可读、schema 错误、case_id 不匹配等工具/输入失败必须非零，并尽量保留 failed/partial result。

## 合成示例（SYNTHETIC）

```bash
bash examples/run_synthetic_example.sh
```

可用 `TMPDIR=/允许的临时目录 SYNTHETIC_KEEP=1` 保留产物。虚构零式 `v-V*S/(K+S)` 经同乘 `K+S`、展开和代入 `V=2,K=3,S=1,v=1/2` 精确核验；另有全精确 complete 分支、高 S 近似、右极限数值见证、一个故意错误 rewrite，以及无公式和 malformed-input 分支。详细预期见 [SYNTHETIC.md](examples/SYNTHETIC.md)。

## 实现限制

仅使用 Python 3.9+ 标准库。解析器支持标识符（含下划线）、十进制/科学计数数字、`+ - * / ^`、括号和非负整数字面幂；`exp/log/sqrt` 只作为不透明原子。它不证明函数恒等式、不等式逻辑蕴含、一般近似误差界或一般极限，也不自动把 MathML 转成推导。当前材料检测针对 MathML；其他格式需 Agent 另行可靠转录，不能据此猜测。
