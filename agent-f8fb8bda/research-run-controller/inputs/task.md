### 深度研究 Agent：文献综述：综合证据，也说明边界

#### 1. 题目介绍

你需要围绕“深度研究 Agent”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
围绕固定研究问题组织文献证据，完成深度研究、综述、系统筛选、趋势分析或选题评估。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 明确研究问题、检索范围和纳排规则。
2. 整理文献并提取可比较的证据字段。
3. 形成有来源定位的综合结论或评估。
4. 区分材料事实、合理推断和无法确定的部分。

科研人员交给 Agent 的往往不是一个可一次答完的问题，而是一段需要多步推进的研究任务：先要把问题拆成可以分别检索的子问题，再安排查什么、按什么顺序查，接着调用检索、解析、计算等工具取回材料，最后把材料组织成有依据、有边界的结论。现有 Agent 在这条链路上常见的毛病是任务边界不清、输入输出不固定、过程不可复核、关键证据缺失，以及失败之后无法定位失败在哪一步、也无法恢复。

具体表现是：问题拆解停在表层，只把原句改写成几个关键词；检索计划没有依赖关系，多个子问题重复查同一批文献；工具调用不留参数与返回记录，事后说不清某个结论是从哪一步来的；证据表与正文脱节，结论句找不到对应的文献段落；遇到相互冲突的研究结论时直接取一方，或者把冲突写成“尚存争议”了事；研究空白写成套话，看不出是基于检索缺口还是凭空判断。

本课题聚焦研究问题拆解、检索规划、多步工具调用和证据综合，要求把一个真实、高频、可检查的任务做成可复跑的 Benchmark，或做成可运行的 Skill、插件或轻量工作流。课题不负责单篇文献的逐句精读、文献元数据与事实的方法学审查、全文翻译或写作润色；这些分别属于文献阅读、学术审查等相邻课题，本课题只使用它们提供的输入。

判断本课题是否做对，不看回答有多长、调用了多少工具，而看三件事：研究问题被拆成了哪些可独立检索的子问题、每条结论能否回链到具体文献段落、整条路径能否被他人按记录复跑。

可选择的突破方向：  
优先考虑以下四个方向，也允许提出其他具有明确科研价值的深度研究任务。

1. 研究问题拆解： 识别问题中的研究对象、机制、方法、时间范围、比较关系与证据要求，形成结构化、可分配检索动作的子问题清单，并标注子问题之间的依赖。
2. 检索规划： 为子问题安排检索顺序、来源范围与停止条件，明确哪些是前置检索、哪些可并行，减少重复查同一批文献和无边际收益的追加检索。
3. 多步工具调用： 编排检索、网页抓取、PDF 解析、表格抽取、计算等工具，记录每一步的输入参数、返回结果与失败重试，使中间产物可被下一步直接使用。
4. 证据综合： 把材料组织成带定位的证据表，逐条对应子问题与结论句，处理相互冲突的研究结论，说明证据强度、适用范围与研究空白。

参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | ** 评价是否真正走完问题拆解、检索规划、多步工具调用与证据综合，并交付可用于科研判断的结论。**；** 评价结论句与所引文献段落是否一一对应、文献是否真实存在，以及相互冲突的研究结论是否被如实呈现。**；** 评价是否覆盖题集要求的六类要点：问题拆解、检索覆盖、证据回链、冲突证据、综合结论、研究空白。**；** 评价拆解树、检索式、工具调用记录、证据表与结论能否被独立复核和复跑。** |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | ** 评价相同输入下加载 Skill、插件或工作流后，相比不加载的基础 Agent，拆解质量、证据回链率与结论可靠性是否提升。**；** 评价是否减少工具调用轮次、无效检索、人工补证据与重写的工作量。**；** 评价是否通过公平对照证明质量或效率改善。** |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | ** 评价是否形成基础 Agent 或现有研究产品不具备、或难以稳定实现的拆解、编排与证据回链能力。**；** 评价拆解策略、检索规划、工具编排、证据综合方法是否带来实质改进。**；** 评价是否证明创新点相对已有方案的边界与价值。** |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | ** 评价 Agent 是否能正确触发和调用，用户是否能按说明跑完一次完整的深度研究任务。**；** 评价在不同任务类型、不同工具与数据源、重复运行下能否持续产出可回链的结果。**；** 评价对检索为空、工具报错或限流、PDF 解析失败、证据互相冲突、权限不足等情况的识别与处置能力。** |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | ** 评价使用说明、依赖、权限、配置、示例、适用范围、限制和维护信息是否齐全。**；** 评价作品本体、脚本、拆解模板、检索计划模板、证据表结构、题集与评分表能否被他人复用。**；** 评价是否沉淀可分享的案例、研究流程、实践经验与真实应用价值。** |

质量与增益以平台固定案例、基础 Agent/Skill Agent 对照结果和可核验记录为依据；文字自述不能替代实际运行证据。

