# evidence-gatekeeper-final 提交说明

## 好任务

候选文献初筛的主要错误不只是漏掉关键词，而是把研究对象、方法、结局或显性限制看错：标题相似的论文可能人群不符，摘要没写随机化也不等于研究没有随机化。用户需要的不只是 keep/exclude，还能逐条检查“哪个条件决定标签、原文哪里支持、哪个条件仍未知、为什么排在这里、重复版本是否占了名额”。本题以固定科研案例检验这一真实问题，具有明确的复核价值。

## 好作品

本版从实测 **69.3333 分**的 attempt 162678 / `evidence-gatekeeper`（GitHub commit `bf8b6f0`）恢复，不采用 66.3333 版本。保留原有“Agent 语义判定 + Python 判据闸门”的方向，并只补强题面明确要求而基线缺少的部分：

- 每条 match/mismatch 证据新增字段与字符起止偏移，保持逐条回链；
- 未解决冲突必须保留支持和反对引文并保持 pending，矛盾自报标签不能终端化；
- 机械精确 DOI+标题版本族与有依据的显式家族，重复导出不消失、不占独立 top-k；
- 公开优先级公式、类别顺序、平局比较、显式 k 与未填名额；
- 留一必需 facet 的确定性敏感性诊断和复核队列；
- 空判据、重复 ID、坏 JSON、无效引文、空候选、k 钳制和乱序回归。

安装后在 `/input` 读取实际案例，在 `/app/work` 保存 assessments，在 `/app/output` 写 `result.json`、`criterion_ledger.json` 与 `screening_report.md`。无判定时立即生成全 pending 的 honest partial。详见 `SKILL.md`、`references/criterion-semantics.md` 与 `examples/EXAMPLE.md`。

## 好效果

本地真实运行一个**完全合成**的 8 条示例：无判定保底为 8 条 pending / partial；提供判定后 top-k 为 G1、G7，G6 作为 G1 的重复版本导出保留但不占名额，G3 为间接证据，G4 与 G8 进入 pending，G2/G5 有明确排除依据。14 项标准库测试覆盖正常与失败路径；重复运行的 result、判据账和报告逐字节一致；输入乱序后语义顺序与 top-k 不变。

本地未获得平台固定案例，也未运行基础 Agent 对照，因此不声称新版准确率提升或预测正式得分。69.3333 仅为恢复基线的既有平台结果；优化效果须由组织方使用同一固定案例重新评测。合成运行只证明功能、契约和可复核性。
