# 好任务

本 Skill 面向科研编辑流程中“上游已圈出候选，下游需要语义裁决”的环节：正式输入为 `/input/input.json` 与其指向的完整 DOCX，包含候选锚点/高亮、候选清单、形式触发、作者范围和锁定要求；输出是逐项严格的 `应保留` / `应修改`、观察到的表达特征、语境功能、可回查证据、处理方向及不确定性。

它解决的是两类同时存在的风险：一是把承担定义、条件、否定、方法顺序、测量互证、证据限定或结论边界的正常表达误删；二是把没有信息或超出证据的包装仅凭“学术常见”误保留。比较、编号、强调、连接、因果、管理建议、伦理价值表述均按当前文本关系测试，而非按词表投票。

明确不处理重新扫描全文、增加候选、作者锁定范围外编辑、提供替换句或改写稿、用脚本自动判断语义对错。DOCX 不是不适用条件：Agent 优先用 Harness 已有文档工具读取原文和高亮；无直接工具时按入口说明用 Python 标准库 zipfile+xml 读取 `word/document.xml`。只有穷尽这些方式仍不可读或无法形成候选映射时才诚实报告 partial/failure。该任务值得做，因为高权重的二元结论和严重误伤控制都取决于下游语境判断，而不是再做一个上游锚点工具。

# 好作品

入口 `SKILL.md` 给出正式 `/input/input.json + DOCX` 读取、`/app/work/normalized_case.json` 规范化、`/app/output/result.json` 先 partial 后成功覆盖的运行契约与标准命令。所有脚本命令都以规范化 JSON 为输入。XML 回退只提供段落和高亮读取底座，候选 ID、锚点、锁定与研究说明仍由 Agent 对照原输入映射，不把实现转成上游全文提取器。

`references/decision_protocol.md` 定义“双向反证裁决”，`references/contextual-adjudication-matrix.md` 增加公开固定案类型的语境检查。裁决明确分为两阶段：先逐项独立形成 provisional verdict 和候选内证据，再作相反假设压力测试，允许反证推翻初判，最后才写正式理由。候选外缺陷不能株连当前候选；`应保留` 不等于文字完美，`应修改` 不等于可以润色。矩阵区分具体限定与空泛含糊，并要求比较、编号、强调、连接通过形式无关测试；脚本标签与实际观察不符时记录实际特征。每个 `应保留` 必须写具体删除损失，每个 `应修改` 必须同时写候选内形式无关缺陷、只清理什么和不可损失什么。不得按标签数量配比或预设每案必有修改/保留。医学综述的因果限定与临床边界、生态学的测量互证与观察到处方、社会学的命题/伦理/理论/方法顺序/价值表述均有针对性检查；比较、编号、强调、连接、因果、管理、伦理七类协议和严重误伤闸门完整保留。

`references/io_schema.md` 固定规范化输入、partial、裁决、审计和最终结果字段。最终五基础外层字段为 `case_id`、`result`、`evidence`、`status`、`uncertainties`；主结果为 `result.judgments`，逐项含单数 `observed_feature` 和中文 verdict。最终不完整回抄输入，只保留源文件哈希、定位、候选数与审计定位等元数据。若原案 `output_contract.required_fields` 有额外路径，规范化输入携带原契约及 `contract_values`，最终化保留嵌套或顶层额外字段；缺值会报错并保留 partial。

主脚本 `scripts/verdict_audit.py` 使用 Python 3 标准库，提供 `scaffold`、`audit`、`finalize`。scaffold 的 `--result-output` 同时写五基础字段齐全、全 null verdict、明确未完成的诚实 partial。audit 也支持可选 `--result-output`，但只允许与 `--allow-partial` 同用；每批至多 4 项即可把当前完成项、余下 null、本次审计计数及具体错误 code/候选 ID 落成 checkpoint。即使审计有错误也先写 `status.state=partial` 再返回 1，严格 audit/finalize 失败时保留最后 checkpoint，不把 partial 伪报成功。审计检查候选覆盖、重复/额外 ID、中文二元 verdict、必要字段、候选锚点证据、逐字 quote、条件保护字段、改写稿迹象、锁定范围、越界声明、额外契约值和空泛理由警告。退出码 0/1/2 区分通过、审计错误和参数/输入/I/O 失败；最终化重新严格审计，只有成功才覆盖 partial。脚本只是 lint，不能证明语义正确。

复用到新案例时，先读取正式输入并规范化，用 scaffold 落 partial，由 Agent 按协议完成 `judgments`，再运行严格 audit 和 finalize。`examples/` 展示完整合成流程；`tests/failure/` 验证故意缺失保护会被发现；`tests/contract_selftest.py` 验证新运行契约。全包无第三方依赖、无网络需求、无凭证。

