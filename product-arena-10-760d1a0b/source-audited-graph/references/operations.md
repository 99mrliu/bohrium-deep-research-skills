# Deterministic operations and failure handling

## 职责边界

**Agent 语义职责**：判断科研对象是否真实出现；识别关系语义、方向、条件和语气；区分本研究与前人工作；做跨篇同一性判断；保留冲突和未报告；回答任务契约字段；提出真实查询。

**脚本确定性职责**：尽早写 partial；哈希输入；抽取/去重段落；按 article-local 身份绑定来源；检查每个 evidence 定位与精确子串；检查 ID、dangling edge、证据模式映射、方向、条件、对齐理由、冲突引用；执行查询；生成五类产物和退出码。脚本不判断科学命题是否真实，也不自动 merge 名称。

## prepare 提取与来源真实性

默认命令：

```bash
python3 scripts/evidence_graph.py prepare --input-dir /input --work-dir /app/work --output-dir /app/output
```

1. 只先读 `case.json`，立刻写 `/app/output/result.json` partial 骨架，再做其他扫描。
2. 递归枚举实际输入文件，记录相对路径、字节数、SHA256；不跟随符号链接。
3. 重点读取 `corpus-manifest.json`、`material.json`、`primary-material.json`、`secondary-material.json`。对 articles/papers/sources/records/items/materials 及嵌套 paragraphs/body/sections/content 做递归提取；也扫描输入根目录 XML 的 JATS `<p>`。
4. 段落需有 `paragraph_id`，或段落上下文中的 `id/@id`，以及 text/#text/content/value。正文空白归一化为单个空格；quote 必须对归一化后的 text 精确匹配。
5. 完全相同 `source_id+paragraph_id+text` 的多文件表示只保留一条，并记录全部文件哈希。相同 source_id 不会跨不同文章自动合并；同定位不同文本会报告 ambiguity。
6. 元数据优先使用当前 article scope，再按 source_id、DOI、title 匹配 manifest。多文章文件的根元数据不继承给子文章；`case.json` 根元数据根本不用于第二篇。无身份的独立记录使用文件名+文章序号并报告 uncertainty。
7. XML 缺 JATS id 时才使用确定性的 `generated-p-0001`，并明确报告；这不是原出版段落 ID，更不是 PDF 页码。若正式案例已有 JATS id，应优先核对其原始 XML。
8. 写 `paragraphs.jsonl`、`source_inventory.json`、`preparation.json`，再次保存仍为 partial 的 result。

已知边界：递归提取面向 JSON/JATS-like 文本，不是任意 PDF 的 OCR/版面恢复器；复杂加密、非 UTF-8、非标准嵌套或缺失正文会进入 uncertainty。没有正文证据时 Agent 必须保持 partial，不得凭根标签生成科研答案。

## output_contract 归一化

支持以下常见形式及其 required 补充：

```json
{"output_contract":{"fields":["answer","unknowns"]}}
{"output_contract":{"fields":{"answer":{"type":"string"},"graph":{"type":"object"}}}}
{"output_contract":{"type":"object","properties":{"answer":{"type":"string"}},"required":["answer"]}}
{"output_contract":{"answer":"string","sources":"array"}}
```

也支持字段列表中的 `name/key/field/id` 对象，以及 contract 自身为 list。properties 与 required 的并集都会出现在 result。类型初值：string `""`、array `[]`、object `{}`、number/integer `0`、boolean `false`、未知 `null`；schema default 优先。它们只是 partial 占位，Agent 用 `result_overrides` 填实质值。`case_id` 始终来自输入原值，status 始终由门禁决定。

## finalize 门禁与退出码

```bash
python3 scripts/evidence_graph.py finalize --input-dir /input --work-dir /app/work --output-dir /app/output
```

- **0**：无双来源不足、图/证据/对齐/冲突错误，且至少 3 个可执行查询；`status=complete`。
- **2**：任一验证错误；`status=partial`，五类产物仍写出，`validation.json.errors` 给出 code/owner/message。
- 查询零结果仅是 warning，不自动令状态 partial；其结果必须带 unknowns/explanation。
- 无第三方依赖、无网络。重复 finalize 会覆盖同名输出，不会修改输入。

常见错误：

| code/情形 | 处理 |
|---|---|
| `bad_quote` | 回 `paragraphs.jsonl` 复制该 source_id+paragraph_id 的连续原文；不要“修正”原文或换段不说明 |
| `evidence_locator` | 使用 prepare 实际存在的成对定位；不要从另一篇借 paragraph_id |
| `dangling_edge` | 补有证据的节点或删除无依据边，并记录真正限制 |
| `claim_evidence_mismatch` | 降低 claim 强度或换正确的直接证据；共现/解释不能作为 direct_fact |
| `alignment_*` | merge 加双篇证据和理由；同名异物改 keep_distinct；无法判别改 uncertain |
| `conflict_items` | 恢复冲突两边并在 item_ids 引用，不能删除不合意结果 |
| `source_hash_mismatch` | 对照 manifest 声明文件与实际 SHA256；不要沿用不可信来源身份 |
| `sources_insufficient` | 检查真实材料/提取失败；缺第二篇时诚实 partial |
| `queries_insufficient` | 至少添加三个对当前任务有意义的查询并重新执行 |
| `preparation_missing` | 先对同一 input/work/output 运行 prepare |

## 人工复核清单

1. 对比 inventory 与 manifest：每篇 DOI/title/authors/license 独立，第二篇绝不是根第一篇；SHA256 是实际文件值。
2. 抽查每类 claim：数值、方向、样品、剂量、温度、任务和数据范围均未跨篇拼接。
3. 检查 reported_prior_work 的 attribution，检查 interpretation/hypothesis 的限定语。
4. 检查 merge 的明确定义证据；检查同名异物仍有两个节点；检查 uncertain 的理由。
5. 检查 conflict 引用的两个对象仍在 graph；未报告仍出现在 uncertainty/result_overrides。
6. 打开 queries.json 的每个 subgraph 和 evidence；零结果解释没有否定科学存在性。
7. 只有 `validation.json.status=complete` 且 `errors=[]`、进程退出 0 才报告 complete。

## 本地合成回归

```sh
scripts/run_example.sh --success-only   # finalize 预期 0
scripts/run_example.sh --bad-quote-only # 被测 finalize 预期 2；runner 验证后自身 0
scripts/run_example.sh all              # 两者都运行
```

运行器从自身位置解析路径，可从任意 cwd 调用。输出均在 `examples/synthetic/generated/`。所有数据与输出都是 SYNTHETIC / 合成示例，不构成正式案例、官方分数或基础 Agent 对照。
