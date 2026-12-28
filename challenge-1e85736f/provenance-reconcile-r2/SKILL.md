---
name: provenance-reconcile-r2
description: >-
  来源绑定的增量文献身份、时间与版本复算。用于已有订阅主题、上一快照和当前
  Crossref/EuropePMC/出版方响应或本地导入记录，需要判定窗口内真正新增、晚入库、
  预印本转正式版、版本更新、撤稿更正与重复记录，并生成可回放提醒证据时。
  不用于一次性主题综述、全文科学结论提取，也不把无基线的首次出现宣称为全球新文献。
---

# 文献来源真实性与增量证据链

## 目标与边界

本 Skill 的重心是**每条增量判定能否由原始来源和上一快照复算**。它把“来源何时入库”与“论文何时发表”分开，将跨源记录归并为工作簇，保留身份键、版本、冲突和来源定位，再生成幂等的本地提醒文件。

不执行未经授权的定时抓取，不发送邮件/webhook，不推断数据库之外的全球覆盖率，不根据标题臆造 DOI、作者、版本或撤稿状态。需要真实外发但未执行时，结果必须为 `partial`。

## 运行契约

- 仅依赖 Python 3 标准库；所有路径以本 Skill 安装根目录为基准，不依赖作者机器。
- 正式输入：`/input/case.json`、`/input/task.md` 及案例声明的原始材料。
- 中间适配器、原始响应和工作状态：`/app/work`；最终交付：`/app/output`。
- 正式结果必须包含 `/app/output/result.json`、`audit.json`、`digest.md`、`normalized_current.json`。审计记录使用 JSON 数组容器，不使用平台不支持的 `.jsonl` 扩展名。
- `result.json` 必须含实际 `case_id`、`status`、`sources`、`uncertainty`、`change_records`，并覆盖 `case.json` 中 **全部 `output_contract` 字段**。未知字段不得猜测；有证据时由 Agent 从结果映射，无证据时保留空值并说明。
- `complete` 仅表示声明来源已成功处理且没有待复核项，不表示全球检索完备。任何来源失败、基线不可用、缺入库时间、未解决冲突或要求但未完成外发，均写 `partial` 和具体限制。

## 正式案例流程

1. **读取实际案例。** 读取任务、输入 JSON 和材料本体，提取 `case_id`、研究范围、来源、窗口、上一快照、投递要求及 `output_contract`。不得依据文件名或领域标签补造内容。先确认正式案例要求的是本地导入增量、授权在线检索，还是两者兼有。
2. **固定窗口与基线。** 使用 UTC 半开区间 `[start, end)`，以 `indexed_at/source_indexed_at/firstIndexDate/imported_at/created` 等来源入库字段判定本窗事件；`published_at` 只用于晚入库解释。没有时区的时刻不得自行当作 UTC。跨窗边界按 `start <= indexed_at < end`，窗口推进时下一窗起点等于上一窗终点。
3. **保留检索证据。** 若案例授权并要求在线检索，使用实际可用检索工具，记录每个来源的完整查询式、过滤条件、请求时间、窗口、返回状态和响应文件；原始响应保存在 `/app/work`，其 SHA-256 和定位写入适配结果。限流、超时、权限和来源改版不得重写为成功的空结果。脚本本身不联网。
4. **建立案例适配器。** 不修改 `/input`。在 `/app/work/case.adapter.json` 写入脚本所需字段，路径使用原始响应的绝对路径或相对适配器路径：
   - `case_id`、`subscription`、`window`；
   - `previous_snapshot`：上一快照 JSON；
   - `current_sources`：当前来源 JSON 路径数组；
   - `output_contract`：原样复制；
   - `network_search_performed` 与 `search_log`：如实记录实际行为；
   - `requires_external_delivery`：仅在案例明确要求真实外发时设为真。
   支持规范化 `items/records/results`、Crossref `message.items` 和 EuropePMC `resultList.result`。其他响应先据真实字段转为 `items`，保留 `source_locator`，转换依据写入 `change_records`。字段不存在就留空，不沿用其他论文的值。
