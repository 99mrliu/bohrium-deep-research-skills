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

Hit 列出 matched terms、各字段分数、最佳字段 snippet、标准化字符范围和 path/hash。snippet 是标准化后的抽取文本，最多约 420 字符，可能含省略号；引用时必须回到同哈希来源核对。标准化空白后换行定位不再等同原 PDF 页码或物理坐标。

## 同义词与零命中

只加载显式 `synonyms.json` 的等价组；每个尝试的 from/to 都进入 query plan。不会凭命中生成同义关系或事实。每组扩展有数量上限，避免爆炸。

零可见命中必须保留 `tried_forms` 和 `broadening`：检查全字段与 auto、去疑问词、使用独特实体/数字/精确短语、查看版本或重复屏蔽、检查抽取失败。若存在 suppressed candidate，建议先审阅关系再开启开关。零命中不是“不存在”的证明；误命中也不是答案。

## 批注定位与卡片回链

结构化批注从输入 JSON/JSONL 内的 `note + quote/locator` 记录中自动发现，也可用 `--annotations`、case 的 `annotations` 相对路径或输入目录的 `annotations.json(l)` 提供。支持 `path`/`source_path`/`document`/`document_id`、`quote`/`target_text`/`highlight`、`note`/`comment`/`annotation`/`margin_note`、`type`、`color`、`tags` 与声明 `locator`。

定位顺序是源抽取正文原样查找、NFKC+casefold+空白折叠查找；JSON 来源另记包含 quote 的 JSON pointer（最多 20 个）。命中时记录 raw 字符起止、行列、标准化范围（若有）、约 200 字上下文和声明 locator；`offset_basis` 明确说明这是抽取正文，不是 PDF 页面坐标。来源定位容忍 `./`、反斜杠、绝对 `source_path`，并仅在文件名唯一时按 basename 回退；声明 hash 比对忽略大小写及可选 `sha256:` 前缀。无 quote、正文找不到或来源文件未抽取时，批注/卡片仍保留，locator 为 `unresolved`，声明页码/section 仍可见。声明 `source_sha256` 不匹配标为 `mismatch`；未声明记 `not_declared`；来源未抽取记 `source_not_extracted`。这些情况只产生 `annotation_issues` 和 `limits`，**不阻断 build/finalize，也不删除卡片**；不得把它们写成已核验位置/来源。

卡片 claim 只保留原始短 note；`annotation_id`/`card_id` 在未显式提供时由稳定字段哈希生成。文档、命中、答案 evidence、卡片通过 ID 回链：卡片 → 批注 → path/source_document/sha256/quote/locator。答案脚本只校验 snippet 是否本题可见，并原样复制 hit 中的回链 ID；语义仍由 Agent 审读。

## 只读复用与变更哈希链

`query --library-dir` 先按 `index_manifest.json.artifacts` 校验 documents/index/annotations/knowledge_cards 哈希，再在内存中的 documents 与过滤后的 postings 上执行同一检索。引用来源文件不必仍可访问；库内任何文件都不写入，`--output` 指向库内会报错。标签按真实 tags token 过滤，实体在全字段找，日期从材料正文/元数据识别；过滤 miss 是检索范围问题，不等于原文没有。

变更事件去掉封装字段后规范化为 `{事件..., "sequence": n, "previous_hash": 前一项 event_hash}`，对 UTF-8 canonical JSON（`sort_keys=True`、紧凑分隔符）计算 SHA-256 即 `event_hash`。build 的早期 partial、失败记录与完成记录都重新封链；finalize 替换自己的旧事件后重新封链。只读 query 不写库，但输出 `change_record` 在库链有效时延续末项的 `sequence`/`previous_hash`/`event_hash`；若链损坏，`change_record_integrity` 给出 `valid=false` 与问题，仍允许只读检索。

## 重复与版本

- 重复：仅按源文件完整字节 SHA-256 归组；目录层级较浅者作为稳定 canonical，其他标 `duplicate_of`。这是物理重复识别，不做语义合并。
- 版本：优先 `relations.json` 的 `versions:[{group,paths,current}]` 显式声明。无声明时，仅对同目录同前后缀的保守 `vN`/`verN`/`versionN` 文件名模式推断当前版本；记录推断来源。
- 默认仍计算所有匹配，再把 duplicate/superseded 候选放入 `suppressed_hits`。问题或 UI 可分别开启 include_duplicates/include_superseded。开启旧版只表示允许浏览，不表示旧版内容仍有效。

## 最低验收

至少验证：英文问题命中正确文档；显式英式/美式同义词扩展；中文 bigram 命中；默认版本/重复屏蔽及开启后的差异；真正零命中；一个无关单词命中仍 unanswered；snippet ID 伪造时 finalize 非零；PDF 跳过或失败仍 partial；异常来源/旧哈希批注保留为 warning；卡片与答案证据回链一致；saved-library query 前后库逐字节不变；哈希链可复算且 query 正确续链；源哈希不变；重复运行/定稿产物一致。
