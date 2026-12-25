# Checkpoint Replay Controller 提交说明

## 好任务

多阶段科研分析失败后，真正昂贵的往往不是某一个脚本的退出，而是无法判断哪些产物仍然有效：旧清洗表可能被新统计引用，输入变更后报告仍保留上一轮数字，恢复时只能全部重跑。本作品解决阶段状态、输入代码指纹、声明输出和最终契约之间缺乏一致约束的问题。其重心是执行过程质量控制，不替代数据来源审查、统计方法论证或领域判断。

## 好作品

`scripts/checkpoint_runner.py` 仅依赖 Python 标准库。Agent 按实际 `/input/case.json`、`/input/task.md` 和数据字典编写导入、清洗、统计、绘图、报告阶段及 `plan.json`，再运行：

```bash
python3 /skills/weekly-skill/scripts/checkpoint_runner.py \
  --case /input/case.json --plan /app/work/plan.json \
  --work /app/work --output /app/output --budget-seconds 900
```

每阶段以 `argv` 数组执行，禁止 shell 拼接。只有成功 checkpoint、阶段定义与全部输入 SHA256、依赖状态和声明输出哈希均有效时才跳过；失败保存 stdout、stderr、退出码、耗时与指纹，依赖失败会阻断下游。输入变化使受影响阶段及下游失效，输出篡改触发重跑。首次运行即写诚实 `partial`，最终只有全部阶段与契约通过复审才写 `success`。

`result.json` 保留原样 `case_id` 和全部 `output_contract` 字段，并含 `status`、`sources`、`uncertainty`、`change_records`、`exceptions`。支持直接字段映射、`output_contract.fields`、字段数组及 JSON-Schema 风格声明。`references/` 给出计划结构、失效恢复语义和适用边界；`examples/` 是明确标注的合成示例。

## 好效果

本地合成集成测试由主会话真实执行，20/20 断言通过，覆盖一次性分析失败、断点恢复、全部有效跳过、输入变更传播、输出篡改恢复、只读核验和空契约拒绝成功；另行测试了超时、缺声明输出与路径逃逸。测试报告、清洗表、统计、ledger、partial/success result 和失败现场均真实生成，源 fixture 运行前后哈希不变。

这些结果只证明合成条件下的执行语义，不是组织方正式案例成绩。本地未运行基础 Agent 对照，不宣称质量或效率增益数值；正式比较应使用相同案例、工具权限和重复次数，记录契约通过率、错误跳过次数、恢复所需重跑阶段数及端到端耗时。
