# SUBMISSION：format-native-evidence

## 好任务

科研知识库问答中，答案是否流畅并不是最难复核的部分；真正影响交接的是：一句话能否回到原文件的特定行、单元格、JSON Pointer、PDF 页段或 Office 原生位置，以及文件变化后能否发现旧引用。异构格式若都被压成无语境文本块，版本说明、表格行列和结构化字段路径就容易丢失。

本作品选择“格式原生证据规范化”这一明确问题：在不修改原始资料、不依赖网络的条件下，盘点真实文件并把可引用原文连同源格式坐标保存下来。它同时要求缺证、不可读、无文本、不支持和冲突都有明确状态，避免把未处理写成已完成。该能力可服务于科研资料问答、审计交接、版本说明核对和人工复核。

## 好作品

Skill 本体为 `SKILL.md`，核心资源为四组标准库 Python 脚本：

- `scripts/native_index.py`：递归 inventory、SHA-256、权限/读取状态、逐文件错误隔离和原生坐标抽取；PDF 仅调用已有的可选 `pdftotext`。
- `scripts/evidence_search.py`：辅助性的确定性字段感知词法候选发现，检查正文及 JSON 字段、CSV 表头、XLSX 表/单元格、Markdown 标题；以 `tried_forms` 和 `score_components` 透明记录尝试形式与排序，不声称是语义答案器。
- `scripts/evidence_audit.py`：bootstrap 早期部分结果；检查 evidence ID、精确且非纯空白 quote、locator 和当前 SHA-256；拒绝空白检索范围及“缺证却带引文”的矛盾状态；finalize 保留原始输出字段并在问题存在时降为 partial。
- `scripts/selfcheck.py`：一条命令实际调用上述 CLI，生成多格式 SYNTHETIC 正负例，保留逐用例退出码、日志、产物哈希、格式矩阵和关键指标。

`references/native_locators.md` 定义每种坐标和抽取边界，`references/answer_contract.md` 定义草稿、审计、退出码、状态与恢复，`references/search_and_verification.md` 定义检索解释字段和自检摘要。`examples/` 提供完全合成的可运行最小流程，运行时生成真实 DOCX/XLSX，而提交包本身只有 UTF-8 文本。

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

## 本次精进与真实复跑记录（2026-12-17）

### 实际改动

1. 审读时发现原检索只检查单元 `text`，JSON 字段名等原生结构没有参与候选发现。现新增显式字段匹配和确定性分项排序；每个查询保留四种 `tried_forms`、过滤 `scope` 和字段命中原因。没有引入同义词、向量、网络或语义答案生成。
2. 改动前探针确认纯空白 quote 会被误判为 `pass`。现以 `quote_blank` 拒绝；大小写或空白被改写仍为 `quote_mismatch`。同时修复 `searched: ["", "   "]` 被当成有效检索范围的问题，并拒绝缺证状态与非空 citations 的矛盾组合。
3. 新增 `scripts/selfcheck.py`，把正例、负例、恢复路径和产物核验固化为可复跑入口，而不是只保留一次性说明。

### 本次实际执行结果

执行环境为本机 Python 3.14，`pdftotext` 位于 `/opt/homebrew/bin/pdftotext`。所有输出均为 SYNTHETIC，不是平台固定案例。

- `bash examples/run_example.sh /tmp/kbqa-improve/final-example`：退出 0；8 个材料文件、28 个证据单元、0 索引错误；有效审计 2/2 引文通过，finalize 为 `complete`；缺证审计/finalize 通过且 citations 为空；篡改引文的 audit/finalize 均按设计退出 1，结果为 `partial`。
- `python3 examples/check_example.py --root /tmp/kbqa-improve/final-example`：单独再次执行退出 0，全部示例断言通过。
- `python3 scripts/selfcheck.py --root /tmp/kbqa-improve/selfcheck`：退出 0；37/37 用例符合预期，0 失败，总耗时 0.912780 秒。同一专用根已成功重复运行，安全标记允许重建。
- 自检主索引：11 个材料文件、38 个证据单元、0 错误、1 组字节重复；TXT、Markdown、CSV、TSV、JSON、JSONL、NDJSON、DOCX、XLSX 共 9 类各一条引文通过，9/9 有效。真实最小 DOCX 表格单元格与 XLSX B2 均参与正例。
- PDF 探针：本机实际生成并抽取 1 个文本 PDF 证据单元，定位到第 1 页；未把 PDF 混入上述九格式答案正例。
- 字段检索：查询 `administrative_note` 返回 `/administrative_note`，`matched_fields` 记录 `json_field/exact`；查询 `B2` 返回 XLSX B2；双空白查询可发现候选，但审计仍要求原 quote 逐字。
- 负例与恢复：篡改、纯空白、大小写变化、空白变化、陈旧 SHA 的 audit 均退出 1；篡改、纯空白和陈旧 SHA 的 finalize 均退出 1 并写 `partial`；恢复原文件字节后复审退出 0。无命中为 `status: empty`、结果数 0；合规缺证结果为 `complete` 且 citations/sources 为空。
- 失败隔离：损坏 JSON 标为 `error`，含坏行 JSONL 标为 `partial`，坏行之后的有效行及其他 Markdown 仍被索引，索引流程退出 0 且整体诚实标为 `partial`。

完整机器可读证据在本地 `/tmp/kbqa-improve/selfcheck/verification_summary.json`，真实命令与断言日志在 `/tmp/kbqa-improve/selfcheck/logs/`。这些路径是本次验证产物位置，不是运行时依赖；任何使用者都可通过上述 selfcheck 命令重新生成。

本次没有正式提交、没有重新运行平台固定案例，也不声称官方分数或排名提升。
