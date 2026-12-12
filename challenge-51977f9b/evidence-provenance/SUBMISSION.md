# evidence-provenance 提交说明

## 好任务

系统性综述的可复核性不仅取决于筛选记录，还取决于两个上游事实：不同数据库中的题录是否指向同一研究，以及综述论断是否能回到所引原文的确定位置。题录元数据冲突、重复研究重复计数、摘要证据被写成强结论、引用只有文献名而无原文位置，都会使后续质量评价和综合失去可靠输入。

本作品聚焦来源身份与证据定位，适用于系统性综述、系统筛选、证据综合和需要证据矩阵的选题评估。它不用于单篇翻译、论文润色，也不把题录内部一致性误称为 DOI 注册真实性或研究结论真实性。

## 好作品

Skill 入口为 `SKILL.md`，仅依赖 Python 3 标准库。平台将 bundle 安装到 `/skills/weekly-skill` 后，读取 `/input/case.json`、`/input/task.md` 和实际科研材料，在 `/app/work` 保存中间结果，在 `/app/output` 交付 `result.json`、`review.md` 与检查报告。

运行顺序如下：

1. `scripts/result_tool.py init` 动态读取 `output_contract`，立即生成含 `case_id` 和全部契约字段的 `partial` 保底结果；已有结果默认不被覆盖。
2. Agent 根据真实任务拆解研究问题，记录逐数据库的完整检索式、字段、日期、限制、命中与意图，并在筛选前固定纳排条款。
3. `scripts/identity_audit.py` 规范化 DOI，报告同 DOI 元数据冲突及同题名不同或缺失 DOI 的候选冲突；不凭模糊题名自动合并。
4. Agent 完成题录与全文两轮筛选，逐条保留条款、理由、判定人和全文可得性。
5. `scripts/evidence_verify.py` 对实际 UTF-8 提取文本执行逐字连续子串验证，输出 Unicode 码点 offsets 与由换页符确定的页码；仅摘要和身份冲突会限制论断强度。
6. Agent 按研究设计完成逐维度质量评价，区分材料事实、推断和无法确定项，并保留冲突证据与研究空白。
7. `scripts/build_review.py` 只排版 Agent 提供的内容，`scripts/result_tool.py validate --promote` 只有在契约、来源、定位、证据链接和限制说明全部通过后才写入 `complete`。

可运行的合成示例：

```bash
python3 /skills/weekly-skill/examples/run_example.py \
  --output-dir /app/work/example-run
```

示例、虚构 DOI 和文本均标注为“合成示例 / synthetic, illustrative”，不是正式测试答案。字段定义见 `references/provenance-schema.md`，检索、筛选、质量和综合协议见 `references/review-protocol.md`。

## 好效果

本地已真实执行端到端合成示例并目检 `review.md` 与 `result.json`：4 条虚构题录完成身份审计，2 条 evidence unit 完成精确 quote、页码与 offsets 验证，最终 48 项检查全部通过，自定义契约字段得到保留。错误 quote 的负例返回退出码 2；同 DOI 元数据冲突与同题名不同 DOI 的负例同时被识别并返回退出码 2。

这些结果证明提交脚本的约定与异常路径可运行，不构成对平台固定案例、基础 Agent 对照或综述科学正确性的预先声明。正式增益由平台在相同案例与条件下评测。

方法边界：脚本不联网核验 DOI 注册；PDF 需使用环境已有工具提取为 UTF-8 文本，扫描件无文本层时诚实降级；offsets 是 Unicode 码点位置而非 UTF-8 字节位置。精确 quote 通过只证明定位一致，不单独证明研究质量或因果结论。
