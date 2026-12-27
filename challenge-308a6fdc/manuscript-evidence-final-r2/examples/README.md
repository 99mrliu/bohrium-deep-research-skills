# 合成示例，非正式案例结果

本目录全部内容均为**合成示例**：测量值、材料、参考文献和输出都是为软件测试而构造，不是平台固定案例、白板、预测答案或真实科研结果。R1 使用 `example.invalid`，严禁当作真实文献引用。

## 文件

- `materials/observations.txt`：合成记录，含 n=12/n=11 冲突、观察性设计限制和逐行来源。
- `manuscript.md`：完整可编辑合成稿，含摘要、引言、方法、结果、讨论、数据可得性和参考文献。
- `claims.json`：6 条论断，每条含语义桥梁、范围、限制和来源；引用、直接数值与派生值分开登记。
- `structure.json`：7 个必需章节、逐章节最少论断数和 R1 引用登记。
- `case.json` / `result_fields.json`：合成 output_contract、真实路径和 2 条结构化修改记录。
- `output/`：实际运行生成的审计、result 和回归报告。

## 端到端成功路径

从 bundle 根目录执行：

```bash
mkdir -p examples/output
cp examples/manuscript.md examples/output/manuscript.md
cp examples/claims.json examples/output/claims.json
cp examples/structure.json examples/output/structure.json
cp examples/result_fields.json examples/output/result_fields.json
python3 -B scripts/audit_evidence.py \
  --case examples/case.json \
  --claims examples/output/claims.json \
  --structure examples/output/structure.json \
  --manuscript examples/output/manuscript.md \
  --fields examples/output/result_fields.json \
  --materials-root examples \
  --out-dir examples/output \
  --artifact-field manuscript_path \
  --artifact-field evidence_ledger_path \
  --artifact-field structure_contract_path \
  --strict
python3 -B scripts/run_tests.py --report examples/output/test_report.json
```

预期：审计退出 0，6/6 claims、7/7 必需章节、1 个引用键、2 条修改记录，errors=warnings=missing_result_fields=0，`result.status=complete`、`partial=false`。样本量冲突和合成文献语义复核仍保留在 uncertainty，不被“通过”吞掉。回归套件 20/20 通过，含 18 类失败路径、直接数值回归和字节确定性验证。

## 失败复现

回归套件在自动清理的临时副本中实际构造并验证：

1. 当前 claim 删除 18.0 mg/L，但摘要仍有同值：`MANUSCRIPT_NUMERIC_NOT_FOUND`；
2. 派生式乘数 100 改为 1000：`DERIVED_EXPECTED_MISMATCH` / `DERIVED_MISMATCH`；
3. 函数调用表达式：`UNSAFE_EXPRESSION`；
4. 观察证据写成 causes：`CAUSAL_OVERSTATEMENT`；
5. Methods 标题缺失：`SECTION_HEADING_COUNT` / `MANUSCRIPT_SECTION_MISSING`；
6. claim 引用标记缺失：`CITATION_NOT_IN_CLAIM`；
7. 未登记 R2：`CITATION_UNREGISTERED`；
8. 修改记录引用不存在的 claim、合同字段缺失、alignment 缺失：分别返回对应错误与 strict 退出 2。
9. claim 标记移到其他章节：`MANUSCRIPT_SECTION_MISMATCH`；
10. 引用元数据标为 unresolved：`CITATION_UNRESOLVED`、partial 和 strict 退出 2。
11. direct claim 冒用设计限制推理：`ALIGNMENT_TYPE_CONFLICT`；
12. References 键存在但题名与登记不符：`REFERENCE_METADATA_MISMATCH`；
13. locator 声明足够 claim 但正文标记不足：`SECTION_CLAIM_COVERAGE`；
14. 修改记录 before/after 相同：`CHANGE_RECORD_NOOP`；
15. 修改记录 claim 与位置章节不一致：`CHANGE_RECORD_LOCATION`；
16. 修改类型不在约定集合：`CHANGE_RECORD_TYPE`。

每个负向用例都确认 `result.partial=true`，并确认 audit/result 仍写出。完整证据见 `output/test_report.json`。这些测试证明指定软件行为，不证明正式案例效果或相对基础 Agent 的提升。
