# SUBMISSION

## 好任务

科研资料交接中，最危险的问题不是“文件没搬完”，而是来源、字段和版本看似完整却无法复核：同内容异名被重复入库，同名不同内容被覆盖，伴随表中的作者/项目被无定位地抄入清单，冲突被多数 vote 或最新时间掩盖，文件名和 mtime 被误当成版本事实。这个问题值得做，因为错误会破坏后续数据复用、合作交接与科研可信度。

本作品选择“字段级证据约束的科研资料入库与检索”这一明确问题，把内容身份、字段出处、冲突/未知和证据检索连成可执行流程。版本管理服务于证据链，不把单纯版本链或归档打包当作核心。

## 好作品

`evidence-bound-ingest` 是 Python 3.10+ 标准库 Skill，无网络、第三方包或外部账号依赖。主命令：

```bash
python3 /skills/weekly-skill/scripts/ingest.py --input /input --work /app/work --output /app/output
```

关键流程：

1. 递归盘点真实材料，排除根目录任务控制文件；记录路径、NFC 键、大小、mtime、权限和流式 SHA-256，符号链接与失败逐项留痕。
2. 以内容寻址复制不同内容，临时文件加 `os.replace`，不移动源文件、不覆盖不同内容；同哈希路径全部登记，别名不重复复制。
3. 从 CSV/TSV/JSON 伴随记录逐字段保存原名、原值、来源路径和定位；只在显式路径/唯一文件名匹配时挂接，冲突保留全部竞争值，未知为 `null+reason`。
4. 显式行政替代语句生成带 locator 的已证实版本边；文件名规范化与 mtime 只产生未证实候选，多父、环和歧义不自动修复。
5. 为可解码文本建立行号索引，提供大小写不敏感子串检索；未支持格式明示未索引。可选 `agent_updates.json` 合并有证据定位的 QA 与合同值。
6. 输出 catalog、metadata ledger、relations、search index、operations、issues、audit、HANDOFF、result 和 library；独立 verify 重算哈希并检查库覆盖、定位与合同。

`SKILL.md` 写明评测合同、预算内先落盘、partial 规则和保留字防护；`references/field-dictionary.md` 给出字段语义及 E0–E4 证据等级；`examples/` 提供标明合成的真实运行输入和文本输出。

## 好效果

仅报告本地合成示例实际结果，**没有平台分数，也未做或虚构基础 Agent 对照**。

- 合成主例实际入库 7 条材料路径、6 个不同内容对象；识别 1 个 exact alias。
- 生成 14 条带定位的字段断言，保留 `project=P-042` 与 `P-043` 的冲突，没有投票或猜值。
- 识别 1 条行政证据版本边及 1 条明确未证实候选；结果因冲突和未决 `project_code` 诚实标为 `partial`。
- 实际执行大小写混合检索 `alpha SIGNAL`，得到 3 条源材料命中及行号。
- 独立 verify 的 6 类检查全部通过；第二次 ingest 前后库对象均为 6 个，稳定证据文件与规范化 catalog 一致。
- 另一个不匹配元数据/保留字边界例产生 0 条错误挂接，状态为 `partial`，列出 `unmatched_metadata_row` 与 `reserved_contract_field`，核心 `status` 未被覆盖。

已知限制：不假装解析 PDF/Office/二进制，不做 OCR、压缩包展开或长期归档签名；行政备注只做可定位声明验证，不验证签章权限；启发式候选可能误提或漏提；大型元数据/索引使用内存，哈希与复制为流式。上述边界均在交付文档和输出原因中公开。
