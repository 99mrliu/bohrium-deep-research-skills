# 本地合成验证记录

验证日期：2026-12-25。环境为 Python 3.12.14、NumPy 2.5.3、Matplotlib 3.11.2，macOS arm64。所有测试输入均为自造合成数据；未获得或运行组织方正式案例，未测量平台得分。

## 最小示例

按 `examples/minimal_example.md` 的命令实际执行，退出码 0。`result.json.status=complete`，通用契约字段均含实际结果；生成 4 个图页、12 个图件文件，`verification.json.status=passed`。主流程使用图像阅读器检查热图与分组箱线散点图，修复长字段裁切后复测，最终未见标签截断。

从输出目录复制出的 `reproduce.py` 在另一个当前目录运行，仅提供新的 input/work/output 路径即成功复跑。其字节内容与 `scripts/run_case.py` 完全一致。

## 多变量与来源审计

九连续变量、一个无序数值 `class` 的合成表用于压力测试。实际生成 4 个行列热图块，合计覆盖完整 9×9=81 单元；生成 3 个关键散点对，均在 analysis_plan 中记录 |Pearson r| 选择规则。分组图有 9 个测量面板，不包含 class 自身。验证状态为 complete。

辅助双源测试比较了匹配 CSV/SQLite 的全部单元格；随后人为改变一个 SQLite 单元格，审计定位该差异，退出码 3，保留 partial，未继续生成统计。

## 失败与边界

无可用数据时退出码 2，`result.json.status=partial`，包含实际 case_id、原始 output_contract、NO_USABLE_DATA 和 uncertainty，不生成虚构统计。

本验证不覆盖所有操作系统、Matplotlib 版本或期刊预检系统。正式数据上的语义判断、PDF 阅读器兼容性和科学结论仍须由使用者复核。
