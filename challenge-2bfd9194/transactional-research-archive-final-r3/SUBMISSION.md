# SUBMISSION

## 好任务

科研结题交接的风险不只是“文件没复制”，而是复制后无法证明来源、冲突时覆盖旧证据、失败后说不清回滚了什么、交接包离开原工具就无法核验。本作品把问题限定为事务化归档与可恢复交接：真实扫描材料，按 plan→stage→verify→commit 落库，保留逐源哈希、操作与失败恢复记录，并生成可迁移、可重跑验证的 ZIP。

它适合批量科研文件归档、合作方交接、同名冲突、异名同内容和行政备注中有明确替代记录的场景。它不把文件名/mtime 当版本事实，不做复杂文献字段抽取，也不冒充云上传或长期保存系统。

## 好作品

入口为 `SKILL.md`，三个脚本仅依赖 Python 3 标准库：

- `scripts/archive.py`：扫描控制文件和实际材料，记录大小、mtime、权限、Unicode/深度与流式 SHA-256；暂存、复读核验、无覆盖提交；冲突使用确定性替代路径；失败只回滚本次新提交；生成清单、日志、审计、恢复说明、result 和运行时 handoff.zip。
- `scripts/verify.py`：独立核验 ZIP 路径、CRC、逐成员解压 SHA-256/大小、envelope、源到归档一一对应、别名、版本 locator、合同镜像与重跑幂等。核验失败会把 result 降为 partial。
- `scripts/query.py`：按路径、归档路径、哈希、显式元数据及版本关系定位 manifest 行和证据。

显式伴随 CSV/TSV/JSON 字段带来源 locator；Markdown/TXT 只接受明确 subject 与 supersedes/replaces/替代指令。`agent_updates.json` 只合并人工/Agent 实际补录，未知合同字段保持 null+reason。`RESTORE.md` 给出无需原 Skill 的标准库流式校验恢复脚本，并说明时间戳、权限与 Unicode 限制。

评测调用、输入输出和合同细节见 `SKILL.md`；状态机和 ZIP envelope 见 `references/TRANSACTION_AND_FORMAT.md`。

## 好效果

本版从 attempt 160238（70.00）的 `transactional-research-archive` 基线恢复，仅做三处高置信度修正：版本关系两端必须为已哈希材料文件且图无环；空 `output_contract` 不再产生未知叶；稳定不可读源重跑不再被误判为未收敛，但结果仍诚实保持 `partial`。没有更换方向或增加元数据/搜索旁支。

以下仅为本机 macOS 上的**合成示例测试事实**，不是平台成绩，也没有基础 Agent 对照：

- 合成输入含 7 个材料文件、2 个控制文件、1 组 exact_alias、1 条带原文行号的显式替代关系、3 行显式伴随元数据、Unicode/特殊字符名和超过 32 层的深路径。
- 第一次 archive 退出 0，7 个材料均 committed；第二次退出 0，7 个均 already_committed_identical，新源提交为 0，ZIP 也为 already_committed_identical。
- 最终 handoff.zip 在临时目录真实生成，ZIP_DEFLATED，11 个成员；目检成员包含 7 个归档文件及 manifest、RESTORE、HANDOFF、archive_contents，CRC 检查无错误。第二次独立 verify 退出 0，71 项检查全部通过；7 个 output_contract 字段均有值。RESTORE.md 中的独立代码块也在不导入 Skill 的情况下执行并解压成功。
- query 退出 0，对“报告 v1.txt”返回 1 个直接证据记录，定位 manifest 第 5 行及管理备注第 4 行。
- 缺失 required source 边界用例中 archive 按预期退出 1，result.status=partial，记录 required_source_missing 和恢复方法；其余有效包的结构核验 69 项通过。
- 另行截断临时 ZIP 后，verify 按预期退出 1，并把此前的 complete 改为 partial，追加 external_verification_failed。

提交 bundle 不放 ZIP 或其他二进制；`examples/synthetic-output/` 只保留文本产物及 archive_contents 验证清单。ZIP 是运行时产物，已在本地合成测试中生成、二次重跑并校验。详细复现记录见 `examples/TEST_LOG.md`。

未进行真实云上传、长期保存、跨平台恢复、真实权限拒绝注入或正式案例评测；这些不作为已验证效果宣称。
