# 合成示例运行命令

所有输入、号码、文献和输出均为**合成示例**，不对应真实专利或论文，也不是平台正式案例。只依赖 Python 3 标准库。在技能目录执行：

```bash
python3 -B scripts/audit_case.py init \
  --case examples/synthetic/case.json --input-root examples/synthetic \
  --work examples/synthetic/work --output examples/synthetic/output
python3 -B scripts/search_engine.py run \
  --spec examples/synthetic/query_spec.json --input-root examples/synthetic \
  --work examples/synthetic/work --output examples/synthetic/work/search_results.json
python3 -B scripts/search_engine.py merge \
  --spec examples/synthetic/query_spec.json --input-root examples/synthetic \
  --work examples/synthetic/work --record examples/synthetic/work/audit_record.json
# 将 record_additions.json 的 scope/evidence/families/legal_status/claims/uncertainty
# 合并进 audit_record.json；tests/test_retrieval.py 的 prepare() 展示实际合法做法。
python3 -B scripts/audit_case.py finalize \
  --case examples/synthetic/case.json --input-root examples/synthetic \
  --work examples/synthetic/work --output examples/synthetic/output
python3 -B scripts/patent_number.py --self-test
python3 -B tests/test_retrieval.py
```

预期 `finalize` 返回 0 并输出 `status=ok`，测试共 12 项全部通过。`work/audit_record.json` 是实际填写的合成工作记录，`output/result.json` 是脚本实际生成的示意输出。核验重点：7 条查询覆盖号码、关键词、短语、IPC/CPC、引证、同义词探针和广泛筛选；4 条候选均有纳入/排除理由；P1 的公开号与分类索引来源合并且保留两个 provenance；引文字符区间可回到原材料；P1/P2 仅构成观察链接；法律状态为 `unknown`；权利要求只描述公开版本文本。

`work/search_results_second.json` 由同一规格第二次独立执行生成，与 `search_results.json` 逐字节一致，验证确定性。失败复现包括字符起点偏移、查询证据回链绕过、遗漏假关闭、合并 ID 冲突、去重元数据冲突、red 来源隔离、重复查询 ID 和来源路径越界。

号码自检也使用合成字符串，只验证格式与保守角色判断，不验证任何真实注册记录。
