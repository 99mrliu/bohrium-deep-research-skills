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
  "additional_changes": [
    {
      "before": "规则未命中的完整原稿片段",
      "occurrence": 1,
      "after": "修订文本；删除时为空字符串",
      "rationale": "为何此未命中片段也需要修改",
      "evidence": [
        {"source": "materials/research_notes.md", "quote": "支持该改动的逐字片段"}
      ]
    }
  ],
  "uncertainties": []
}
```

`additional_changes` 可省略或为空数组。`before` 唯一命中时可省略 `occurrence`；重复文本必须为每条记录提供 1-based `occurrence`，逐处定位并分别说明理由。`occurrence` 不能为布尔值、0、负数或超过实际出现次数；对同一位置重复打补丁会因区间重叠而失败。省略 `occurrence` 的多义匹配不会被猜测处理。

补充改动的 `before` 不得与任何 scan 候选区间重叠；若重叠，必须改为对应 candidate 的 decision，不能借补充通道绕过逐项审计。补充证据不得引用 draft 自身，应指向研究记录、case 或编辑要求。候选与补充改动共同生成完整正文，并共同接受锁定文本、数值及科学保护检查。`result.evidence` 中补充记录包含 `additional_change_id`、`occurrence` 和原稿 offsets。

要求：

- scan 中每个 candidate_id 恰好出现一次，不允许未知或重复 ID；
- 每项都有 `decision`、非空 `rationale` 和至少一条可回查的 `source+quote`；
- `retain` 的 after 省略或等于 before；`rewrite` 的 after 非空且不同；`delete` 的 after 省略或为空；
- 所有候选保留、没有候选且没有补充改动时，顶层增加非空 `no_change_reason`；
- 可选 `revised_text` 必须与按候选区间及补充改动应用 after 后的全文相同，用于交叉检查；
- `status` 为 `success` 或 `partial`。只要 uncertainties 非空就强制 partial；显式 partial 而 uncertainties 为空属于验证失败。

### evidence source 回查

source 可指向：

- `draft`、draft 文件名或 `materials/<相对路径>`；
- `case` / `case.json`；
- 与 draft 同目录下已登记材料的文件名、相对路径或传入路径。

quote 必须是 source UTF-8 文本中的非空逐字子串。脚本不访问网络，也不通过任意未登记路径寻找证据。候选的保留决定同样需要证据；引用 draft 只能证明原句存在，不能单独证明外部科学事实，Agent 应优先引用研究记录或编辑要求。对 `additional_changes`，draft 自引用会被硬校验直接拒绝。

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
- `diagnostic_report.md`：逐候选处置、材料理由、证据、before/after、补充改动 occurrence/offsets、覆盖原稿与修订稿全部段落的逐段映射，以及句级 unified diff。逐段映射会列出未修改段落的 sha256，包括 unified diff 上下文未显示的末尾段落。

成功时 exit 0。合法的 `status=partial` 且 uncertainties 非空也可正常完成，exit 0，但明确表示未完全解决。任何验证失败均 exit 2，并尽可能输出 partial：以完整原稿作为安全 `result.text`，把具体错误放入 uncertainties。读取输入失败导致无法获得原稿时，正文可能为空，同时错误必须明确记录。

## 硬验证范围

finalize 检查：

1. case、draft hash、scan 与 revision 的对应关系；
2. 每个候选的 decision 覆盖、before/after 和不重叠修改区间；补充改动的唯一或 occurrence 定位、候选排斥、非 draft 证据、rationale 和 offsets；
3. 完整正文由完整原稿加候选与补充改动的明确补丁生成，不截段、不拼接摘要；
4. 每条 evidence 的 source 和 quote 可回查；
5. case 中 `locked_text` / `locked_texts` / `locked_segments` 等字段的文本在原稿存在、修改区间不触及且修订后逐字保留；
6. 数值与百分比多重集合不变；
7. 修改触及带非随机设计、阴性结果、比较方向、因果边界、研究范围或未来建议保护标记的句子时，原科学句仍逐字存在；
8. partial 必有非空 uncertainties。

这些检查不能证明语义一定正确，也不能替代 Agent 对材料、比较对象、忠实翻译及未命中限制的人工复核。

## 合成例自测

从任意目录运行，显式提供 bundle 外的 WORK 与 OUTPUT：

```sh
sh <SKILL>/examples/run_synthetic.sh /tmp/defensive-work /tmp/defensive-output
```

脚本不会写回 bundle。示例全部标注 synthetic，不是真研究；包含应处置的 universal-then-denial 与 hedge stack，以及必须保留的 non-randomized design、null result、数值和 future recommendation。

补充改动、重复 occurrence、完整 `revised_text` 交叉检查和逐段映射可运行：

```sh
sh <SKILL>/examples/run_additional_synthetic.sh /tmp/additional-work /tmp/additional-output
```

该中文案例同样完全虚构，含两处相同空泛句、一个未命中退让句，以及锁定比较对象、数值、非随机因果边界、阴性结果和后续建议。
