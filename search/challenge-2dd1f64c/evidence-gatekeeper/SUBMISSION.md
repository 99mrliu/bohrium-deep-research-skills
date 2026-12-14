# evidence-gatekeeper 提交说明

## 好任务

候选文献初筛的主要错误不只是漏掉关键词，而是把研究对象、方法、结局或显性限制看错：标题相似的论文可能人群不符，摘要没写随机化也不等于研究没有随机化。用户需要的不只是 keep/exclude，还能逐条检查“哪个条件决定了标签、原文哪里支持、哪个条件仍未知”。本题以固定科研案例检验这一真实问题，具有明确的复核价值。

## 好作品

本 Skill 把任务拆成两步：Agent 将实际研究问题编译为 population、intervention、method、outcome、timeframe 判据并逐篇判断；Python 标准库脚本按公开闸门计算 direct/indirect/none/unclear 与 keep/pending/exclude，检查每条决定的本题录证据，装配完整排序、复核队列、来源、不确定性和 output_contract。

安装后在 `/input` 读取实际案例，在 `/app/work` 保存 assessments，在 `/app/output` 写 `result.json` 与 `criterion_ledger.json`。无判定时立即生成全 pending 的 honest partial；判据缺失、未知记录和无效引文不会静默消失。详见 `SKILL.md`、`references/criterion-semantics.md` 与 `examples/EXAMPLE.md`。

## 好效果

本地真实运行了一个**完全合成**的 5 条示例。无判定保底路径生成 5 条 pending / partial；提供判定后生成 5 条完整决策 / complete，验证通过。示例复现了直接证据保留、间接机制证据单列、信息不足进入 pending，以及人群和干预明确不匹配时排除。脚本另以 coverage、引文和契约检查约束交付。

本地未获得平台固定案例，也未运行基础 Agent 对照，因此不声称准确率提升或正式得分。质量与效率增益须由组织方使用同一固定案例的实际对照验证；此处的合成运行只证明功能路径和结果契约可执行。
