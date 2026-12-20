# Nano Reading Composer 提交说明

## 好任务

科研断言即使已经拆分并绑定证据，下游仍可能因图结构不一致、序列化转义错误、来源字段缺失或标识符语义夸大而难以复用。本作品聚焦下游组装与阅读工程：将 Agent 从实际论文撰写的规范化语义包，确定性地转换为机器可读 Nanopublication 和可离线复核的阅读视图。它不把结构通过误称为科学正确，也不替代上游证据检索与语义裁决。

## 好作品

完整契约见 `SKILL.md` 与 `references/packet-spec.md`。生产环境读取 `/input/case.json`、`/input/task.md` 和实际材料，先写 `/app/output/result.json` 的 `partial` 检查点；Agent 在 `/app/work/packet.json` 记录原子断言、受控谓词、限定条件、最小证据、定位、真实来源元数据与置信依据。随后脚本输出：

- 每条断言一个 Nanopublication，各含 head、assertion、provenance、publication-info 四个命名图；
- 等价内容源的 TriG、JSON-LD 1.1、离线 HTML 和 `result.json`；
- 来源哈希、证据完整性、图链接、动态合同路径、HTML 结构和确定性重建检查；
- 诚实 `success / partial / error`、uncertainty、warnings/errors 与 change records。

标识符为内容派生的本地 URN，明确不可解析且不是 Trusty URI。脚本使用 Python 3 标准库，不联网、不安装依赖；PDF/OCR 阅读由 Agent 使用平台工具完成。闭合一词指版本内受控词表，通用科研关系与样例专用关系均列于 `references/predicate_map.json`。

## 好效果

本包仅报告明确标注的合成软件示例。实际执行 compose 与 check 后，20 条不同断言生成 20 个 Nanopublication、80 个命名图及 TriG、JSON-LD、HTML；图链接、三元组保留、来源与引文、动态及嵌套合同字段、HTML 离线结构和确定性重建检查全部通过。相同输入重复执行所得工件逐字节一致。伪引文与缺证据负例被预期拒绝；HTML/RDF 特殊字符转义测试通过。针对 JSON Schema 的附加测试确认全部属性均被保留，未填必填字段不会被错误覆盖为 `success`。

这些是本地可复现的工程检查，不是外部 RDF 推理认证、正式案例结果、基础 Agent 对照或平台分数。
