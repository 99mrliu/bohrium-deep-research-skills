---
name: ai-context-source-audit
description: 对科研原稿中给定的 AI 特征候选逐项作“应修改/应保留”语境裁决；先核验 DOCX 上游锚点、原文与上下文，再保护定义、条件、否定、方法顺序及证据边界，并输出可机器校验的逐字证据。
---

# 上游证据与锚点完整性：科研写作语境判别

## 何时使用

输入是带完整 Word 原稿、候选清单、作者编辑范围或锁定要求的科研写作复核任务时使用。目标不是寻找更多“AI 味”，而是只复核已经给出的候选：把**形式命中**与**编辑结论**分开，并让每个结论都能回到候选原句及其语境。

不改写原文，不提交润色稿，不新增候选，不评价清单外句子，不用词表或脚本代替语义判断。先读 [上下文功能与保护规则](references/context-and-protection.md) 和 [二元语义校准](references/verdict-calibration.md)，再开始裁决。

## 环境与输入

- 隐藏评测中本 Skill 位于 `/skills/weekly-skill`，案例位于 `/input`，中间文件位于 `/app/work`，最终文件固定为 `/app/output/result.json`。
- 只依赖 Python 3 标准库。`docx_anchor_map.py` 直接读取 DOCX ZIP/XML；不需要联网、安装包、模型 API 或凭证。
- 案例 JSON 通常是 `/input/input.json`，也可能是 `/input/case.json`。DOCX 文件名和作者范围以案例材料为准，不把示例文件名套到正式案例。
- 两个脚本都只处理给定清单；`contract_guard.py` 会读取 `case_id`、候选 ID 和 `output_contract.required_fields`。除五个外层必备字段外，合同指定的额外字段必须全部保留。

## 必须按序执行的工作流

### 1. 先生成诚实 partial 脚手架

先创建运行目录，再调用 `scaffold`。以下假定案例为 `/input/input.json`；若实际是 `case.json`，显式替换路径。

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/contract_guard.py scaffold \
  --case /input/input.json \
  --output /app/work/scaffold.json
```

脚手架按输入顺序列出全部候选，`verdict` 为 `null`，状态为“部分完成”。它是待填结构，不是答案；绝不能把 `null` 自动变成任一标签，也不能在后续丢失额外 required fields。

### 2. 再抽取 DOCX 锚点与完整上下文

将 `<case.docx>` 替换为本案真实文件名：

```bash
python3 /skills/weekly-skill/scripts/docx_anchor_map.py \
  --docx '/input/<case.docx>' \
  --case /input/input.json \
  --context-size 2 \
  --output /app/work/anchor-map.json
