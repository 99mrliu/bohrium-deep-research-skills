# Cleaning Accountability 提交说明

作品公开地址：https://github.com/99mrliu/bohrium-deep-research-skills/tree/main/agent-6aefb2fd/cleaning-accountability

## 好任务

科研数据清洗经常只留下清洗后的表格，无法回答某条原始记录为何被保留、修改或排除，也无法区分规则本身的科学问题与执行过程的记账错误。本作品针对这一可复核性缺口，将任务和数据字典授权的清洗规则转化为逐行状态机，保留每个输入行的命运、每次单元格修改的类型化 old/new 值、逐规则行数变化及反向恢复证据。

该方向聚焦清洗过程问责，不做多源真实性评分或主源裁决，也不以数据集名称推断清洗规则。默认只标记完整行重复和缺失，不自动填补、删除、截断或规范化；任何变更或删除规则都必须记录任务/数据字典定位和理由。

## 好作品

`SKILL.md` 给出正式运行顺序，`scripts/cleaning_accountability.py` 实现 CSV、TSV 和只读 SQLite 单表处理。核心运行契约如下：

- 读取 `/input/case.json`、`/input/task.md` 和实际数据材料；中间快照与配置写入 `/app/work`，最终交付写入 `/app/output`。
- 在读取配置和数据前写入 `status=partial` 的 `result.json`；最终保留原始 `case_id`、完整 `output_contract`、`sources`、`uncertainty`、`change_records` 和错误信息。
- 支持扁平字段字典、字段名数组及 `{"fields":[{"name":"..."}]}` 契约。每个命名字段在结果顶层填入真实值；无法完成的字段保持 `null`，列入 `unpopulated_contract_fields` 并保持 `partial`。
- 配置数组顺序就是规则优先级。每个规则输出 `rows_in`、`rows_out`、`affected`、`dropped` 和 `cells_changed`；被排除行不再进入后续规则。
- 主要产物包括 `cleaned.csv`、`audit/row_fate.csv`、`audit/cell_changes.csv`、`audit/rule_summary.csv`、`audit/row_states.jsonl`、`audit/audit.json`、`statistics.json`、`cleaning_impact.svg`、`report.md` 和 `result.json`。
- `verify` 重算核心产物 SHA-256 并反向回放全部变更；`restore` 输出逻辑恢复表。SQLite 恢复限类型化逻辑行，不声称重建数据库字节、schema、索引或 rowid。
- 清洗器只生成清洗统计和行数图。原任务另有统计、SQL 或科研图要求时，按 `references/analysis_completion.md` 编写并执行实际分析代码，再通过 `--result-fields` 回填任务专属产物，不提前把清洗成功当作全案成功。

核心引擎仅依赖 Python 3.10+ 标准库，无网络或个人路径依赖。它适用于普通规模的单表科研数据；完整逐行轨迹会占用与输入相近量级的内存。BLOB、非有限 SQLite 浮点数、空表、重复列名、行宽不一致、未知列、多表未指定及缺少决策依据的变更均明确拒绝。

最小示例位于 `examples/`，全部标注为 **SYNTHETIC / 合成示例**，不包含正式案例答案。运行：

```bash
python3 scripts/run_example.py --test-root /tmp/cleaning-accountability-test
```

## 好效果

本地最终回归由主代理从空测试目录实际执行，结果如下：

- 12 行玩具输入经显式规范化、去重、缺失删除和边界截断后保留 8 行、排除 4 行，满足 `12 = 8 + 4`；逐规则计数链全部通过。
- 生成 12 条逐行 fate 和 3 条类型化单元格 old/new 记录；恢复 CSV 与原始合成输入逐字节一致。
- `run`、`verify`、`restore` 均返回 0；缺少规则依据的配置返回 65 并产生诚实失败结果；篡改 `cleaned.csv` 后 `verify` 返回 65。
- 扁平契约与嵌套 `output_contract.fields` 两种表示均通过，原始契约保留且全部示例字段具有实际值。
- 行数 SVG 已渲染并目检，规则名称与 12/12/10/8/8/8 的计数清晰一致。

上述结果只证明合成示例上的执行、记账、恢复和拒绝行为。本次未运行平台基础 Agent 对照，也未取得正式案例评分，因此不声称已证实的质量增益、效率增益或基准分数。
