# 合成示例（非官方案例）

本目录只验证离线检索工程，不含官方题目答案、真实科研结论或任何 PDF 文件。PDF 失败分支由 `tests/run_tests.py` 在临时目录复制合成输入后动态创建无效 `scan.pdf`；显式 `pdftotext` 验收应记录失败，不能声称已提取扫描手写内容。

```bash
OUT_DIR=/path/to/output WORK_DIR=/path/to/work bash examples/run_example.sh
```

从 `skill/` 目录运行时，可直接 `bash examples/run_example.sh`。默认输出到本作品目录的 `outputs/example-run`，检查文件到 `outputs/example-work`；两者均不在提交 bundle 内。可用环境变量改到 `/app/output` 与 `/app/work`。

流程先真实 build 六条问题，再用 `agent_answers.json` 定稿。后者是本 Agent 打开当次 snippet 后手写的合成示范，包含四个 `supported` 与两个 `unanswered`；它不是搜索引擎自动生成的答案。`result_draft.json` 验证草稿值和额外字段保留。若修改任何输入、问题或版本关系，必须重新 build、重新审读 snippet 并更新示例证据 ID，不能复用旧答案。

## 一键自检

```bash
python3 scripts/selfcheck.py --output-dir /tmp/annotation-search-workbench-selfcheck
```

自检独立创建合成语料，覆盖多题中英文/同义词/CJK、重复与旧版、零命中扩展、评分解释、源哈希和 snippet 源切片；另实际运行伪造 ID、篡改 snippet、显式 PDF 失败三个负例。`verification_summary.json` 汇总用例状态、每条命令期望/实际退出码、产物存在性与 SHA-256、指标和耗时，`logs/` 保留原始 stdout/stderr。正常结果为四个用例全通过、自检退出 0；两个伪造证据命令自身按合同退出 2。
