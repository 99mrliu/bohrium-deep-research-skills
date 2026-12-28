# SUBMISSION — formula-source-forensics

## 好任务

论文公式在文本线性化、变量整理和手工复算中经常丢失分式层级、上下标、不可见算子、定义域前提或原文定位；派生公式子集还可能漏项、重复或出现孤儿。本作品解决一个真实、可复核的窄问题：**从出版商 MathML 保留公式结构与来源，区分符号出现和原文定义，审计派生子集，并在有依据时检查推导与代入**。缺失公式或数据时明确拒绝补造。

## 好作品

Skill 名为 `formula-source-forensics`，仅依赖 Python 3.9+ 标准库。Agent 按四步执行：

1. `scripts/bootstrap.py` 在解析前创建契约完整的 early partial `result.json`，只读取 case 显式声明的材料。
2. `scripts/mathml_forensics.py` 输出结构保真 LaTeX、完整 tree、tokens、符号出现、annotations、source ID/编号/XPath/SHA256，并按唯一严格超集与精确 ID/结构哈希审计 publisher/derived 关系。
3. Agent 阅读真实 `task.md` 和源 XML 上下文，写 `analysis.json`：每个符号的 definition/unit/range/origin/evidence/locator、逐公式解释、可选 zero-form 推导图与数值样本。
4. `scripts/finalize.py` 校验来源、XPath、定义规则和契约字段，调用 `derivation_core.py`/`expr.py` 检查精确代数、非零前提、定义域、近似与极限见证，生成 `result.json`、`formula_report.md`、`formula_catalog.json`、`provenance_ledger.json` 和 `derivation_check.json`。

公式证据与推导证据相互绑定：推导变量必须有变量表条目，推导 source 的 `formula_id` 必须存在于 catalog。错误改写是有效 `partial` 科学发现；伪造来源、非法输入和契约错误非零退出并保留失败结果。无公式时即使误传 derivation 也不评估、不反推、不填零。

所有示例 XML 以 `.xml.txt` 文本资源交付；解析器按内容识别，兼容运行时原始 `.xml`。包内无 `.xml`、`.jsonl`、`.log`、二进制、符号链接或第三方依赖。

## 好效果

仅声明实际合成验证，不声称官方案例结果、成绩或基础 Agent 增益。最终合成主分支得到 `success`：9/9 required fields，3 条 publisher + 2 条 derived 公式，准确检出唯一故意漏项 `eq-energy`，0 orphan、0 duplicate、0 同 ID 结构冲突；`δ` 保持 `not_reported`。F1 推导的 4 步全部 `exact_verified`，代入中间值为 0。malformed XML 分支 exit 2 且保留 failed result；无公式分支为 `insufficient_evidence`。8 项回归覆盖安全后缀、运行时 `.xml`、错误 rewrite、缺非零前提、伪造 source ID、非有限值与符号出现/定义区分。重复运行产物逐字节一致。

这些证据只证明合成夹具上的可运行性、结构/来源审计、精确复算和异常处理，不构成正式三案、白板对照、效率提升或真实论文科学复现的证据。
