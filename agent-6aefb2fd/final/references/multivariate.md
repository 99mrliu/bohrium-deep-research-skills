# 多终点聚合运行契约

`scripts/multivariate_workflow.py` 是 `artifact_consistency.py` 的多终点编排层，不替代单终点统计实现。它针对**一个显式分组列和至少两个显式数值终点**，逐终点以 subprocess 执行主脚本的 `analyze`、`seal`、`verify`，再聚合真实产物。主脚本仍只负责终点内 omnibus、效应量和 pairwise Holm。

## 适用边界

- 只支持显式 `design.structure="between_subjects"`；`design.independence` 只能为 `unverified` 或 `declared_by_user`，二者都不表示机器验证了独立性。
- 不猜分组列、终点列、组顺序、实验单位、配对关系或因果关系。不自动识别重复测量、聚类、层级或协变量，也不将不同量纲合成评分。
- 每个终点分别执行 complete-case 规则。顶层行数是 endpoint-row 账目之和，不是唯一试样数，也不是 pooled independent sample。
- **唯一实现的 family 是 `endpoint_specific`：Holm 只覆盖同一终点内的成对比较。未做跨终点校正，没有全局 adjusted p。**
- 缺省 `analysis.multiplicity_family` 为 `endpoint_specific`。若显式设为 `global`、`all_endpoints` 或其他未实现值，`run` 保留 `status=partial`、写明限制并非零退出；`verify` 同样非零。不会伪造全局校正结果。任务有全局 family 要求时，必须在配置中明确表达；脚本不对自然语言任务做 family 猜测。

## 输入配置

默认输入/工作/输出为 `/input/case.json`、`/input/task.md`、`/app/work`、`/app/output`。数据相对路径以原始 case 所在目录解析。最小配置：

```json
{
  "case_id": "actual-multi-id",
  "analysis": {
    "data": "actual.csv",
    "group_column": "actual_group",
    "value_columns": ["actual_endpoint_a", "actual_endpoint_b"],
    "design": {"structure": "between_subjects", "independence": "unverified"},
    "multiplicity_family": "endpoint_specific",
    "test": "auto",
    "alpha": 0.05,
    "group_order": ["group_a", "group_b"]
  },
  "figure_by_endpoint": {
    "actual_endpoint_a": {"title": "Endpoint A", "y_label": "A unit"},
    "actual_endpoint_b": {"title": "Endpoint B", "y_label": "B unit"}
  },
  "output_contract": {
    "fields": [
      {"name": "cleaned_data", "path": "analysis_data.csv"},
      {"name": "statistics", "path": "statistics.json"},
      {"name": "figures", "type": "array"},
      {"name": "figure_manifest", "path": "figure_manifest.json"},
      {"name": "report", "path": "report.md"},
      {"name": "quality_evidence", "type": "array"},
      {"name": "exceptions", "path": "excluded_rows.csv"},
      {"name": "run_log", "path": "run_log.json"},
      {"name": "result", "path": "result.json"},
      {"name": "seal", "path": "seal.json"}
    ]
  }
}
```

共享 `test`、`alpha`、`group_order` 和 `design` 默认应用于全部终点。`analysis.endpoint_options` 可按终点覆盖 `test`、`alpha`、`group_order`，例如：

```json
{
  "endpoint_options": {
    "actual_endpoint_a": {"test": "welch"},
    "actual_endpoint_b": {"test": "kruskal"}
  }
}
```

`figure` 是共享图配置，`figure_by_endpoint` 是逐终点覆盖。聚合器会加入分行终点标题，避免不同单位共用一条 y 轴标签。主脚本的 auto 规则及诊断阈值不因聚合而改变。

共享导入与清洗字段 `table`、`header`、`column_names`、`delimiter`、`encoding`、`duplicate_policy`、`outliers` 会原样传给每个终点。无表头或 SQLite 输入必须在原始 `analysis` 中显式配置。

## 调用

在已安装 Skill 中：

```bash
python3 /skills/weekly-skill/scripts/multivariate_workflow.py run \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output

python3 /skills/weekly-skill/scripts/multivariate_workflow.py verify \
  --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

`--script` 可显式指定主 `artifact_consistency.py`；默认是聚合脚本同目录下的该文件。`run` 与 `verify` 应使用同一个主脚本。所有 subprocess 都设置 `MPLBACKEND=Agg`、`PYTHONDONTWRITEBYTECODE=1`，Matplotlib 配置目录位于 work。

`run` 要求 output 为新目录或空目录，拒绝混入旧聚合产物。它先写 honest partial，再逐终点运行；任一端点失败会继续保留其他终点已产生的真实证据，但最终保持 partial、非零退出。`run` 成功只表示生成和封验步骤完成，交付前仍须单独执行顶层 `verify` 并要求退出 0。

`verify` 不修改 output，只在 work 使用渲染缓存。它重新调用每个终点的主 verifier，并要求主 verifier 为 valid 且终点 result 为 success；顶层 result 为 partial/failed 时，即使部分 hash 可读也返回非零。

## 最终产物

所有交付链接均相对于 output，拒绝绝对产物路径、`..` 穿越、路径碰撞、符号链接和顶层占用保留的 `endpoints/` 树。原始 case/task/data/脚本的 sources 为 provenance，可使用运行时绝对定位并记录 SHA-256；它们不是交付链接。

```text
output/
├── analysis_data.csv          # long: endpoint,source_row,group,value
├── excluded_rows.csv          # endpoint,source_row,group_raw,value_raw,reason
├── statistics.json
├── figure_manifest.json
├── report.md
├── quality.json
├── run_log.json
├── result.json
├── seal.json
└── endpoints/
    ├── <deterministic-slug-a>/
    │   ├── case.json          # 可独立复核的单终点 case，原契约只保留在顶层
    │   ├── task.md
    │   ├── analysis_data.csv
    │   ├── excluded_rows.csv
    │   ├── statistics.json
    │   ├── group_summary.png
    │   ├── figure_manifest.json
    │   ├── report.md
    │   ├── quality.json
    │   ├── run_log.json
    │   ├── result.json
    │   └── seal.json
    └── <deterministic-slug-b>/ ...
