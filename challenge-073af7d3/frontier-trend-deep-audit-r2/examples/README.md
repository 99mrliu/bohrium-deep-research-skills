# SYNTHETIC 示例（全部虚构）

本目录只演示数据契约和可复算过程。**所有标题、DOI 样式标识符、引用数、定位、记录及结论均为虚构，不对应真实文献，不可作为研究事实引用。**

## 一键运行

```sh
./examples/run_example.sh
```

脚本使用自身位置定位 Skill，因此也可从任意当前目录调用；只需 Python 3 标准库。它会：

1. 用 `synthetic_case/{case.json,records.json,analysis.json}` 重新生成 `example_output/` 的全部十三个文本产物；
2. 断言研究问题/实际范围/纳排协议齐全，18 条原始记录去重为 17 条 canonical、一个 unknown year、七个日历年、四条补零主题轨迹、两个结构化主题事件、两个前沿候选、三个阶段和八条证据矩阵记录；
3. 故意用 `analysis_broken.json` 引用不存在的 `record-does-not-exist`，要求退出码为 2，并检查 `broken_output/result.json` 为 `blocked`。

好例为 `partial` 是预期结果：`r012` 没有有效年份，`r017` 缺引用数；脚本不会为了得到 `ok` 而隐藏这些限制。坏例的非零退出是预期校验行为，不代表示例脚本失败。

完整回归（27 项，含数值对账、日期口径敏感性与自定义优先级、主题端点证据、when/why、事件窗口、前沿反证、阶段证据、空白近失记录、合同保留与全产物确定性）：

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

## 单独运行好例

在 Skill 根目录执行：

```sh
PYTHONDONTWRITEBYTECODE=1 python3 scripts/temporal_audit.py \
  --case examples/synthetic_case/case.json \
  --records examples/synthetic_case/records.json \
  --analysis examples/synthetic_case/analysis.json \
  --outdir examples/example_output
```

成功校验时进程返回 0，JSON `status` 独立取 `ok` 或 `partial`。输入/证据结构错误返回 2，未预期异常返回 3；后两者会尽量写一个 `blocked` 的 `result.json`，不会补造结论。

## 产物阅读顺序

1. `result.json`：状态、原始 `output_contract` 字段及汇总答案；
2. `audit.json`：日期口径、逐版本日期、去重谱系、候选近似重复、补零/小样本/右截断、拐点公式、阶段覆盖、前沿筛查及限制；
3. `annual_counts.csv`、`topic_year_counts.csv`、`topic_trajectories.csv` 与 `date_basis_sensitivity.csv`：可复算计数、零值主题轨迹和四种日期口径对照，均带证据 ID；
4. `evolution_events.csv`、`frontier_screen.json` 与 `evidence_coverage.json`：when/why 事件、主题端点/逐年证据、近期轨迹与有理由近失记录、逐产品覆盖；
5. `evidence_matrix.csv`：每条趋势、演化、有界空白和前沿候选的证据、依据、claim_type 与事件回链；
6. `normalized_records.jsonl`：原 DOI、规范 DOI、各日期原值/解析值、canonical 谱系和日期来源版本；
7. `artifact_manifest.json`：十二份非自指产物的字节数和 SHA-256；
8. `review_outline.md`：含执行摘要、日期口径敏感性、主题端点证据和前沿近期轨迹的综述骨架。

`r001`/`r002` 是同一虚构工作的两个版本：DOI 规范化后相同，`r001` 为 canonical，但 `first_public` 计数日期来自 `r002` 的 2017 preprint。`r003`/`r009` 仅为近似标题候选，不合并。这两个例子共同说明“记录去重”与“版本日期抹除”不能混为一谈。
