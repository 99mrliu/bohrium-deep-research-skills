# Nano Reading Composer 提交说明

## 好任务

科研断言即使已经拆分并绑定证据，下游仍可能因图结构不一致、序列化转义错误、来源字段缺失或标识符语义夸大而难以复用。本作品聚焦下游组装与阅读工程：将 Agent 从实际论文撰写的规范化语义包，确定性地转换为机器可读 Nanopublication 和可离线复核的阅读视图。它不把结构通过误称为科学正确，也不替代上游证据检索与语义裁决。

## 好作品

完整契约见 `SKILL.md` 与 `references/packet-spec.md`。生产环境读取 `/input/case.json`、`/input/task.md` 和实际材料，先写 `/app/output/result.json` 的 `partial` 检查点；Agent 在 `/app/work/packet.json` 记录原子断言、受控谓词、限定条件、最小证据、定位、真实来源元数据与置信依据。随后脚本输出：

- 每条断言一个 Nanopublication，各含 head、assertion、provenance、publication-info 四个命名图；assertion 图保留结构化 qualifiers 与人读标签，provenance 图以 `prov:wasDerivedFrom` 从 assertion 图指向证据并记录来源字段已提供/未提供状态，publication-info 图记录生成活动、完整/部分元数据状态以及显式时间/Agent 或明确的未提供状态；
- 等价内容源的 TriG、JSON-LD 1.1、离线 HTML 和 `result.json`（质量审阅结果嵌入其中，不作为额外导出产物）；
- 来源哈希、证据完整性、图链接、结构化定位、PublicationInfo 完整性、动态及嵌套合同路径/类型、HTML 结构和确定性重建检查；
- 非阻断 `review` 命令与完整质量审查：复合句候选、重复三元组、长引文、缺失 atomicity/minimality 说明和发布元数据缺失均给出可执行建议；审阅发现同时进入结果与阅读视图；
- 诚实 `success / partial / error`、uncertainty、warnings/errors 与 change records。

标识符为内容派生的本地 URN，明确不可解析且不是 Trusty URI。脚本使用 Python 3 标准库，不联网、不安装依赖；PDF/OCR 阅读由 Agent 使用平台工具完成。闭合一词指版本内受控词表，通用科研关系与样例专用关系均列于 `references/predicate_map.json`。

## 好效果

本包仅包含明确标注的合成软件示例，不附带预生成示例输出。实际执行 compose、check 与 review 后，20 条不同断言生成 20 个 Nanopublication、80 个命名图及 TriG、JSON-LD、HTML；21 类结构检查全部通过，增强示例的质量审查为 0 findings。19 项回归全部通过，覆盖旧版 73 分基线包形状（不含新增可选字段）仍可完整组装、复合陈述被非阻断提示而非误拒、合法并列实体、陈述与三元组数值一致性审阅、qualifiers/Provenance/PublicationInfo 图放置、来源/发布元数据完整性、恶意合同覆盖、定位/推理说明类型、CRLF 精确引文、嵌套合同类型、失败后陈旧工件清理、review 命令、重复检测、来源元数据、HTML 转义和确定性导出。相同输入重复执行所得工件逐字节一致。

本修订刻意不采用“新增字段全部必填、复合句直接拒绝”的严格策略：本地复现表明该策略会把合法旧包和审阅候选误判为失败。v1.2 保留基线兼容性，同时把拆分与完整性机会显式暴露给 Agent。

这些是本地可复现的工程检查，不是外部 RDF 推理认证、正式案例结果、基础 Agent 对照或平台分数。
