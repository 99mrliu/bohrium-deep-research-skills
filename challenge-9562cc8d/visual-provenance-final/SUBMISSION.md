# 科研数据可视化提交：Visual Provenance Final

## 好任务

科研图件的一个隐蔽风险是图形与所依据的数据版本、记录筛选或统计口径脱节。CSV 与 SQLite 快照不一致、混合类型被转成零、重复行被静默删除、相关系数使用不同样本却未说明，都会使外观正常的图失去证据价值。本作品解决上游数据身份、行级来源和统计复算问题，适用于表格或 SQLite 驱动的描述统计与科研可视化；不替代实验设计、领域真实性鉴定或统计方法创新。

## 好作品

Skill 安装到 `/skills/weekly-skill` 后运行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/run_case.py \
  --input-dir /input --work /app/work --out /app/output
```

程序读取实际 `case.json`、`task.md` 和材料，立即写入诚实 `partial`。它计算源文件 SHA-256，检查候选 CSV/SQLite 快照，审计缺失、混合类型、完整行重复和 IQR 异常而不静默删行，按任务语义选择分组或回归目标，并生成统计表、300 dpi PNG、PDF、SVG、独立图注和实际运行代码。`figure_data.json` 将直方图 bin 边界/计数、箱线图五数/须/离群点、散点和热图单元绑定到源文件、列、行号、过滤条件和计算式；独立验证器重新读取原始输入与来源快照复算。`result.json` 保留原 `case_id` 与完整 `output_contract`，动态映射产物并记录来源、不确定性和变更。快照冲突、复算或预检失败不会标为成功。

本轮保持 74 分基线的数据发现、审计、统计与选图规则，只强化成图保真：显式箱线图统计避免渲染器隐式须线差异；热图固定 [-1,1] 色标并校验 SVG 显示文本；固定 89–183 mm 画布、最小 7 pt、真实文字边界审计和 PDF 嵌入字体检查；固定元数据实现重复运行字节一致。`chart_data.csv` 供表格软件编辑，`figure_index.html`/`provenance_links.json` 回链 SVG 活文本锚点与 `source_snapshot/` 原始来源，避免只有图片没有可追溯数据。

`references/method.md` 给出统计定义和适用边界，`references/output_contract.md` 给出失败语义，`examples/` 是明确标注的合成示例。依赖仅为 Python 3、NumPy 和 Matplotlib，无需网络或数据库服务。

## 好效果

本地真实执行的 12 行合成分类示例保留全部记录，生成 4 张三格式图件、可编辑长表、来源快照和相对回链索引；独立验证器通过。九个合成回归测试覆盖契约、回链、箱线图五数、热图 SVG 文本、版式/导出、三类图形数值篡改失败、快照篡改失败、重复运行逐字节一致、无数据失败和 CSV/SQLite 快照冲突。示例中的缺失、`bad` 混合类型、重复和 IQR 异常均被审计，显式单位与面板字母已目检。人为制造 CSV/SQLite 单元格差异后，两种来源仍真实分析，但状态为 `partial` 并披露冲突。无数据输入返回 `unable_to_determine`，未生成虚构结论。

这些结果证明声明的计算与失败规则在合成示例上可运行、可复核；尚未获得平台固定案例材料，也未自行运行基础 Agent 对照，因此不声称平台分数或相对增益数值。