```

slug 由显式终点名 NFKC/casefold 后转为小写 ASCII 连字符形式；空 slug 或碰撞用终点名 SHA-256 前缀消除。相同终点顺序得到相同路径，不依赖目录枚举顺序。

### statistics.json

- `analysis`：原数据 hash、显式 group/value 列、设计和 `independence_machine_verified=false`。
- `multiplicity`：`family=endpoint_specific`、`cross_endpoint_adjustment=not_performed`、`global_adjusted_p_available=false` 和醒目 warning。
- `aggregate`：终点数及 total/used/excluded 的跨终点账面求和与口径说明；没有 pooled p 或跨终点效应量。
- `endpoints`：按 `value_columns` 顺序保存每项 slug、状态、独立产物路径/hash/bytes，以及**完整单终点 statistics 对象**（描述统计、诊断、omnibus、效应量、pairwise 等）。

### 图、报告与质量证据

- `figure_manifest.json` 的 `figures` 逐项链接真实 PNG，记录实际 SHA-256/bytes 及对应单终点 manifest/hash。PNG 是运行时产物，不放入纯文本 Skill bundle。
- `report.md` 的 `data-mv-key`/`data-mv-value` 数字从顶层 statistics 对象生成，并带 statistics SHA-256。正文明确 omnibus p 未跨终点调整，Holm p 只属本终点。
- `quality.json` 保存原 case/task/data、聚合脚本和主脚本 hash、行数账目、实际 Python/Agg、限制与检查。
- `run_log.json` 保存每次 subprocess 的 stage、argv、returncode、stdout、stderr 和逐终点状态。
- `result.json` 原样保留 `case_id` 与完整 `output_contract`（包括 `fields` 列表及额外属性），并镜像每个非保留契约字段的实际值；`sources`、`uncertainty`、`change_records`、`limitations`、`errors` 均保留。
- `seal.json` 覆盖 output 中除自身外的所有实际文件，包括 endpoint case/task、endpoint result/seal 和顶层 result。聚合 seal 不替代各终点自己的 seal。

典型字段映射：

| 契约字段 | 顶层实际值 |
|---|---|
| `cleaned_data` / `analysis_data` | 聚合 long CSV 相对路径 |
| `statistics` | 聚合 statistics JSON 相对路径 |
| `figures` | 所有真实终点 PNG 相对路径数组 |
| `figure_manifest` / `plot_manifest` | 聚合图 manifest 相对路径 |
| `report` | 聚合报告相对路径 |
| `quality_evidence` | 顶层 quality、figure_manifest、run_log 路径数组；终点证据另由 endpoints 汇总链接 |
| `exceptions` / `exclusions` | 含 endpoint 的排除账簿相对路径 |
| `run_log`、`result`、`seal` | 对应真实聚合文件相对路径 |

契约中标准字段的 path 可更换为 output 内其他相对路径。`figures` 是多图数组，不能声明成单一 PNG；如需声明 JSON 路径，它映射 figure_manifest。无法填充或生成任何原始契约字段/路径都会使运行 partial，而不会删改契约。

## 顶层 verify 的拒绝范围

1. 逐终点重跑主 verify，核对终点 success、case/task/data、报告、图源聚合及终点 seal。
2. 核对顶层 case_id、原始 output_contract 的深层完全相等，以及每个顶层契约字段的重新计算实际值。
3. 从当前终点文件重建完整 endpoints 数组和跨终点行数汇总，与顶层 statistics 比较；重算 long CSV 和排除 CSV 的每一行。
4. 重算各 PNG 与 manifest 的实际 hash，核对报告 statistics hash、全部关键指标的机器值及完整机器模板。
5. 核对 result summary/sources、quality 原输入 hash、run_log subprocess 状态，以及两个 `false`：未机器验证独立性、未做跨终点校正。
6. 重算顶层 seal/result 全部 path、SHA-256、bytes 和精确文件覆盖；缺失、额外、符号链接或篡改均拒绝。

hash 一致只说明封验后字节未变，不证明科研设计、独立性、外部真实性或因果性。

## SYNTHETIC 最小示例

`examples/synthetic_multivariate.csv` 是玩具材料硬度与表面粗糙度双终点数据，与现有电池示例及正式案例无关。`examples/run_multivariate.py` 会真实执行：

- 双终点 run + 顶层 verify；
- 两个终点各自的主 verifier 独立复核；
- 篡改聚合 `report.md` 后要求顶层 verify 退出 1，并出现 `Hash or byte-size mismatch: report.md`；
- 恢复原报告后再次 verify 通过；
- 将 family 改为 `global` 后要求 run 和 verify 均非零、result 保持 partial。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/run_multivariate.py --sandbox /tmp/ac-multivariate-example
```

sandbox 必须为新/空目录且不能位于 bundle 内。示意数值见 `examples/expected_multivariate.md`；它们不是正式案例答案，实际输出每次由主脚本重新计算。
