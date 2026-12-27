# 运行、数据格式与验证

## 环境与路径

仅使用 Python 3 标准库，无网络、无第三方依赖、无凭据访问。规则默认路径由脚本相对自身定位到 `../references/defense_patterns.json`，不依赖机器绝对路径。官方 Harness 中工作目录为 `/app/work`，结果为 `/app/output`。

查看帮助：

```sh
python3 <SKILL>/scripts/defense_diagnostics.py --help
python3 <SKILL>/scripts/defense_diagnostics.py scan --help
python3 <SKILL>/scripts/defense_diagnostics.py finalize --help
```

## scan

```sh
python3 <SKILL>/scripts/defense_diagnostics.py scan \
  --case /input/case.json \
  --draft /input/materials/<draft> \
  --out /app/work/scan.json
```

可选 `--patterns` 用于显式指定同一格式的规则文件；通常不需要。scan 输出：

- `case_id`、原稿 SHA-256；
- `paragraphs`：段落原文、全局字符 offsets、句 ID；
- `sentences`：保守中英文分句、原文、全局 offsets、保护标记；
- `candidates`：稳定的 `candidate_id`、类别、原文、段落/句/offsets、风险、所需材料核查、locked/protected 上下文；
- `deletion_recommended=false`：强调没有自动删除或自动改写。

offsets 是 Python Unicode 字符串的 `[start, end)` 区间。分句不把段间空白吞入句子，但不会规范化原稿。小数点、常见英文缩写及中英文句末标点采用保守处理；Agent 仍应目检定位。

同一候选区间内出现多类信号时合并为 `secondary_observations`，避免要求互相重叠的冲突改写。每个候选仍需覆盖该区间内的全部次级诊断。

## revision.json

最小结构：

```json
{
  "case_id": "与 case 一致",
  "status": "success",
  "decisions": [
    {
      "candidate_id": "C0001",
      "decision": "retain",
      "before": "与 scan.original 逐字一致",
      "rationale": "为何保留；说明科学功能与材料判断",
      "evidence": [
        {"source": "materials/research_notes.md", "quote": "材料中的逐字片段"}
      ]
    },
    {
      "candidate_id": "C0002",
      "decision": "rewrite",
      "before": "候选原文",
      "after": "完整替换文本",
      "rationale": "为何能无损精简",
      "evidence": [
        {"source": "materials/research_notes.md", "quote": "支持改写的逐字片段"}
      ]
    },
    {
      "candidate_id": "C0003",
      "decision": "delete",
      "before": "候选原文",
      "after": "",
      "rationale": "为何整个区间均无必须保留的信息",
      "evidence": [
        {"source": "materials/research_notes.md", "quote": "支持删除判断的逐字片段"}
      ]
    }
  ],
  "uncertainties": []
}
```

要求：

- scan 中每个 candidate_id 恰好出现一次，不允许未知或重复 ID；
- 每项都有 `decision`、非空 `rationale` 和至少一条可回查的 `source+quote`；
- `retain` 的 after 省略或等于 before；`rewrite` 的 after 非空且不同；`delete` 的 after 省略或为空；
- 所有候选保留或没有候选时，顶层增加非空 `no_change_reason`；
- 可选 `revised_text` 必须与按候选区间应用 after 后的全文相同，用于交叉检查；整段删除产生的多余空段会先折叠再比较，其余任何差异仍验证失败；
- `status` 为 `success` 或 `partial`。只要 uncertainties 非空就强制 partial；显式 partial 而 uncertainties 为空属于验证失败。

### 规则未命中的补充改动

完整通读后发现的冗余防御，若不在 scan 候选区间内，写入顶层 `additional_changes`：

```json
{
  "before": "原稿中逐字存在、规则未命中的句子",
  "occurrence": 1,
  "after": "",
  "rationale": "逐处说明为何没有新增科学信息",
  "evidence": [{"source": "materials/research_notes.md", "quote": "材料逐字片段"}]
}
```

- `after` 必须是字符串；删除用空串，改写后的句子必须完整、有材料依据且不同于 `before`。
- `before` 唯一出现时可省略 `occurrence`；重复文本必须用从 1 开始的整数逐处指定，禁止全局替换。
- 补充区间不得与任何候选区间重叠，也不能只引用 draft 为删除或改写自证。
- `before` 与 `after` 都不得跨段、超过两句或覆盖整篇；`after` 不得仅为空白。`after` 为空表示删除整句；删除整段时不得留下空段，finalize 会折叠整段删除留下的段间空行再生成完整正文。该通道只做局部冗余防御编辑，不得扩写或新增段落。
- 补充改动与候选共用 offsets、重叠、锁定文本、数值、科学保护和完整正文校验。

### 必要信息保留账本

对数据、比较方向、阴性结果、设计/因果边界、后续建议及编辑要求中的锁定原句，建议逐项登记：

