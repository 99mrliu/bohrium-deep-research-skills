# 验收契约与实现映射

## 输入

| 项目 | 契约 | 实现 |
|---|---|---|
| 入口 | `python -X utf8 plot_cycles.py data.csv request.json out` | `plot_cycles.py:main` |
| 质量 | `active_mass` + `mg/g` | 统一转为 mg；比容量乘 `1000/mg` |
| 圈号 | 5 类英文/中文别名 | 归一化列名后识别 |
| 工步 | 有列时语义优先；无列时电流符号 | 充/放/静置三态 |
| 电压 | V 或 mV | 列名单位因子 |
| 容量 | Ah/mAh；单列或充/放双列 | 单列归零连续化；双列按相选取 |
| 配置 | 基准圈、保持率类型、CE 方向、8.3/17.1 cm | 严格枚举校验 |

## 指标公式

```text
specific_capacity_mAh_g = capacity_mAh * 1000 / active_mass_mg
retention_pct = selected_capacity / base_selected_capacity * 100
CE_pct = (discharge/charge or charge/discharge) * 100
```

缺失规则：目标圈不存在→不画；半圈不存在→不画该半曲线；缺任一半→无 CE；缺配置容量类型→无该圈保持率；基准圈缺配置半圈→无保持率组。

## SVG 契约

- `svg.fonttype='none'`，字体 Arial，普通文字 5–7 pt；
- 线性轴，物理量与单位齐全；
- `chg-n`、`dchg-n`、`cyclabel-n`、`retention`、`ce`；
- 圈号采用曲线上方图例，避免文字压线；
- 宽度由 `figsize` 精确控制，不使用 `bbox_inches='tight'` 改宽；
- 导出后重新解析，检查 ID 唯一、必填 ID、活文本与无栅格嵌入。

## 输出

`figure.svg` 与 `result.json` 为平台主产物；`figure.png` 为预览；`metrics.json` 为数值证据；`cycles.csv` 与 `summary.txt` 为可复核派生表。无动态契约时，`result.json` 固定包含 `case_id/status/complete/errors/figure_svg/figure_png/metrics_json/cycles_csv/summary_txt/plotted_cycles/retention_point_count/coulombic_efficiency_point_count`。存在 `output_contract` 时保留全部声明字段，支持 `fields` 列表/映射、`required_fields`、`field_id`、JSON Schema、直接映射和输出列表；未知可选字段写 `null`，未知必填字段另记入 `errors` 并降为 `partial`，不填造测量值。严格 `additionalProperties=false` 同时适用于上述字段形式。

## 第二轮契约修复

- 根入口保持为包根目录 `plot_cycles.py`，命令为 `python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>`。
- 公开示例以 ASCII 路径 `example-figure/figure.svg` 随包。Playground CLI 0.1.61 写 ZIP 时未设置 UTF-8 文件名标记，中文路径会被 Python 解码为乱码；题书中的 `示例出图/figure.svg` 仅是可选自检附件，不影响数值主产物，因此发布包不使用中文路径。
- 充/放双列与通用单列同时存在时，优先使用对应半圈的双列；只有单列时执行工步归零连续化。
- SVG 后置门禁额外核对曲线 gid 集合、圈号标签集合、精确宽度和 5–7 pt 文字。
- 全部无效输入不再发布“成功”空图，而是非零退出并写失败 `result.json`。

## 第三轮契约修复

- 失败复现证实基线把 `output_contract.fields` 容器误作结果字段，导致有效输入退出 2；同时漏掉 `required_fields` 与 `field_id` 声明，并在严格契约下过滤掉实际必需字段。
- 规范化器现合并 `properties`、`fields` 和必需字段清单，保留每个声明字段；未知可选字段为 `null`，未知必填字段才触发 `partial`。
- 修复仅涉及 `result.json` 契约装配；公开 CSV 复算、双列容量、CC+CV 拼接、单位换算与 SVG 生成逻辑保持基线实现。

## 已知限制

仅覆盖声明格式；未知列名/单位会明确失败。单列容量连续化依赖记录顺序和可观察的归零行为，不修复时间戳乱序或私有仪器编码。保持率基准不可用时不画该组点，并在 metrics 中披露。
