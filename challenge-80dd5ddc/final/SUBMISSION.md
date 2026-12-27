# SUBMISSION：format-native-evidence final

## 好任务

科研知识库问答的交接风险不只是“找不到文件”，而是答案中的关键论断无法逐项回到具体版本、行列、字段或页段；历史副本、行政版本说明和相反证据并存时，Agent 容易静默选择有利版本，或把未抽取、不可读和不存在混为一谈。本作品选择“格式原生证据规范化与论断回链”这一明确问题，在不修改原始资料、不依赖网络的条件下，把异构材料变成可检索、可逐字引用、可哈希复核的证据单元，并公开覆盖缺口与冲突。

## 好作品

Skill 本体为 `SKILL.md`，仅依赖 Python 3 标准库；PDF 只调用本机已有 `pdftotext`，不访问账号或网络。

- `scripts/native_index.py`：递归 inventory、SHA-256、权限/读取状态、逐文件错误隔离、原生坐标，以及与可引用 text 分离的标题/字段/行检索上下文。
- `scripts/evidence_search.py`：确定性候选发现，支持原生字段、英文保守词形、中文 bigram、`--match all` 与路径排除；每个结果解释命中字段，明确空结果，不声称语义答案。
- `scripts/evidence_audit.py`：bootstrap 早期部分结果；检查精确 quote、字符跨度、locator、当前哈希、claim→citation→source 回链、根元数据版本引用和双方冲突来源；finalize 生成来源、回链、冲突与逐文件覆盖报告，并保留原始 output_contract。
- `scripts/selfcheck.py`：实际调用示例和全部 CLI 的可复跑正负例回归。

`references/` 定义原生坐标、答案/冲突合同与检索解释；`examples/` 提供完全合成的端到端流程。平台安装为 `/skills/weekly-skill`，输入只读 `/input`，中间文件 `/app/work`，最终 `/app/output/result.json`。操作顺序为 bootstrap → index → search → draft → audit → finalize。行政版本规则必须带逐字引文，禁止按 mtime 猜版本。

适用边界：不做 OCR、语义蕴含证明、公式重算、完整 Office 排版重建、权限绕过或符号链接跟踪。不支持、不可读、无文本、解析失败、重复、缺证和冲突都有显式状态。

## 好效果与本次真实验证

本作品从已核对的 72.00 分 attempt 166113 原始提交恢复，保持格式原生证据方向；没有采用 71.67 的事务执行器或 66.33 的增强树作为基线。本次不声称新的官方分数或相对基础 Agent 的提升。

本地全部使用 SYNTHETIC 数据，实际结果：

- `scripts/selfcheck.py --root /tmp/kbqa-80dd-final-selfcheck`：47/47 用例通过，0 失败；主示例 9 个材料文件、29 个证据单元；故障隔离索引 15 个材料文件、40 个证据单元、3 个诚实记录的错误。
- 端到端示例覆盖 Markdown/TXT、CSV、JSON、JSONL、真实 DOCX/XLSX，以及回归中的 TSV 和真实单页文本 PDF。
- 有效答案生成 2 条 claim_source_links；每条来源带 evidence ID、quote、字符跨度、路径、SHA-256 和原生 locator；根元数据版本规则也通过独立回链检查。
- 未解决冲突保留双方引用与 uncertainty；已解决冲突还必须有裁决规则的有效 `rule_citation_indices`。`conflict_report` 可复核；冲突侧引用越界和缺失规则来源均被拒绝。
- 失败复现：原始 72 基线把 quote 改为单个空格时 audit 错误返回 pass；最终版返回 `quote_blank` 且退出 1。空白检索范围、缺证却带引文、错误字符跨度、claim 双向映射不一致、元数据 quote 篡改也均被拒绝。
- 修改已引用源文件后返回 `stale_evidence`；恢复源字节后重新 audit 通过。
- 坏 JSON、坏 JSONL、权限拒绝、重复文件和不支持类型被隔离并保留记录；PDF 坐标、TSV、字段名与中文召回通过。
- 完整示例在同一安全根连续运行两次，索引、有效结果、冲突结果和无效结果逐字节 SHA-256 一致；索引单独重建也逐字节一致。

这些观察证明机械接口、回链和错误路径可运行，不证明科学结论真实性或正式案例效果。机器可读摘要、逐用例日志、输入、草稿、审计和结果均保留在 selfcheck 根目录。