```json
{
  "preservations": [
    {
      "original_quote": "原稿中必须逐字保留的完整句子",
      "revised_quote": "原稿中必须逐字保留的完整句子",
      "rationale": "该项为何是必要信息",
      "evidence": [{"source": "materials/research_notes.md", "quote": "材料逐字片段"}]
    }
  ]
}
```

`revised_quote` 省略时默认等于 `original_quote`，两者必须逐字相同，且修订稿中的出现次数必须与原稿相同（减少或复制增加均验证失败）。该账本是保护记录，不是新的改写通道；不得借此改写或复制必要信息。

### evidence source 回查

source 可指向：

- `draft`、draft 文件名或 `materials/<相对路径>`；
- `case` / `case.json`；
- 与 draft 同目录下已登记材料的文件名、相对路径或传入路径。

quote 必须是 source UTF-8 文本中的非空逐字子串。脚本不访问网络，也不通过任意未登记路径寻找证据。保留决定同样需要证据；引用 draft 只能证明原句存在，不能单独证明外部科学事实，Agent 应优先引用研究记录或编辑要求。

## finalize

```sh
python3 <SKILL>/scripts/defense_diagnostics.py finalize \
  --case /input/case.json \
  --draft /input/materials/<draft> \
  --scan /app/work/scan.json \
  --revision /app/work/revision.json \
  --output /app/output
```

输出：

- `result.json`：`case_id`、`result.text`、`evidence`、`status`、`uncertainties`；
- `revised_discussion.md`：完整正文，内容与 `result.text` 相同；
- `diagnostic_report.md`：逐候选处置、补充改动、必要信息账本、材料理由、证据、完整逐段映射与覆盖首末段的句级 unified diff。

成功时 exit 0。合法的 `status=partial` 且 uncertainties 非空也可正常完成，exit 0，但明确表示未完全解决。任何验证失败均 exit 2，并尽可能输出 partial：以完整原稿作为安全 `result.text`，把具体错误放入 uncertainties。读取输入失败导致无法获得原稿时，正文可能为空，同时错误必须明确记录。

## 硬验证范围

finalize 检查：

1. case、draft hash、scan 与 revision 的对应关系；
2. 每个候选的 decision 覆盖、before/after、补充改动的逐处定位和不重叠修改区间；
3. 完整正文由完整原稿加明确补丁生成，不截段、不拼接摘要；
4. 每条 evidence 的 source 和 quote 可回查；
5. case 中 `locked_text` / `locked_texts` / `locked_segments` 等字段的文本在原稿存在、修改区间不触及且修订后逐字保留；
6. 数值、正负号、科学计数法与百分比多重集合不变；preservations 中的必要原句在修订稿中逐字保留且出现次数不变；
7. 修改触及带非随机设计、阴性结果、比较、因果边界、研究范围或未来建议保护标记的句子时，原科学句仍逐字存在；
8. partial 必有非空 uncertainties。

这些检查不能证明语义一定正确，也不能替代 Agent 对材料、比较对象、忠实翻译及未命中限制的人工复核。

## 合成例自测

从任意目录运行，显式提供 bundle 外的 WORK 与 OUTPUT：

```sh
sh <SKILL>/examples/run_synthetic.sh /tmp/defensive-work /tmp/defensive-output
sh <SKILL>/examples/run_additional_synthetic.sh /tmp/defensive-extra-work /tmp/defensive-extra-output
sh <SKILL>/examples/run_stress_synthetic.sh /tmp/defensive-stress-work /tmp/defensive-stress-output
```

脚本不会写回 bundle。示例全部标注 synthetic，不是真研究；包含应处置的 universal-then-denial 与 hedge stack，以及必须保留的 non-randomized design、null result、数值和 future recommendation。

补充例另覆盖规则未命中的句子改写、重复空泛句逐处删除、完整 `revised_text` 交叉检查和必要信息保留账本。压力例覆盖未命中的整句疑问改写、整段删除后不留空段、完整 `revised_text` 交叉检查，以及数值/比较/因果边界/阴性结果/后续建议的保护。它们用于验证机制，不代表官方案例或预期分数。

完整回归（仅标准库，所有临时文件写入系统临时目录，不写回 bundle）：

```sh
python3 <SKILL>/tests/test_regression.py
```

回归包含三个正例、无改动、合法 partial、输出确定性，以及候选缺失、重复文本定位、区间重叠、draft 自引用及其 `materials/discussion.md` 别名、锁定文本、数值新增/正负号翻转、因果边界、阴性反转、保留账本复制、错误/空白引文、全文重写、补充 after 超两句或跨段、空白替换等失败探针；另验证整段删除时已折叠与未折叠的 `revised_text` 均可通过。每个预期失败都必须 exit 2、输出 partial，并以完整原稿作为逐字一致的安全正文。
