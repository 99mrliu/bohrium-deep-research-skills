# 合成示例任务：三组响应比较

**合成示例，不是正式案例或成绩。**

读取同目录 `synthetic_groups.csv`。这是明确的三组独立观察比较示例，使用 `group` 作为分组列、`response` 作为待比较的连续 feature；`batch` 仅用于演示字段画像，不参与检验。采用默认完整案例缺失策略，完全重复行保留第一次，IQR 只标记。按实际统计前提选择 omnibus 与两两方法，feature 家族执行 Holm 校正，输出完整证据链并运行 verifier。

```bash
python3 examples/run_synthetic.py --output /app/work/synthetic-output
```
