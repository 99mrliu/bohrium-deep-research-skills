# Submission

## 好任务

把下游过程质量控制做成真正通用、契约驱动的语义清洗任务：任意 CSV 表头与列名、逐列显式缺失语义、可选精确 Decimal 换算、可选 inclusive 范围，以及显式重复记录策略。主清洗结果排除归档的精确重复行，冲突行保留并隔离，严格满足 `input_rows = cleaned_rows + duplicate_archive_rows`，而 quarantine 只是 cleaned 的子集。任务边界清楚，不修改源输入，也不涉及 PDF 溯源或编码修复。

## 好作品

两个仅依赖 Python 3 标准库的程序分别负责清洗与独立验证，验证器不 import 清洗器、不信任账本或报告。提供输入快照、覆盖所有原始单元格与多测量列的账本、重复归档、冲突隔离、逐字段机器/人工质量报告、运行清单、结果契约及完整哈希。结果支持 field/default map、字段列表、fields/properties 形式；已知字段映射到产物，未知字段为 null 并明确报告。最终状态严格区分 success、partial、failed，并保留 sources、uncertainty、changes 和 review items。

全合成样例使用重命名 schema 和任意声明的 ppb→ppm 换算，覆盖大小写/空白近重复、精确重复排除并归档、冲突保留并隔离、两类缺失、真零、精确换算和越界；同时故意包含 unknown contract field 以展示 partial。文档中的规则模式、生成列、账本动作、状态、守恒式、哈希边界与程序行为一致。

## 好效果

已实际运行合成样例并由独立验证器通过。另用至少两个测量列的边界用例验证逐列状态/账本，并验证无 `unit_column` 时对所有观测单元执行固定换算。对输出副本进行篡改后，独立验证器按设计非零退出并把对应结果标为 failed。这里只记录可复现的功能测试，不宣称任何未提供或未经评测的分数、排名、线上效果或官方答案一致性。
