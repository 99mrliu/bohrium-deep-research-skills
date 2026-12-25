# 运行合同、依赖与异常处理

## 输入和目录

平台输入为 `/input/case.json` 与 `/input/task.md`。运行工作目录 `/app/work`，最终实际结果 `/app/output`。本地等价调用可替换这些路径，但必须显式传参。

数据位置按 `case.json.data_files`（字符串、对象或映射）读取，并在 `--input-root`（默认 case 所在目录）递归发现 `.csv/.tsv/.txt/.sqlite/.sqlite3/.db`。同一路径去重，排除常规 output/outputs/work 目录；不使用作者个人路径。默认资源上限 250,000 行/表、5,000,000 单元格/表，防止预算失控。

## 命令

在 Skill 安装于 `/skills/weekly-skill` 时：

```bash
export PYTHONDONTWRITEBYTECODE=1
python3 /skills/weekly-skill/scripts/lineage_pipeline.py \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work /app/work --output /app/output --seed 20261225
python3 /skills/weekly-skill/scripts/lineage_check.py \
  --case /input/case.json --output /app/output
```

checker 成功退出 0，审计失败退出 1，调用/内部错误退出 2。pipeline 成功完成或诚实 partial 通常退出 0；主流程无法完成退出 2，同时尽量保留早期 `result.json`、manifest 和 report。不要把退出 0 等同于科学结论显著。

## 依赖与可复现性

- Python 3.10+；平台现有 numpy、pandas、scipy、matplotlib。
- 不联网、不安装依赖、不需要 API key，不调用外部服务。
- SVG 使用 Matplotlib Agg。工作目录可保存字体缓存；Skill bundle 不含缓存或二进制。
- `source_manifest.json` 记录本次 Python、平台及 numpy/pandas/scipy 实际版本，另记录 pipeline 版本、UTC 起止时间、case/task SHA-256 和随机种子。不要把文档中的本地验证版本当作其他机器的预装保证。

## 输出与动态合同

至少生成：

- `result.json`；`report.md`；`cleaned.csv`；`change_ledger.csv`；`source_manifest.json`；`distribution.svg`；
- `source_snapshots/` 中的原始文件副本。

`result.json` 总有 `case_id`。程序动态读取 `output_contract.required_fields`，也支持 `required`、`fields`、`properties` 或一层嵌套结果 schema。所有 required 字段必须存在；已知同义字段映射到真实结果，未知字段以明确 `not_applicable` 结构保留，绝不编数。只要存在这种未知字段占位，最终状态必须为 `partial`，并在 `limitations` 逐字段写明限制，不得报告 `completed`。标准字段 `cleaning/descriptive/hypothesis_test/effect_size/confidence_interval/interpretation/limitations/sources/uncertainty/change_records` 都提供实质状态、数据或不可估计原因。

## 状态和失败边界

- `completed`：选定数据源完成谱系、描述和可执行任务；不代表所有科学假设成立。
- `partial`：部分源解析失败、任务要求比较但字段无法安全解析、检验不可估计、未知合同字段以 `not_applicable` 保留，或主流程在已有部分证据后停止。限制必须具体写入 `limitations`。
- `failed`：没有可用分析源或初始化后主流程失败。空结果不解释为“无差异”。
- 输入不存在/全源失败、空表/零列、保留列冲突、超资源预算、SQLite 失败、无效 alpha、样本不足、零方差均有显式路径。无效 alpha 回退 0.05 并记录；其他关键失败不伪造数字。
- 不支持任意 SQL、配对/重复测量设计识别、自动因果建模、自动单位换算、无政策的重复删除。遇到这些需求应标记人工确认，而非扩张解释。

## 预算与自查

在平台 64 次模型请求、900 秒总预算内，先一次运行 pipeline 保存完整产物，再运行独立 checker；不要用多轮抽样或反复换检验追求显著。数据超限时保留失败证据并缩小明确范围，不静默抽样。最后用文件大小、行数、哈希、图表和报告交叉检查。checker 会验证原文件/快照哈希、动态合同、cleaned 行哈希、从原始快照重算的逐行回溯、ledger 对应、描述统计、Welch t/df/p、均值差 CI、Hedges g（以及适用时 Welch ANOVA/Holm）和必要文件；篡改应非零退出。
