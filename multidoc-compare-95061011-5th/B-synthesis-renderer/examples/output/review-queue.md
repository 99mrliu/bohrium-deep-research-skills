# 复核队列：synthetic-renderer-demo-001

运行状态：**成功**。本队列是人工接管入口，不是自动纠错结果。

## 建议顺序

1. 先处理 `critical / validation`：修正错来源、缺失论文、非法枚举或 contract 未映射字段，再重渲染。
2. 对冲突同时阅读两侧引文与条件差异；不得只凭数值大小覆盖任一论文。
3. 对 `not_reported / unclear` 检查给出的检索范围；未报告不填 0，不清楚不猜值。
4. 在语义 JSON 的 review_queue 中更新处置记录并追加 change_records，随后重新运行渲染命令。

## 开放项（3）

### REVIEW-SYNTHETIC-CONFLICT

- 类别：`conflict`；严重性：`warning`；状态：`open`
- 事项：人工复核 REL-A-B-TREND 的两侧趋势引文，确认 pH/搅拌未被过度归因为冲突原因。
- 关联：REL-A-B-TREND, DOC-A, DOC-B
- 接管位置：编辑语义 JSON 对应字段；用 `comparison.html` 搜索上述 ID 并展开证据。

### AUTO-CELL-3-limitations-1

- 类别：`missing_evidence`；严重性：`info`；状态：`open`
- 事项：DOC-C 的 局限性 为 未报告；按段落定位人工确认检索范围。
- 关联：DOC-C, limitations
- 接管位置：编辑语义 JSON 对应字段；用 `comparison.html` 搜索上述 ID 并展开证据。

### AUTO-REL-2

- 类别：`conflict`；严重性：`warning`；状态：`open`
- 事项：REL-A-B-TREND：冲突，复核条件差异与两侧引文。
- 关联：DOC-A, DOC-B
- 接管位置：编辑语义 JSON 对应字段；用 `comparison.html` 搜索上述 ID 并展开证据。
