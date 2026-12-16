# SUBMISSION：format-native-evidence

## 好任务

科研知识库问答中，答案是否流畅并不是最难复核的部分；真正影响交接的是：一句话能否回到原文件的特定行、单元格、JSON Pointer、PDF 页段或 Office 原生位置，以及文件变化后能否发现旧引用。异构格式若都被压成无语境文本块，版本说明、表格行列和结构化字段路径就容易丢失。

本作品选择“格式原生证据规范化”这一明确问题：在不修改原始资料、不依赖网络的条件下，盘点真实文件并把可引用原文连同源格式坐标保存下来。它同时要求缺证、不可读、无文本、不支持和冲突都有明确状态，避免把未处理写成已完成。该能力可服务于科研资料问答、审计交接、版本说明核对和人工复核。

## 好作品

Skill 本体为 `SKILL.md`，核心资源为三组标准库 Python 脚本：

- `scripts/native_index.py`：递归 inventory、SHA-256、权限/读取状态、逐文件错误隔离和原生坐标抽取；PDF 仅调用已有的可选 `pdftotext`。
- `scripts/evidence_search.py`：辅助性的确定性词法候选发现，返回原生 locator 和原文，显式记录空结果，不声称是语义答案器。
- `scripts/evidence_audit.py`：bootstrap 早期部分结果；检查 evidence ID、精确 quote、locator 和当前 SHA-256；finalize 保留原始输出字段并在问题存在时降为 partial。

`references/native_locators.md` 定义每种坐标和抽取边界，`references/answer_contract.md` 定义草稿、审计、退出码、状态与恢复。`examples/` 提供完全合成的可运行最小流程，运行时生成真实 DOCX/XLSX，而提交包本身只有 UTF-8 文本。

平台使用方式是将 Skill 安装为 `/skills/weekly-skill`，以 `/input` 为只读案例根、`/app/work` 为中间目录、`/app/output/result.json` 为最终结果。操作说明先 bootstrap 再索引，行政版本说明必须带引文遵循，禁止从 mtime 猜当前版本。

适用边界包括：不做 OCR、不证明语义蕴含、不执行公式、不重建完整 Office 排版、不绕过权限、不跟踪材料符号链接。完整限制和最终自检清单已写入 Skill。

## 好效果

本提交不声称官方分数、排名或相对基础 Agent 的已证实提升，也不自行编造对照实验。可核验效果来自随附的可复跑 SYNTHETIC 示例及实际本地运行观察：

- 同一流程覆盖 Markdown/TXT、CSV、JSON、JSONL、真实最小 DOCX 与 XLSX；不支持文件仍有哈希和跳过记录。
- 有效引文通过精确子串、原生定位与当前文件哈希检查，最终状态为 `complete`。
- 将引文中的 `release-B` 故意改为 `release-Z` 后，审计报告 `quote_mismatch`，audit 与 finalize 均退出 1，最终结果降为 `partial`。
- 无命中查询明确输出 `status: empty` 和 `results: []`；结构化 `no_evidence` 答案保留缺口与已查范围、`citations: []`，无需伪造来源即可通过审计。
- 根 `case.json`/`task.md` 被解析为上下文但不混入材料 units；原始 `output_contract` 字段在最终结果中完整保留。
- 补充边界运行使用真实双页文本 PDF 定位到第 2 页段落；空白 PDF 记录 `no_text`，指定不存在的工具时记录 `tool_unavailable`，其他文件仍继续。
- 修改已引用源文件后，审计以 `stale_evidence` 拒绝旧哈希；恢复源文件后不再触发该陈旧性错误。
- 将合成材料临时设为不可读后，索引记录 `permission_denied` 并继续可读文件，测试结束恢复其权限。
- 完整 SYNTHETIC 示例连续运行两次，生成的 DOCX、XLSX、索引和最终 JSON 分别具有相同 SHA-256，支持复跑核对。

这些观察证明的是机械接口和错误路径可运行，不证明语义正确性、科学结论可靠性或正式案例效果。平台固定案例上的实际表现仍应由平台运行记录评价。
