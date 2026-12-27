# 合成示例（非官方案例）

本目录只验证离线检索工程，不含官方题目答案、真实科研结论或任何 PDF 文件。PDF 失败分支由 `tests/run_tests.py` 在临时目录复制合成输入后动态创建无效 `scan.pdf`；显式 `pdftotext` 验收应记录失败，不能声称已提取扫描手写内容。

```bash
OUT_DIR=/path/to/output WORK_DIR=/path/to/work bash examples/run_example.sh
```

从 `skill/` 目录运行时，可直接 `bash examples/run_example.sh`。默认输出到本作品目录的 `outputs/example-run`，检查文件到 `outputs/example-work`；两者均不在提交 bundle 内。可用环境变量改到 `/app/output` 与 `/app/work`。

流程先真实 build 六条问题，再用 `agent_answers.json` 定稿。后者是本 Agent 打开当次 snippet 后手写的合成示范，包含四个 `supported` 与两个 `unanswered`；它不是搜索引擎自动生成的答案。`result_draft.json` 验证草稿值和额外字段保留。若修改任何输入、问题或版本关系，必须重新 build、重新审读 snippet 并更新示例证据 ID，不能复用旧答案。

示例另在 `annotations.json` 放入 4 条合成批注，覆盖 JSON 字符串的 JSON pointer、CJK 精确行定位、声明旧 hash 和抽取文本中不存在的 quote。后两条保留为 `needs_review` warning 与卡片，不阻断 build/finalize；它们不能被称为“已核验锚点”。`documents.jsonl`、答案 evidence、HTML 命中区和卡片区通过 `annotation_ids` / `knowledge_card_ids` 互链。重复 finalize 若要保留 draft 值，必须继续传同一份 `result_draft.json`。

对已定稿库做只读复用（不修改库）：

```bash
python3 ../scripts/workbench.py query \
  --library-dir "$OUT_DIR" --query "opaque envelopes" --tag methods \
  --since 2025-01-01 --until 2025-12-31 --output /tmp/query-result.json
```

查询输出会保留命中路径、来源 hash、批注/卡片回链与延续库内哈希链的 `change_record`；库目录前后逐字节不变。
