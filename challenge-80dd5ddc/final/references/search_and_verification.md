# 检索召回与可解释排序

## 1. 定位

`evidence_search.py` 是确定性的候选发现器，不是语义答案器。它不联网、不调用嵌入、不生成答案，也不把词法得分解释为正确概率。最终引用仍必须通过 quote、locator 和当前 SHA-256 审计。

## 2. 检索字段

每个单元分别检查：

- `text`：唯一可 quote 的抽取文本；
- `path`：相对材料路径；
- `search_context`：标题栈、CSV 行上下文、JSON 祖先字段、DOCX 表格行、XLSX 工作表/行上下文；
- `locator`：JSON Pointer、表头、工作表、单元格、页码等原生坐标；
- `heading`：Markdown 标题元数据。

`search_context` 与 `text` 严格分离。查询可以因字段名或上下文命中，但返回的 `text` 不会被上下文污染，quote 仍必须逐字来自 `text`。

## 3. 查询形式与召回

- 大小写折叠和空白归一化只用于检索；
- 英文使用保守词形形式（如复数、`-ing`/`-ed` 的有限还原）；
- 中文连续串在查询侧和文档侧都使用 bigram；单字中文保留单字形式。这样非字面中文短语也能按二元组覆盖率排序，避免只有单字噪声的文本仅凭字数/词频压过真正来源；
- `--match any` 默认要求任一形式命中；
- `--match all` 要求全部去重词项形式均命中，适合实体+属性组合；
- `--per-path-limit N` 可选限制每个文件最多返回 N 条，避免同一文件或历史副本占据全部高排名结果；
- `--exclude-path` 可重复，用于排除已确认无关的目录/文件；
- `--path-contains`、`--format` 可缩小范围。

这些形式可能提高候选召回，也可能引入噪声。Agent 必须读原文判断，不得把检索命中当作证据支持。

## 4. 输出解释

每个 search 包含：

- `query`、`status`、`result_count`、`total_matching_units`；
- `scope`：路径、格式、排除项、match 模式与 `per_path_limit`；
- `selection`：`limit`、`returned`、`matching_but_not_returned` 与 `returned_paths`；
- `match.literal_substring`：原词是否在可引用 text 中；
- `match.normalized_substring_fields`：归一化短语命中哪些字段；
- `match.matched_fields`：原生字段名命中；
- `match.matched_tokens`、`matched_cjk_bigrams`、`token_coverage`；
- `match.match_mode` 与 `semantic_match_claimed: false`。

排序确定性使用分数、路径、规范化 locator、evidence ID。相同输入产生相同结果。`status: empty` 表示当前索引和词法方法未命中，不表示知识库绝对没有该事实；应换实体词、缩写或由实际材料支持的同义词再查，并保留空检索记录。

中文 bigram 的 `matched_cjk_bigrams` 只解释召回原因；引用仍必须从 `text` 连续复制。`selection.matching_but_not_returned` 因 `limit` 或 `per_path_limit` 而大于零时，可调节限额继续查，不应把未返回误写成不存在。

## 5. 推荐检索顺序

1. 行政版本词：版本、有效、作废、替代、current、supersede、release 等实际出现词。
2. 问题中的精确实体、属性、单位和缩写。
3. 字段名/表头/JSON Pointer 线索。
4. 多词 `--match all` 缩小组合条件。
5. 对空结果记录查询、范围与缺口；对冲突查询双方原文，不先入为主选版本。
