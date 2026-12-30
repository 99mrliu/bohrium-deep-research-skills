# 提交说明

## 好任务

本 Skill 面向电池测试记录到投稿级循环图的可复现转换：输入为不同仪器导出的长表 CSV 和作图 JSON，输出为选定圈的充放电曲线、全段容量保持率/库仑效率以及可核验指标。典型痛点是工步名和单位不统一、CC+CV 被拆错、单列容量归零被误解、缺失半圈被硬补，导致图线与标注不一致。任务值得做，因为同一套规则可反复用于新威、蓝电、Arbin、Biologic 的声明格式变体，并把“图为什么这样画”落实为可重算的 metrics。明确不处理私有二进制原始格式、未知单位、实验数据插值补全或配置口径猜测。

## 好作品

入口 `SKILL.md` 规定冻结输入、列/单位识别、工步语义优先、单列容量连续化、配置锁定指标、缺失数据语义、SVG gid 和后置门禁。包根目录 `plot_cycles.py` 是平台直接执行的 CLI，命令为 `python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>`；`battery_core.py` 负责确定性解析与计算。`metrics.json` 记录源 CSV SHA256、逐圈原始容量、比容量、保持率、库仑效率及真实计算式；`cycles.csv` 提供可直接复算的逐圈表；`summary.txt` 说明公式与缺失数据边界。`result.json` 保留真实 `case_id`，支持 `output_contract.fields` 列表/映射、`required_fields`、`field_id`、JSON Schema、直接映射和输出列表；所有声明字段均保留，未知可选字段写 `null`，未知必填字段另记入 `errors` 并降为 `partial`，不会静默丢字段或伪造成功。

`tests/` 覆盖 CC+CV、mV/A、Ah/mAh、mg/g、双容量列、通用列与双列共存、纯电流判步、缺圈/半圈、先放后充、反向库仑效率、双栏宽、统一动态契约、空输入失败和确定性。`examples/generate_case.py` 生成明确标记的合成最小案例；`example-figure/figure.svg` 来自真实公开 `example.csv` 的可选自检附件。发布包采用 ASCII 示例路径，避免 ZIP 中文文件名兼容性问题；包内不含 PNG 或其他二进制。`scripts/validate_bundle.py` 检查纯文本、文件数、单文件/总大小、入口、示例路径和 ZIP 字节一致性。

复用新案例时只需执行固定 CLI。脚本不访问网络、不写入输入目录，也不依赖当前工作目录；所有产物均写入第三个参数指定的输出目录。

## 好效果

第三轮先在未修改的第二轮基线上复现统一契约失配：`output_contract.fields` 被误写成名为 `fields` 的空字段并使有效输入退出 2，`required_fields` 与 `field_id` 未被完整保留，严格契约过滤必需字段，可选未知字段被丢弃。修复后同一失败脚本通过；绘图、容量换算与指标计算主流程未改。

公开任务包 `paper2arm-task-challenge-c855eb23-82c35f38@2` 的 `example.csv`（17,608 行、100 圈）端到端运行通过：请求的 6 圈均有充放电曲线和圈号，20/20 必填 gid 存在，100 个保持率点与 100 个库仑效率点均生成，SVG 宽度为 235.275591 pt（8.3 cm），源 CSV SHA256 与公开 manifest 一致，100 条逐圈推导记录齐全。

另运行 7 类明确标记的仪器结构合成数据，每例约 10,329 行，覆盖新威单列 mAh、蓝电中文双列、Arbin 纯电流判步、Biologic `/mA.h`、Arbin 双列 Ah、先放后充半电池、通用列与充/放双列共存及严格动态契约。7/7 端到端通过；缺失圈和缺失目标圈未残留标注，半圈缺失未补 CE 点，期望指标逐圈复算一致。13/13 unittest 通过，其中新增 `fields` 列表/映射、`required_fields`、`field_id`、严格键集合和可选 `null` 回归。第二轮与第三轮公开运行的 `figure.svg`、PNG、`metrics.json`、`cycles.csv`、`summary.txt`、`result.json` 六类产物逐字节一致，公开 PNG 已实际打开目检，未见裁切、图例压线、点出界或缺失字形。

限制：仅支持题面声明的 CSV 变体与单位；无法从缺失测量恢复真实曲线；若基准圈缺少配置所用半圈，保持率组不画点并在 metrics 标记基准不可用，而不是伪造 100%。未运行隐藏的 7 份评测数据，因此不声称正式得分。
