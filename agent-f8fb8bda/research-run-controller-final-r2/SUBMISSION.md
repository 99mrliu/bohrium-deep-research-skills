# SUBMISSION — research-run-controller

## 好任务

科研人员需要的不是无限检索，而是能回答“下一步查什么、为什么还查、何时停、失败后怎样恢复”的研究运行控制。本作品处理深度研究、综述、系统筛选、趋势和约束性选题评估中的真实链路：按任务拆成有依赖的 SQ/动作 DAG，复用重复查询，按关键证据角色与新增合格证据停止，在限流、空结果、解析/权限失败时留下可恢复状态，并为综合和最终输出保留预算。它不是引文审计工具，也不采用固定三篇或三波模板。

## 好作品

入口为 `SKILL.md`，控制器为 `scripts/controller.py`，只用 Python 3 标准库。运行契约是读取 `/input/case.json` 与 `/input/task.md`，工作于 `/app/work`，输出到 `/app/output`：init 枚举材料、记录输入指纹并尽早写 partial；Agent 根据真实任务填写 plan；validate 严格检查 DAG、依赖、重复动作/查询、角色和预算；Agent 用真实工具检索，record 原子追加 JSONL 并替换 checkpoint；status 重放真实事件，产生覆盖、饱和、预算与 next_actions；finalize 保留原 case_id 和 output_contract 全字段，写 result.json、run_report.md、audit.json 和 reproducibility.json。

最终化新增闭合审计：所有 eligible 与 screened_out record 必须进入证据矩阵，来源与定位必须匹配真实账本；claim 的 evidence_refs 与矩阵 supports 双向对应；推断列前提，未知列缺口；冲突至少两条 claim/evidence 并做六维可比性分析。第二轮只补两处闭环：每个 gap 必须有已知 sq_id 和非空 basis_refs，回链到合格记录逐字 locator 或同一 SQ 已完成的真实查询事件/动作；另生成 reproducibility.json，逐个绑定 materials、plan、answer、events 和全部 artifact 的字节数/SHA-256，记录控制器版本、输入指纹、时钟模式和重放命令。输入字节或 artifact hash 变化也会拒绝成功。核心结构、事件和恢复政策分别在 `references/`；自足 synthetic 输入、Agent plan、六个事件、answer 与 runner 在 `examples/`。运行 `python3 examples/run_synthetic.py`，不需要网络。正式运行时控制器不代替 Agent 拆解或检索；脚本只控制状态和审计。前瞻协议不会被写成已完成实验，趋势不越出实际时间窗，选题建议保留约束与待验证项。

## 好效果

只报告本次提交的 synthetic 集成例实测，未进行也不虚构基础 Agent 或平台对照：

- init→validate→record（成功、synthetic 429、退避重试、cache_hit）→status/replay→finalize 跑通，最终 success；负例 DAG 环与缺依赖以退出码 2 拒绝，早期 partial 保留。
- 两条合格 synthetic 记录通过一次命中映射多个 SQ；角色覆盖、多样查询族和连续零新增共同触发饱和。
- 实测账本指标为 calls=5、unique_queries=4、cache_hits=1、new_eligible=2、failures=1。大小写/多余空白不同的重复查询复用同一 artifact；重试保留失败事实，恢复后不重复成功动作。
- result 保留 synthetic case_id 及 5 个 contract 字段，run_report 给出覆盖、失败恢复与预算；audit 验证 3 条返回记录（2 include、1 exclude）、4 条 claim、1 项六维冲突和 2 类空白。
- 悬空 claim、缺冲突维度、遗漏排除记录、artifact 篡改、缺 answer、输入变化，以及悬空/缺失/跨 SQ 的 gap 依据共十类负例均以退出码 2 复现，并保留 partial 与诊断；固定时钟下两次独立完整运行的 result、报告、audit、reproducibility 清单和事件账本逐字节一致。以上数值只描述合成运行，不能换算为相对效率或质量提升。

可复核产物位于 `../outputs/final/synthetic-example/`。平台固定案例上的实际效果与任何增益仍须由组织方同输入对照验证。
