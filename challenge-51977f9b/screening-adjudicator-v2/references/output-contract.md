# 动态 output_contract 与 result.json 契约

## 1. 初始化优先

正式输入是 `/input/case.json` 和 `/input/task.md`，中间文件在 `/app/work`，最终结果在 `/app/output`。首先运行 init_result.py。输入有效时立即生成 `status=partial` 的 result.json；筛选中断后仍有可用保底结果。

初始化器从 `case_id`（兼容 `id`、`caseId`）提取标识，从 `output_contract` 提取点路径，并把字段清单写到 `/app/work/contract_fields.json`。它不会读取或伪造任何科研答案。

## 2. 支持的 contract 形态

字符串列表：

```json
["review", "evidence_matrix", "uncertainty"]
```

对象描述符列表：

```json
[{"name":"review"},{"path":"screening.kappa"}]
```

字段映射或 JSON-Schema 风格：

```json
{
  "properties": {
    "review": {"type":"object"},
    "custom": {"properties": {"note": {"type":"string"}}}
  },
  "required": ["review", "custom.note"]
}
```

以及由 `output_contract`、`fields`、`properties`、`result` 或 `results` 包裹的嵌套变体。描述、类型、格式等元数据不应被当成结果字段。点路径会创建嵌套对象；自定义字段与标准字段同等校验。

## 3. partial 与 complete

`partial` 必须包含：

- case_id、实际已有结果和 sources；
- 尚未完成或失败的具体 limitations；
- uncertainty，包括证据缺口、冲突和无法确定项；
- 最终校验失败时的 validation_errors。

`complete` 的必要条件不是“文档已写”，而是：双人筛选与必要仲裁通过；final 可追溯；included_record_ids 与 agreement metrics 能由 final 重算；质量、非空来源注册表、证据 source_id 回链、检索式、冲突、空白和 uncertainty 完整；contract 每个字段非空且不是 `__PENDING__`；case_id 一致。finalize_result.py 只有在这些检查全部通过后才将状态改为 complete。complete 与 partial 均生成 synthesis.md，报告状态必须与 result.json 一致。

若校验失败，脚本将结果保持 partial 并非零退出。不要用文本编辑器手工把 status 改为 complete 来绕过检查。

## 4. 结果结构建议

标准键包括：

- `review`：综述主结果或正文摘要；
- `search_strategy`：每个数据库的完整可执行检索；
- `screening`：final decisions、disagreement matrix、agreement metrics、PRISMA、protocol audit；
- `quality_assessments`：纳入研究逐维度质量评价；
- `evidence_matrix`：可比较字段与来源定位；
- `claims`：结论及 evidence_links；
- `conflicts`、`research_gaps`、`uncertainty`、`limitations`；
- `sources`：非空来源注册表，每项含唯一 source_id 和可访问位置；证据矩阵以 source_id 回链，可选 record_ids 限定对应题录；
- `synthesis_artifact`：固定为 `synthesis.md`，指向由最终校验器生成的可读综合报告。

这些标准键不替代原 output_contract。若 contract 使用其他名称或嵌套自定义键，Agent/values 文件必须显式提供。最终校验只检查结构和追溯，不评价科学结论是否真实正确；研究者仍须目检材料与综述。
