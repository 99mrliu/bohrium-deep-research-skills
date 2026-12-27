# SUBMISSION

## 好任务

科研结题交接的风险不只是“文件没复制”，而是复制后无法证明来源、冲突时覆盖旧证据、失败后说不清回滚了什么、交接包离开原工具就无法核验。本作品把问题限定为事务化归档与可恢复交接：真实扫描材料，按 plan→stage→verify→commit 落库，保留逐源哈希、操作与失败恢复记录，并生成可迁移、可重跑验证的 ZIP。

它适合批量科研文件归档、合作方交接、同名冲突、异名同内容和行政备注中有明确替代记录的场景。它不把文件名/mtime 当版本事实，不做复杂文献字段抽取，也不冒充云上传或长期保存系统。

## 好作品

入口为 `SKILL.md`，四个脚本仅依赖 Python 3 标准库：

- `scripts/archive.py`：扫描控制文件和实际材料，记录大小、mtime、权限、Unicode/深度与流式 SHA-256；暂存、复读核验、无覆盖提交；冲突使用确定性替代路径；失败只回滚本次新提交；生成清单、日志、审计、恢复说明、result 和运行时 handoff.zip。
- `scripts/verify.py`：独立核验 ZIP 路径、CRC、逐成员解压 SHA-256/大小、envelope、源到归档一一对应、别名、版本 locator、合同镜像与重跑幂等。核验失败会把 result 降为 partial。
- `scripts/query.py`：按路径、归档路径、哈希、显式元数据及版本关系定位 manifest 行和证据。
- `scripts/search.py`：检索确定性文本行索引，返回源路径、归档路径、SHA-256、`input://...#line=N` 和命中片段；不生成科学结论。

显式伴随 CSV/TSV/JSON 字段带来源 locator，并保留 `metadata_ledger.jsonl` 全部断言；同字段竞争值不覆盖、不投票，manifest 保持 null+conflict 且结果 partial。引用按输入根、伴随目录或唯一文件名安全解析。Markdown/TXT 只接受明确 subject 与 supersedes/replaces/superseded_by/取代/替代指令；`relations.json` 汇总别名、显式版本图、未解析边、自环与环。`agent_updates.json` 只合并人工/Agent 实际补录，未知合同字段保持 null+reason。`RESTORE.md` 给出无需原 Skill 的标准库流式校验恢复脚本，并说明时间戳、权限与 Unicode 限制。

评测调用、输入输出和合同细节见 `SKILL.md`；状态机和 ZIP envelope 见 `references/TRANSACTION_AND_FORMAT.md`。

## 好效果

以下仅为本机 macOS 上的**合成示例测试事实**，不是平台成绩，也没有基础 Agent 对照：

- 合成输入含 7 个材料文件、2 个控制文件、1 组 exact_alias、1 条带原文行号的显式替代关系、3 行显式伴随元数据、空格/`&`/`#` 特殊字符名和超过 32 层的深路径；Unicode 文件名与 UTF-16 正文由回归脚本动态生成并验证。
- 第一次 archive 退出 0，7 个材料均 committed；第二次退出 0，7 个均 already_committed_identical，新源提交为 0，ZIP 也为 already_committed_identical。
- 最终 handoff.zip 在临时目录真实生成，ZIP_DEFLATED，16 个成员；除 7 个归档文件外，还包含 manifest、RESTORE、HANDOFF、archive_contents、transaction_plan、issues、metadata_ledger、relations、search_index，CRC 检查无错误。第二次独立 verify 退出 0，162 项检查全部通过；7 个 output_contract 字段均有值。RESTORE.md 中的独立代码块也在不导入 Skill 的情况下执行并解压成功。
- query 退出 0，对“report v1.txt”返回 1 个直接证据记录；search 对“逐字节相同”返回 2 条带行号的证据，正确定位新版报告及其 exact_alias。
- 同目录重跑与两个干净输出目录的 handoff.zip 均逐字节一致，SHA-256 为 `d284f3968b8a1e0d4ee80dcc0e3b0244f24776809ec0b1c51b5cca5e3e1e3ca7`。
- 自动化回归覆盖 6 组：主流程/确定性、元数据竞争值、版本环、伴随目录相对引用与 UTF-16 索引、缺源/损坏 ZIP、独立恢复；全部通过。竞争元数据与版本环均诚实保持 partial，损坏包使 result 降为 partial。
- 缺失 required source 边界用例中 archive 按预期退出 1，result.status=partial，记录 required_source_missing 和恢复方法；其余有效包的结构核验 69 项通过。
- 另行截断临时 ZIP 后，verify 按预期退出 1，并把此前的 complete 改为 partial，追加 external_verification_failed。

提交 bundle 不放 ZIP 或其他二进制；`examples/synthetic-output/` 只保留文本产物及 archive_contents 验证清单。ZIP 是运行时产物，已在本地合成测试中生成、二次重跑并校验。详细复现记录见 `examples/TEST_LOG.md`。

未进行真实云上传、长期保存、跨平台恢复、真实权限拒绝注入或正式案例评测；这些不作为已验证效果宣称。
