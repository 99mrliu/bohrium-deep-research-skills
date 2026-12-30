---
name: cellcount-errorbar-final
description: 将生物实验 raw.csv 与 design.json 转为独立个体统计图：先聚合技术重复，再执行配对完整案例筛选，按线性算术均值或 log10 几何均值计算 SD/SEM/95% CI，输出带 gid 的 SVG、600 dpi PNG 与英文 caption。适用于 ELISA、细胞活力、菌落计数等长表，不执行显著性检验或从图像猜数。
---

# 生物实验样本计数与误差线

## 目标与科学边界

把“技术重复”与“独立生物学个体”严格分开。所有点数、`n`、中心值、误差线和图注都从同一个个体层级统计表生成；配对设计先做完整案例筛选，非配对设计中的个体编号只在组内解释。

适用：题面约定的长表与 `design.json`，组数、技术重复数、配对关系、SD/SEM/CI95 和线性/log 口径可变。不适用：宽表、缺少个体标识、需自行选择统计方法、显著性/p 值检验、离群值删除、从栅格图恢复数据。输入非法时非零退出比生成看似完整的图更可靠。

## 平台入口与输出

```bash
python -X utf8 make_plot.py <raw.csv> <design.json> <输出目录>
```

脚本固定写出：

- `figure.svg`：`svg.fonttype='none'`，Arial，全部文字 7 pt，物理宽度等于 `width_cm`，高度不超过 8 cm；
- `figure.png`：600 dpi；
- `caption.txt`：一段英文图注，只声明一种误差线类型。
- `result.json`：由同一统计对象生成，含真实 `case_id`、逐组个体值/中心值/误差上下限、产物哈希、派生规则，并保留实际 `output_contract` 字段。

脚本会读取 `design.json` 以及同目录可选 `case.json`/`input.json` 中的 `case_id` 与 `output_contract`。合同可为字段映射、JSON Schema 或含 `name`/`field`/`key` 的对象数组。已实现的科学字段写入真实值；无法映射的合同字段保留 `null`、记录 `uncertainty` 并将状态诚实标为 `partial`，不得编造。输入非法时仍非零退出，不生成伪造的成功结果。

## 强制工作流

1. **锁定输入契约。** 以 UTF-8-SIG 读取 CSV，strip 表头与组名；只保留 `design.groups` 中的组。空、`NA`、`nan` 等测量值按缺失跳过；非数值、非有限值、缺个体 ID、缺列、非法枚举均失败关闭。
2. **先聚合技术重复。** 线性口径直接对个体有效测量求算术均值；log 口径先要求每个有效测量为正，再取 `log10` 并求个体均值。每个个体只产生一个分析值。
3. **配对完整案例。** `paired=true` 时取所有目标组个体 ID 的交集；缺任一组数据的个体从所有组整体剔除。非配对设计不跨组匹配同名 ID。
4. **在正确尺度统计。** 线性尺度中心为算术均值；log 尺度中心为几何均值。SD 用 `ddof=1`；SEM 为 `SD/sqrt(n)`；CI95 为 `t.ppf(0.975,n-1)*SEM`。log 误差在 log10 尺度计算后分别换回原单位，形成不对称上下限。
5. **绘制可机读元素。** 每个独立个体一个 `pts-*` 散点；每组一个 `mean-*` 短横线和一个 `err-*` 竖线；配对个体一条 `pair-*` 连线。配对连线逐组使用与对应散点完全相同的固定横向错位，端点与散点中心坐标一致；端盖使用 `cap-*`，不重复占用 `err` 前缀。散点不使用随机 jitter。
6. **完整可见。** 纵轴范围包含所有点、中心值和误差两端；log 轴下限必须为正；`n` 放在组名下一行。常规长组名自动换行；拥挤窄图使用单列竖排并将高度增至 8 cm，再按实际渲染文本包围盒调整下、左边距，避免裁切与相邻组重叠。无柱子遮挡，无额外图例或显著性标记。
7. **图注语义门禁。** 明确 arithmetic mean/geometric mean、唯一误差类型、点与 `n` 的生物学单位、技术重复聚合，以及配对连线与缺失个体剔除规则。
8. **复核。** 重读 SVG/PNG/caption，核对 `gid` 数量、600 dpi、尺寸、`n`、caption 与统计结果；查看实际 PNG 确认无裁切或重叠。

## 文件分工

- `make_plot.py`：平台入口、参数与退出码。
- `cellcount_core.py`：输入校验、个体聚合、配对筛选、统计、绘图、caption 与原子输出。
- `tests/test_make_plot.py`：合成回归、统计公式、SVG/PNG 契约、确定性与失败关闭测试。
- `tests/reproduce_r3_failures.py`：长组名裁切和对象数组合同缺字段的失败优先复现；所有记录均为 synthetic。
- `examples/generate_case.py`：明确标记的合成 fixture 生成器。
- `references/contract.md`：验收矩阵、公式与限制。
- `scripts/validate_bundle.py`：纯文本提交包、文件数、大小、凭证与必需结构检查。

## 本地复现

```bash
python3 -X utf8 -m unittest discover -s tests -v
python3 -X utf8 examples/generate_case.py /tmp/cellcount-case --scenario paired_ci95
python3 -X utf8 make_plot.py /tmp/cellcount-case/raw.csv /tmp/cellcount-case/design.json /tmp/cellcount-out
```

测试数据均为合成或组织方公开示例，不代表隐藏测试得分。
