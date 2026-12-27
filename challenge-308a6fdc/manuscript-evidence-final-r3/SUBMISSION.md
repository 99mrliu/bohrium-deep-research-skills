# SUBMISSION — manuscript-evidence-final

## 好任务

科研写作的失败往往不是“写不出来”，而是稿件看似完整，关键论断却超出证据：直接转写改了单位或样本量，派生指标算错，观察证据被写成因果，引用只出现在段尾却不支撑该句，摘要与结果口径不一致，冲突在成稿中消失，修改后无法复核。

本作品聚焦一个真实且可独立验证的环节：**以论证地图组织完整稿件，再把关键论断绑定到精确证据、推理桥梁、范围和限制，最后机械检查结构、引用、数值和修改记录。** 它不试图替代完整论文系统或领域评审。

## 好作品

- `SKILL.md` 给出触发/近邻不触发、真实材料读取、900 秒/64 请求预算、honest partial、原 output_contract 保全和“先成文、后审计”的工作流。
- `scripts/audit_evidence.py` 仅依赖 Python 3 标准库。保留最高分方向的精确 quote/行锚、当前 claim 内数字/单位检查和 Decimal 安全派生复算；新增与写作质量直接相关的检查：
  1. `alignment` 四要素，强制 Agent 写明主张、证据、推理和限制；
  2. direct/derived/interpretation 与推理标签的类型冲突；
  3. 实际 Markdown 必需章节和按正文标记计数的逐章节覆盖；
  4. claim 引用键、引用登记、References 条目、登记元数据对应与核实状态；
  5. 结构化 change_records、真实前后文、after 正文落点、类型、位置和关联 claim 校验。
- 派生表达式使用 AST 白名单，无 eval/exec；strict 发现 partial 退出 2 且仍保存 `audit.md`、`audit.json`、`result.json`；操作性错误退出 3。
- `references/` 提供论证、专业语言、章节、引用、修改记录、schema 和限制说明。语义蕴含始终标为未由机械审计证明。
- `examples/` 是明确标注的合成全文示例，不是预制正式答案。`output/` 保存实际运行输出和回归报告。
- `scripts/run_tests.py` 可重复执行端到端、失败复现、回归和字节确定性验证。

## 好效果

仅报告本机合成软件测试，不声称平台固定案例得分或相对基础 Agent 的提升：

1. **端到端**：完整合成稿实际运行 strict 审计退出 0；6/6 claims、7/7 必需章节、1 个引用键、2 条修改记录，errors=0、warnings=0、missing_result_fields=0，`result.status=complete`、`partial=false`。n=12/n=11 冲突仍保留在 uncertainty。
2. **失败与回归**：`scripts/run_tests.py` 实际运行 22/22 通过。覆盖派生错误、危险表达式、因果夸大、章节缺失、引用错配、未登记/未核实引用、修改记录错引、after 未落入正文、畸形 claim id、合同缺项、alignment 缺失/类型冲突、claim 跨章节错位、正文实际覆盖不足、References 元数据错配和“不能从其他 claim 借数字”的直接数值回归。第三轮先在未改脚本的 67.67 基线上复现 2 项漏报，再修复并全量复跑。
3. **确定性**：相同输入与路径重复运行，`audit.json`、`audit.md`、`result.json` 逐字节一致；报告保存两次 SHA256。
4. **产物目检**：合成主稿具备完整章节、可编辑 Markdown、引用条目、数据可得性和两条前后文修改记录；审计报告逐条列出论断状态与 uncertainty。软件测试不等于科学有效性证明。

## 版本依据与边界

本版本延续 `evidence-ledger` 方向，以本地 `308a6fdc__final-r2`（平台 attempt **184619 = 67.67**）为第三轮基线，只增加可复现的小幅检查，没有更换方案。历史 attempt 166276 = 63.3333、166277 = 61.3333；本轮不重新声称已取得其原始 raw_messages 或 bundle。

当前不直接读取 PDF/OCR/Office，不做单位换算、量纲分析、统计设计、外部 DOI 真实性验证或因果识别；机械检查不证明语义支撑。References 元数据检查是规范化文本对应，不证明文献真实，也不能替代作者格式转换。GitHub 目录由维护者统一发布，本包 `GITHUB_URL.txt` 指向本轮目标公开位置。
