# 合成示例（非官方案例）

本目录只验证离线检索工程，不含官方题目答案、真实科研结论或任何 PDF 文件。PDF 失败分支由 `tests/run_tests.py` 在临时目录复制合成输入后动态创建无效 `scan.pdf`；显式 `pdftotext` 验收应记录失败，不能声称已提取扫描手写内容。

```bash
OUT_DIR=/path/to/output WORK_DIR=/path/to/work bash examples/run_example.sh
```

从 `skill/` 目录运行时，可直接 `bash examples/run_example.sh`。默认输出到本作品目录的 `outputs/example-run`，检查文件到 `outputs/example-work`；两者均不在提交 bundle 内。可用环境变量改到 `/app/output` 与 `/app/work`。

流程先真实 build 八条问题，再用 `agent_answers.json` 定稿。后者是本 Agent 打开当次 snippet 后手写的合成示范，包含五个 `supported` 与三个 `unanswered`（含一个 tag 过滤 miss）；它不是搜索引擎自动生成的答案。`result_draft.json` 验证草稿值和额外字段保留。若修改任何输入、问题或版本关系，必须重新 build、重新审读 snippet 并更新示例证据 ID，不能复用旧答案。

示例另有一条结构化 margin note：`quote` 必须逐字出现在 `methods.json` 的标准化 body 中，才生成一条 annotation 和一张知识卡片。运行后可检查：

```bash
python3 scripts/workbench.py query --library-dir /path/to/output \
  --query "opaque envelopes" --tag methods --entity "opaque envelopes" --since 2025-01-01
```

该只读命令应返回 `methods.json` 与同一 card_id；`--tag does-not-exist` 应零命中并保留过滤原因。
