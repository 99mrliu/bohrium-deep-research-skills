# 检索、评分与验收规则

## 字段与索引

每份抽取文本成为一个 document，保留 `body/title/path/metadata/tags` 五类可检索字段。`body` 是真实抽取文本；JSON 展开为带 `$` 路径的行，CSV 保留 `source_row`，HTML 只取可见文本并忽略 script/style。源文件 SHA-256 是证据身份的一部分。

Python 与浏览器均从 documents 的全文及元数据建立倒排索引；没有 SQLite。标准化为 Unicode NFKC、casefold（浏览器是近似的小写转换）、连续空白折叠。索引分两类：

- `token`：ASCII 字母数字词（允许内部 `_`/`-`）及 CJK 单字；默认去查询停用词。
- `cjk_bigram`：每个连续 CJK 序列的相邻二字；单字没有 bigram。
- `exact`：不依赖倒排表，对所选字段做标准化后的字面短语查找。

`auto` 合并 exact、token 和 CJK bigram；`exact`、`token`、`cjk_bigram` 可单独选择。`index_manifest.json` 记录实际 term/posting 数、每文档字段长度、索引和 documents 哈希；`index.json` 是可复核 postings 本体。

## 评分（解释相关性，不是真值概率）

对字段 `f`、词项 `t`：

`IDF = 1 + ln((N + 1)/(df + 1))`

token/bigram 贡献为 `field_weight × IDF × (1 + ln(tf))`。字段权重：body 10、title 14、path 4、metadata 5、tags 8。auto 的 exact 每出现一次贡献 `3 × field_weight`。另加 `5 × 查询 token/bigram 覆盖比例`。默认最低分为 2.0，问题可设置 `min_score`；当前浏览器交互也采用 2.0。分数只用于排序和可解释召回，不得表述为答案置信度。

Hit 列出 matched terms、各字段分数、最佳字段 snippet、标准化字符范围和 path/hash。可见与屏蔽候选均有 `score_explanation`：`field_contributions[]` 给出字段、字段权重、逐词项 kind/tf/df/IDF（或 exact occurrences）及贡献，`query_term_coverage` 给出覆盖率与最多 5 分的覆盖加分，`total_score` 与 hit 分数一致。可见 hit 的 `matched_terms` 保留所有字段的 `kind:term`，`snippet_matched_terms` 只表示最佳 snippet 字段实际定位到的词项。分数只用于排序，不是答案置信度。

snippet 是标准化后的抽取文本，最多约 420 字符，可能含省略号；引用时必须回到同哈希来源核对。标准化空白后换行定位不再等同原 PDF 页码或物理坐标。finalize 会按 locator 重算源字段切片与 snippet ID，并核对 document/path/source_path/SHA-256/field，拒绝被篡改的报告证据。

## 同义词与零命中

只加载显式 `synonyms.json` 的等价组；每个尝试的 from/to 都进入 query plan。不会凭命中生成同义关系或事实。每组扩展有数量上限，避免爆炸。

零可见命中必须保留 `tried_forms` 和 `broadening`：检查全字段与 auto、去疑问词、使用独特实体/数字/精确短语、查看版本或重复屏蔽、检查抽取失败。若存在 suppressed candidate，建议先审阅关系再开启开关。零命中不是“不存在”的证明；误命中也不是答案。

## 重复与版本

- 重复：仅按源文件完整字节 SHA-256 归组；目录层级较浅者作为稳定 canonical，其他标 `duplicate_of`。这是物理重复识别，不做语义合并。
- 版本：优先 `relations.json` 的 `versions:[{group,paths,current}]` 显式声明。无声明时，仅对同目录同前后缀的保守 `vN`/`verN`/`versionN` 文件名模式推断当前版本；记录推断来源。
- 默认仍计算所有匹配，再把 duplicate/superseded 候选放入 `suppressed_hits`。问题或 UI 可分别开启 include_duplicates/include_superseded。开启旧版只表示允许浏览，不表示旧版内容仍有效。

## 最低验收

至少验证：英文问题命中正确文档；显式英式/美式同义词扩展；中文 bigram 命中；默认版本/重复屏蔽及开启后的差异；真正零命中；一个无关单词命中仍 unanswered；snippet ID 伪造时 finalize 非零；真实 ID 配合篡改 snippet 正文也非零；PDF 跳过或失败仍 partial；源哈希不变；重复运行产物一致。`scripts/selfcheck.py` 将上述核心路径压缩为可复跑的四个用例并保留真实日志与 `verification_summary.json`。
