# 合成示例（非官方案例）

本目录只验证离线检索工程，不含官方题目答案或真实科研结论。`scan.pdf` 是为了保持提交包纯文本而放置的**无效 PDF 文本占位**，默认被跳过；显式 `pdftotext` 验收应记录失败，不能声称已提取扫描手写内容。

```bash
OUT_DIR=/path/to/output WORK_DIR=/path/to/work bash examples/run_example.sh
```

从 `skill/` 目录运行时，可直接 `bash examples/run_example.sh`。默认输出到本作品目录的 `outputs/example-run`，检查文件到 `outputs/example-work`；两者均不在提交 bundle 内。可用环境变量改到 `/app/output` 与 `/app/work`。

流程先真实 build 六条问题，再用 `agent_answers.json` 定稿。后者是本 Agent 打开当次 snippet 后手写的合成示范，包含四个 `supported` 与两个 `unanswered`；它不是搜索引擎自动生成的答案。`result_draft.json` 验证草稿值和额外字段保留。若修改任何输入、问题或版本关系，必须重新 build、重新审读 snippet 并更新示例证据 ID，不能复用旧答案。
