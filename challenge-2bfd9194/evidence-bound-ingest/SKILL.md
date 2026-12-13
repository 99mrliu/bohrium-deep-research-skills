---
name: evidence-bound-ingest
description: 当用户要求把科研文件批量盘点、入库、去重、维护有出处的元数据、辨认有证据的版本关系、建立可定位检索或核验交接清单时触发；尤其适用于同内容异名、元数据冲突、行政替代备注、缺失字段和权限/读取异常。邻近但不触发：只做文献综述或科学问答而不处理实际文件，只按文件名批量改名，只生成归档压缩包，或要求凭文件名/修改时间猜作者、项目及已证实版本链。
---

# Evidence-bound ingest

## 目标与原则

对**真实材料**执行字段级证据约束的入库：内容身份由 SHA-256 确认；每个元数据值保留原字段名、来源和定位；冲突与未知保持可见；行政版本事实与文件名/mtime 推测严格分层。重点不是移动多少文件，而是半年后仍能回答“它从哪里来、这个值凭什么、哪个关系已证实、如何独立复核”。

不移动源文件，不静默跳过，不投票解决冲突，不声称解析未支持的 PDF/Office/二进制格式。

## 平台评测契约（必须遵守）

1. 读取 `/input/case.json`、`/input/task.md` 和 `/input` 下真实材料。根目录的 `case.json`、`task.md` 是任务控制文件，不作为材料入库；其余路径递归盘点。
2. 所有中间工作写 `/app/work`，所有最终清单、库对象、日志和可交接文件写 `/app/output`。不要写输入目录。
3. 在平台预算内**先落盘、后完善**：先运行主命令生成可用产物，再依据真实索引回答题目、补充 `agent_updates.json` 并重跑。即使时间不足或异常，也保留诚实的 `blocked`/`partial` 结果，不能等所有分析结束才写文件。
4. `/app/output/result.json` 必须含：
   - `case_id`；
   - 原 `output_contract` 的**每一个字段，直接位于 result 顶层**；同时 `contract_fields` 给出合同路径、值来源和产物映射；
   - `status`、`sources`、`uncertainties`、`change_records`、`failures_and_recovery`。
5. `output_contract` 可以是 dict/list/string，描述可嵌套。防御式收集字段；已知产物映射为相对 `/app/output` 的路径，`agent_updates.contract_values` 优先。未知字段必须是 `{value:null, reason:...}`，不得漏字段、编造值或把未知解释成“没有”。
6. 若合同字段名是 `case_id`、`status`、`sources` 等保留字段，不得破坏核心字段；请求值只放在 `contract_fields`，并登记 issue。
7. `partial` 必须说明限制。存在未完成复制、未解决冲突或校验失败时必须为 `partial`；待人工补充的必填元数据列入 `uncertainties`，不得无依据报告 `complete`。

## 标准运行

仅依赖 Python 3.10+ 标准库，无安装步骤、网络或外部服务。脚本内部以 `__file__` 定位同级验证器，不嵌入作者本机路径。

```bash
python3 /skills/weekly-skill/scripts/ingest.py \
  --input /input --work /app/work --output /app/output
```

主命令成功运行并完成验证返回 0；验证失败返回 1；致命异常尽量留下结果并返回 2。业务上的 `partial` 不等于进程崩溃，仍应读取产物处理可恢复项。

### 建议的 Agent 顺序

1. **首轮入库**：立即运行主命令，读取 `HANDOFF.md`、`issues.json`、`audit.json` 和 `result.json`。
2. **真实检索**：从 `task.md` 提取检索问题，使用下方 `search.py`；只对命中行作答，保留 `path#line=N`。无命中不能编造。
3. **人工/Agent 补录**：将答案、合同值、不确定性和变更写入 `/app/work/agent_updates.json`。只能转录有证据的答案，不让脚本自动生成科学结论。
4. **重跑合并**：再次运行 ingest。相同内容不会重复入库；已存在对象会重算哈希验证。
5. **独立复核**：运行 verify，查看 `audit.json` 每项检查。交付前确保所有原合同字段仍在 result 顶层。

## 检索与验证

```bash
python3 /skills/weekly-skill/scripts/search.py \
  --index /app/output/search_index.jsonl --query 'Alpha signal'

python3 /skills/weekly-skill/scripts/verify.py \
  --input /input --output /app/output
```

`search.py` 对每条命中输出一个 JSON 对象，含 `path`、`line`、`locator`、`snippet`；不区分大小写，采用 Unicode `casefold` 子串匹配。stderr 给出命中计数；无匹配返回 0 且 stdout 为空。它不会把未索引格式当作已搜索。

`verify.py` 独立重算源与库对象 SHA-256，核对 catalog/库对象覆盖、别名正本、CSV/JSON 元数据定位、版本证据、文本行定位、result 合同与状态规则，并原子更新 `audit.json`。

## `agent_updates.json` 接口

此文件可选；只有 `/app/work/agent_updates.json` 存在时才生成 `QA_LOG.json` 并合并。结构：

