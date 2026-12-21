# Nano Reading Composer 提交说明

## 好任务

科研断言即使已经拆分并绑定证据，下游仍可能因图结构不一致、序列化转义错误、来源字段缺失或标识符语义夸大而难以复用。本作品聚焦下游组装与阅读工程：将 Agent 从实际论文撰写的规范化语义包，确定性地转换为机器可读 Nanopublication 和可离线复核的阅读视图。它不把结构通过误称为科学正确，也不替代上游证据检索与语义裁决。

## 好作品

完整契约见 `SKILL.md` 与 `references/packet-spec.md`。生产环境读取 `/input/case.json`、`/input/task.md` 和实际材料，先写 `/app/output/result.json` 的 `partial` 检查点；Agent 在 `/app/work/packet.json` 记录原子断言、受控谓词、限定条件、最小证据、定位、真实来源元数据与置信依据，并显式提供 Nanopublication 创建时间、阅读 Agent 和本地实体的人读标签。随后脚本输出：

- 每条断言一个 Nanopublication，各含 head、assertion、provenance、publication-info 四个命名图；限定条件与实体标签位于 assertion，证据派生、定位、置信与不确定性位于 provenance，显式时间、阅读 Agent 与组装 Activity 位于 publication-info；
- 等价内容源的 TriG、JSON-LD 1.1、离线 HTML 和 `result.json`，保留本地键、人读标签、结构化 qualifiers 和逐条证据审查；
- 来源哈希、证据完整性、图链接、图派生、时间/Agent、动态合同路径与基本类型、HTML 结构和确定性重建检查；
- 诚实 `success / partial / error`、uncertainty、warnings/errors 与 change records；失败时删除陈旧 RDF/HTML，不允许生成字段被 `contract_values` 覆盖。

标识符为内容派生的本地 URN，明确不可解析且不是 Trusty URI。脚本使用 Python 3 标准库，不联网、不安装依赖；PDF/OCR 阅读由 Agent 使用平台工具完成。闭合一词指版本内受控词表，通用科研关系与样例专用关系均列于 `references/predicate_map.json`。

## 好效果

本包报告明确标注的合成软件示例及本轮针对 73 分基线缺陷的本地复现。v1.1 实际执行 compose 与 check 后，20 条不同断言生成 20 个 Nanopublication、80 个命名图及 TriG、JSON-LD、HTML；17 类检查全部通过。基线曾把“Alpha 均值 4.5，且 Beta 均值 6.0”的复合陈述接受为单条断言，v1.1 已预期拒绝，同时允许合法并列实体表述。9 项回归覆盖 qualifiers 所在图、assertion graph 派生、PublicationInfo 时间与 Agent、恶意合同覆盖、定位/推理说明类型、CRLF 精确引文、动态字段空值与错误类型、失败后陈旧导出清理及确定性人读导出。相同输入重复执行所得工件逐字节一致，TriG/JSON/HTML 已目检，HTML 已用无头浏览器渲染检查。

这些是本地可复现的工程检查，不是外部 RDF 推理认证、正式案例结果、基础 Agent 对照或平台分数。
