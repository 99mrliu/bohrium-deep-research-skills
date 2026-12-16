# SUBMISSION — formula-source-forensics

## 好任务

论文公式经文本线性化后，分式、上下标、不可见算子和来源 ID 很容易丢失；派生公式节点子集还可能漏项、重复或出现孤儿，变量表则常把符号出现误当原文定义。本作品聚焦一个可复核的窄任务：**出版商 MathML 结构保真、精确来源定位、变量定义证据与派生公式目录完整性审计**。它直接服务科研阅读中的“这条公式来自哪里、结构是否完整、派生目录漏了什么、符号定义是否有原文依据”。它不扩张为 SI 数值审计或推导引擎，也不从缺失材料反推公式。

## 好作品

`SKILL.md` 规定触发/不触发、状态律和四步调用：

1. `scripts/bootstrap.py` 在任何公式解析前创建 early partial `result.json`，初始化原 `output_contract` 全部 required fields；只解析 case 中实际声明且存在的 artifacts。
2. `scripts/mathml_forensics.py` 以 Python 3.9+ 标准库结构化转换 MathML，输出 LaTeX、tokens、完整 tree、符号出现、annotations、source ID、公式编号、XPath 和 SHA256。它支持分式、上下标、根式、上下限、括号、表格、semantics 等常见节点；未知节点显式 warning。通过唯一严格结构超集识别 publisher/derived，按来源 ID/唯一结构哈希审计缺项、重复、孤儿和同 ID 结构变化，不按文件名或位置猜。
3. Agent 根据真实任务和上下文写 `analysis.json`，把 `source_explicit`、`context_inferred`、`common_knowledge`、`not_reported` 分开，并为定义和逐公式解释提供精确定位。
4. `scripts/finalize.py` 校验引用、XPath、来源文件、定义出处与 `not_reported`，生成 `formula_report.md`、`formula_catalog.json`、`provenance_ledger.json` 和契约完整的最终 `result.json`。

无公式材料时为 `insufficient_evidence`（契约不支持则 `partial`）；XML 错误非零退出并保留失败结果。输出保留 sources、uncertainties 和 change records。全部 bundle 资源为 UTF-8 文本，无二进制、无第三方依赖、无缓存。

## 好效果

只声明实际合成验证，不声明官方增益或成绩。`examples/run_synthetic_example.sh` 已于 2026-12-16 完整真实运行并读回目检：

- 主合成例得到最终 `success`，9/9 required fields 存在，验证错误/完整性问题均为 0；publisher 2 条、derived 1 条，准确定位故意漏掉的 `eq-energy`，并检出 0 孤儿、0 重复组、0 同 ID 结构冲突。
- 目检报告确认 `eq-energy` 的 `\frac`、`\sqrt`、组合上下标、希腊字母、公式编号、精确 XPath、SHA256 与显式 `InvisibleTimes` 均保留；未定义的 δ 为 `not_reported`，自动 token 未冒充定义。
- malformed XML 分支按预期 exit 2，保留契约完整的 `failed` result 和解析错误。
- 纯文本无公式分支得到空 catalog 与 `insufficient_evidence`，没有反推公式、填零或伪造变量表。

这些结果只证明合成夹具上的可运行性、结构/来源审计和异常分支，不构成正式三案、基础 Agent 对照、效率提升或科学复现的证据。详细命令与实际观察见 `examples/SYNTHETIC.md`。
