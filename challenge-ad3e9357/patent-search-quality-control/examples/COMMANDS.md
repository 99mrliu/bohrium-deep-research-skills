# 合成示例复现命令

以下命令均在 `skill/` 目录执行，仅使用 Python 3 标准库。两个案例的全部数据均为**合成示例**，不是平台正式测试，也不是预制正式答案。

## 成功与空结果

```bash
python3 scripts/run_case.py \
  --case examples/synthetic_success/case.json \
  --task examples/synthetic_success/task.md \
  --record examples/synthetic_success/runtime_record.json \
  --work examples/synthetic_success/work \
  --output examples/synthetic_success/output
```

预期退出码 `0`，`output/result.json` 的 `status` 为 `ok`。其中 `Q002` 是真实执行语义下的合成零命中记录，用于验证“空结果不等于未检索”。

## 部分结果与字段缺失

```bash
python3 scripts/run_case.py \
  --case examples/synthetic_partial/case.json \
  --task examples/synthetic_partial/task.md \
  --record examples/synthetic_partial/runtime_record.json \
  --work examples/synthetic_partial/work \
  --output examples/synthetic_partial/output
```

预期退出码 `2`，`status` 为 `partial`。结果必须列出 `$.required_review`、`input:materials`，并保留限流、权限失败、开放遗漏及未解决冲突。退出码非零不妨碍读取已经保存的结果。

## 一次运行两项断言测试

```bash
python3 tests/test_synthetic.py
```

测试会真实执行以上两个命令，检查退出码、严格输出契约、覆盖矩阵、质量门、缺失字段说明、工作记录和至少五个增量检查点。测试自身的失败退出码为 `1`。

每次运行会覆盖对应合成示例的 `work/work_record.json`、`work/checkpoints/` 中同名检查点以及 `output/result.json`，以便交付文件确实来自端到端执行。
