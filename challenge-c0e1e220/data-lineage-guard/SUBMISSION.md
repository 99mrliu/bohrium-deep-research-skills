# Data Lineage Guard 提交说明

## 好任务

科研表格的错误往往发生在统计之前：同一个文件被重复堆叠、NA 被当成 0、完全重复与一键多行混为一谈、异常值被无声删除、单位字段始终没人核对。即使后续 t 检验计算正确，结果也无法回答“这些数字究竟来自哪些原始行”。

本作品选择“**上游数据语义、真实性与谱系审计，同时完成常见描述/组间推断**”这一明确问题。它把原始字节快照、SHA-256、字段/单位、跨源一致性、缺失 token、重复、IQR 标记和行级 change ledger 串成证据链，再让描述统计、检验、效应量、CI 和图使用同一份 cleaned 数据。重点是可追溯和诚实边界，不是换一种包装复制正态性/方差齐性门控决策树。

## 好作品

### 调用

平台安装后运行：

```bash
python3 /skills/weekly-skill/scripts/lineage_pipeline.py \
  --case /input/case.json --task /input/task.md --input-root /input \
  --work /app/work --output /app/output --seed 20261225
python3 /skills/weekly-skill/scripts/lineage_check.py \
  --case /input/case.json --output /app/output
```

不安装依赖，不联网；要求 Python 3.10+ 和平台已有 numpy/pandas/scipy/matplotlib。脚本读取实际 case/data_files、目录文件、constraints、数据字典和 task.md；Concrete/Iris/Wine 位置字段名仅用于通过实际结构校验的无表头输入，不按文件标签填数据或答案。运行只依赖提交包内脚本与资源，不依赖任何 inbox 辅助脚本。

### 关键流程

1. 对 CSV/TSV/TXT 记录实际编码、分隔符和有无表头；无表头首行保留为数据，字段名优先按数据字典顺序，字典不足时仅在校验通过后采用标准位置模式，并在 manifest/uncertainty 留痕。SQLite 只读、安全内省多表，不执行任意 SQL。
2. 原文件先复制到 `source_snapshots/`，分别计算原文件与快照 SHA-256；manifest 保存路径、表结构、schema assignment、查询、版本和种子。
3. 只选明确主表，其他来源做字段/一致性审计，不自动堆叠。单位仅取字典或显式字段名，未知就不猜、不换算。
4. 缺失按精确 token 和变量有效 n 处理，不零填；完全重复与键重复分别标记；IQR 异常只标记，不删除或缩尾。
5. `cleaned.csv` 每行有源表/源行、原始行哈希、质量标记和 cleaned 哈希；ledger 以“行×动作”保存前后值。未改变行也保留在 cleaned。
6. 两组数值结局执行 Welch t、均值差 CI、Hedges g；多组执行 Welch ANOVA、eta²/omega²，omnibus 触发时做 Holm 事后 Welch；分类结局有卡方/Cramér's V 与适用时的 Fisher 敏感性结果。
7. 动态保留 output contract 所有 required 字段；未知字段以 `not_applicable` 保留时必须降为 partial 并逐字段说明。结果解释区分统计显著、实际意义、不确定性和因果边界；不可估计、部分源失败或无法识别字段时写 partial/failed 及原因。

### 输出和复用

至少交付 `result.json`、`report.md`、`cleaned.csv`、`change_ledger.csv`、`source_manifest.json`、`distribution.svg` 和原始快照。`lineage_check.py` 不导入 pipeline，独立验证输入/快照哈希、行对应、动态合同、描述统计及关键检验数值。references 给出语义/单位/重复政策、统计口径和运行合同；examples 提供现场合成数据生成器、脚本和真实文本输出。

适用边界：独立组常见描述与比较。配对/重复测量、复杂协变量、因果识别、多重插补、自动单位换算、任意 SQL 和其他重复删除政策需人工明确设计；本版本不会擅自扩张。

## 好效果

以下仅为**实际本地验证**，不是平台分数，也不是基础 Agent 对照。

本地环境：macOS arm64；Python 3.12.14；numpy 2.5.3；pandas 3.1.1；scipy 1.18.1；matplotlib 3.11.2。随机种子 20261225。

### 合成 CSV/TSV 正例与篡改反例

实际命令：

```bash
bash skill/examples/run_example.sh
```

结果：

- 现场生成 26 行合成主 CSV 和审计 TSV，pipeline 端到端退出 0；26 行全部保留。
- 正例 checker 输出 `AUDIT PASS: 12 passed, 0 failed`。
- 实际识别 1 个缺失 outcome token、1 个 NA、1 个数值转换失败、1 组完全重复、1 组键重复，并标记 IQR 异常；未知单位保持 null。
- 独立重算描述统计、Welch t/df/p、均值差 CI 和 Hedges g 均通过。
- 将 cleaned 首个 response_mg 篡改为 999999 后，checker **按预期退出 1**，报告 cleaned 行哈希及数值不一致。

证据：`examples/example_output/audit_pass.txt`、`tamper_test.txt`、`result.json`、`change_ledger.csv` 和 `source_manifest.json`。这些全部醒目标为“合成示例”，不是正式答案。

### 对照与未声明事项

未运行组织方三个正式案例，未获得平台分数，未执行同条件基础 Agent 对照，因此不声称质量增益百分比、平台排名或 GitHub 链接已经公开可访问。这里能验证的是：本地真实执行、独立数值/谱系检查和篡改拒绝；平台相对增益仍应由组织方固定案例与同条件白板验证。
