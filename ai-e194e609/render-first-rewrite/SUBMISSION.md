# 好任务

本任务把科研改写约束在“编号且黄色高亮”的 Word 段落，交付完整逐段替换稿、保真核对表与 revised DOCX。目标集合由文档实际标记决定，不用固定案通常 8 个或公开案 9 个先验补段。原文件 SHA256、严格目标集合校验和失败非零退出用于防止错版回写与静默漏段。

# 好作品

- `SKILL.md` 定义 `/input`、`/app/work`、`/app/output` 契约、`/skills/weekly-skill` 加载入口、模型/随机设置记录和四种状态。
- `scripts/docx_rewriter.py` 仅用 Python 标准库，实现 `extract`、`apply`、独立 `audit`。回写保留 XML 结构；逐段 canonical XML、包条目字节和目标文本回读构成确定性审计。
- `references/docx_handling.md` 记录缺失标记、多 run、复杂域、文本框、修订、锁定内容和部分完成的保守处理，并明确结构审计不等于语义保真。
- `examples/synthetic/` 的输入材料与 draft 均标明“合成示例”。三段替换分别减少机械重复和过度推断，保留 `42/18/[1]`、`2024/3/[2-4]`、`12/[5]` 及研究状态。

# 好效果

在 `skill/` 目录实际执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/run_synthetic.py
```

脚本在自动清理的临时目录构造 7 段 DOCX，依次真实调用 `extract`、`apply`、`audit`，然后执行缺少 E02 的失败用例。最终运行记录为：

- 提取目标恰为 E01、E02、E03；E01 跨多个 run，原文与高亮文本均被记录。
- 成功用例三个命令退出码均为 0；3 个 replacement 全部精确回读。
- 4 个非目标段（含无编号段、E04 未高亮段、无编号黄色段）canonical XML 全部不变。
- ZIP 条目列表不变，除 `word/document.xml` 外所有条目字节不变；独立审计与 apply 内审计一致。
- 缺少 E02 的 apply 退出码为 2，写出 `status=partial`，错误列出缺失 E02，且不生成 revised DOCX。
- 最终只在 `examples/synthetic/output/` 保留 `result.json`、`roundtrip_audit.json`、`case.json`、`run_record.json` 四个 UTF-8 文本；临时 DOCX 未保留。
- 再次完整运行合成脚本退出码为 0，四个保留输出与上一轮逐字节一致。最终静态检查通过：bundle 恰为 11 个 UTF-8 文件，JSON 均可解析、Python 均可内存编译，frontmatter 仅 `name/description`，无 README、DOCX、`__pycache__`、符号链接或本机绝对路径。

实际输出显示原输入 SHA256 为 `7c9f225428cccad6c2e28a8dc3bcc63cf66e1fd99a84d7b012a2320804355bf2`，合成 revised SHA256 为 `3cd9edfc6894c3afb456e268acd0d8dc565a181c3daaf8ee787384d50e9559b6`。局限也写入输出：未用真实 Word 样本验证复杂结构，且语义保真仍需人工复核。