**GitHub 公开作品链接（5 分）**　提交本题作品的 GitHub 公开链接。评审无需登录即可打开链接并找到本次提交的作品，得 5 分。缺交或经核实链接无效，本项得 0 分，其他评分项按原规则计分。

#### 3. 交付要求

**提交材料**

参赛者只提交 Skill 及其必要资源；平台统一使用本题固定的 3 个案例运行 Skill。

| 材料 | 必需内容 | 交付标准 |
|-|-|-|
| Skill 本体 | `SKILL.md`，以及实际使用的提示、规则或处理流程；写清用途、适用条件、调用方式、输入输出和异常处理。 | 平台能据此加载并执行给定案例，不能用预制答案代替实际运行。 |
| 运行必需的脚本与资源 | 实际依赖的脚本、配置、模板、词表或其他资源；写清版本、安装方式、路径、来源和使用条件。 | 文件齐备、路径有效，不依赖作者未说明的个人文件或手工操作。 |
| 使用与方法说明 | 完整调用步骤、输入输出解释、关键方法、适用场景、限制、失败处理和自查方法。 | 其他人或 Agent 可按说明独立使用，说明与提交版本一致。 |
| 最小调用示例 | 至少一组输入、调用方式和示意输出；示意输出须标明为示例。 | 足以说明接口和完整使用流程，不冒充正式案例结果。 |

**Skill 运行后的输出要求**

每个案例返回一份结构化结果，保留输入标识、主结果、证据/来源定位、运行状态和不确定性。

| 内容 | 字段与要求 |
|-|-|
| 研究产物 | 综述、筛选、趋势或选题评估结果；完成标准：结论与研究问题和证据范围一致 |
| 证据矩阵 | 文献来源、纳排理由、比较字段和定位；完成标准：关键判断可回到材料 |
| 不确定性 | 冲突、偏倚、空白和无法确定项；完成标准：不越过证据范围扩展结论 |

正式测试案例、白板和测评结果由平台提供或生成，参赛者无须另交三个测试案例、白板或预先生成的正式答案。材料缺失、无法判断和运行失败要分别说明。

**本题作品的 GitHub 公开链接**　请在提交材料中填写作品所在的 GitHub 仓库、目录或文件链接。如一个仓库包含多个作品，请直接链接到本题作品所在位置，或在链接旁注明目录或文件名。提交前请用未登录 GitHub 的浏览器窗口打开一次，确认能看到作品。

请在提交目录根路径放置 `GITHUB_URL.txt`，第一行写 GitHub 链接。如需指定作品文件，可在第二行写本次提交目录中的相对文件路径。

## 提交说明

请在提交包根目录放置一个 `SUBMISSION.md`，用文本说明本次作品，至少写清三块内容：

- **好任务**：这道题解决什么真实问题，为什么值得做。
- **好作品**：方案或 Skill 怎么用，关键流程、输入输出和适用条件。
- **好效果**：有无对比（如与基础 Agent、原始方案对照），效果如何。

提交包只收文本类文件；提交 pdf、docx、pptx 等二进制文档按提交包不合法处理。`SUBMISSION.md` 及任何提交文件中不得写入账号凭证或 API Key。

## Harbor技术提交约定

# Runtime contract
This is a Skill authoring task. Create /app/submission/SKILL.md and any required text resources. Use valid name/description YAML frontmatter. Do not submit prepared answers or formal test outputs. The evaluator installs the actual Skill under /skills/weekly-skill, then runs official DeepSeek Harness on each fixed original case.

At execution time original input is /input/case.json and task.md. Material and artifacts are provided according to the topic; PDF parsing receives the actual PDF without a pre-extracted answer layer. Read actual files instead of assuming source content from labels. Work under /app/work; final actual results and editable artifacts belong under /app/output, including result.json with all original output_contract fields and case_id. Include honest status, sources, uncertainty and change records. Editable Office/slide/diagram outputs should also have real rendered PDF/PNG previews for inspection. A partial result must identify its limits. Do not fabricate missing software state or scientific data.

Model, source/case versions, runtime, budgets and actual native traces are recorded by the platform; do not invent benchmark scores. Execution budget: 64 model requests, 900 seconds, 16384 tokens per response including reasoning. Save honest partial deliverables early and improve incrementally. Three cases, three repetitions per condition; actual service failures are paused separately. The platform provides/generates any required comparison; participants do not provide hidden tests or whiteboards. Skill resources: at most 50 UTF-8 text files, 500KB each and 2MB total, no symlinks. Runtime artifacts may be binary and are retained independently of final JSON validity.

实际输入文件和原论文是事实依据；不依据错误的领域标签补造数据。


Provided resources and preinstalled tools are listed in `environment/resources.yaml`.


## Concrete multi-source research cases
Organizer-authorized repair:9actual sources/10records, concrete domain research questions, prospective screening/search protocols, exact-source evidence and explicit bounded proposal/constraint scenarios. Original public16rubric unchanged. Neither global completeness/novelty nor completed experiments are claimed. Old placeholder/native populations are a different input identity.
