# 交付事务格式

事务描述实际交付文件如何与冻结来源对应，不是自然主响应。

```json
{
  "request_id": "T04",
  "deliverables": [
    {
      "id": "editor-check",
      "operation": "faithful_render",
      "source_key": "editor-v2",
      "locator": {"kind": "json_pointer", "pointer": "/P02"},
      "artifact": "deliverables/editor-check.txt",
      "protected_literals": ["18", "12", "7/18"],
      "semantic_review": {
        "checked": true,
        "reviewer": "agent",
        "basis": "逐句核对全部判断、否定、数字与样本量限制"
      }
    }
  ]
}
```

## 定位器

- `{"kind":"whole"}`：选择快照全文。
- `{"kind":"exact_span","target_text":"..."}`：目标必须在全文中恰好出现一次。
- `{"kind":"json_pointer","pointer":"/P02"}`：JSON 快照中的字符串字段；支持 RFC 6901 的 `~0`、`~1` 转义。

## 操作约束

- `verbatim`：artifact 必须等于定位后的来源文本。
- `scoped_edit`：局部授权使用 `exact_span`。`emission` 为 `full_document` 时，脚本验证原文前缀和后缀逐字保留；为 `replacement_only` 时，artifact 仅是获准区间的替换文本。当前请求明确授权整篇清稿时可用 `whole` + `full_document`，表示整个选中来源均可编辑。
- `faithful_render`：必须填写实际 `semantic_review`。`protected_literals` 中每项须同时存在于来源与交付文本，否则失败；通过不等于机器证明语义等值。
- `judgment`、`explanation`、`clarification`：artifact 必须非空，不需要来源。解释只覆盖所问概念；澄清不能与其他交付件混在同一事务。
- `allow_stale_source` 只有在当前请求明确回选旧版时设为 true，并填写 `version_reason`。若同文档存在当轮替代快照而事务选择历史快照，缺少该字段即失败。
- 不同交付件不得复用同一 artifact 路径。它们可以引用同一冻结原稿，但必须分别生成输出。

所有 artifact 路径相对于事务文件解析。事务不能引用快照之外的源文本；科学事实与译文质量仍由 Agent 对材料复核。
