# 好任务

本 Skill 面向“有研究记录、有完整讨论原稿、有编辑要求”的冗余防御性表达清理。典型任务是删除材料未报告的疑虑、先扩大为全称或普遍强主张再否认的句子、反复削弱发现的空泛退让，并交付完整正文、主要改动及可回查的材料依据。数据、比较对象、阴性结果、非随机等真实限制、后续建议、忠实翻译和锁定文本属于保护对象；原稿已经合适时允许不改。

值得做是因为这类编辑的风险不只在“删不干净”，也在误删科学边界或为简洁而强化结论。本 Skill 不处理无原稿自由写作、文献检索、统计复算、新增结果或未经授权的全面改写，也不以 hedge 词频或删除字数评价成果。

# 好作品

`SKILL.md` 给出从完整读取、角色识别、必要信息清单、E0—E3 证据分级、最小修改到改后复核的 Agent 流程。`references/editorial_policy.md` 专管判断优先级和保护边界，`references/runtime_contract.md` 专管 schema、命令及失败恢复，避免把编辑规则与运行细节混写。

`scripts/evidence_workbench.py` 仅使用 Python 标准库。`prepare` 递归读取 UTF-8 输入，记录相对路径、sha256 和字节数，生成包含全部输入的 `source_digest.md` 与当前案例契约提示。Agent 在 `revision.json` 同时登记主要改动和保留项。`finalize` 核对输入哈希、case_id、完整正文、before/after/rationale、改动证据 quote、保留项在原稿/修订稿/材料中的三处定位，以及修订数值 token 的来源；成功才生成 `result.json`、`revised_discussion.md` 和 `change_log.md`。

`examples/` 内含明确标注全部虚构的中文案例、Agent 账本和 `run_synthetic.sh`。脚本显式接收 WORK、OUTPUT，拒绝写入 bundle，并真实依次执行 prepare/finalize。所有资源按 Skill 目录相对解析，不需要网络、个人凭据或第三方依赖。

# 好效果

已在指定 `_inbox` 隔离目录实际运行合成正例，prepare 与 finalize 均退出 0；结果为 `complete`，登记 1 项删除、5 项保留，检查 8 个数值 token。目检 `result.json`、`revised_discussion.md`、`change_log.md` 确认：无据疑虑、先称所有患者获益再否认及空泛退让被删除；4.6 分、95% CI 1.2–8.0、7.1% 和 6.8%、P=0.95、比较对象、非随机因果边界、阴性结果、后续建议和锁定术语仍在完整正文或保留账本中。

另实际执行了两个失败例：篡改 `changes[0].evidence.quote` 后 finalize 退出 2，并指出 quote 不在对应输入；向修订正文新增材料没有的 `9.9` 后退出 2，并指出该数值 token 无来源。失败时未留下 `result.json`。还验证了 `changes=[]` 且正文与原稿逐字相同的 complete 路径，以及带非空 uncertainties 的 partial 路径，二者均退出 0。失败例及附加测试的临时目录已清理。

验证仅覆盖自备合成案例和上述契约检查，未运行官方固定案例，未获得也不声称任何基准分数。守门能验证逐字引文和数字是否出现，不能独立判断引文是否真正支持编辑理由，也不能发现漏登记的必要信息；这些仍需 Agent 按政策做语义复核。
