# 合成示例，非官方答案

此目录全部是合成输入和合成输出，不是正式案例、白皮书、白板或官方答案，也不对应真实论文。

## 真实执行命令

从本 Skill 根目录运行：

```bash
python3 scripts/render.py \
  --case examples/input/case.json \
  --task examples/input/task.md \
  --material-dir examples/input \
  --work-dir examples \
  --output-dir examples/output
```

输入同时覆盖：嵌套 `records` / `rows`、CSV、制表符 TXT、字段别名、摄氏度到 K 的仿射转换、百分比到 fraction、区间、缺值、未知单位、未知字段、精确重复候选和 same-core-different-context。

## 实测关键断言

- 共 8 个输入行，8 个输出行，7 个必需 gates 全部 `pass`，退出码 0。
- R000001：`25 °C -> 298.15 K`；R000002 用 `298.15 K` 表达相同标准化 core/context，因此指向 R000001 的精确重复候选，但两行都保留。
- R000003 同为 `298.15 K`，但条件为 `10 bar`；R000001–R000003 均标 `SAME_CORE_DIFFERENT_CONTEXT`，没有跨条件合并。
- R000004：`20–30 °C -> [293.15, 303.15] K`；`value=null`，没有中点。
- R000005：`N/A` 保持 null；R000006：`12 furlong` 保留原值、标准数值 null、未知单位 unresolved。
- R000007：`5 % -> 0.05 fraction`，`mystery_column` 留在 `unmapped_fields` 并复核；R000008：`120 % -> 1.2 fraction` 且 `OUT_OF_RANGE`。
- 实测 34 条 change records、8 条 unresolved review items。这里的 success 指事务和所有机器门通过，不表示上述科学未决项已解决。

`output/result.json` 含声明的全部 output_contract 字段及来源、状态、不确定性、变更和 artifact hashes。输出内绝对路径反映本次本机执行位置；在其他目录重跑时路径会随实际输入位置改变。
