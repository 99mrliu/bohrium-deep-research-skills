# 合成示例，非官方答案

此目录全部是合成输入和合成输出，不是正式案例、白皮书、白板或官方答案，也不对应真实论文。

## 真实执行命令

从本 Skill 根目录运行：

```bash
python3 scripts/render.py \
  --case examples/input/case.json \
  --task examples/input/task.md \
  --material-dir examples/input \
  --work-dir examples/work-v1 \
  --output-dir examples/output
```

输入同时覆盖：嵌套 `records` / `rows`、CSV、制表符 TXT、字段别名、摄氏度到 K 的仿射转换、百分比到 fraction、区间、缺值、未知单位、未知字段、精确重复候选和 same-core-different-context。

## 实测关键断言

- 共 8 个输入行，8 个输出行，9 个必需 gates 全部 `pass`，退出码 0。
- R000001：`25 °C -> 298.15 K`；R000002 用 `298.15 K` 表达相同标准化 core/context，因此指向 R000001 的精确重复候选，但两行都保留。
- R000003 同为 `298.15 K`，但条件为 `10 bar`；R000001–R000003 均标 `SAME_CORE_DIFFERENT_CONTEXT`，没有跨条件合并。
- R000004：`20–30 °C -> [293.15, 303.15] K`；`value=null`，没有中点。
- R000005：`N/A` 保持 null；R000006：`12 furlong` 保留原值、标准数值 null、未知单位 unresolved。
- R000007：`5 % -> 0.05 fraction`，`mystery_column` 留在 `unmapped_fields` 并复核；R000008：`120 % -> 1.2 fraction` 且 `OUT_OF_RANGE`。
- 实测 34 条 change records、8 条 unresolved review items。这里的 success 指事务和所有机器门通过，不表示上述科学未决项已解决。

`output/result.json` 含声明的全部 output_contract 字段及来源、状态、不确定性、变更和 artifact hashes。输出内绝对路径反映本次本机执行位置；在其他目录重跑时路径会随实际输入位置改变。

## R2 扩展合成夹具

`input/r2/` 与 `output-r2/` 同样是**合成数据，非官方答案**。执行：

```bash
python3 scripts/render.py \
  --case examples/input/r2/case.json \
  --task examples/input/r2/task.md \
  --material-dir examples/input/r2 \
  --work-dir examples/work-r2 \
  --output-dir examples/output-r2
```

实测退出 0：12/12 行保留，9/9 gates 通过，32 条 change records，7 条 unresolved review items。`2 μg/L -> 0.002 mg/L`、`250 mg -> 0.00025 kg`、`-20–-10 °C -> [253.15,263.15] K` 与 `1.5 kJ mol⁻¹ -> 1.5 kJ/mol` 均逐端点复算。`PASSED` 归一为 `accepted`，`yes/no` 转为 JSON boolean；`maybe/perhaps` 不编造。跨单位等价记录只标精确重复候选，`120%` 保留为 1.2 并标越界，`≈25°C` 保留 qualifier。`row_count`/`change_count` 以 integer 契约通过，`source_coverage` 以 object 契约通过。

## R4 扩展合成夹具

`r4-input/` 与 `output-r4/` 是独立的**合成数据，非官方答案**，不会进入前两组示例的递归材料目录。执行：

```bash
python3 scripts/render.py \
  --case examples/r4-input/case.json \
  --task examples/r4-input/task.md \
  --material-dir examples/r4-input \
  --work-dir examples/work-r4 \
  --output-dir examples/output-r4
```

实测退出 0：8/8 行保留，9/9 gates 通过，24 条 change records，1 条重复候选 review。`measurements` 嵌套记录和 `columns + rows` 列表行均进入结果，后者的 `raw_input` 保持 `["B","time","2 min"]`。`Value_kJ=0.05` 使用表头默认单位得到 50 J；`1 eV` 得到精确十进制文本 `0.0000000000000000001602176634 J`。同一 `source_id + experiment_id` 的两条 CSV 记录跨文件标为重复候选，原始行仍全部保留。`cleaned_csv`、`audit_report`、`anomalies`、`partial`、`unresolved_contract_fields` 与 `input_fingerprint` 均按实际输出和状态填写。
