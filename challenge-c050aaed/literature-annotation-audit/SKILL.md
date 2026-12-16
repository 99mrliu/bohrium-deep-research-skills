---
name: literature-annotation-audit
description: 对真实科研文档库执行来源—版本—变更可审计的安全修复；盘点文件/权限/hash，依据明确管理说明维护版本与 alias，在 work mirror 应用恢复/索引操作，保留 diff、冲突、回滚证据并生成动态 result contract。适用于 aliases、administrative version notes、metadata、recovery/index operations 和需诚实标注无证据问题的案例。
---

# Literature Annotation Audit

## 触发与不触发

**触发**：用户给出文献库/阅读资料目录，要求修复文件、盘点重复、保留版本关系、维护元数据、建立 alias、恢复丢失文件、重建文件索引并留下可复核操作记录。

**不触发**：文献检索、论文内容判断、学术写作、无来源的自动问答；也不要仅凭标题推断重复/版本、访问私人 Zotero、编造原论文或出版商修订。本 Skill 不替代 PDF/OCR 批注坐标抽取。

目标是**实际执行修复并交付**，不是只给建议。脚本为 Python 3 stdlib，无安装、网络或凭证依赖。

## 路径与预算

- `/input`：永远只读；先读完整 `/input/task.md`、`/input/case.json` 和实际材料。
- `/app/work`：唯一应用修复的 mirror，固定为 `/app/work/repaired_library`。
- `/app/output`：报告、`result.json` 和最终 `/app/output/repaired_library`。
- 总预算 900 秒；先交付 honest partial，再增量完善。不要把时间耗在语义猜测或检索框架上。

规范细节：[输入发现](references/input-discovery.md)、[plan schema](references/plan-schema.md)、[result contract](references/result-contract.md)、[异常恢复](references/recovery.md)。

## 必做执行流程

以下 `SKILL_DIR` 是安装后的本 Skill 目录（平台通常为 `/skills/weekly-skill`）。命令中的 raw plan 必须由 Agent 根据**当前实际输入**编写，不能复用 examples/plan.json。

### 1. 盘点并尽早保存 partial

```sh
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/audit_library.py" inventory \
  --input /input --output /app/output/inventory.json
python3 "$SKILL_DIR/scripts/audit_library.py" result \
  --input /input --inventory /app/output/inventory.json \
  --output /app/output/result.json
```

此时 result 必须显示阶段未完成的 partial；不要等全部成功才写结果。即使 inventory 失败，也立即单独运行不带 `--inventory` 的 result 命令以保留失败状态。审阅文件清单、权限、hash 重复组和 case 的 `output_contract/questions/recovery/index operations`。

### 2. 将明确管理指令转成 plan

在 `/app/work/raw_plan.json` 写结构化操作。只纳入实际要求且受支持的操作；每个源操作带 `expected_source_sha256`。版本/alias 引用管理说明的 `source_path + line_start/line_end + 逐字 quote`。不支持、歧义、缺字段和冲突不要猜，保留给 plan 进入 issues。

```sh
python3 "$SKILL_DIR/scripts/audit_library.py" plan \
  --input /input --inventory /app/output/inventory.json \
  --plan /app/work/raw_plan.json --output /app/output/plan.validated.json
```

读回 validated plan 和 issues。若需回答 case questions，只能根据可回读文本另写 evidence-backed question results；无证据就保持 null。

### 3. 显式应用，仅修改 work mirror

```sh
python3 "$SKILL_DIR/scripts/audit_library.py" apply \
  --input /input --work /app/work \
  --plan /app/output/plan.validated.json --output-dir /app/output
```

apply 生成 change records、前后 hash/diff、library audit 和 recovery manifest。重复内容仅按 SHA-256 判定；版本关系仅采用明确管理证据；冲突不静默。不得直接编辑 `/input`，也不要把手工变更伪装成脚本记录。

### 4. 独立验证并交付

```sh
python3 "$SKILL_DIR/scripts/audit_library.py" verify \
  --input /input --work /app/work \
  --inventory /app/output/inventory.json \
  --apply-report /app/output/apply_report.json \
  --output /app/output/verification.json
python3 "$SKILL_DIR/scripts/audit_library.py" deliver \
  --input /input --work /app/work \
  --apply-report /app/output/apply_report.json \
  --verification /app/output/verification.json --output-dir /app/output
```

verify 必须确认源文件集/hash/mode/readability 不变、最终 work hash 符合最后变更记录。verify 失败时 deliver 会拒绝；保留 partial 与恢复现场，不强行交付。

### 5. 生成动态 result 并检查 contract

```sh
python3 "$SKILL_DIR/scripts/audit_library.py" result \
  --input /input \
  --inventory /app/output/inventory.json \
  --plan /app/output/plan.validated.json \
  --apply-report /app/output/apply_report.json \
  --verification /app/output/verification.json \
  --recovery /app/output/recovery_manifest.json \
  --delivery /app/output/delivery.json \
  --output /app/output/result.json
python3 "$SKILL_DIR/scripts/audit_library.py" contract \
  --input /input --result /app/output/result.json \
  --output /app/output/contract_check.json
```

如有证据化问题结果，在 result 命令增加 `--question-results /app/work/question_results.json`。`result.json` 必须动态保留实际 `case_id` 和 `output_contract` 的**全部字段**；未知字段留空并列入 `_audit.unpopulated_contract_fields`。最终读回 JSON/JSONL，检查 sources、uncertainty/issues、change_records、recovery 与交付路径，不能把不支持操作、缺失材料、无证据问题写成完成。

## 回滚与边界

只有用户/任务明确要求回滚时才执行 `rollback`；它将新建文件隔离到 work、逆向 move，并用精确备份恢复覆盖前内容。命令和限制见 recovery 规范。重复运行是同内容 no-op，同 plan 完全重跑会保留首轮证据；不要用删除目录来制造“成功”。

最小合成（非官方）端到端示例：`examples/run_example.sh`；边界与回滚测试：`examples/tests/test_boundary.py`。示例结果不代表官方得分或案例。
