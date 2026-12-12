# SUBMISSION：source-span-synthesis

## 好任务

深度研究中最容易失控的不是“少找了一篇”，而是答案与原文脱节：引文改字后不可回查、观察与推断混写、不同设计的结果被多数票压平、固定语料未命中被误述为全球空白。本作品把“证据定位—逐字回查—claim 审计—冲突可比性—有边界综合”做成可执行质量门，服务综述、筛选、多来源检索、趋势和受限选题评估。价值在于让复核者能从任一 claim 回到具体来源片段，并清楚看到什么仍不可知。

## 好作品

- `SKILL.md` 给出 DeepSeek Harness 的逐步指令：读取 `/input/case.json` 与 `/input/task.md`，在 `/app/work` 工作，尽早向 `/app/output/result.json` 写诚实 partial，最终保留原 `case_id` 和 `output_contract` 全字段。
- `scripts/bootstrap.py` 仅用 Python 3 标准库，枚举真实输入并计算 SHA256；txt/md/csv/json/jsonl 直接读取，PDF 优先 `.parser/<原名去.pdf>.jsonl` 及同名 parser JSONL，否则调用已有 `pdftotext -layout`，保留 form-feed 页映射；失败标错而不猜文本。它生成 source catalog、协议与各工作模板，并在抽取前先落盘 partial。
- `scripts/audit.py` 校验跨引用、规范化空白后的逐字 quote、可用页/段/字符定位、claim 类型与推断前提、unknown 缺失信息、冲突六维、逐条筛选理由、多报告关系、三类空白和 contract 非空/类型。任何错误均非零退出，同时保留 partial、人类可读 `synthesis.md`、`evidence_matrix.csv` 和 `audit.json`。
- `references/schemas.md` 与 `references/synthesis-rules.md` 定义可复用结构和边界规则；`examples/` 提供无网络、完全虚构且自足的两文本最小案例及端到端运行器。

平台调用命令、异常处理和交付前人工核查见 `SKILL.md`。独立合成例调用：

```bash
python3 skill/examples/run_synthetic.py --output-dir outputs/final/synthetic-example
```

适用条件是证据必须来自实际可读文本；PDF 无 parser 时需要环境提供 `pdftotext`。脚本只验证结构与文本回查，不证明科学命题为真，不替代全文语义审查，也不证明全球检索完备。权限不足、检索为空和解析失败均需保留记录。

## 好效果

仅报告本次实际运行的合成验证，不声称平台分数、正式案例表现或基础 Agent 增益：

1. `run_synthetic.py` 真实串联 bootstrap 与 audit，最终退出码为 0。生成结果的 `status=success`，原 `case_id=SYNTHETIC-SPAN-001`，3 个原 contract 字段均非空且类型通过。
2. 审计实际通过 4 条逐字引文及页/段定位、4 条 claims（observation/inference/unknown）、1 个六维冲突、2 条筛选记录和 2 类空白；`quotes_verified=4`、`quotes_failed=0`，错误与警告均为 0。结果与 CSV/Markdown 产物位于 `outputs/final/synthetic-example/`。
3. 在指定 `_inbox/f8fb8bda-source-span-synthesis/` 独立复制同一合成例，将 E01 的“降低 4 分”篡改为“降低 5 分”后，audit 实际退出码为 2，`status=partial`，检测到 quote 不存在等 3 个错误，并保留四项 partial 输出；随后已清理该失败试验目录。

这些结果证明提交脚本的正向链路和一项引文损坏负向门可用，不构成与基础 Agent 的对照实验。
