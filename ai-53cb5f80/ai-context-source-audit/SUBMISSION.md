## 好任务

本 Skill 面向“上游证据与锚点完整性”这一窄任务：科研原稿已经由确定性脚本圈出候选，复核者需要先确认候选编号、原文字符串、DOCX 段落和上下文能一一对应，再判断该形式在当前语境中是否真的构成编辑问题。典型输入是完整 Word 原稿、`candidates` 或 `anchors` 清单、作者编辑范围/锁定要求及可选 `output_contract`；期望产出是覆盖全部候选的严格“应修改/应保留”判断，以及语境功能、候选与上下文逐字证据、定位和功能不受损的处理方向。

它不改写原文，不扩候选，不寻找全文“AI 味”，不替作者决定研究结论，也不把高亮、比较、编号、排比或抽象词直接当成问题。值得做的原因是：上游锚点若串项，后续理由再流畅也无法回查；而只按形式修改又可能删去定义、条件、否定、方法依赖顺序、证据与结论边界。本 Skill 把可确定检查的锚点完整性与必须由 Agent 完成的语义裁决分开，专门防止这两类失败。

## 好作品

版本为 v1 的可选语义校准增强版，独立实现，仅依赖 Python 3 标准库，无外部素材、联网要求或凭证；脚本、中文二元标签和输出 schema 均保持不变。入口 `SKILL.md` 给出隐藏评测路径下的完整顺序：先 `scaffold`，再抽取 DOCX，Agent 阅读全上下文并逐项作 provisional 判断与候选内取证，再以相反假设压力测试复核、允许推翻，最后撰写正式理由并组装 `/app/output/result.json`，最终 `validate`。DOCX 首选结构不支持时，要求使用环境已有工具继续读全稿；只有真正不可读才保留诚实 partial，不能为通过校验猜标签或造引文。

- `scripts/docx_anchor_map.py`：用 `zipfile` 和 `xml.etree.ElementTree` 抽取正文段落、文本、表格、黄色/其他高亮及前后非空段；从案例的候选/锚点列表提取 ID 与原文，进行段内大小写敏感精确匹配，记录 DOCX/案例 SHA256、未匹配、歧义和抽取警告。多重匹配不猜测，不支持的结构明确 partial/failed，不作语义判断。
- `scripts/contract_guard.py`：`scaffold` 生成 `verdict: null` 的未裁决 partial，保留五个外层字段及 `output_contract.required_fields` 额外路径；`validate` 检查 case ID、字段、候选覆盖/顺序/重复/越界、二元 verdict、逐项必要字段和候选+上下文证据。可选 `--anchor-map` 进一步检查逐字 quote、定位与 DOCX 哈希。退出码区分合同失败、输入/JSON 错误和 I/O 失败，不自动语义判定。
- `references/context-and-protection.md`：用“删除后损失什么”的功能守恒测试区分定义、条件、否定、方法顺序、测量互证、证据/结论边界与空洞包装；显式列出严重误伤，包括删除/削弱关键功能、无信息包装误判保留及越界处理。
- `references/verdict-calibration.md`：新增独立、精简的语义校准，覆盖候选原子边界与真实修改阈值、具体限定和空泛表述、比较/编号/强调/连接测试，以及医学因果与临床边界、生态测量互证与管理处方、社会学命题/伦理/理论/方法/价值。要求形式标签不符时按实际观察，候选外缺陷不株连，禁止按标签配比定案。
- `examples/`：源输入与人工预置 decisions 分离；`run_synthetic.py` 临时生成小 DOCX，真实调用两个脚本、组装并校验。所有输入、结果和运行元数据均带 `SYNTHETIC` 标签，临时 DOCX 退出时删除。

复用到新案例时，只替换显式 `--case`、`--docx` 和输出路径，候选顺序及额外合同字段均来自本案输入，不在脚本中写死。正常命令为：

```bash
python3 scripts/contract_guard.py scaffold --case /input/input.json --output /app/work/scaffold.json
python3 scripts/docx_anchor_map.py --docx /input/case.docx --case /input/input.json --context-size 2 --output /app/work/anchor-map.json
python3 scripts/contract_guard.py validate --case /input/input.json --result /app/output/result.json --anchor-map /app/work/anchor-map.json --report /app/work/validation.json
```

## 好效果

实际从 Skill 根目录运行 `PYTHONDONTWRITEBYTECODE=1 python3 examples/run_synthetic.py`，退出码为 0。真实生成记录位于 `examples/synthetic-output/`：3 个输入候选全部唯一精确绑定，按显式 decisions 得到 2 项“应保留”和 1 项“应修改”；抽取到 7 个段落（含表格内段落）、1 个表格、3 个黄色高亮 run 和 1 个其他颜色高亮 run。`validation.json` 为 `valid: true`、0 errors、0 warnings；3 个额外 required fields 均保留。`run-metadata.json` 记录实际命令、逐步返回码、Python 版本、输入/脚本/DOCX 哈希，并确认临时 DOCX 已删除。

还用位于 `examples/` 内的临时文本夹具做了负向回归：非法 verdict、缺项、越界、重复、乱序、伪造候选引文和额外字段缺失均使 `validate` 返回 1，并产生对应错误码；未裁决脚手架的 `scaffold` 返回 0、`validate` 返回 1；损坏 DOCX 返回 3 且写出 `status: failed`；坏 JSON 返回 2，缺失文件返回 3。`judgments: null` 和非字符串 context location 均返回 1 而无 traceback；两个脚本 `--help` 返回 0，三个 Python 文件均通过 AST 解析。以上仅为原有合成机械流程与异常路径检查，不是语义准确率；新增语义校准不属于上述测试的验证对象，不能据此推断分数变化。

限制：精确匹配不处理跨段、空白变体或模糊锚点；文本框、脚注、嵌入对象、修订和复杂严格 OOXML 结构可能需替代工具，自动引文核验覆盖范围必须随之如实缩小。合同校验通过不证明语义判断正确。本例没有覆盖真实文档全部复杂结构，未获得或运行 P01/固定案例成绩，也不用于估计分数。