# 好效果

实际在 Python 3.12.14 下重跑了 11 项合成端到端样例，标签为“SYNTHETIC - 合成示例，非 P01，不用于估计分数”。样例覆盖定义、条件/否定、方法顺序、测量互证、比较、强调、因果、管理建议、伦理价值、结论边界和重复连接，其中两个候选项锁定。手工裁决为 7 个 `应保留`、4 个 `应修改`。

实际结果：scaffold 成功并先落诚实 partial；partial 审计 11/11 覆盖、0 错误、状态 partial；严格审计 11/11 覆盖、中文二元完整率 100%、0 错误、0 警告；finalize 成功生成 `examples/result.json`，状态 success。契约断言确认五基础字段、`result.judgments`、全部中文 verdict、单数 `observed_feature`、无完整输入回抄、哈希/locator/候选数元数据，以及额外 `result.editorial_note` 和 `delivery_note` 的保留。另一个临时缺值测试返回 1，触发 `E_CONTRACT_VALUE_MISSING`，且 finalize 未覆盖已有 partial。

本轮在 Python 3.12.14 下实际新增并通过 checkpoint 回归：4 项完成加 7 项 null 的 audit checkpoint 返回 0，`result.judgments` 与当前裁决逐项一致，外层状态为 partial，二元完整率 36.36%，额外契约字段保留；把 SYN-001 的 `deletion_loss` 置空后仍先写 partial，再返回 1，并在不确定性中给出 `E_REQUIRED_EMPTY` 与 `SYN-001`；缺少额外 `contract_values` 时 checkpoint 仍明确列出缺失 paths；单独使用 `audit --result-output` 返回使用错误 2，且不写审计或结果文件。失败的严格 audit 和 finalize 均逐字节保留最后 checkpoint。原 11 项严格审计仍为 0 错误、0 警告且报告与原夹具一致；finalize 在仅归一化临时审计路径、规范化输入路径和 Python 版本元数据后，输出与原 `examples/result.json` 完全一致。上述测试均使用临时目录并自动清理。

独立失败夹具实际返回退出码 1，检出 SYN-001 的空 `deletion_loss` 和 SYN-006 的缺失 `must_preserve`，共 2 个错误；断言通过且没有覆盖正式示例输出。实际运行 `tests/mutation_selftest.py` 的 10 项检查，锁定修改、非逐字引文、替换稿、越界 ID、第三 verdict、英文 verdict、旧复数字段、缺候选、空泛理由和缺额外契约值分别触发预期错误/警告。`tests/contract_selftest.py` 的全部断言通过，临时文件已删除。命令和观察值记录在 `examples/RUN.md` 与 `examples/run_metadata.json`。

另有一次已经完成的**独立新鲜上下文真实合成 DOCX 端到端试运行**，case 为 `SYNTHETIC-FRESH-DOCX-E2E-001`，明确标记 `SYNTHETIC`、非 P01、非固定案，也不是提交时隐藏评测运行。该次运行没有读取 Skill 现成 examples；面对未知的原始 `original_text`/`feature` 字段，实际显式映射为 `text`/`formal_trigger`，再由 DOCX XML 补齐来源定位。XML 回退实际读得 5 个正文段落、4 个黄色高亮段落；scaffold、partial audit、严格 audit、finalize 和独立 verify 均退出 0。最终 4/4 覆盖、中文二元完整率 100%，2 个 `应保留`、2 个 `应修改`，严格审计 0 错误、0 警告；4 条候选锚点均从对应 DOCX XML 段落独立逐字回查通过。完整记录与最终结果已分别纳入 `examples/fresh-docx-run.md` 和 `examples/fresh-docx-result.json`，只复制文本，未纳入 DOCX 或其他二进制。这次运行早于第三版语义矩阵改进，因此只证明当时流程在新鲜合成 DOCX 上可执行，不声称验证了新增矩阵的 A/B 效果。

限制：独立工作区未提供公共 P01 或 C01—C03 的正式输入与 DOCX，因此未运行这些案例，未做 A/B 或分数估计。原 11 项手工样例没有 DOCX；上述独立新鲜上下文运行已实际验证真实合成 DOCX 的 XML 高亮读取和逐字回查，但段落中的文本框、修订删除内容或复杂嵌套高亮仍可能需要按实际 XML 补充映射。启发式改写/空泛检查可能误报或漏报，字段齐全和引文逐字匹配不代表裁决在科学或语义上正确，仍需 Agent 按协议复核。
