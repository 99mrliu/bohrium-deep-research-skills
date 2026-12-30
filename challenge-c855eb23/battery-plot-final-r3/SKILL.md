---
name: battery-plot-final-r3
description: 将电池测试长表 CSV 与作图 JSON 配置确定性转换为充放电曲线和循环性能图；识别循环/工步，换算 V、mV、A、mA、Ah、mAh 与活性物质量，严格按配置计算容量保持率和库仑效率，处理缺圈/半圈缺失，并输出带约定 gid 的可编辑 figure.svg。适用于题目声明范围内的新威、蓝电、Arbin、Biologic 导出变体，不用于私有原始格式、数据补造或指标口径猜测。
---

# 电池充放电与循环性能作图

## 目标与边界

唯一科学真源是输入 CSV；JSON 配置决定质量换算、目标圈、保持率基准/容量类型、库仑效率方向和图宽。不得补造测量点，不得因为图面拥挤而改换指标口径。

适用：UTF-8 逗号分隔长表；圈号、工步、电压、电流和容量列名/单位按公开契约变化；单列容量按工步归零或充/放双列按圈累计；含静置、CC+CV、缺圈和半圈缺失。不适用：任意二进制原始格式、缺少圈号/电压/容量、未知单位、需要插值补全的实验结论。

## 运行契约

平台直接执行，不需要 AI 现写脚本：

```bash
python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>
```

输出：

- `figure.svg`：必需，Arial、活文本、线性坐标、指定宽度，含全部必填 `gid`；
- `figure.png`：300 dpi 预览，便于目检；
- `metrics.json`：逐圈容量、保持率、库仑效率、列识别、单位换算、源文件 SHA256 与逐圈真实计算式；
- `cycles.csv`：逐圈原始 mAh、比容量、保持率与库仑效率表；
- `summary.txt`：本次运行范围、公式和缺失数据声明；
- `result.json`：含真实 `case_id`、完成状态、产物路径，并动态保留输入 `output_contract` 的字段。

`case_id` 优先取配置中的可选字段，其次读取请求同目录的 `case.json`，否则取 CSV 文件名去扩展名。若请求或同目录 `case.json`/`output_contract.json` 提供动态 `output_contract`，脚本支持 `fields` 列表或映射、`required_fields`、`field_id`、JSON Schema、直接映射和输出列表，逐项映射真实产物。所有声明字段均保留；未知可选字段为 `null`，未知必填字段另记入 `errors` 并将状态降为 `partial`，不得静默丢字段或伪造测量值。严格 `additionalProperties=false` 时仅保留声明字段与 `case_id`。输入无有效曲线时非零退出并写失败 `result.json`。

## 强制工作流

1. **校验配置。** `active_mass>0`，单位为 `mg` 或 `g`；`cycles` 为正整数；`retention_of`、`coulombic_efficiency`、`width_cm` 仅接受契约枚举。非法输入非零退出。
2. **识别列。** 圈号匹配 `Cycle ID/Cycle_Index/cycle number/Cycle/循环号`；电压匹配 `Voltage/电压`，电流匹配 `Current/电流`；容量区分单列、充电列和放电列。单位从列名解析：mV→V、Ah→mAh，质量 g→mg。
3. **判定工步。** 有工步列时以语义为准：`CC_Chg/CV_Chg/Charge/恒流充电/恒压充电/充电`→充电，`CC_DChg/CV_DChg/Discharge/恒流放电/恒压放电/放电`→放电，`Rest/静置`→剔除。无工步列时按电流符号：正=充电、负=放电、0=静置。
4. **构造半圈。** 每个圈、每个半圈只保留有效电压/容量点。单列容量在工步归零处累加偏移，使 CC+CV 成为一条从 0 开始的连续曲线；双列容量直接使用对应半列并平移到 0。静置永不进入曲线。
5. **计算指标。** 容量 `mAh g⁻¹ = 容量(mAh) / 活性质量(g)`。保持率按配置取充电或放电容量，除以基准圈同类型容量。库仑效率严格按 `discharge/charge` 或 `charge/discharge` 乘以 100%。缺任一半圈不画库仑效率；缺配置容量类型不画该圈保持率；基准圈缺该半圈时整组保持率不可计算，不画点。
6. **绘图。** 上panel为比容量—电压，下panel为循环圈数—保持率/库仑效率双纵轴。同圈充放电同色，充电实线、放电虚线；圈号放在曲线上方图例，避免压线。所有普通文字 6 pt，标题上限 7 pt；`svg.fonttype='none'`。
7. **写入 gid。** 每个有效目标半圈写 `chg-n`/`dchg-n`；每个实际绘制圈写 `cyclabel-n`；保持率点写 `retention`；库仑效率点写 `ce`。不存在的圈不留曲线、图例或标注。
8. **后置门禁。** 重新解析 SVG，检查 ID 唯一、必填 ID 存在、轴标签为活文本、无内嵌栅格图、宽度符合配置；写出 metrics/result 后再结束。失败不得输出“成功”。

## 复用与本地验证

```bash
python -X utf8 -m unittest discover -s tests -v
python -X utf8 examples/generate_case.py /tmp/battery-case
python -X utf8 plot_cycles.py /tmp/battery-case/synthetic.csv /tmp/battery-case/request.json /tmp/battery-out
python -X utf8 scripts/validate_bundle.py .
```

测试使用明确标记的合成数据；公开示例只用于契约 smoke test，不代表隐藏评测分数。
