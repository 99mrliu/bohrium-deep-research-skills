# 合成示例：现场调用说明

> **本目录全部为合成示例，仅用于演示和自测，不是组织方正式案例、白板或答案。**

## 示例设计

`make_synthetic.py` 用 Python 标准库现场生成 26 行、两个文本来源：主 CSV 与审计 TSV。人为包含：

- `response_mg` 的明确单位 mg，以及 `instrument_reading` 的未知单位；
- `NA` 和显式配置为缺失的 `-999`，以及数值列中的 `bad`；
- 一组完全重复行和一组“键相同但整行不同”的记录；
- 一个 IQR 异常值；
- 明确的 cohort 两组、response_mg 结局、sample_id 键和动态 output contract。

数据由生成器写入，不包含正式数据。主分析保留 26 行，缺失和异常均不零填或删除；TSV 仅做跨源审计。

## 一条命令完整复跑

```bash
cd /skills/weekly-skill
PYTHONDONTWRITEBYTECODE=1 bash examples/run_example.sh
```

在本提交工作区则运行：

```bash
PYTHONDONTWRITEBYTECODE=1 bash skill/examples/run_example.sh
```

可用 `PYTHON=/path/to/python3` 指定已有 Python，不安装依赖。脚本只重建 `examples/` 下固定的 generated_input、example_output、e2e_output、example_work 和临时 tamper_output，不触碰 `/input` 正式材料。

## 等价的分步命令

```bash
python3 examples/make_synthetic.py
python3 scripts/lineage_pipeline.py \
  --case examples/generated_input/case.json \
  --task examples/generated_input/task.md \
  --input-root examples/generated_input \
  --work examples/example_work \
  --output examples/example_output --seed 20261225
python3 scripts/lineage_check.py \
  --case examples/generated_input/case.json \
  --output examples/example_output
```

## 已生成的文本输出

`example_output/` 中保存的是上述脚本的真实本地运行产物，而非手写示意数字：

- `result.json`、`report.md`、`cleaned.csv`、`change_ledger.csv`；
- `source_manifest.json` 和原始 CSV/TSV 快照；
- 可查看的文本 `distribution.svg`；
- `audit_pass.txt`：正例独立检查；
- `tamper_test.txt`：把首个 response_mg 改成 999999 后的**预期失败**证据。

示例断言关注来源哈希、12 个动态合同字段、26 个 cleaned 行哈希及其原始快照行回溯、ledger 对应、描述统计、Welch t/df/p、均值差 CI 和 Hedges g。正例共 12 项通过；篡改测试必须退出 1。示例中的 p 值和效应量只描述这份人工数据，不能外推，也不能用于正式案例。

`test_regression.py` 另核对 alpha 对应区间、精确 J、Pearson/Fisher-z、OLS/HC3 和诊断非门控；`test_end_to_end.py` 现场生成相关、回归、三组、零方差、高缺失与无输入案例，逐例执行 pipeline 和独立 checker，比较两次运行去除时间戳/临时路径后的科学结果，并验证报告数字方向篡改被拒绝。`run_output.txt` 保存实际命令输出。
