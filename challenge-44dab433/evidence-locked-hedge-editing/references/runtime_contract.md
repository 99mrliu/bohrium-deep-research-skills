# 运行与输出契约

本文件只规定可执行接口、机器校验和失败恢复；编辑判断见 `editorial_policy.md`。

## 命令

以下 `SKILL_DIR` 指 Skill 安装目录，不由当前工作目录推断：

```bash
python3 "$SKILL_DIR/scripts/evidence_workbench.py" prepare \
  --input /input --work /app/work

python3 "$SKILL_DIR/scripts/evidence_workbench.py" finalize \
  --input /input --work /app/work --output /app/output
```

查看接口：`python3 "$SKILL_DIR/scripts/evidence_workbench.py" --help`，也可对 `prepare`/`finalize` 使用 `--help`。脚本只用 Python 标准库。

`prepare` 递归读取输入中的 UTF-8 文本，从根目录 `case.json` 提取 `case_id`，生成：

- `work/input_manifest.json`：每个输入的根目录相对路径、原始字节 sha256、字节数；
- `work/source_digest.md`：带文件边界的全部输入文本；
- `work/agent_contract.md`：当前案例的路径与账本提示。

`finalize` 重新计算输入清单，与 prepare 时比较；输入变化必须重新 prepare。它读取 `work/revision.json`，成功才写 `output/result.json`、`revised_discussion.md`、`change_log.md`。重新 finalize 前会清除这三个同名旧产物，避免失败后误读旧 complete。

## revision.json schema

顶层必须是对象，必需字段如下；额外字段可保留给 Agent 内部审计，但不会替代必需字段。

```json
{
  "case_id": "与 case.json 相同",
  "manuscript_path": "materials/discussion.md",
  "revised_text": "完整讨论正文",
  "status": "complete",
  "uncertainties": [],
  "changes": [
    {
      "before": "原稿逐字片段",
      "after": "修订稿逐字片段；整段删除时为空字符串",
      "rationale": "为什么此改动必要且不改变证据力度",
      "evidence": {
        "source": "materials/research_record.md",
        "quote": "该输入中的逐字连续片段"
      }
    }
  ],
  "preservations": [
    {
      "kind": "design_limit / negative_result / numeric_result / comparison / follow_up / locked_text / faithful_translation / other",
      "original_quote": "指定原稿中的逐字片段",
      "revised_quote": "完整修订正文中的逐字片段",
      "rationale": "为什么必须保留",
      "evidence": {
        "source": "materials/research_record.md",
        "quote": "研究材料中的逐字连续片段"
      }
    }
  ],
  "no_change_rationale": "仅 changes=[] 时必填"
}
```

路径均相对于 `--input` 根目录，必须能在 manifest 找到，不能含 `..`。`manuscript_path` 指定唯一原稿，不能是 `case.json`。任何 `evidence.source` 都不能是该原稿；应指向非原稿的研究记录、编辑要求或其他依据材料。`quote` 是相应文件中的逐字连续子串，不是相近转述，不跨文件拼接。

### 改动校验

- `changes` 每项必须有非空 `before`、字符串 `after`、非空 `rationale` 和一个 `evidence` 对象。
- `before != after`；`before` 必须存在于指定原稿，非空 `after` 必须存在于完整修订正文。
- 删除整句用 `"after": ""`，不要在正文留下删除标记。
- `changes=[]` 合法，但必须有非空 `no_change_rationale`，且 `revised_text` 与原稿逐字相同。

### 保留与正文校验

- `preservations` 每项必须有 `kind`、`original_quote`、`revised_quote`、`rationale`、`evidence`。
- `original_quote` 必须存在于指定原稿，`revised_quote` 必须存在于修订正文，`evidence.quote` 必须存在于其非原稿来源。
- 所有 `evidence`（包括改动与保留）都会检查 source/quote 的逐字对应。
- `revised_text` 必须是非空完整正文。其数值 token（含小数、百分号、科学计数法及千分位形式）必须能在原稿或任一非原稿输入中找到同形 token；这用于拦截新增数字，不是统计复算。
- `status` 只能是 `complete`/`partial`。`partial` 的 `uncertainties` 必须是非空字符串数组，逐项说明限制；`complete` 可用空数组。

## result.json 与文本产物

`result.json` 至少包含：

- `case_id`；
- `result.text`：与 `revised_discussion.md` 对应的完整修订正文；
- `evidence`：改动与保留项的 source、quote、理由及定位组成的数组；
- `status`、`uncertainties`；
- `audit`：验证器版本、原稿路径、manifest 与 revision 哈希、改动数、保留项数、检查过的数值 token 数。

`change_log.md` 展示每项改动的 before/after/rationale/材料依据和保留账本。输出文件均为 UTF-8 文本。

## 失败处理

- 命令校验失败会打印 `ERROR:` 并非零退出；不要声称 complete。
- JSON/schema、case_id、路径、引文或数字错误：修正 `revision.json` 后重跑；这些是机械可修复问题。
- 输入哈希变化：重新 prepare，并重新确认原稿角色与账本。
- 材料不足、科学含义无法确定：可交完整原稿或已完成的安全修订，设置 `partial` 并写清 `uncertainties`；若未作改动仍需 `no_change_rationale`。partial 也必须通过 schema 和引文守门。
- 原稿不可读、case_id 缺失或 finalize 持续失败：明确报告失败及缺失项，不伪造结果文件或验证状态。

守门不判断引用是否真正支持 rationale，也不保证所有必要信息都已列入账本；Agent 仍须完成语义复核。
