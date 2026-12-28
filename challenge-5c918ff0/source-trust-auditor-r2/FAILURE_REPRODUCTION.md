# Failure reproduction and repair evidence

这些失败在优化实现回归中真实触发，再修复并复跑；不是官方评分或白板结果。

1. **不同 DOI 的全部记录对被误报 identity conflict。** 首轮合成例得到 5 observations / 4 records / 5 reviews，5 条全是无关论文间 DOI 不同。修复：只有共享其他 ID、标题极相似或标题+作者+年份支持同一作品时，DOI 差异才构成冲突。复跑：0 reviews，exit 0。回归 `test_unrelated_different_dois_are_not_conflicts`。
2. **不同字段的值被放进同一个集合，误报字段分歧。** 相同 title 与相同 year 构成两个 canonical 值，触发 `field_disagreement`。修复：按 title/year/journal 分别比较。回归 `test_complete_exact_merge_and_contract`。
3. **无效 DOI 被静默丢弃但测试仍期待精确归并。** 测试夹具 `10.1/a` 不符合 DOI 语法。修复夹具为 `10.5555/a`，并保留 DOI 语法测试；不放宽校验来迎合错误数据。
4. **把输出目录放在输入根下会二次读取产物。** 临时目录集成测试暴露了该问题。修复测试布局为同级 input/work/output，与平台 `/input`、`/app/work`、`/app/output` 契约一致。
5. **merged fields 没有 title_norm，词面筛选崩溃。** 合成例真实触发 KeyError。修复筛选函数从 display title 重新归一化。
6. **query-aware 不能只把 query_id 藏在 work。** 最终复核发现 query/request 上下文未进入最终 query ledger；已将每组去重后的 query_id/request/pointer 写入 `query_ledger.json[].queries`，合成例保留 Q1/Q2。

确定性证据：相同输入、两个独立 work/output 目录，`diff -qr` 无差异。测试：10/10 通过。产物目检：`examples/synthetic/output/result.json`、records、candidates、coverage 与 provenance 已读取核验。
