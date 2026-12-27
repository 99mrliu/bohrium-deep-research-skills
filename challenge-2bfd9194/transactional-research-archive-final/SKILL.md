---
name: transactional-research-archive
description: >-
  当用户要求把一批科研资料真实落库、做事务化归档、哈希清单、失败回滚、可迁移 handoff.zip、独立恢复校验或重跑收敛时触发；也适用于结题交接、同名冲突、异名同内容、行政备注中的显式替代关系及“查找某份已归档资料并给出证据”的任务。邻近但不触发：只做文献字段抽取/参考文献格式化、只按文件名或 mtime 重建版本世系、纯知识问答、不接触实际文件的目录建议、云同步/长期保存策略本身，或需要编辑科研内容而非保存与交接文件。
---

# Transactional Research Archive

## 目标与边界

本 Skill 用 Python 3 标准库执行 **plan → stage → verify → commit**，交付逐源可追踪、失败可回滚、ZIP 可迁移、重跑可收敛的归档。复制而不移动源文件，不覆盖已有不同内容；相同内容标记 `exact_alias`，但所有源路径都保留独立映射。版本只接受行政备注或伴随记录中的显式 `supersedes` / `replaces` / `替代` 证据；文件名和 mtime 至多是 candidate，本实现不把 candidate 当成版本事实。

不做复杂元数据抽取，不猜作者、年份、项目或仪器，不自动回答科研问题，不声称云上传、加密、异地容灾、保存期限或长期保存已经完成。符号链接不跟随；权限、读取、深层路径、Unicode、特殊文件和缺失源都必须显式记录。

## 评测运行契约（必须遵守）

1. 读取真实 `/input/case.json`、`/input/task.md` 和 `/input` 下所有实际材料。根目录 `case.json`、`task.md` 是控制文件，不作为材料复制；其他文件不能只凭名称猜测内容。
2. 中间事务只写 `/app/work`，最终结果写 `/app/output`。先尽早落盘诚实的 `partial`，再在预算内完善；不得等待所有回答生成后才创建产物。
3. 最终 `/app/output/result.json` 必须有 `case_id`、`status`、`sources`、`uncertainties`、`change_records`、`failures_and_recovery`、`contract_fields`，并把原 `output_contract` 的每个字段直接镜像到顶层（保留名冲突见下文）。任务规则优先于默认目录策略。
4. `status` 只能是 `complete`、`partial`、`blocked`。复制/归档/审计失败、未决冲突、缺源、未解决合同字段或包校验失败均为 `partial`；无法运行才是 `blocked`。没有已生成且逐成员验证的 ZIP 不得宣称 `complete`。
5. 不伪造外部系统状态、科学数据、平台成绩或对照结果。失败记录必须给恢复方法。

### 标准调用

```bash
python3 /skills/weekly-skill/scripts/archive.py \
  --input /input --work /app/work --output /app/output

python3 /skills/weekly-skill/scripts/verify.py \
  --input /input --output /app/output

python3 /skills/weekly-skill/scripts/query.py \
  --manifest /app/output/manifest.jsonl \
  --query '任务中的路径、SHA-256 或元数据关键词'

python3 /skills/weekly-skill/scripts/search.py \
  --index /app/output/search_index.jsonl --query '文件正文中的关键词'
```

`archive.py`：0=complete，1=partial（仍应保留并检查结果），2=输入无法运行；`verify.py`：0=通过，1=核验失败，2=报告写入失败；`query.py`/`search.py`：0=检索执行（可能零匹配），2=清单/索引/查询错误。所有脚本以 `__file__` 所在位置独立运行，不依赖当前工作目录、第三方包或本机绝对路径。运行时 ZIP 是合法二进制产物，但提交 bundle 只放文本。

## 执行顺序

### 1. 读任务并建立可选补录

先读 `task.md` 的显式目录、查询和输出要求。默认归档保留源相对路径；只有任务明确要求改目录时，在运行前创建 `/app/work/task_policy.json`：

```json
{
  "rationale": "task.md 第 N 段要求的显式规则",
  "path_map": {"原始/相对路径.txt": "任务指定/相对路径.txt"},
  "required_sources": ["原始/必须存在.dat"]
}
```

`path_map` 只接受安全相对路径，任务显式映射优先于默认策略；`required_sources` 使不存在源成为明确失败而非静默跳过。未知策略键不会被假装执行。

可选 `/app/work/agent_updates.json` 结构：

```json
{
  "qa": [{"question": "task.md 原问题", "answer": "基于证据的回答", "evidence": ["input://路径"]}],
  "contract_values": {
    "字段名": {"value": "实际回答", "evidence": ["manifest.jsonl:行号", "input://路径"]}
  },
  "uncertainties": ["仍不能确定的事项"],
  "change_records": [{"action": "人工复核", "detail": "实际做了什么"}]
}
```

`contract_values` 也可用完整 `contract_path` 作键。其值优先于程序的确定性产物路径映射。没有补录或确定性产物对应的字段保持 `{value:null, reason:...}`，程序不会编造答案。`qa` 原样合并进 `QA_LOG.json`，自动检查与任务回答分开放置。

### 2. 扫描、计划与暂存

