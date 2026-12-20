# Source Version Adjudicator

## 好任务

科研资料库中的同名文件、重复下载、别名和管理备注不能单独证明出版版本。把备注中的年份当作论文事实、把哈希相同解释为修订关系，都会污染后续分类、命名和检索。本作品处理这一上游证据问题：每个输出字段均须关联实际输入中的定位与引文，并明确区分正文观察、管理声明、推断和未知；重复副本与预印本、正式版、修订版、补充材料分别建模。批量操作同时采用计划哈希、逐条日志、断点续跑、覆盖验收、幂等证书和安全回滚，保证证据判断能够落到可复核的真实文件交付。它不负责文献发现、精读或翻译。

## 好作品

安装后按以下顺序运行：

```bash
S=/skills/weekly-skill/scripts/adjudicator.py
python3 $S inspect --input /input --work /app/work --output /app/output
# 阅读 inspection.json、task.md、提取文本和管理备注，编写 decisions.json
python3 $S validate --input /input --work /app/work --decisions /app/work/decisions.json
python3 $S execute --input /input --work /app/work --output /app/output --decisions /app/work/decisions.json
python3 $S verify --input /input --work /app/work --output /app/output --decisions /app/work/decisions.json
python3 $S certify --input /input --work /app/work --output /app/output --decisions /app/work/decisions.json
python3 $S finalize --input /input --work /app/work --output /app/output --decisions /app/work/decisions.json
# 需要回滚时：python3 $S undo --work /app/work --output /app/output
```

`inspect` 立即写出诚实 partial，盘点全部普通文件与目录、权限、SHA-256、提取状态、跳过符号链接和查询；单文件读取失败不中断其余文件。`validate` 检查 JSON Pointer、字段值、原文片段、页/行定位、版本关系、冲突声明与操作路径；`execute` 先写带 `plan_hash` 的 `ops_plan.json`，逐条更新 `operations.jsonl`，续跑时以哈希核验并记录 `verified_skip`，冲突可按显式策略自动加后缀；`verify` 检查计划、回执、实际产物哈希和全部输入资料覆盖，把未复制但有证据引用的文件列为 reviewed，把遗漏和显式 planned skip 分开报告；`certify` 在两次 verify 均通过、两轮产物指纹一致且第二轮零新执行时才签发证书；`undo` 仅删除计划创建且哈希未变的文件；`finalize` 保留原 `case_id` 和全部 `output_contract` 字段，并综合盘点错误、验证、覆盖报告、操作回执和证书计算顶层 `status`。依赖 Python 3 标准库，PDF 文本提取使用已有 `pdftotext`；无提取器、无文本层或证据不足时保留 unknown/partial。具体决策格式见 `references/evidence-model.md`。

最小示例全部使用合成文件：

```bash
bash /skills/weekly-skill/examples/run_example.sh /tmp/source-version-adjudicator-example
python3 /skills/weekly-skill/examples/test_regressions.py \
  --script /skills/weekly-skill/scripts/adjudicator.py \
  --root /tmp/source-version-adjudicator-regressions
python3 /skills/weekly-skill/examples/test_transaction_regressions.py \
  --script /skills/weekly-skill/scripts/adjudicator.py \
  --fixture-maker /skills/weekly-skill/examples/make_fixture.py \
  --root /tmp/source-version-adjudicator-transactions
python3 /skills/weekly-skill/examples/test_verification_regressions.py \
  --script /skills/weekly-skill/scripts/adjudicator.py \
  --fixture-maker /skills/weekly-skill/examples/make_fixture.py \
  --root /tmp/source-version-adjudicator-verification
```

## 好效果

本地合成端到端测试覆盖 6 个输入、6 条字段证据、2 条版本关系和 3 个实际操作，生成恢复文件、整理副本、索引及完整 `result.json`；完整复跑后的结果逐字节一致。测试确认：正文的 2026 年与管理备注的 2025 年同时保留并标为冲突；哈希相同仅支持 `duplicate_of`；含不支持 DOI 的决策以非零状态拒绝。合同字段/嵌套查询、异常文件盘点、操作失败回执三组回归继续通过。r4 在同题 70.67 旧作方向上叠加事务控制后，平台 attempt 172536 实测 70.00；本轮保留其全部事务回归，并补入独立 `verify`、输入资料覆盖报告和带恢复建议的 `planned_skipped`。新增回归先在 70.00 的 r4 上失败，再在 r5 通过：未 verify 不得 complete，外部篡改导致验收与证书失败，删除 draft 关系会产生 `unaccounted_library_files`，显式 skip 可通过覆盖验收但最终保持 partial。原例四个资料文件中两个执行复制、两个列入 reviewed，未产生不必要的复制。上述结果仅证明合成 fixture 上的机制有效性，不宣称预先达到任何平台分数；相对基础 Agent 的增益由平台固定对照评估。
