# 合成双人筛选与仲裁任务

> **合成示例 / synthetic, illustrative**：本任务、题录、质量评价和结论全部虚构，仅用于验证软件流程，不代表真实研究结论。

围绕 case.json 中的合成研究问题执行可复核的双人筛选流程。读取冻结 protocol 和六条合成 records；两名 reviewer 已分别独立给出 TA 与必要的 FT 判定。要求：

1. 验证协议在筛选前冻结，排除理由与 criterion_id 对应。
2. 形成一个 TA final、必要的 FT final；TA 排除不得进入全文，未获取全文不得纳入。
3. 解决一个 TA 分歧和一个 FT 分歧，均使用独立仲裁者、理由和条款定位。
4. 输出逐条 disagreement matrix、每阶段 Cohen's kappa、从 final decisions 重算的 PRISMA 计数。
5. 对最终纳入的合成记录使用给定质量评价和证据矩阵，生成带证据链接的 claims，并说明冲突、研究空白和不确定性。
6. result.json 覆盖 output_contract，包括自定义 `custom_delivery.note` 与 `custom_delivery.audit_scope`。

本示例不要求真实在线检索，不提供真实研究答案。search_strategy.json 仅展示可执行语法的结构，不声称在任何真实数据库执行过。