5. **先落保底结果，再确定性复算。** 从 Skill 根目录运行：

   ```bash
   python3 scripts/reconcile.py --case /app/work/case.adapter.json --work /app/work --output /app/output
   ```

   对有效窗口，脚本先写 `status=partial` 的契约骨架，再处理来源。正常解析失败返回非零；不得把失败当作零新增。
6. **审查事件而非盲信标签。** 核对 `needs_review`、元数据冲突、身份键和版本链。只有 DOI、arXiv 基号、来源内 ID，或“归一化标题 + 首位作者”等证据才合并。仅标题相似、仅年份相同或仅作者相同均不足以合并。预印本转正式版要求基线存在预印本且当前簇存在非预印本；版本更新要求版本集合发生实际变化。修正适配器时只能引用来源证据，并记录修正。
7. **处理提醒与状态。** `notification_id` 由案例、窗口、工作簇、事件和版本确定；重跑相同输入产生相同 ID。提醒状态始终是 `prepared_not_sent`，除非外部系统真实返回投递凭据，否则不得写成已发送。来源未全部成功时不得推进生产水位；`normalized_current.json` 只是下一快照候选，不会自动提交状态。
8. **完成契约与回放检查。** 检查每条事件的 `evidence[].locator` 能回到原始响应，检查 `counts` 与事件列表一致、窗外项未进入提醒或版本集合、晚入库旧论文没有被描述为新发表。相同标题/作者但显式 DOI 冲突时不合并；撤稿与更正分别保留 `notice_subtype` 和优先级。用相同命令重跑并比较 `result.json`、`audit.json`、`digest.md` 的字节或 SHA-256。最终读取 `result.json`，逐项核对原 `output_contract`，不能只留下脚本退出码。

详细判定和适配格式见 `references/method.md` 与 `references/case_adapter.md`。

## 异常与诚实降级

- **空窗口**：声明来源全部成功且确无窗内事件，可为 `complete`，digest 写明“声明来源本窗无事件”，不得外推为全球无新文献。
- **无上一快照**：标为 `first_seen_without_baseline`，不是 `new_publication`，结果为 `partial`。
- **日期缺失/无时区**：进入 `needs_review`；发表日期不能替代入库日期。
- **元数据冲突**：保留全部值及各自定位，不静默选值；可由原始出版方记录解决时才收窄结论。
- **来源失败**：保留已成功部分和失败原因，结果为 `partial`，不推进水位。
- **权限或全文不可得**：只评价已有元数据，不声称完成全文验证。
- **撤稿/更正**：只依据显式类型、状态、布尔标记或关系字段；标题出现“correction”而来源未标注时，需复核而非自动断言。

## 最小合成示例

`examples/` 全部为**合成示例**，DOI 和论文均不对应真实文献。运行：

```bash
python3 scripts/reconcile.py --case examples/case.json --work examples/output/work --output examples/output --relative-paths
python3 scripts/selftest.py
```

示例实际生成 `examples/output/result.json`、`audit.json`、`digest.md` 和 `normalized_current.json`。自测验证新增 2 条（其中晚入库 1 条）、预印本转正式版 1 条、版本更新 1 条、更正 1 条、待复核 1 条、窗外 1 条，以及重复运行逐字节一致和无时区窗口拒绝。上述数字只是合成回归测试，不是正式案例成绩或相对基础 Agent 的增益。

## 触发与近邻边界自检

- 应触发：“根据上一快照和这三个数据库响应，列出本窗真正新增及版本变化并给出回放证据。”
- 应触发但降级：“上一快照损坏，先处理能确认的更新。”不得把首次出现当新增。
- 不应触发：“只根据这篇 PDF 写研究综述。”本 Skill 不承担全文综述或科学结论评价。
