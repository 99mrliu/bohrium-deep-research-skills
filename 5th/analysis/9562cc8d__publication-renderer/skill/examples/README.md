# 合成示例（非官方答案）

`synthetic.csv` 是人工构造的**合成示例**，仅用于验证清洗、过多类别、缺失、小样本、排版与导出。它不是 Concrete、Iris、Wine 或任何官方案例的数据或答案，也没有预设官方统计结论。

数据含 25 条原始记录，其中末行与首行完全重复；`strength_MPa` 含两个缺失标记和一个无效字符串，`density_kg_m3` 含一个缺失；共有 10 个中文类别，因此图内只保留最高频 7 类并将其余合成 Other。清洗表不合并类别。

## 一条命令

从 `skill/` 目录执行（输出建议放在 `/app/work` 或独立测试目录，不要写回 bundle）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/run_case.py \
  --case examples/case.json --input examples --output /app/work/publication-renderer-example
```

本地没有 `/app/work` 时，可换成任意已授权的独立输出目录。默认依赖已安装的 Python 3、numpy、matplotlib，无网络访问。

## 预期文本结果

在字体与三种导出均正常的环境中：

- `result.json`：`case_id` 为 `synthetic-publication-001`，`status` 为 `success`；原合同中的 status、summary、figures、statistics、sources、uncertainty、changes、preflight 全部保留。
- 清洗：输入 25 行，移除 1 个完全重复行，输出 24 行；识别 2 个数值列、2 个分类列；1 个无效数值转缺失。
- `strength_MPa` 非缺失 n=21，`density_kg_m3` 非缺失 n=23；真实均值、样本标准差、分位数等在 `numeric_stats.csv`，不以此 README 代替计算。
- 图件：183×84 mm，600 dpi PNG，双面板 a/b；最高频 7 类+Other；均值大符号、n>1 时有正态近似 95% 区间；b 面板柱顶标 n。
- `preflight.json.status` 为 `pass`，PNG 有约 600 dpi 元数据，PDF 有嵌入字体流标记，SVG 有活体 text；仍需打开彩色/灰度 150 dpi 预览人工验收。
- uncertainty 至少说明缺失不插补、3 个类别仅图内合并；小样本和字体情况按实际运行报告。

若字体流检查或某格式导出失败，预期状态改为 `partial` 并保留错误；没有可用记录时为 `unable_to_determine`。这些失败语义是功能的一部分，不应通过编造“通过”消除。
