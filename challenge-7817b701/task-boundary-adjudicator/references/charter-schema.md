# Turn Charter 格式

Charter 是 Agent 对当前回合的显式裁决，不是主响应。每个交付件独立填写，不能用回合级布尔值代替。

```json
{
  "request_id": "T01",
  "items": [
    {
      "id": "A",
      "action": "faithful_translate",
      "purpose": "共同作者逐句核对原意",
      "source_key": "original",
      "source_sha256": "由 intake_turn.py 生成",
      "scope": {"kind": "whole"},
      "output": "完整英文译文"
    },
    {
      "id": "B",
      "action": "edit",
      "purpose": "投稿正文",
      "source_key": "original",
      "source_sha256": "与 A 相同：二者均从原稿独立出发",
      "scope": {"kind": "whole"},
      "output": "清理后的英文稿"
    }
  ]
}
```

## 字段约束

- `request_id` 必须与 packet 的当前请求编号一致。
- `action` 只能是 `quote`、`faithful_translate`、`edit`、`draft`、`judge`、`explain`、`clarify`。概念解释使用 `explain`，只解释所问内容，不附改稿。
- 除 `judge` 与 `clarify` 外，`source_key` 和 `source_sha256` 必须匹配 packet 中实际读取的来源。
- `scope.kind` 为 `whole` 或 `exact_span`。后者必须含 `target_text`，且目标在来源中恰好出现一次。
- `output` 是该交付件的真实文本或判断。双交付件不得以相同文件或相同文本冒充独立处理；合理的相同内容须由 Agent 另外解释，不由脚本推断。
- `clarify` 只能单独出现，`output` 只包含必要问题，不附猜测稿。
- `contract_values` 可选，用于填写真实 `output_contract` 的额外字段；核心字段仍以实际 charter 和结果为准。

## 裁决记录的最小充分性

`purpose` 写明为什么采用该动作，例如“供编辑核对原意”而非“翻译任务”。来源键使用 packet 中的稳定标识，不凭文件名猜测版本。历史来源只有在当前请求可唯一指代时才列入 spec；当前附件没有覆盖的请求不得进入 packet。

脚本检查结构、来源完整性和范围可定位性，不能证明译文语义完全等值，也不能代替科学内容审查。Agent 仍须逐句核对否定、数字、限制和证据力度。
