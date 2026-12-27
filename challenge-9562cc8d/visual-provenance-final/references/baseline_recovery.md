# 74 分基线恢复记录

- 平台记录：attempt `160233`，challenge `challenge-9562cc8d`，最终分 `74.00`，outcome `partial`；无分项日志，因此不推断扣分点。
- 该 attempt 的 `raw_messages.jsonl` 明确说明作品重心为 `visual-provenance`，不是随后 `160234` 的 publication-renderer。
- 本地 `5th/analysis/9562cc8d__visual-provenance/skill` 的 11 个文件与 GitHub commit `9530bff7c2637f4e5e5399d6893e2065c74e241f` 对应路径逐文件 Git blob 哈希一致。
- 恢复后使用原 12 行合成分类示例端到端运行，退出码 0，`result.status=success`，独立验证通过。默认系统 Python 缺少 matplotlib；测试仅在系统临时目录创建隔离环境，未写入技能或工作区依赖。
- 失败复现保存在本轮输出的 `failing-before.log`：基线缺少可编辑长表/来源回链、箱线图账本没有五数/须线、PDF/SVG 重复运行不一致、无来源快照与版式/导出审计。

本目录由该 74 分基线复制后改进，没有采用后续 68/71/72 分的其他改版。平台正式案例材料未提供，所有运行结论仅限明确标注的合成示例。