- 流式 SHA-256，每块 1 MiB；记录源相对路径、URI、大小、mtime/ns、八进制权限及 `stat.filemode`、深度、Unicode NFC/NFD。
- 控制文件仍进入清单/sources 作证据，但不复制进 `archive/`。目录进入清单，不作为文件归档。
- 符号链接、特殊文件、读取失败和缺失 required source 都有 issue；Unicode 和超 32 层路径是信息记录，不会仅因此跳过。
- `transaction_plan.json` 先写计划、冲突与回滚规则。每个新材料写入 `/app/work/staging/`，暂存后再次独立读哈希，再 `os.replace` 提交到 `/app/output/archive/`。
- `operations.jsonl` 的每个 step 都有 before/after/hash/status。源在暂存期间变化、提交后哈希不符或目标突然出现都构成失败。

### 3. 冲突、回滚与重跑

目标不存在才可提交。目标已存在且哈希相同，状态为 `already_committed_identical`，不再次复制；不同内容使用 `__conflict-<内容哈希前缀>` 的确定性替代路径，保留冲突双方并标记人工未决，因此整体 `partial`。完整哈希兜底仍冲突时停止该源而不是覆盖。

失败只回滚本次新提交且操作日志明确标识的文件，绝不删除运行前已存在的相同内容。其他已成功项及失败项均如实保留为 `partial`。重跑应让源文件与 ZIP 都 `already_committed_identical`，不新增重复副本；`audit.json.rerun.converged` 和独立 verifier 会检查这一点。

### 4. 最小元数据与版本证据

支持伴随 CSV/TSV（含 `path`/`source_path`/`file`/`subject` 列）及 JSON 对象列表或 `{records:[...]}`。只有表里明确出现的字段进入 `metadata`，每个值保存伴随文件来源与行/列或 JSON locator。引用只接受安全相对路径，可按输入根、伴随文件所在目录或唯一文件名解析，并记录 `match_basis`。同一字段出现不同显式值时，`metadata_ledger.jsonl` 保留全部断言，manifest 中该字段保持 `value:null + conflict:true`，结果降为 `partial`，绝不静默覆盖或自动投票。Markdown/TXT 解析同一备注中显式 `subject:` 与 `supersedes:`/`replaces:`/`superseded_by:`/`取代`/`替代` 行。

旧文件记录获得 `superseded_by`，包含新旧源路径、证据文件、行号/字段 locator 和原文。`relations.json` 汇总显式版本图、未解析边、自环与环；环和自环保留为证据并使结果 `partial`。两端哈希相同会标注 `identical_exact_alias`，提醒这是行政断言而非内容变化。目标未解析会记录失败；不会按相似文件名或时间戳补成事实。

### 5. 包、独立核验与查询

`handoff.zip` 使用 `ZIP_DEFLATED`，包含 `archive/`、`manifest.jsonl`、`RESTORE.md`、`HANDOFF.md`、`archive_contents.json`、`transaction_plan.json`、`issues.json`、`metadata_ledger.jsonl`、`relations.json`、`search_index.jsonl`。当次 committed/already 动作留在包外 `operations.jsonl`，避免轮次动作破坏包字节收敛。成员使用安全相对路径；ZIP 时间/权限规范化以支持字节级重跑收敛，原始时间与权限只保留在清单。

`archive.py` 先在 staging 生成并逐成员读取以触发 CRC 校验，重算解压 SHA-256/大小、检查路径穿越、成员集合及源映射，再提交包。`verify.py` 独立重算上述内容，并验证外部 envelope 一致、归档哈希、别名、版本 locator、重跑幂等和 result 合同；结果写 `verification.json`。ZIP 失败或验证失败不得宣称完成。

`query.py` 可检索路径、归档路径、哈希、显式元数据及版本证据，返回 manifest 行号和 locator。`search.py` 检索 UTF-8/UTF-16/UTF-32 文本逐行索引，返回 `input://路径#line=N`、归档路径、SHA-256 与片段；单文件上限 8 MiB/5 万行，超限或不可解码会明确记录，不冒充已搜索。两者都只定位证据，不代替 Agent 形成任务回答。

## 输出与 result 合同

固定文本输出：`manifest.jsonl`、`transaction_plan.json`、`operations.jsonl`、`issues.json`、`metadata_ledger.jsonl`、`relations.json`、`search_index.jsonl`、`RESTORE.md`、`HANDOFF.md`、`archive_contents.json`、`audit.json`、`QA_LOG.json`、`result.json`、`verification.json`（运行 verifier 后），以及运行时 `handoff.zip` 和 `archive/`。

合同收集兼容 dict/list/string 与嵌套 `fields`/`properties` 描述。每个合同项在 `contract_fields` 中保存原路径、描述、值、来源/原因及 `result_key`；可安全镜像时同值对象也直接位于顶层。`case_id`、`status` 等核心保留名绝不覆盖：冲突项只留在 `contract_fields` 并列 issue。重复叶名称使用确定性后缀，原路径仍是消歧依据。

`RESTORE.md` 内含不依赖本 Skill 的标准库恢复脚本及权限/时间戳限制。更多状态和格式见 `references/TRANSACTION_AND_FORMAT.md`。`examples/` 全部是合成示例，不是正式案例或平台结果。
