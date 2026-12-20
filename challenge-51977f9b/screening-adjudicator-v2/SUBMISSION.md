# screening-adjudicator 提交说明

## 好任务

系统性综述的纳入集容易受到不可见过程变化影响：纳排条款在筛选途中被放宽，两名评审的分歧没有仲裁记录，全文不可得的记录被静默丢弃，或者最终排除理由无法回到原始判定。即便最终综述文字完整，这些缺陷也会使纳入集无法重算。

本作品聚焦筛选过程质量控制，适用于需要双人独立题录/全文筛选、条款版本管理、独立仲裁、一致性分析和 PRISMA 计数的系统性综述。单纯 DOI 核验、单篇精读或语言润色不触发本 Skill。一致性指标描述评审 agreement，不被解释为纳排正确率。

## 好作品

Skill 入口为 `SKILL.md`，仅依赖 Python 3 标准库。正式运行读取 `/input/case.json`、`/input/task.md` 与实际材料，中间文件写入 `/app/work`，最终结果写入 `/app/output`。输入未提供角色时，Agent 保留原输入不变，在 `/app/work/case.runtime.json` 登记两名 reviewer 和独立 arbitrator；模拟角色不得被称为真实人类独立评审。

关键流程如下：

1. `scripts/init_result.py` 首先生成 `partial` 的 `result.json`，保留 `case_id` 和动态 `output_contract` 的全部点路径。
2. Agent 拆解研究问题并记录可执行检索式，在查看筛选判定前冻结协议。每条条款具有稳定 `criterion_id`、定义、阶段、类型、优先级和 `reason_code`。
3. 两名 reviewer 分别生成独立 JSONL 判定。脚本不根据标题或全文自动作科研判断。
4. `scripts/adjudicate.py` 仅在两人一致或存在合规独立仲裁时形成 final。双方同为 `exclude` 但主条款或理由码不同，也必须仲裁。TA 排除不得进入 FT，全文未获取不得进入纳入集。
5. 条款变化必须提升版本、保留变更记录、声明受影响记录与阶段，并提供两名 reviewer 的新版本重筛；同版本静默修改会被拒绝。
6. 引擎输出逐条 final decisions、disagreement matrix、每阶段 Cohen’s $\kappa$、协议审计和由 final decisions 重算的 PRISMA 计数；数学上无法定义时 $\kappa=null$ 并解释。
7. Agent 对纳入研究完成逐维度质量评价、来源注册表、证据矩阵、结论、冲突与研究空白。每条证据以 `source_id` 回链实际来源，每个纳入研究均有证据记录。
8. `scripts/finalize_result.py` 从 final decisions 重算纳入 ID、PRISMA、成对数、混淆矩阵、边际分布与 $\kappa$，并检查契约、质量、证据链接和不确定性。全部通过才写入 `complete`，失败保持 `partial`；两种状态均生成只渲染实际结果的 `synthesis.md`。

可运行的合成示例：

```bash
/skills/weekly-skill/examples/run_example.sh \
  /app/work/synthetic-example-run
```

所有输入和输出均为“合成示例 / synthetic, illustrative”，不代表真实研究结论。详细协议见 `references/decision-schema.md`、`references/protocol-and-kappa.md`、`references/operations.md` 和 `references/output-contract.md`。

## 好效果

本地已真实执行并目检合成 `review.md`、`synthesis.md` 与 `result.json`：6 条虚构题录形成 9 条 final decisions，一个 TA 分歧和一个 FT 分歧均由独立仲裁解决；TA $\kappa=0.5714285714$，FT $\kappa=0.4$；PRISMA 重算得到 TA 排除 2、全文未获取 1、FT 评估 3、FT 排除 1、最终纳入 2。自定义嵌套契约字段全部保留，综合报告包含 claim—evidence—source 回链。

三个筛选负例均返回退出码 2：缺失 FT 仲裁、同版本静默修改协议、两人同为排除但主理由码不同。新增的五个最终校验负例也均返回退出码 2，且 result 与 synthesis 均保持 partial：空来源注册表、未登记 source_id、included_record_ids 与 final 不一致、人为改错 kappa、畸形条目。另行验证了协议 `1.0.0 → 1.1.0` 的变更与重筛路径、零边际变异时 $\kappa=null$、以及错误 `case_id` 保持 `partial`。

这些结果验证软件契约和过程控制，不是平台固定案例结果，也不虚构与基础 Agent 的对照增益。正式科学结论仍取决于实际检索、材料、评审判断和质量评价。

方法边界：引擎固定处理两名 reviewer；一次运行处理一个基线到当前版本的完整变更，多跳变更需分阶段执行；条款影响范围由研究者声明，脚本只能核对声明范围内的重筛，不能发现被漏报的语义影响。$\kappa$ 受边际分布影响，双人一致不证明纳排正确。
