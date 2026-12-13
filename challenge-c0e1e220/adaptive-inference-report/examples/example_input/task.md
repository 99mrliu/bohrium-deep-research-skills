# 合成独立两组任务

估计 treatment − control 的总体均值差。使用 Welch 默认路线，不以正态性检验选择检验。
报告原始观测、均值差及 95% CI；不要自动删除异常值。

显式字段如下（task 中的键值会覆盖 case 同名字段）：
design: independent
group: group
outcome: score
alpha: 0.05
