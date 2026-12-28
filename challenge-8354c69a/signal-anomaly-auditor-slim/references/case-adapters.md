# 三个固定案例族的输入适配（case-adapters.md）

本文件给出题面三个固定案例族把真实材料整理成 tidy CSV 的**操作配方**，不是预制答案。所有数值、批次、单位、阈值都必须来自实际读取的材料；读不到的专有格式标为限制，不猜测。配方只说明"怎么整理、怎么回链"，结论仍由 Agent 阅读真实材料后按 `interpretation-guide.md` 撰写。

运行时材料在 `/input/case.json`、`/input/task.md` 及其他真实文件。先盘点文件、表头、sheet、单位、缺失，再生成 CSV；工作目录 `/app/work`，结果 `/app/output/result.json`。

## 1. 弯曲 traces 族（197 raw bending traces + workbook/MATLAB）

目标：把每条 trace 整理为 `series_id,x,y`，并把 workbook/MATLAB 中的批次、通道、单位、重复映射到可选列。

配方：
1. 盘点 trace 文件与 workbook/MATLAB：列出文件、sheet/变量名、维度、单位行/列。PDF 不预提取，用 `pdftotext` 等自行读取并核对页码。
2. 每条 trace 一个 `series_id`（用原始 trace 编号/文件名，保留可回链）；`x` 为位移/时间等自变量，`y` 为力/响应等因变量，单位从 workbook 的单位行/列取，取不到就留空（脚本记 `missing_unit`，不猜）。
3. 把批次→`batch`、通道→`channel`、平行样→`replicate_id`、实验分组→`group_id`。`group_id` 必须有真实实验依据，不能用 batch/channel 冒充而没有依据。
4. 来源说明记录原文件、sheet/变量、行号到每条 series 的映射；不能读取的专有格式（加密 .xls、二进制 .mat 无解析器）标为 limitation。
5. 至少 4 条**完全相同 x 网格**的曲线才做 LOO 包络；网格不齐时脚本会列出被排除的 cohort，不要逐点交集把缺失曲线悄悄变完整。
6. 弯曲 traces 常见端点重合导致零 MAD：按 `flag_kind` 区分 `zero_mad_only` 与 `scaled_outlier`，端点伪影不当真实异常。
7. 饱和/超量程只有材料显式给限值时才配 `case.audit.saturation`；不从观察最大值反推。

## 2. Iris 计算实验族（5 split × 2 estimator）

目标：整理为 `split,estimator,metric`，同一 split 的两个 estimator 配对。

配方：
1. 每行一个 (split, estimator, metric)；metric 为有限数（准确率等），单位/含义在来源说明写明。
2. 恰好两个 estimator 名称；每 split 各一个有限 metric 才成对。重复 split-estimator、缺对进 QC。
3. 差值方向固定为"排序第一 estimator 减排序第二 estimator"，脚本写入 `difference_orientation`，结论引用同一方向。
4. n=5 时枚举全部 32 个符号翻转，双侧精确 p 的最小非零值为 2/32=0.0625。**不能写 p<0.05**，也不能改成独立样本检验或渐近近似。
5. 解读仅限这五次划分的描述与分辨率限制；要提升分辨率须预先增加独立 split 并保持配对（见 next_experiments），不声称已证明估计器普遍优劣。
6. 逐 split 差值表（`per_split_differences`）直接引用，不只看均值。

## 3. Cefixime 族（12 sheet 主 workbook + 全文论文）

目标：逐 sheet 整理曲线/读数，按实验结构设 `group_id`，论文只提供可定位上下文或阈值。

配方：
1. 逐 sheet 盘点：sheet 名、行列维度、曲线/读数列、单位、重复、缺失。12 个 sheet 都要覆盖，不遗漏边界 sheet。
2. 按实验结构（如制剂/批次/处理）设 `group_id`，**不 pooled 全局统计冒充组内对照**；不同 group 永不合并成"组内"参考。
3. 每 sheet 检查单位冲突、缺失、重复 x、重复数不足，引用 `qc_summary` 如实交代。
4. 论文用 `pdftotext` 提取后 grep 回查方法、样本量声明、阈值定义，结论定位到页码；论文结论不得冒充本数据结果，本数据结论也不得仅凭论文断言。
5. 结论同时定位数据列/sheet/x 与论文页码（若使用）；单位/方法/阈值歧义保留并显式标注，不静默择一。

## 通用边界

- 脚本只消费 tidy CSV，不自行解析专有 workbook/MATLAB/PDF；解析由 Agent 用环境工具完成并记录来源。
- 不预制任何案例答案；本文件的示例数值（如 curve_D、n=5）仅来自合成示例，不代表正式案例。
- 材料缺失、无法判断、运行失败分别说明；诚实 partial 优于假完成。
