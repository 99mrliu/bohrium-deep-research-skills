# 最小合成调用示例（不是正式案例）

## 明确声明

本目录的 case、task、search spec 和输出全部是 **SYNTHETIC / 合成算法 fixture**：

- 不代表组织的三个固定案例、隐藏白板或官方答案；
- 不包含真实实验测量、实际 vendor quote、booking、安全批准或 future response；
- synthetic response 只用于让 Pareto/逐轮轨迹有值可画，basis 逐项标为 `synthetic_example`；
- 正式运行省略 `--synthetic` 时，脚本会以退出码 2 拒绝这些值；
- 最终 example `status=partial` 是故意且诚实的，不通过把它改称 measured 来“修复”。

## 文件

- `synthetic_case.json`：3 个版本化候选，3 个因子，18 个原始网格点，700 synthetic CNY / 15 天限制；候选 P-C 的 80°C 与 75°C 合成设备上限冲突。
- `synthetic_task.md`：说明该冲突要求排除而不是 clip。
- `synthetic_search_spec.json`：来源定位、2 个响应定义、显式权重和容差、3 轮 synthetic observations、maximin/stopping、固定单点成本模型。
- `synthetic_output/`：当前 CLI 的真实端到端生成结果；不是手写答案，也不代表真实实验。

## 平台式路径调用

安装到 `/skills/weekly-skill` 后：

```bash
mkdir -p /app/work/budgeted-search-synthetic/materials /app/output/budgeted-search-synthetic

python3 /skills/weekly-skill/scripts/optimize.py bootstrap \
  --case /skills/weekly-skill/examples/synthetic_case.json \
  --task /skills/weekly-skill/examples/synthetic_task.md \
  --materials /app/work/budgeted-search-synthetic/materials \
  --work /app/work/budgeted-search-synthetic \
  --output /app/output/budgeted-search-synthetic

python3 /skills/weekly-skill/scripts/optimize.py run \
  --case /skills/weekly-skill/examples/synthetic_case.json \
  --spec /skills/weekly-skill/examples/synthetic_search_spec.json \
  --work /app/work/budgeted-search-synthetic \
  --output /app/output/budgeted-search-synthetic \
  --synthetic
```

正式 case 不能使用第二条命令中的 `--synthetic`，而应先把真实输入依据填入 `/app/work/search_spec.json`。

## 预期算法行为

1. bootstrap 先保存 early partial，然后 run 覆盖为搜索后的 partial；
2. 三个候选都保留成本/版本比较，P-C 显示 `SYNTH-EQUIPMENT-TMAX` 违规且不进入排名；
3. 18 点全域可完全枚举，硬约束排除 80°C 层；
4. 3 个 supplied rounds 的 admitted 成本累计分别为 **140、260、320** synthetic CNY；P-C 的 120 仍显示在该比较行及 would-be 算术，但 `admitted=false` 且不消耗预算；总计明确为 **320 (=60+80+60+60+60)**；
5. Pareto layers 和 weighted utility 可从 trace 重算，主停止为 `awaiting_next_round`；
6. 提出 2 个 maximin 点，响应为 unknown，不伪造下轮 yield/impurity；
7. SVG 顶部有 `SYNTHETIC EXAMPLE — NOT MEASURED EVIDENCE`；
8. 同样输入跑两遍，`result.json`、`search_trace.json`、`plan.json`、`plan.md`、`tradeoff.svg` 字节一致。

交付输出只含便携来源 locator：规范显式提供的 `examples/...` 优先，否则使用 basename 或材料发现根相对路径，并保留独立的 `source_id`、`kind` 和 SHA-256。运行时用于哈希门禁的绝对路径不会写入示例交付物，因此从不同调用目录 bootstrap/run 也得到一致的五件产物。上述显式空 `materials` 目录用于隔离 synthetic 示例，避免默认 `/input` 发现正式材料。

## 黑盒测试

```bash
python3 -B /skills/weekly-skill/scripts/self_test.py \
  --work /app/work/budgeted-search-self-test \
  --report /app/output/self_test_report.json
```

自检报告中的数值均来自上述 synthetic fixture，只证明软件行为通过回归，不证明实验效果或排行榜增益。
