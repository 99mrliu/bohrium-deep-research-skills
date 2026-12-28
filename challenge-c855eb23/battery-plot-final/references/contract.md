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

`figure.svg` 与 `result.json` 为平台主产物；`figure.png` 为预览；`metrics.json` 为数值证据。`result.json` 固定包含 `case_id/status/figure_svg/figure_png/metrics_json/plotted_cycles/retention_point_count/coulombic_efficiency_point_count`，不填造测量值。

## 已知限制

仅覆盖声明格式；未知列名/单位会明确失败。单列容量连续化依赖记录顺序和可观察的归零行为，不修复时间戳乱序或私有仪器编码。保持率基准不可用时不画该组点，并在 metrics 中披露。
