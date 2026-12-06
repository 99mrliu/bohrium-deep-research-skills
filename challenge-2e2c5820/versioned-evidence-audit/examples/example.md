# 合成示例，非正式案例结果

本目录只演示接口、证据校验和两版本差异。**所有方案、批件编号、设备记录、数值和结论均为合成示例，不是正式案例结果，不得复制到正式审查。** 正式案例有三个版本；这里刻意只用 v1/v2 两版。bundle 内不预放生成答案。

## 示例覆盖

- 每版完整 16 项，共 32 个全局唯一 judge；
- v1-E2 为 `missing`，含实际检索范围、缺失说明和可验收条件；
- v1-S1 为硬门槛 `violated`，v1-S3 以同意书与样本台账的多条引文判定 `conflicting`；
- v2-E2/S1/S3 有新证据并变为 satisfied，展示缺口关闭和 blocker 解除；
- H2 文本改变但状态不变，由 `version_notes` 记录；
- `output_contract` 使用 `properties`，含字符串、对象、布尔、嵌套对象及带 items 的数组；部分字段由脚本安全映射，其余由 Agent 明确填写；
- v1 结论为 infeasible，v2 为 feasible；脚本运行本身可以 success，两者不混同。

## 可执行命令

以下使用平台约定的安装路径与调用者输出目录，不依赖当前 cwd：

```bash
python3 /skills/weekly-skill/scripts/evidence_audit.py init \
  --case /skills/weekly-skill/examples/case.json \
  --output /app/output/synthetic-example

python3 /skills/weekly-skill/scripts/evidence_audit.py finalize \
  --case /skills/weekly-skill/examples/case.json \
  --audit /skills/weekly-skill/examples/audit.json \
  --input-root /skills/weekly-skill/examples \
  --output /app/output/synthetic-example
```

成功后由 finalize 新生成：

- `/app/output/synthetic-example/evidence_matrix.md`
- `/app/output/synthetic-example/version_comparison.md`
- `/app/output/synthetic-example/audit_result.json`
- `/app/output/synthetic-example/result.json`

`result.json` 保留所有契约字段和运行时保留字段；`audit_result.json` 含每个来源的 SHA256、有效 gate、逐版判断、证据差异、契约字段来源。输出目录由调用者指定，脚本不会把答案写回 examples。

## 本地负例方法

复制 audit.json 到调用者工作区，把任一 satisfied 判断的 quote 改成一个来源中不存在的字符，再以相同 input-root 运行 finalize。预期非零退出，stderr 指出具体 evidence 的 quote 不存在，并保留/生成 `status=partial` 的 result.json。不要通过删除校验、扩大来源或改写原文来让负例通过。
