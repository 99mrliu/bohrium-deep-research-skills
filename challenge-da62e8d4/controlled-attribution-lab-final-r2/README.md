# Controlled Attribution Lab

论文数值方法的预注册受控干预与独立数值核验 Skill。仅依赖 Python 3.10+ 标准库。

## 快速开始

```bash
bash examples/synthetic/run_example.sh /tmp/controlled-attribution-example
python3 tests/test_controlled_attribution.py
```

正式输入为 `/input/case.json`、`/input/task.md` 及真实论文/候选/数据。先建立 `/app/work/plan.json`，核对 `metric` 的定义、单位、数据切分、聚合与事前容差，然后：

```bash
python3 scripts/controlled_attribution.py --seal-plan /app/work/plan.json
python3 scripts/controlled_attribution.py --plan /app/work/plan.json --output-dir /app/output
```

## 输出

- `result.json`：真实 case 合同全部顶层字段、状态、来源、不确定性、变更记录。
- `intervention_report.json/.md`：目标容差、ULP 边界规则、效应、noise floor、配对单因素审计与机器可读限制核验。
- `preregistered_plan.json`、`plan.sha256`：完整封存计划。
- `runs/index.json` 与每次运行记录：argv、env、cwd、stdout/stderr、退出码、超时、输入前后哈希、runner 重算结果。

## 适用与限制

适用于两个候选数值方法的参数/实现/数据/环境/seed 单因素归因。不是通用候选发现器、独立数学 Oracle、PDF 图表自动读取器或唯一根因证明器。合成示例不是正式案例答案；平台固定三案例未提供时不得声称已运行。

详见 [SKILL.md](SKILL.md)、[计划契约](references/plan_schema.md)、[实验协议](references/protocol.md) 与 [提交说明](SUBMISSION.md)。
