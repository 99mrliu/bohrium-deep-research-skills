# 来源身份与 evidence unit 字段规范

本规范只规定可核验的数据结构，不提供任何科研事实。示例标识均为“合成示例 / synthetic, illustrative”。

## 1. 题录 records

`identity_audit.py --records records.json` 接受数组或 `{ "records": [...] }`。每条记录建议使用：

| 字段 | 必需 | 含义 |
|---|---:|---|
| `record_id` | 是（缺省时脚本仅临时编号） | 数据库内稳定标识；正式使用应显式提供且唯一 |
| `source_database` | 建议 | 实际检索平台或数据库，不写未经访问的名称 |
| `doi` | 视材料 | 原始 DOI 字符串；缺失用 `null`，不得猜补 |
| `title` | 是 | 当前题录原始题名 |
| `authors` / `year` / `journal` / `publication_type` | 建议 | 仅填写实际获得的字段；缺失不视为一致 |

DOI 规范化包括 NFKC、去 `doi:`、识别 `doi.org`/`dx.doi.org` URL、URL 解码、去末尾句读和小写化。脚本检查 `10.<4—9 位数字>/<非空后缀>`，不访问网络，也不证明 DOI 真实注册。

- **同 DOI**：逐字段比较实际提供的题名、年份、期刊、作者、类型；不一致产生 `same_doi_metadata_conflict`。脚本不会擅自选取“较可信”的值。
- **同规范化题名、不同或缺失 DOI**：只产生 `same_title_different_or_missing_doi` 候选冲突，须查出版社页面或原文。
- **近似题名**：不计算相似度、不自动合并。题名相同也不等于身份相同。
- 输出 `identity_status` 为 `clear`、`incomplete`、`metadata_conflict` 或 `invalid`。`incomplete` 表示身份字段不全，不等于真实或虚假。

## 2. 来源目录 sources

`evidence_verify.py --sources sources.json` 接受数组或 `{ "sources": [...] }`：

| 字段 | 含义 |
|---|---|
| `source_id` | 证据使用的稳定来源标识，唯一 |
| `record_ids` | 可选，对应题录标识；重复题录可指向同一来源，但不得重复计算研究数 |
| `file_name` | 真实原始文件名，不含目录；例如 `paper.pdf`。证据中的 `source_file` 必须逐字相等 |
| `text_path` | 实际 UTF-8 文本路径。相对路径以来源目录 JSON 所在目录为基准；可指 `pdftotext` 生成的文本 |
| `availability` | `full_text`、`abstract_only`、`unavailable` 三选一 |
| `metadata_status` | `clear` 或 `metadata_conflict`；后者表示身份冲突尚未解决 |

PDF 与提取文本可以不同名：`file_name` 保持真实 PDF 名，`text_path` 指向工作目录中的提取文本。不能把模型生成的摘要冒充提取文本。脚本只读取本地 UTF-8 文本，不联网、不调用 OCR，也不改写原文。

## 3. 待验证 evidence unit

输入为数组或 `{ "evidence": [...] }`，每条字段如下：

| 字段 | 含义 |
|---|---|
| `evidence_id` | 唯一证据标识 |
| `claim_id` | 对应关键论断标识；综合时必填 |
| `claim_strength` | `strong`、`qualified`、`hypothesis` |
| `source_id` / `source_file` | 来源目录标识与真实文件名 |
| `quote` | 来源文本中的逐字连续子串；不得翻译、拼接、改标点或归一化空白后冒充原文 |
| `locator.page` | 可选页码，从 1 开始；文本页由 U+000C 换页符确定 |
| `locator.start` / `locator.end` | 可选预期字符位置；`start` 为 0 基，`end` 为开区间 |
| `locator.section` | 可选章节说明，不能替代 quote 或字符/页定位 |

脚本执行精确子串查找，输出所有必要定位：`start`、`end`、`offset_unit=unicode_codepoint`、实际 `page`、匹配次数与 `verification_status`。字符 offset 不是 UTF-8 字节 offset。重复 quote 必须靠 `start` 或 `page` 消歧；给定 locator 与计算值不符即失败。

## 4. 可得性、身份与论断强度

| 情形 | 允许的证据状态 | 论断限制 | 必须进入 uncertainty 的内容 |
|---|---|---|---|
| `full_text` + `clear` | quote 通过后可 `verified` | 是否 `strong` 仍由研究质量、直接性和一致性决定 | 实际偏倚、间接性、冲突与空白 |
| `abstract_only` | 只能验证摘要文本 | 禁止 `strong`；仅 `qualified`/`hypothesis` | evidence_id、全文缺失及不可判断的方法/数据/偏倚 |
| `metadata_conflict` | 可验证已有文本，但身份冲突仍未消失 | 禁止 `strong` | evidence_id、冲突类型与人工核验需求 |
| `unavailable` | 不得形成 verified evidence unit | 不作来源内容断言 | 获取尝试、缺失原因及对筛选/综合的影响 |

“quote 通过”只证明文字位置，不证明题录真实、方法可靠或结论正确。结论强度还受质量评价与跨研究冲突限制。

## 5. result.json 核心字段

- `case_id`：逐字等于输入。
- `status`：`complete`、`partial` 或 `failed`。
- `sources`：来源目录；`evidence`/`evidence_matrix`：验证后的单元。
- `claims`：至少含 `claim_id`、`text`、`claim_strength`、`evidence_ids`。
- `uncertainty`：冲突、偏倚、可得性、失败与研究空白；`partial`/`failed` 必须非空。
- `change_records`：实际人工或脚本处理变更，不虚构模型、平台或评测记录。
- `output_contract` 中的其他字段：原键名保留；无法推断时骨架先写 `null`，完成前必须显式填写。禁止以“不认识”为理由删字段。

`review_input.json` 的可复用结构见 `../examples/review_input.json`；其中问题拆解、检索、两轮筛选、质量评价和 claims 都由 Agent 根据实际材料填写。`build_review.py` 只排版这些内容，并合并验证器要求的不确定性。
