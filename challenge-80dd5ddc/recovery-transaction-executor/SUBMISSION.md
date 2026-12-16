# 提交说明

## 好任务

科研资料恢复工单真正困难的一步不是再列一份文件清单，而是在缺失文件、归档别名、旧索引、管理说明和临时文件并存时，安全地**执行**修复：不能覆盖错版本，不能把计划写成完成，失败后还要能回到原状。本作品聚焦“可逆修复事务执行”这一明确问题，让文档库恢复和索引重建具有预检、哈希保护、备份、验证、幂等和回滚，适合需要实际变更与交接证据的科研知识库场景。

## 好作品

独立 Skill 名为 `recovery-transaction-executor`，仅依赖 Python 3 标准库。`scripts/repair_transaction.py` 提供 bootstrap、plan/preflight、apply、verify、rollback、finalize；计划支持 mkdir、copy、move、write_text、delete。source/work/target 根显式声明，路径穿越、越界和符号链接组件会被拒绝，覆盖/删除必须匹配 expected hash。

执行器顺序应用、首错停止、每项原子写日志，记录操作 ID、源/目标 expected/before/after hash、备份、状态和错误。回滚逆序恢复覆盖/删除、反转 move、仅清理本事务创建且未漂移的对象，并独立验证。bootstrap 尽早生成带全部合同字段的 partial result；finalize 保留实际 cited answers/sources/uncertainty，合并真实事务证据并对失败、缺字段或未验证结果降级。

中文 `SKILL.md`、接口合同、恢复 runbook 和最小合成示例给出安装路径 `/skills/weekly-skill`、命令、权限/版本/别名/冲突处理、非触发边界及自检。示例不是正式案例或预置答案。

## 好效果

本地仅使用合成夹具完成了端到端运行：只读预检前后目标树哈希一致；归档相同别名恢复、索引覆盖重建、move 和 delete 均有 before/after hash；重复 apply 全部 noop/already_applied；逆序回滚后目标树哈希等于初始值；回滚后重应用和验证通过，finalize 生成完整合同结果。另一项故意 expected-hash-mismatch 测试以受控退出码 3 结束，重要文件及已修复库树哈希均未变化。

这些观察只证明随附合成示例中的可复跑行为，不是官方案例结果，不声称官方分数、相对基础 Agent 的增益或外部比较。正式效果仍须由组织方在固定真实案例上检验。
