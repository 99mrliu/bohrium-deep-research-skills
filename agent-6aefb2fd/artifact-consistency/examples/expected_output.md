# SYNTHETIC / 合成示例：预期示意输出

本文件只描述 `case.json`、`task.md`、`synthetic_battery.csv` 这组玩具输入的示意结果，不是正式案例答案，也不是随 bundle 交付的预生成运行产物。每次测试由 `run_synthetic.py` 通过 subprocess 重新计算。

## 调用

```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/run_synthetic.py --sandbox /tmp/ac-synthetic-run
```

sandbox 必须为新目录或空目录且不能位于 bundle 内。实际 `/app` 运行时可换成 `/app/work/ac-synthetic-run`。

## 统计示意

33 行玩具记录中，30 行进入分析；`not_recorded`、空白组和空白数值各排除 1 行。显式组顺序为 pulse、standard、trickle，各 n=10。均值分别为 514.4、478.6、440.6 分钟；SD 分别约为 8.56608、5.83476、32.7828。

本玩具数据的 Levene p 约为 1.32581e−08，因此 auto 规则选择 **Welch ANOVA**。示意主结果：Welch F=67.83423987413859，df1=2，df2=15.546875874287506，p=2.0903090672846803e−08，descriptive η²=0.7191301531876539。三组进行 Welch 成对 t 与 Holm 校正，并报告 Hedges g。所有完整精度以运行时生成的 `statistics.json` 为准，以上仅为示例显示。

这些数字不代表真实电池或传感器性能；独立性仍未机器核验，不作因果结论。

## 成功与篡改拒绝示意

正常 analyze 输出含：

```json
{"status": "success", "case_id": "SYNTHETIC-BATTERY-001", "omnibus_test": "welch"}
```

正常 verify 输出含：

```json
{
  "status": "valid",
  "result_status": "success",
  "failures": []
}
```

runner 随后向 `report.md` 添加 `Tampered after seal: 999999`，再次 verify，必须退出 1 且含：

```json
{
  "status": "invalid",
  "failures": ["Hash or byte-size mismatch: report.md"]
}
```

恢复原始字节后，最后一次 verify 必须再次为 valid。runner 还会以 `{"fields":[{"name":...}]}` 形式运行另一组契约，要求原契约逐字保留、各命名字段填入实际产物且 verify 通过。最终打印：

```json
{
  "self_test": "PASS",
  "synthetic": true,
  "omnibus_test": "welch",
  "tamper_rejected": true,
  "restored_verified": true,
  "nested_contract_verified": true
}
```

## sandbox 生成物

- `input/`：三份合成输入的副本；
- `work/`：Matplotlib 缓存与三次 verify 的 JSON 记录；
- `output/analysis_data.csv`、`excluded_rows.csv`；
- `output/statistics.json`、`group_summary.png`、`figure_manifest.json`；
- `output/report.md`、`quality.json`、`run_log.json`；
- `output/result.json`、`seal.json`。

PNG 显示所有玩具源行散点和各组均值 ±1 SD，并带 `SYNTHETIC EXAMPLE` 标题。bundle 本身始终只有 UTF-8 文本，不保存 PNG、正式输出或缓存。
