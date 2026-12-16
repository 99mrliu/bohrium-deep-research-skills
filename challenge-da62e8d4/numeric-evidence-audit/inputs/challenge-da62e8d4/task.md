## 本版明确任务范围

本版选定“参数/代码/指标验算与差异归因”子场景，实际运行包内两份候选数值方法，核对原始来源、实际环境和事前容差。组织方合成试验不是原作者代码、物理实验或全量PMLB复现；缺失原始数据/仓库明确保留。


### 论文复现与方法验证：科研阅读：回答问题，也给出依据

#### 1. 题目介绍

你需要围绕“论文复现与方法验证”制作一个可被 Agent 调用的 Skill，在组织方提供的 3 个固定科研案例上完成实际任务，并交付能够被复核的结果。  
读取固定科研材料并完成本题指定的解析、翻译、问答、提取、核验或知识结构化，关键结果回到原文证据。

组织方为本题准备 3 个固定案例。每个案例包含任务说明、科研材料、必要的输入约束和评分所需的证据范围；案例会以相同内容分别交给基础 Agent 和加载参赛 Skill 的 Agent。你不需要自带正式测试案例，也不需要提交预先写好的答案。

1. 先识别输入材料和问题边界。
2. 按题目要求完成阅读或解析动作。
3. 为关键结论保留页码、段落、字段或图表定位。
4. 对未报告、无法判断和材料冲突明确说明。

围绕一篇有公开材料的真实论文，开发能够记录输入、环境、步骤、结果和差异原因的复现工作流，重点改善材料定位、环境配置、参数复原、代码运行、结果比较、差异归因与复现结论这七个环节中的至少一个。  
参赛者可以选择一个真实、可判定的子场景进行突破，例如把论文正文、附录与仓库中的超参对齐成一张可执行参数表，或把训练日志与论文表格对齐成一张带容差的对比表，或把“结果对不上”拆解成可核验的归因条目。  
本课题重点关注四个问题：  
找得齐： 论文声明的代码、数据、参数、依赖和许可证是否被定位到具体版本，缺失项是否被显式登记而不是默默跳过。跑得对： 运行环境与关键参数是否按论文复原，而不是按仓库默认值或本机习惯随手一设。对得上： 复现结果是否与论文的关键指标可比，偏差是否落在事先声明的容差内。讲得清： 差异是否被归因到环境、数据、实现或论文描述不足等具体原因，结论能否被他人按记录独立复核。

可选择的突破方向：  
优先考虑以下五个方向，也允许提出其他具有明确复现价值的子问题。  
复现清单： 从论文正文、补充材料和仓库中抽取必需材料与最小复现路径，标注每项的来源、版本与缺失状态，形成可勾选的清单。环境检查： 记录依赖版本、硬件与驱动、随机种子和关键系统设置，输出可在其他机器上重建的环境快照，并识别与论文声明不一致之处。参数复原： 处理正文、附录与代码默认值之间的冲突，说明每个关键参数的取值依据，区分论文明确给出、从代码推断和自行设定三类。结果比较： 把复现输出与论文表格、曲线或指标对齐，明确比较的口径、容差与统计方式，区分数值波动与方法性差异。复现报告生成： 把材料、环境、参数、日志、对比结果和归因组织成可核验的报告，给出可复现、部分复现或不可复现的分级结论及依据。  
参赛者只需要选择一个明确问题，形成能够真实运行、独立验证、持续改进的最小成果。

平台固定运行 3 个案例，比较不加载 Skill 与加载参赛 Skill 时的实际结果。双方使用相同案例输入、任务要求和可比条件；需要相对比较的评分项使用组织方预先固定的白板。白板是对照结果，不是参赛者答案。

#### 2. 评分维度概要

原题满分 **100 分**。GitHub 公开作品链接为额外附加分，最高加 **5 分**。综合三个固定案例的实际表现和提交材料评分，各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。

| 评分维度 | 分值 | 评分点及分值 | 考察内容 |
|-|-|-|-|
| 实际效果 | 40 分 | 任务完成度 15 分；结果正确性 15 分；结果完整性 5 分；结果可核验性 5 分 | 是否按论文材料走完“材料定位—环境配置—参数复原—代码运行—结果比较—复现结论”的闭环，并交付与论文表图对应的结果。；复现得到的指标、曲线与表格数值是否与论文一致且在容差内，差异是否被正确解释，以及转述的论文结论、超参和数据切分是否准确。；是否覆盖论文声明的主要材料、关键超参与复现结论所需的全部证据。；他人能否按提交的 commit、环境快照、数据版本与命令重跑并复算指标。 |
| 使用增益 | 25 分 | 质量增益 15 分；效率增益 5 分；增益可验证性 5 分 | 相同条件下加载 Skill、插件或工作流后，相比不加载的基础 Agent，复现产物的完成度、正确性与归因质量是否提升。；是否减少环境试错、参数查找、重复运行与人工核对条目数。；是否通过公平对照证明质量或效率改善。 |
| 创新增益 | 15 分 | 新增能力 5 分；方法改进 5 分；创新证据 5 分 | 是否形成基础 Agent 或现有方案不具备、或难以稳定实现的能力，例如把论文叙述映射为可执行参数表、把训练日志映射为差异归因、生成带证据链接的复现报告。；清单结构、环境快照方式、容差设定与失败分级等方法是否带来实质改进。；是否证明创新点相对已有方案的边界与价值。 |
| 可靠体验 | 10 分 | 调用与易用性 3 分；运行稳定性 4 分；异常处理 3 分 | Agent 是否能正确触发和调用，用户是否能按说明完成一次完整复现。；在不同论文、不同仓库结构与重复运行下能否持续产出可核验结果。；对仓库不可访问、依赖冲突、算力不足、数据需申请、评价脚本缺失、结果对不上等情况的识别与处置能力。 |
| 生态贡献 | 10 分 | 文档完整性 3 分；资源可复用性 4 分；分享推广价值 3 分 | 使用说明、依赖、配置、示例、适用范围、限制与维护信息是否齐全。；Skill 本体、脚本、清单模板、环境快照脚本、结果对比表与归因表等资源能否被他人复用。；是否沉淀可分享的案例、Benchmark、复现方法与真实经验。 |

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
| 阅读/解析结果 | 按题目要求的答案、结构化字段、翻译或知识结构；完成标准：覆盖任务要求且能回到材料定位 |
| 证据与边界 | 页码、段落、图表、字段或公式位置；未报告和不确定项；完成标准：关键结论可复核，无法判断不被写成事实 |
| 运行状态 | 成功、部分完成、无法判断或拒答及原因；完成标准：异常原因和可人工接管位置清楚 |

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
