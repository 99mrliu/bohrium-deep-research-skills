# 可运行合成示例

**合成示例，不是正式案例或成绩。**

本目录只验证多阶段控制器行为，不提供任何正式案例答案。CSV 含一个重复 sample_id 和一个缺失 value；清洗规则为保留首条、同组中位数填补，统计仅为描述统计。

## 文件

- `case.json`、`task.md`、`measurements.csv`：合成输入 fixture。
- `plan.json`：import → clean → analyze → report 四阶段依赖与契约。
- `stages/`：四个可独立执行的标准库 Python 阶段脚本。
- `run_synthetic.py`：复制 fixture 后执行真实集成断言；源 fixture 不修改。

## 运行

需要 Python 3.9+，无第三方包。将 `--output` 换成一个不存在或为空的可写目录：

```bash
python3 examples/run_synthetic.py --output /tmp/checkpoint-replay-synthetic
```

驱动拒绝非空目录，不会为用户测试清空旧文件。正常运行自身退出码为 0；它内部主动检查控制器的非零失败退出码。

## 实际测试序列

1. 在 work 写一次性 analyze 故障标记。第一次控制器退出码必须为 2：import/clean 成功，analyze 退出 42，report 被阻断，result 为 partial。
2. 不重置 work/output，第二次 resume 退出码为 0：import/clean 为 skipped，analyze/report 完成。
3. 第三次退出码为 0：四阶段全部 skipped。
4. 只修改**复制后的** CSV，新增一条合成记录。第四次 import 因指纹变化执行，clean/analyze/report 因依赖重跑传播全部执行。
5. 篡改复制后的 cleaned.csv。第五次 clean 因输出哈希变化执行并恢复，下游执行，无关 import 跳过。
6. `verify` 对最终 result 和产物只读核验通过。
7. 在另一个副本把 `quality_flag` 契约值改成空字符串。所有阶段虽成功，封口仍退出 2，result 为 partial，异常含 `EMPTY_CONTRACT_VALUE`。

## 输出

主输出位于 `DIR/output/`：

- `report.md`：从统计 JSON 和清洗规则回填的合成报告。
- `cleaned.csv`：清洗表，每行显式含 `synthetic=true`。
- `statistics.json`：描述统计与 synthetic 标记。
- `run_ledger.json`：五次 run 和 verify 前后的历史（verify 本身只读，不新增 run）。
- `result.json`：最终 success 结果，原始 case_id 与全部契约字段。
- `first_partial_result.json`：第一次故障时的 partial 快照。

另有：

- `DIR/work/failures/analyze/attempt_0001/`：退出码 42、stdout/stderr 和失败元数据。
- `DIR/work/checkpoint_state.json`：最新 checkpoint。
- `DIR/invalid_empty_contract/output/result.json`：契约拒绝证据。
- `DIR/demo_summary.json`：全部断言、实际退出码和输出定位，明确 `synthetic=true`。

若断言失败，驱动自身退出 1，保留整个 DIR 并写 `status=failed` 的 demo_summary，便于排查。