```

检查 `status`、`extraction_warnings`、`unmatched_candidate_ids` 和每个候选的 `match_status`。`matched` 只表示唯一精确字符串绑定，**不表示应修改或应保留**。黄色和其他颜色高亮均只是定位信息。`ambiguous`、`unmatched`、缺失原文均不得靠相似句猜测补齐。

读取 map 中的全部 `paragraphs` 和表格定位，而不只读高亮句。逐项查看绑定段、前后非空段；讨论、局限、方法、命题或伦理边界相隔较远时，还要回看对应章节。候选原句之外的内容用于解释功能，不得变成新候选。

### 3. 结构无法抽取时的降级，而非跳过判断

若内置 ZIP/XML 抽取不支持某个结构，使用运行环境**已有**的 DOCX/文档读取工具继续读取完整原稿和候选锚点，记录所用工具、未覆盖结构及新定位。不得因为首选脚本报 partial 就省略候选项；只要通过替代工具读清了原文和上下文，仍须逐项给出严格二元判断。

只有原稿或关键上下文经可用工具仍真正不可读时，才保留“部分完成”或“无法判断”，在 `uncertainties` 指明候选、缺失材料和尝试过的读取方式。此时不要捏造引文、定位或二元标签；合同校验失败应如实保留，不能伪报成功。

### 4. Agent 读全上下文后独立语义裁决

脚本不得也不会替 Agent 作判断。每项必须经过“逐项暂定—相反假设压力测试—正式定稿”，不得先写正式理由再拼贴支持证据。

**阶段 A：逐项 provisional 与候选内证据**

1. **锁定对象**：复述候选 ID、逐字候选文本和唯一定位，确认没有串项；单独处理本项，不看其他项的标签数量。
2. **记录实际观察**：说明候选实际做了什么，例如定义、限定、否定、方法依赖、测量互证、结论边界或空洞评价。输入形式标签与实际文本不一致时，一律按实际观察记录和判断。
3. **形成 provisional verdict**：结合本段及必要远端语境暂定 `应修改` 或 `应保留`，同时记下候选内证据、具体语境功能和删除/弱化后的信息损失。
4. **核清缺陷责任**：暂定 `应修改` 时，缺陷必须能定位到当前候选自身；候选外原文只用于还原设计、条件或冲突，外部缺陷不得株连本项。暂定 `应保留` 时，也不能只凭“正式、学术、常见”作答。

**阶段 B：相反假设压力测试**

5. **强制反向复核**：暂时假设相反 verdict，重新核对候选与上下文。暂定保留时，检查学术外壳是否掩盖无信息、逻辑错误或证据越界；暂定修改时，检查是否会误删定义、条件、否定、步骤、互证或结论边界。
6. **测试形式与真实关系**：对比较、编号、强调和连接，分别核对比较单位、分项依赖、强调指向及前后命题关系；形式醒目或普通都不能代替实质缺陷证据。
7. **允许推翻**：反证成立就推翻 provisional，并重新核清候选边界；不得为维持初判、追求两类数量平衡或迎合全案配比而保留旧结论。

**正式定稿**

8. **最后写正式理由**：两阶段完成后才填入唯一二元 verdict 和本案语境理由。局部可清理但核心功能不可损失时，可以判 `应修改`，但理由和方向只能针对有证据的缺陷并明确保护有效功能。
9. **限定处理方向**：说清“只处理什么、绝不能损失什么”，不写替换句，不处理候选外文字；无法提出功能不受损的处理方向时，不应借修改之名削弱功能。

详细判别清单、学科边界和严重误伤见两个 reference。正式理由必须由本案原文支持，不是“该词常见”“AI 常这样写”之类规则复述。

### 5. 组装 result，不改写原文

以 `/app/work/scaffold.json` 为底稿，保留其 `case_id`、候选顺序和所有额外合同字段，填入 `result.judgments`。每项严格使用：

```json
{
  "candidate_id": "与输入一致",
  "observed_feature": "普通语言描述实际形式，不把命中当结论",
  "verdict": "应保留",
  "contextual_function": "该候选在本段及全文中的功能",
  "evidence": {
    "candidate": {"quote": "候选原文逐字引用", "location": "P0002 或 map 的 location"},
    "context": [
      {"quote": "支持该功能的上下文逐字引用", "location": "P0001 或 map 的 location"}
    ]
  },
  "handling_direction": "仅说明处理对象及必须保护的信息，不给改写稿"
}
```

`quote` 必须逐字，不得省略号拼接、翻译或改写；`context` 至少一项，必要时列多项远端证据。定位使用 anchor map 的 `paragraph_id` 或完整 `location`；用替代工具读取时给出该工具可回查的等价定位并解释差异。

外层必须保留：

- `case_id`：与案例完全一致；
- `result`：含完整、按输入顺序排列的 `judgments`；
- `evidence`：记录案例 JSON、DOCX SHA256、anchor map 或替代读取记录；
- `status`：以“成功”“部分完成”“无法判断”或“失败”开头并附原因；
- `uncertainties`：未匹配、冲突、权限、作者范围及适用边界；无其他不确定项也不能虚构问题。

另外，`output_contract.required_fields` 中每个额外路径都必须存在且填为如实值。不得用本 Skill 的固定结构覆盖案例更具体的字段要求。最终只写 `/app/output/result.json`，不要输出候选之外的评语或原文改写。

### 6. 最后 validate，失败必须处理

所有候选均有唯一绑定时，同时校验结构和逐字证据：

```bash
python3 /skills/weekly-skill/scripts/contract_guard.py validate \
  --case /input/input.json \
  --result /app/output/result.json \
  --anchor-map /app/work/anchor-map.json \
  --report /app/work/validation.json
```

若 map 的未匹配项已由替代工具解决，内置 map 无法核验该项，应改用不带 `--anchor-map` 的结构校验，并在 `evidence` 与 `uncertainties` 说明自动逐字校验的覆盖边界；不能声称 map 验证了它未验证的内容。

```bash
python3 /skills/weekly-skill/scripts/contract_guard.py validate \
  --case /input/input.json \
  --result /app/output/result.json \
  --report /app/work/validation-structure-only.json
```

`validate` 返回 0 才表示合同校验通过；返回 1 表示合同/证据校验失败，2 表示命令或 JSON/案例解析错误，3 表示 I/O 失败。修复缺项、重复、越界、顺序、二元标签和引文定位后重跑。校验器不判断语义正确性，通过不等于判断正确。真正不可读的 partial 可能无法通过最终校验，应保留非零结果和原因，禁止为了返回 0 而编造内容。

## 完成前逐项自查

- 输入候选数与 judgments 数一致；ID、顺序一致，无重复、无缺项、无越界。
- 每项 verdict 仅为两个中文字符串之一，没有“建议”“视情况”等第三态。
- 每项都有候选与至少一条上下文的逐字 quote 和可回查 location；理由确实使用该语境。
- 应修改项只清理局部问题并列出不可损失信息；应保留项指出受保护功能。
- 未把定义、条件、否定、方法顺序、证据/结论边界误当作冗余；未把无信息包装误判为必须保留。
- 没有原文改写、清单扩项或形式命中直接定性；外层及额外 required fields 完整。
- 最终文件确实存在于 `/app/output/result.json`，状态、异常和校验覆盖范围真实一致。

## 脚本边界与退出码

`docx_anchor_map.py`：0 表示 map 已写出（可为 complete 或带警告的 partial）；2 表示案例/参数错误；3 表示 DOCX ZIP/XML 不支持或损坏并写出失败记录；4 表示文件读写失败。它只做精确匹配，不做模糊匹配或语义裁决。

`contract_guard.py scaffold` 成功返回 0，即使生成的是未裁决 partial；`validate` 的退出码见上。脚本 `semantic_judgments_performed` 永远为 false，这是刻意边界。

可运行 `python3 /skills/weekly-skill/examples/run_synthetic.py` 验证安装。该例是**合成示例，非 P01，不用于估计分数**；其临时 DOCX 自动删除，只有文本 JSON 记录留在 `examples/synthetic-output/`。
