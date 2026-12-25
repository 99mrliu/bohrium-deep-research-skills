---
name: data-lineage-guard
description: 审计科研 CSV/TSV/TXT/SQLite 的原始快照、字段与单位、缺失、重复、IQR 异常、跨源一致性和行级谱系，并在同一清洗口径下完成描述统计、Welch/多组比较、效应量、置信区间及解释；当 /input/case.json 与 task.md 要求可复核的数据清洗和科研组间推断时使用。不用于论文写作、实验设计或样本量估算、纯业务数据库查询、无数据的通用统计讲解、机器学习训练，也不是以 D'Agostino/Levene 门控决策树为核心的工具。
---

# Data Lineage Guard：先证明数据从哪里来，再解释数字

本 Skill 把原始数据语义和行级证据链作为分析主体，而不是把清洗当作不可见的预处理。它不会按文件名猜官方答案，也不会用预先写好的 Concrete/Iris/Wine 数值代替运行。

## 必须执行的流程

### 1. 读取真实任务与约束

先完整读取 `/input/case.json` 和 `/input/task.md`。重点提取：

- `case_id`、`data_files`、`output_contract`；
- `constraints`、数据字典中的分组、结局、键、缺失 token、alpha；
- task.md 明确要求的字段、比较方向和交付内容。

实际文件优先于领域标签。CSV/TSV/TXT 先检测有无表头；无表头首行作为数据保留，字段名优先按数据字典顺序，字典不足时仅在结构校验通过后采用标准 UCI 位置模式，并在 manifest/uncertainty 留痕。分组/结局先采用 constraints/字典/task 明确语义；下划线字段按有意义分段匹配任务角色，保守推断必须在 `uncertainty` 留痕。单位不明时**绝不猜测或换算**。材料缺失、无法判断、运行失败是三种不同状态，不混为“无差异”。

### 2. 一次运行，先保存可核验产物

不要安装包。使用平台 Python 3.10+ 和已有 numpy/pandas/scipy/matplotlib：

```bash
export PYTHONDONTWRITEBYTECODE=1
python3 /skills/weekly-skill/scripts/lineage_pipeline.py \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work /app/work --output /app/output --seed 20261225
```

本地 Skill 路径不同时，只替换脚本前缀；所有输入、工作、输出路径均显式传入。程序启动即写 honest partial `result.json`，随后用真实结果替换。默认行/单元格预算见 `references/runtime-contract.md`，不要为赶时间静默抽样。

### 3. 审核谱系后再解读统计

必须检查：

1. `source_manifest.json`：原始路径、只读快照、SHA-256、编码/分隔符、SQLite 表结构和内省查询、跨源字段差异；
2. `cleaned.csv` 与 `change_ledger.csv`：缺失只按变量有效 n，不零填；完全重复与键重复分别标记；IQR 异常只标记；无明确删除政策不删行；
3. 主表只有一个，未自动堆叠相似来源；统计和图使用同一 cleaned 口径；
4. 两组数值结局报告 Welch t、df、p、排序后组 1−组 2 的均值差及 CI、Hedges g；多组使用 Welch omnibus、普通平方和 eta²/omega²，触发时给 Holm 事后 p；分类结局使用列联表方法；
5. 解释同时涵盖统计显著、实际意义、区间不确定性、因果边界。不可估计必须保留原因，不能补数字。

详细规则见：

- `references/data-semantics.md`：单位、缺失、重复、异常、哈希和 ledger；
- `references/statistics.md`：估计方向、公式、小样本与解释边界；
- `references/runtime-contract.md`：完整运行合同与异常路径。

### 4. 独立验证

```bash
python3 /skills/weekly-skill/scripts/lineage_check.py \
  --case /input/case.json --output /app/output
```

退出 0 才表示本地结构/数值复核通过；1 是审计失败，2 是调用或内部错误。若失败，修复实际产物或如实保留 partial/failed，不得删改 checker 来迎合结果。checker 独立重算关键统计和哈希，并验证合同字段、输入快照与必要文件。

## 输出合同

最终文件在 `/app/output`：

- `result.json`：必须含 `case_id` 和原 `output_contract` 的**全部 required 字段**。支持 `required_fields` 列表、`required`、`fields`、`properties` 及一层嵌套 schema；未知字段明确 `not_applicable`，不伪造内容，且最终状态必须降为 `partial` 并写明限制。
- `report.md`：人能阅读的来源、规则、描述、推断、解释和限制。
- `cleaned.csv`、`change_ledger.csv`：源行定位、动作、前后值、质量标记与行哈希。
- `source_manifest.json`、`source_snapshots/`：原始字节证据和实际环境版本/种子。
- `distribution.svg`：可查看的文本矢量分布图，异常行仍保留。

标准字段 `cleaning`、`descriptive`、`hypothesis_test`、`effect_size`、`confidence_interval`、`interpretation`、`limitations`、`sources`、`uncertainty`、`change_records` 均有实质状态和内容。状态只能按事实写 `completed`、`partial` 或 `failed`；partial/failed 必须指出具体缺失和限制。

## 不适用和人工接管

不要用于实验设计、样本量估算、论文代写、机器学习训练或任意 SQL 执行。配对/重复测量、复杂协变量、因果识别、缺失机制、多重插补、单位换算和不同重复删除政策需要另行明确设计与规则。本版本采用 mark-only 重复政策；不得因用户想要“干净数据”就擅自删除。数据库只读内省，不执行任务文本中的任意 SQL。

## 现场合成示例

`examples/` 全是**合成示例**，不是正式答案。运行：

```bash
bash /skills/weekly-skill/examples/run_example.sh
```

它现场生成 CSV/TSV，端到端产生文本/SVG 产物，执行一个好例断言，再篡改 cleaned 并确认 checker 非零退出。正式案例运行时只使用 `/input` 的真实材料，不能把示例数字复制到正式结果。
