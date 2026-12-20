# Source Version Adjudicator

## 好任务

科研资料库中的同名文件、重复下载、别名和管理备注不能单独证明出版版本。把备注中的年份当作论文事实、把哈希相同解释为修订关系，都会污染后续分类、命名和检索。本作品处理这一上游证据问题：每个输出字段均须关联实际输入中的定位与引文，并明确区分正文观察、管理声明、推断和未知；重复副本与预印本、正式版、修订版、补充材料分别建模。它不负责文献发现、精读或翻译，也不以事务幂等控制为目标。

## 好作品

安装后按以下顺序运行：

```bash
S=/skills/weekly-skill/scripts/adjudicator.py
python3 $S inspect --input /input --work /app/work --output /app/output
# 阅读 inspection.json、task.md、提取文本和管理备注，编写 decisions.json
python3 $S validate --input /input --work /app/work --decisions /app/work/decisions.json
python3 $S execute --input /input --work /app/work --output /app/output --decisions /app/work/decisions.json
python3 $S finalize --input /input --work /app/work --output /app/output --decisions /app/work/decisions.json
```

`inspect` 立即写出诚实 partial，盘点全部普通文件与目录、权限、SHA-256、提取状态、跳过符号链接和查询；单文件读取失败不中断其余文件。`validate` 检查 JSON Pointer、字段值、原文片段、页/行定位、版本关系、冲突声明与操作路径；`execute` 仅执行显式声明的输出目录复制或文本/JSON 写入，失败时保留 completed/failed/skipped 回执；`finalize` 保留原 `case_id` 和全部 `output_contract` 字段，并由盘点错误、验证及操作回执计算顶层 `status`。依赖 Python 3 标准库，PDF 文本提取使用已有 `pdftotext`；无提取器、无文本层或证据不足时保留 unknown/partial。具体决策格式见 `references/evidence-model.md`。

最小示例全部使用合成文件：

```bash
bash /skills/weekly-skill/examples/run_example.sh /tmp/source-version-adjudicator-example
python3 /skills/weekly-skill/examples/test_regressions.py \
  --script /skills/weekly-skill/scripts/adjudicator.py \
  --root /tmp/source-version-adjudicator-regressions
```

## 好效果

本地合成端到端测试覆盖 6 个输入、6 条字段证据、2 条版本关系和 3 个实际操作，生成恢复文件、整理副本、索引及完整 `result.json`；完整复跑后的结果逐字节一致。测试确认：正文的 2026 年与管理备注的 2025 年同时保留并标为冲突；哈希相同仅支持 `duplicate_of`；含不支持 DOI 的决策以非零状态拒绝。新增三组回归先在 68.00 基线对应 commit 上复现失败，再在改进版通过：合同字段/嵌套查询、异常文件盘点、操作失败回执。异常用例实际生成空文本 PDF、非法 UTF-8、无权限文件和预先存在的冲突输出，并确认失败后的结果为 partial。上述结果仅证明合成 fixture 上的机制有效性，不是平台正式案例得分；相对基础 Agent 的增益由平台固定对照评估。
