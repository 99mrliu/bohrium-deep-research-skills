# 合成示例，非正式案例结果

> **本目录全部为合成示例，非正式案例结果。** 所有设备、库存、价格、货期、预订和审批均为虚构输入，不代表真实实验室、供应商报价、伦理批准、科学结论或正式测评成绩。

## 文件

- `case.json`：虚构案例标识、30小时deadline、单位字典、版本比较优先级和三种输出合同字段。
- `review.json`：两个独立规范化版本及七类审查；每类证据都是可逐字核验的 citation 对象。不是可复用于正式案例的答案。
- `materials/scenario.txt`：合成 UTF-8 文本；正式运行使用 `--input-root` 验证每个 quote 并记录 SHA256。

## 真实运行方式

从任意当前目录执行（把 `SKILL_DIR` 和 `RUN_DIR` 替换为本次环境的实际路径）：

```bash
python3 "$SKILL_DIR/scripts/resource_audit.py" init \
  --case "$SKILL_DIR/examples/case.json" --output-dir "$RUN_DIR"

python3 "$SKILL_DIR/scripts/resource_audit.py" finalize \
  --case "$SKILL_DIR/examples/case.json" \
  --review "$SKILL_DIR/examples/review.json" \
  --input-root "$SKILL_DIR/examples" \
  --output-dir "$RUN_DIR"
```

成功时第二条命令打印：

```text
finalized 2 versions; run status=success; best feasibility=conditionally_feasible
```

## 应复算出的示例差异

| 项目 | A-fast-overdraw | B-conditioned |
|---|---:|---:|
| 有限参数域 | pH=9，越界，hard fail | pH=7.5，通过 |
| 样本需求 | `ceil(2×4×1.25)=10 sample`，缺口1 | 同为10，可用10，缺口0 |
| 耗材需求 | `10×2=20 mL`，可用18，缺口2 mL | 同为20 mL，可用22，缺口0 |
| 材料 | 4 mL需求由on_hand覆盖 | 6 mL需求，on_hand=4，purchase=2；原缺口2，采购后缺口0但有到货条件 |
| 成本 | `2×40+20=100 USD` | `2×50+20=120 USD` |
| DAG理论关键路径 | 9小时 | 14小时 |
| 实际贪心排程 | 13小时，deadline余量17小时 | 17小时，deadline余量13小时 |
| 审批/采购证据 | 虚构approved记录 | 虚构pending审批；采购步骤有5小时时长但无证据 |
| 版本结论 | `infeasible` | `conditionally_feasible` |

资源冲突等待也可直接核对：

- A：`prepare=0—2`；R1在2—4已预订，所以`assay=4—8`；R2在8—10已预订，所以`analyze=10—13`。
- B：`procure=0—5`、`prepare=5—7`；R1在7—9已预订，所以`assay=9—13`；R2在13—14已预订，所以`analyze=14—17`。材料的 `required_for_steps=["prepare"]` 还把2 mL采购的5小时货期作为prepare的release floor，二者一致。

按示例case的字典序，先比较可行性，因此选择B。该选择不是主观评分，也不证明排程全局最优。B仍须完成采购到货、补采购时长证据并取得覆盖该版本的批准；在这些条件闭环前不得写成`feasible`。

## 回归与输出检查

运行合成回归：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s "$SKILL_DIR/tests" -v
```

回归覆盖已知样本缺口不被未知耗材降级、未知供应量不按零、负数量校验、attrition与technical replicates、成本下界超支、首个可开工版本选择、引文quote/SHA256、递归合同、零时长、资源/材料release floor及重复运行确定性。

成功运行应生成：

- `result.json`：运行`status=success`，总体可行性`conditionally_feasible`，`selected_version=B-conditioned`，并保留全部合同字段；自动映射计算值为JSON number；所有引文保留 `path=materials/scenario.txt` 及SHA256；
- `schedule.csv`：上述七行步骤及等待原因；
- `calculations.json`：Decimal字符串、理论关键路径、实际排程、七类覆盖和完整审查；
- `resource_ledger.md`：参数、材料、样本、设备与成本复算；
- `feasibility_report.md`：版本差异、纠正动作、负责人、验收条件和引文。
