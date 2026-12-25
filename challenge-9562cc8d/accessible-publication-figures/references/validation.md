# 本地合成验证记录

验证日期：2026-12-25。环境为 Python 3.12.14、NumPy 2.5.3、Matplotlib 3.11.2，macOS arm64。所有测试输入均为自造合成数据；未获得或运行组织方正式案例，未测量平台得分。

## 最小示例与目检

按 `examples/synthetic_three_group/minimal_example.md` 实际执行，退出码 0，`result.json.status=success`。37 行源记录全部保留，识别 1 个缺失值和 1 个整行重复；生成 4 个图页及 12 个 PNG/PDF/SVG 文件。

布局预检最初报告 2 个横轴标画布越界，修复后为 0，未降低字号。主流程目检分组图、关键散点和热图，确认颜色/形状、箱线、mean±SD、坐标标尺和色标可辨，未见裁切。导出审计记录 PNG pHYs 换算 299.9994 dpi、PDF 字体程序标记、SVG 活文本和 89 mm 宽度。

## 多变量与统计

九连续变量和无序 class 的合成表生成 3 个上三角热图块；61 个显示单元覆盖全部不重复变量对，完整矩阵另含 81 个单元。所有描述与分组统计包含 SEM，分类频数包含 class。result、layout、accessibility 和 export 的硬状态均通过。

## 失败与边界

无可用数据时退出码 4，保留实际 case_id、原始 output_contract、partial 状态和 uncertainty，不生成数据依赖结果。

色觉与灰度模拟仅用于筛查，不能保证所有打印、显示器和观察者条件下的可辨性。PDF 字体程序标记检查不替代目标投稿系统的逐字体预检。其他运行时版本应重新执行示例和全部硬检查。
