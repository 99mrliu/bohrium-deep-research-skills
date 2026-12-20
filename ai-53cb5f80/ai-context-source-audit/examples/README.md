# SYNTHETIC 最小端到端示例

**合成示例，非 P01，不用于估计分数。**

本例只证明文本 Skill 的机械流程可以运行，不提供任何固定案例答案，也不估计 R、V、S 或总分。三个语义裁决由人在 `synthetic-decisions.json` 中显式预置；运行器不会根据词形自动作判断。

## 运行

从 Skill 根目录执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 examples/run_synthetic.py
```

只依赖 Python 3 标准库。运行器在 `examples/` 内创建临时目录和小 DOCX，依次调用：

1. `contract_guard.py scaffold`：生成带 `verdict: null` 的诚实 partial；
2. `docx_anchor_map.py`：抽取全文段落、表格、黄色/青色高亮和上下文，记录 DOCX SHA256；
3. 按 `synthetic-decisions.json` 组装结果，并保留合同额外字段 `synthetic_label`、`review_scope`、`run_mode`；
4. `contract_guard.py validate --anchor-map ...`：检查结构、候选覆盖/顺序及逐字引文定位。

临时 DOCX 在运行结束或异常退出时删除，不留在 bundle。重复运行会覆盖下列真实生成的文本 JSON：

- `synthetic-output/scaffold.json`：未裁决起点；
- `synthetic-output/anchor-map.json`：完整段落、表格、高亮和逐候选绑定；
- `synthetic-output/result.json`：三项显式 decisions 的最终合成结果；
- `synthetic-output/validation.json`：机器校验报告；
- `synthetic-output/run-metadata.json`：实际命令、退出码、版本、输入/脚本哈希、检查结果与临时 DOCX 清理状态。

`SYNTHETIC` 标签在源输入、decisions、result 和运行元数据中均可见。表格里的青色高亮没有列入候选，用于演示“读取其他高亮但不扩候选”。

## 已知边界

本例只有普通正文段和一个单单元格表格，不覆盖文本框、脚注、修订、嵌入对象、跨段候选、严格 OOXML 命名空间或复杂嵌套表格。锚点脚本采用段内大小写敏感精确匹配，不做模糊对齐；遇到这些情况须依据警告使用环境已有工具补读，并如实缩小自动校验覆盖范围。
