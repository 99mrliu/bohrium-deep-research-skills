# Nano Provenance Auditor 提交说明

## 好任务

论文结论常以复合句呈现，主体、比较方向、数值、条件和推测语气容易在结构化时脱落；仅复制整段摘要也无法逐条复核。本作品面向这一上游质量问题，把结论拆成单一主体—关系—客体断言，并建立 `来源文件 → 页/段 → 原文跨度 → 断言` 的可回溯链。它适用于需要从真实论文形成可审查知识单元的阅读任务，不负责 HTML 展示或 RDF 渲染。

## 好作品

运行入口、字段和异常语义见 `SKILL.md`。生产环境读取 `/input/case.json`、`/input/task.md` 与实际材料，先在 `/app/output/result.json` 写入诚实 `partial`，再在 `/app/work` 建立语料定位。Agent 负责语义拆解和证据选择；脚本负责可复现检查：

- 文本与 PDF 文本层提取、来源 SHA-256、页段锚点和字符偏移；
- 原子性、受控关系、直接与间接证据、最小跨度说明；
- 必需术语、数值、单位、限定词和推测语气保留诊断；
- 重复与冲突候选、来源元数据缺口、动态 `output_contract` 覆盖；
- `success / partial / error` 状态、uncertainties、warnings/errors 与 change records。

通过结构检查不证明语义蕴含或科学真实性；扫描件、图像表格和外部元数据认证需要运行时 OCR/渲染或人工接管。所有处理仅依赖 Python 3 标准库与运行时 `pdftotext`。

## 好效果

本包的效果证据限于明确标注的合成软件夹具，不是正式案例答案或平台分数。实际执行 `python3 -B scripts/run_example.py` 后，22 条不同的合成断言及其证据定位通过检查；将受支持的 `95 nm` 改为 `900 nm` 而保留真实引文的负例被 `numeric_retention_failed` 和 `required_term_missing` 拒绝。列表、字典、JSON Schema 合同形式及显式空白归一化测试均通过。另以本地生成的合成 PDF 走通实际 `pdftotext`、页段定位和合同输出路径。

这些结果证明工作流和指定质量控制可运行，不构成相对基础 Agent 的质量增益测量；固定三案例对照由平台评测产生。
