# 文档库恢复 Runbook

## 1. 开工单前

1. 读 `/input/case.json` 和任务文本，圈定授权目录、具体恢复/索引动作、原输出合同；不把通用整理建议当成变更许可。
2. 先 bootstrap `/app/output/result.json`，状态 partial。
3. 盘点真实目录、普通文件、不可读项、权限和可用空间。输入根不修改；遇到符号链接、socket、设备文件停止相应路径。
4. 为每个来源与目标计算 SHA-256。归档相同别名必须实际字节一致；只同标题/同 DOI 不等于同版本。
5. 建立操作顺序：父目录 mkdir → copy 恢复 → write_text 索引 → 其他明确变更。为每项写 expected hash 和最终 postconditions。

## 2. 版本、别名、权限、冲突决策

| 观察 | 处理 |
|---|---|
| 归档与当前别名哈希相同，目标缺失 | 用 copy 恢复；catalog 记录 identical_alias 和来源哈希，不捏造“新版”。 |
| 同名但哈希不同 | 标记 distinct_versions/conflict；无明确规则不覆盖。 |
| 目标已存在且与源/期望内容一致 | 让 apply 返回 already_applied；不制造变更。 |
| 目标已存在且不同 | 只有工单授权覆盖且 expected target 匹配才备份覆盖；否则失败/跳过并说明。 |
| 文件不可读或目录不可写 | 记录实际错误和权限边界，保持 partial；不伪造权限修复。 |
| 管理说明要求迁移 | move 两端必须都在授权 target root；源哈希固定，回滚可恢复。 |
| 临时文件要求删除 | delete 必须固定当前哈希；目录不能 delete。 |
| 内容缺证/扫描不可读/证据冲突 | 在 answers/sources/uncertainty 精确记录，不用修复动作填补科学证据。 |

## 3. 标准执行顺序

1. `plan` 或 `preflight`；保存 stdout 供审阅。对目标库做独立树哈希/清单，确认 preflight 没变。
2. 检查 journal/backup 不在操作 managed path 上，备份空间足够，根列表没有多写/漏写。
3. `apply --confirm APPLY`。若退出 3，读 journal 最后一个 attempt；不要重复盲目执行。
4. `verify --update-journal`。postcondition 失败退出 4，不能 finalize 为 complete。
5. 再执行相同 apply 做幂等检查：应只有 noop/already_applied；目标库树哈希不变。
6. 写 draft：目录/元数据/版本关系，以及实际问题的 cited answers、sources、uncertainty。
7. finalize，检查结果 status、completion_issues、change_records 和 verification。

## 4. 失败恢复

### expected hash mismatch

这是保护生效，不是可忽略警告。执行器不会覆盖目标；apply 会写失败日志并退出 3。重新盘点真实版本，若工单仍允许变更，生成**新计划/正确 expected hash**；不要直接删掉保护字段。

### 部分 apply

首错后的操作 skipped，前面 applied 的操作和备份在 `active_operations`。可以：

- 需要整体撤销：执行 `rollback --confirm ROLLBACK`，检查 `rollback.verification.status=passed`，再核对树哈希；
- 明确继续：排除外部漂移后修正计划/环境并重跑。已有成功项应 already_applied/noop，新的实际变更会加入活动事务；finalize 会保留历史失败并谨慎保持 partial。

### 回滚失败

退出 5 表示不能声称恢复完成。查看 reverse attempt 中首个 failed：常见原因是文件被外部修改、备份哈希不符、创建目录已非空。不要强制删非空目录或覆盖新文件。保留现场和日志，由授权人员决定合并/另存冲突后再重试。

### applying / rolling_back 中断日志

这是崩溃或并发保护状态。先检查进程确已停止、每项 before/after hash 和备份；不要并发启动第二个 apply。当前版本不自动推断中断操作意图，必要时在隔离副本重演，或由授权人员根据实际状态恢复后另建 journal。不得直接把状态文本改成 verified。

## 5. 回滚后复验与再交付

- copy/write 新建：文件消失；覆盖：目标恢复 before hash。
- delete：删除文件及元数据可恢复部分从备份还原，内容必须等于 before hash。
- move：源恢复 before hash，新建目标消失；若目标原本存在则恢复其 before hash。
- mkdir：只移除事务创建且为空的目录；已有目录 noop 不会删。
- 全部通过后 journal 是 rolled_back、active=false。计划 postconditions 此时通常失败，这是预期，不要把回滚验证和计划验证混为一谈。
- 若工单仍需交付，修复冲突后重新 apply、verify、finalize；新一轮备份按 attempt 分开保存。

## 6. 最终自检清单

- [ ] `/app/output/result.json` 早先存在 partial，最终包含 case_id 和全部原合同字段。
- [ ] 目录、类型、权限、来源、哈希、别名/版本关系来自实际读取。
- [ ] preflight 未改库；apply 同时有子命令与 APPLY；路径无 traversal/越界/symlink。
- [ ] 所有覆盖和删除都有匹配 expected hash 与备份；日志每项有 before/after。
- [ ] 首错停止，failed/skipped 未伪装成功；最终验证通过或结果 partial。
- [ ] 重跑没有重复变更；回滚验证真实执行并保留记录。
- [ ] answers 的关键论断能回链到真实文件版本和页/段；缺证与不确定性没有被修复日志掩盖。
- [ ] 不删除仍需恢复的证据，不声称官方分数、外部同步或未执行的权限/版本操作。