```json
{
  "qa": [
    {
      "question": "原任务问题",
      "answer": "仅基于检索证据的答案",
      "evidence_locators": ["data/a.txt#line=2", "metadata.csv#row=2&column=project"]
    }
  ],
  "contract_values": {
    "search_answer": {"value": "答案", "evidence_locators": ["data/a.txt#line=2"]}
  },
  "uncertainties": ["仍需人工确认的字段及原因"],
  "change_records": [{"action": "qa_added", "basis": "search_index.jsonl"}]
}
```

非空 QA 答案必须有 `evidence_locators` 数组和至少一个定位，否则登记 issue。`contract_values` 中的值原样优先用于对应顶层合同字段；保留字除外。不要填入未实际观察到的科学数据或元数据。

## 产物

| 产物 | 内容 |
|---|---|
| `library/objects/` | 每份不同内容一个 SHA-256 寻址正本；复制而非移动，临时文件写完后 `os.replace` |
| `catalog.jsonl` | 每个源路径一行：相对路径、NFC 匹配键、大小、mtime、权限、SHA-256、库路径、别名/复制状态 |
| `metadata_ledger.jsonl` | 原字段名和值、目标路径、`source_path`、`locator`、`match_basis`；空值含原因 |
| `relations.json` | `exact_aliases`、有 locator 的 `confirmed_versions`、明确未证实的 `version_candidates` |
| `search_index.jsonl` | 可解码文本逐行索引；未支持/不可解码文件为 `indexed=false` 和原因 |
| `operations.jsonl` | 扫描、复制、复用、别名和运行状态；重跑日志时间是本轮事实 |
| `issues.json` | 权限、读取、符号链接、冲突、歧义、多父、环、失败及恢复建议 |
| `audit.json` | 独立验证检查及通过/失败详情 |
| `QA_LOG.json` | 可选人工/Agent QA 与证据定位 |
| `HANDOFF.md` | 数量、状态、产物说明、检索方法、未决事项 |
| `result.json` | 原合同字段、核心状态、来源、不确定性、变更和失败恢复 |

所有 JSON/JSONL/Markdown 均为 UTF-8。JSONL 一行一个对象。

## 证据和异常规则

- **内容别名**：SHA-256 相同即为 `exact_alias`；所有路径仍在 catalog，别名用 `alias_of` 指向首个稳定排序正本，不重复复制。
- **已证实版本**：只接受显式行政备注/伴随元数据中的 `supersedes`、`replaces`、`替代`、`取代`、`作废，以…为准` 等，且两端必须唯一解析到材料路径；证据含 `source_path+locator`。
- **候选版本**：文件名规范化与 mtime 只生成 `version_candidate`，`confirmed=false`，不能当作事实。多父、多后继、环、歧义引用都列 issues，不自动删边或修复。
- **元数据挂接**：CSV/TSV 以表头行第 1 行、数据从第 2 行编号；JSON 用 JSON Pointer。显式相对路径优先，唯一文件名次之；不唯一或不匹配则不挂接。无路径列且文件名也不像伴随表的普通数据 CSV 只作为材料，不把每行误报为元数据失败。所有竞争值留在台账，缺失为 `null+reason` 并进入 uncertainties。
- **文件安全**：流式哈希；符号链接不跟随并列 issue；逐项记录权限/读取失败。目标已有不同内容时拒绝覆盖。复制中源哈希改变会丢弃临时文件。
- **状态**：开放错误 issue、未知必填合同值或验证失败使结果保持 `partial`。只有候选版本或警告而没有其他问题时可完成，但候选仍不得称为已证实。

详细字段和证据等级见 `/skills/weekly-skill/references/field-dictionary.md`。

## 合成示例

`examples/` 全部是**合成示例**，不是平台正式结果。输入含冲突字段、同内容异名文件、显式版本备注与 QA 更新，文本输出来自实际运行。复跑：

```bash
cp /skills/weekly-skill/examples/agent_updates.json /app/work/agent_updates.json
python3 /skills/weekly-skill/scripts/ingest.py \
  --input /skills/weekly-skill/examples/synthetic-input \
  --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/search.py \
  --index /app/output/search_index.jsonl --query 'alpha SIGNAL'
python3 /skills/weekly-skill/scripts/verify.py \
  --input /skills/weekly-skill/examples/synthetic-input --output /app/output
```

该例应因 `project` 冲突与 `project_code` 未决而为 `partial`，这是正确行为。

## 已知限制

- 保守索引 UTF-8（含 BOM）及 BOM 标记 UTF-16 文本；不解析 PDF、Office、压缩包、图片 OCR、HDF5 等。需要这些格式时先由可信工具生成有来源的文本，再纳入材料。
- 不验证行政备注本身的签章/权限，也不判断哪条冲突元数据在科研上更权威；只证明“某来源在某位置如此声明”。
- 候选文件名规则是启发式，可能漏掉或误提候选；它永远不是确认版本事实。
- 内容寻址库不是完整长期保存系统：不生成归档包、fixity 外部签名、保留期限或异地副本。
- 大型 CSV/JSON 元数据和文本索引会占用内存；文件哈希与复制采用流式处理。
