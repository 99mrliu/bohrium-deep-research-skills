# SUBMISSION — formula-source-forensics

## 好任务

论文公式在文本线性化、变量整理和手工复算中经常丢失分式层级、上下标、不可见算子、定义域前提或原文定位；派生公式子集还可能漏项、重复或出现孤儿。本作品解决一个真实、可复核的窄问题：**从出版商 JATS/MathML 保留公式结构与来源，区分符号出现和原文定义，审计派生子集，并在有依据时检查推导、精确代入与量纲**。缺失公式或数据时明确拒绝补造。

## 好作品

Skill 名为 `formula-source-forensics`，仅依赖 Python 3.9+ 标准库。Agent 按五步执行：

1. `scripts/bootstrap.py` 在解析前创建契约完整的 early partial `result.json`，只读取 case 显式声明的材料。
2. `scripts/mathml_forensics.py` 输出结构保真 LaTeX、完整 tree、tokens、符号出现、annotations、source ID/编号/XPath/SHA256、邻近上下文候选，并按唯一严格超集与精确 ID/结构哈希审计 publisher/derived 关系。真实 JATS 的外部 DOCTYPE 被接受，标准 HTML/MathML 命名实体通过固定表离线解析，自定义 ENTITY 声明和未知实体名被拒绝；公式 ID/编号只来自公式容器，避免误用表格或段落标签。
3. `scripts/scaffold_analysis.py` 生成 `workplan.json` 和 source-bound `analysis_skeleton.json`，覆盖每个 publisher 公式、每个符号出现和每个原始契约字段，保持契约声明的字段类型，但不预写科学答案。
4. Agent 阅读真实 `task.md` 与源 XML 上下文，写 `analysis.json`：每个符号的 definition/unit/range/origin/evidence/locator、逐公式解释、可选 zero-form 推导图、可选精确数值/量纲检查。
5. `scripts/finalize.py` 校验来源、XPath、逐字引文、定义规则、解释与公式身份一致性、契约字段类型和推导来源绑定；调用精确代数与 MathML 数值核验器，生成 `result.json`、`formula_report.md`、`formula_catalog.json`、`provenance_ledger.json`、`derivation_check.json` 和 `numeric_check.json`。

公式证据与推导/数值证据相互绑定：推导变量必须有变量表条目，希腊字母可通过 `symbol` 绑定安全表达式名；source ID/结构哈希必须存在于 catalog。`source_explicit.evidence_text` 必须在所引 XML 上下文中真实出现。错误 rewrite、错误单位或代入矛盾是有效 `partial` 科学发现；伪造来源/引文、非法输入和契约类型错误非零退出并保留失败结果。无公式时即使误传 derivation/numeric checks 也不评估、不反推、不填零。

所有示例 XML 以 `.xml.txt` 文本资源交付；解析器按内容识别，兼容运行时原始 `.xml`。包内无二进制、符号链接或第三方依赖。

## 好效果

仅声明实际本地验证，不声称官方案例结果、成绩或基础 Agent 增益。

- **失败复现**：新增 8 项完整性回归在首轮实现上得到 7 失败、1 错误，覆盖脚手架缺失、契约类型未校验、解释/定位串号、伪造引文、上下文缺失、MathML 版式/字符串丢失、纯文本误判 XML、数值核验缺失。
- **合成主分支**：契约完整，3 条 publisher + 2 条 derived 公式，准确检出唯一故意漏项 `eq-energy`，0 orphan、0 duplicate、0 同 ID 结构冲突；F1 的 4 步全部 `exact_verified`，精确数值代入与无量纲检查通过。
- **真实论文烟雾测试**：本地读取 PLOS ONE DOI `10.1371/journal.pone.0254749` 的公开出版商 JATS XML，提取 18 个公式与 17 个符号出现；M12 在合成全 1 速率常数见证下精确得到 `x_1=4`。该测试不是官方案例、答案 key 或科学复现。
- **异常与可靠性**：malformed XML 非零退出并保留 failed result；无公式分支为 `insufficient_evidence`；外部 DOCTYPE 可解析而 ENTITY 被拒绝；纯文本 `a < b` 不再被误判为 XML；结构哈希忽略公式节点外部 tail。
- **回归**：20 项既有 unittest 全部保持通过，覆盖真实 `.xml` 后缀、安全 `.xml.txt`、错误 rewrite、缺 guard、伪造 source/quote、契约类型、非有限值、符号出现/定义区分、数值/量纲错误和未知公式引用。
- **本轮失败复现与修复**：新增 6 项回归在修复前得到 5 失败、1 通过；修复后 6/6 通过，合并套件 26/26 通过。已验证外部 DTD 下 `&nbsp;`/`&alpha;` 的离线解析、未知实体拒绝、公式容器 ID/编号、数组/对象契约脚手架，以及 `C = A*s` 的量纲关系。
- **真实公开来源回归**：PLOS ONE JATS 摘录中的表格标签不再误记为公式编号，行间公式编号 `(1)` 保持正确；完整公开 JATS 仍提取 18 个公式、17 个符号，finalize 为 `partial` 且无验证错误。该结果不是官方案例、答案 key 或科学复现。
- **R4 可接管性与数值边界**：新增 6 项失败优先回归在 69.3333 分版本上全部失败，修复后 6/6 通过，合并套件 32/32 通过。未修改的科学分析脚手架现在保留全部证据并以 `partial`、0 验证错误和 0 退出码交付，不再因空解释变成 `failed`。补充 `ms`/`mM`/`mV` 等 SI 词头量纲、异量纲相减拒绝、负整数精确幂、多子节点平方根、零负幂和 fenced sequence 拒绝；词头不用于数值换算。完整 synthetic 仍为 `success`，无公式仍为 `insufficient_evidence`。

这些证据只证明本地夹具与真实 XML 上的可运行性、结构/来源审计、精确复算和异常处理，不构成正式三案、白板对照、效率提升或真实论文科学复现的证据。
