# SYNTHETIC / 合成示例：多终点预期示意

本文件只说明 `synthetic_multivariate.csv` 与 `run_multivariate.py` 动态创建的玩具材料案例。**不是正式案例答案、真实实验结论或随 bundle 交付的预生成结果。** 所有统计、PNG、报告和 seal 都由 runner 在 bundle 外重新执行生成。

## 调用

```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/run_multivariate.py \
  --sandbox /tmp/ac-multivariate-example
```

sandbox 必须为新目录或空目录，且不能位于 Skill bundle 内。实际平台测试可使用 `/app/work/ac-multivariate-example`。

## 玩具输入与排除

27 行 SYNTHETIC 材料记录包含显式组列 `surface_treatment`（annealed、as_cast、quenched）和两个显式终点：

- `hardness_hv`：玩具硬度（HV）；
- `surface_roughness_um`：玩具表面粗糙度（µm）。

每个终点独立 complete-case：AN04 的硬度为 `not_recorded`，AC04 的粗糙度为空白，QU05 的组为空白。因此硬度排除 AN04、QU05，粗糙度排除 AC04、QU05。两个终点各分析 25 行、排除 2 行；顶层 endpoint-row 账目为 total=54、used=50、excluded=4。这里的 54/50 不是唯一试样数。

## 统计示意

以下为当前固定玩具输入的运行示意；完整精度、诊断和 pairwise 明细以 sandbox 中实际 `statistics.json` 为准。

### hardness_hv

各组顺序为 annealed、as_cast、quenched；n 分别为 8、9、8，均值分别为 154.925、175.2111111111111、211.1125 HV，SD 分别约为 2.267629347389658、3.2826987542433885、4.06357952689849。

auto 规则在本玩具数据上选择经典 one-way ANOVA：

- F=600.4051430664105，df1=2，df2=22；
- omnibus p=6.392924459417444e−20；
- η²=0.9820086564126184。

### surface_roughness_um

各组 n 分别为 9、8、8，均值分别为 0.8522222222222221、1.49875、0.7012499999999999 µm，SD 分别约为 0.037342260837346805、0.08166788142925505、0.03833592123769632。

Levene p=0.023978601298376714，因此 auto 规则选择 Welch ANOVA：

- Welch F=297.83604660541977，df1=2，df2=13.411706408800661；
- omnibus p=7.710933195470193e−12；
- descriptive η²=0.977027809322744。

两个终点各自有 3 个成对比较，并分别做终点内 Holm 校正。**omnibus p 没有跨终点校正，Holm p 也不是全局 adjusted p；聚合器没有生成全局 adjusted p。** 这些巨大玩具效应不代表真实材料性能，独立性仍未机器核验，不作因果解释。

## 正常与拒绝分支示意

正常 run 输出包含：

```json
{
  "status": "success",
  "case_id": "SYNTHETIC-MATERIALS-MULTI-001",
  "endpoints": ["hardness_hv", "surface_roughness_um"],
  "multiplicity_family": "endpoint_specific",
  "cross_endpoint_adjustment": "not_performed"
}
```

正常顶层 verify 退出 0，输出包含：

```json
{
  "status": "valid",
  "result_status": "success",
  "multiplicity_family": "endpoint_specific",
  "cross_endpoint_adjustment": "not_performed",
  "failures": []
}
```

runner 还直接调用两次主 `artifact_consistency.py verify`，分别复核：

- `output/endpoints/hardness-hv/`；
- `output/endpoints/surface-roughness-um/`。

随后向顶层 `report.md` 添加 `Tampered aggregate report: 999999`，顶层 verify 必须退出 1，并含：

```text
Hash or byte-size mismatch: report.md
```

同时还会出现聚合报告模板或 result artifact hash 不一致。恢复原始字节后 verify 再次通过。

另一个分支把 `analysis.multiplicity_family` 改为 `global`。由于未实现全局 family，run 必须退出 1，`result.json` 必须为 `status=partial`，错误说明只有 `endpoint_specific` 已实现；verify 同样退出 1。此分支不生成或声称全局 adjusted p。

runner 最终打印的示意摘要：

```json
{
  "self_test": "PASS",
  "synthetic": true,
  "endpoints": [
    {"endpoint": "hardness_hv", "test": "anova", "n_used": 25},
    {"endpoint": "surface_roughness_um", "test": "welch", "n_used": 25}
  ],
  "nested_contract_verified": true,
  "primary_endpoint_verifiers_passed": true,
  "tamper_rejected": true,
  "restored_verified": true,
  "global_family_honest_partial": true
}
```

## sandbox 证据

- `input/`：合成 CSV、动态 case/task，以及 global-family 失败分支 case；
- `work/`：顶层初次/篡改/恢复 verify JSON 和每个终点独立主 verifier JSON；
- `output/`：顶层聚合产物和两个完整终点目录；
- `global_output/`、`global_work/`：未支持全局 family 的 honest partial 与拒绝记录。

两幅 PNG 均显示源行散点、组均值 ±1 SD 和 SYNTHETIC 标题。PNG、缓存和测试日志只留 sandbox，不进入 bundle。
