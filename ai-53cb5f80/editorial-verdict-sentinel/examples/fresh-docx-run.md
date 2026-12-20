# SYNTHETIC 新鲜上下文端到端试运行记录

- case_id：`SYNTHETIC-FRESH-DOCX-E2E-001`
- 标签：`SYNTHETIC`；非 P01；不用于估计分数。
- 只读 Skill：`/Users/liuhengshen/Desktop/bhr_product/5th/writing/ai-53cb5f80__editorial-verdict-sentinel/skill/`
- 已读必要资源：`SKILL.md`、`references/decision_protocol.md`、`references/io_schema.md`、`scripts/verdict_audit.py`。
- 未读取第一方向，未读取或复制 Skill 的现成 examples；未联网，未执行 git 或提交。
- 所有写入均位于本 `fresh-docx` 目录。Python 均以 `-B` 运行，避免生成字节码缓存。

## 实际命令与退出码

以下是实际执行的核心命令；各 Python 命令均将 stdout/stderr 重定向到对应日志，并用 `rc=$?` 捕获后 `exit "$rc"`，工具返回的退出码均为 0。

1. 创建隔离目录，退出码 0：

```bash
mkdir -p /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/output
```

2. 用 Python 标准库 `zipfile` + `ElementTree` 创建 `input.json` 与 `synthetic.docx`，退出码 0；日志 `01_create_input.log`：

```bash
python3 -B /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/create_synthetic_input.py
```

3. 读取 DOCX XML、核验黄色高亮并显式映射未知字段，退出码 0；日志 `02_normalize.log`：

```bash
python3 -B /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/normalize_synthetic_case.py
```

4. Skill scaffold 先落 partial，退出码 0；日志 `03_scaffold.log`：

```bash
python3 -B /Users/liuhengshen/Desktop/bhr_product/5th/writing/ai-53cb5f80__editorial-verdict-sentinel/skill/scripts/verdict_audit.py scaffold --input /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/normalized_case.json --output /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/judgments.partial.json --result-output /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/output/result.json
```

5. partial 审计，退出码 0；日志 `04_partial_audit.log`：

```bash
python3 -B /Users/liuhengshen/Desktop/bhr_product/5th/writing/ai-53cb5f80__editorial-verdict-sentinel/skill/scripts/verdict_audit.py audit --input /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/normalized_case.json --judgments /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/judgments.partial.json --output /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/partial.audit.json --allow-partial
```

6. 在 finalize 覆盖正式路径前保存初始 partial，退出码 0：

```bash
cp /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/output/result.json /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/result.partial.json
```

7. Agent 独立撰写 `judgments.json` 后执行严格审计，退出码 0；日志 `05_strict_audit.log`：

```bash
python3 -B /Users/liuhengshen/Desktop/bhr_product/5th/writing/ai-53cb5f80__editorial-verdict-sentinel/skill/scripts/verdict_audit.py audit --input /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/normalized_case.json --judgments /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/judgments.json --output /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/audit.json
```

8. finalize 重新严格审计并覆盖 partial，退出码 0；日志 `06_finalize.log`：

```bash
python3 -B /Users/liuhengshen/Desktop/bhr_product/5th/writing/ai-53cb5f80__editorial-verdict-sentinel/skill/scripts/verdict_audit.py finalize --input /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/normalized_case.json --judgments /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/judgments.json --audit-output /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/audit.json --output /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/output/result.json
```

9. 独立从 DOCX XML 回查证据并检查契约、覆盖、中文 verdict、无改写稿，退出码 0；日志 `07_verify.log`：

```bash
python3 -B /Users/liuhengshen/Desktop/bhr_product/_inbox/ai-53cb5f80-editorial-verdict-sentinel/fresh-docx/work/verify_synthetic_result.py
```

## 问题、障碍与修复

1. **目标目录起初不存在**：首次 glob 返回 `No such file or directory`。修复为仅创建指定 `fresh-docx/work` 与 `fresh-docx/output`，未触碰其他位置。
2. **原始字段不是 Skill 规范字段**：按要求，原始候选只有 `candidate_id + original_text + feature`，不能直接通过 `validate_input`。修复是在规范化阶段显式执行 `original_text -> text`、`feature -> formal_trigger`，再从 DOCX 取得 `source_id + locator + quote`；保留原 ID 和顺序，未扩列。
3. **DOCX 不是拒绝执行理由**：环境无专用 DOCX 工具，采用 Skill 允许的标准库 XML 回退；实际读得 5 个正文段落和 4 个黄色高亮段落，每个候选均在唯一段落中被黄色高亮完整覆盖。
4. **Harness 固定路径与本地权限边界不同**：Skill 文档中的 `/input`、`/app/work`、`/app/output`、`/skills/weekly-skill` 是挂载约定。本次将输入、工作、输出映射到允许的 `fresh-docx` 对应路径，同时从真实只读 Skill 路径调用脚本，未修改 Skill。
5. **partial 与正式结果的 schema 状态不同**：null verdict 只能用于 scaffold/`--allow-partial` 阶段。已先保存 `judgments.partial.json`、`partial.audit.json`、`result.partial.json`，随后由 Agent 独立写完整四项裁决，再严格 audit/finalize；没有让脚本代替语义判断。
6. **最终输出字段限制**：`output_contract.required_fields` 只列 `case_id/result/evidence/status/uncertainties`，无额外 `contract_values`。最终独立验证外层恰好这五项；`result.judgments` 与 `result.run_metadata` 是 Skill 在五字段内部生成的结构。
7. **无运行时错误需要修复**：输入生成、规范化、scaffold、partial audit、strict audit、finalize、独立 verify 均以 0 退出；严格审计错误 0、警告 0。

## 最终核验摘要

- 候选覆盖：4/4，100%；中文二元完整率：100%。
- 判断：C1 应保留；C2 应修改；C3 应保留；C4 应修改。
- 证据：4 条候选锚点引文全部直接从 `synthetic.docx` 对应 XML 段落逐字回查通过。
- 边界：保留项有具体删除损失；修改项有形式无关缺陷、清理范围和不可损失信息。
- 无改写稿：独立扫描命中数 0；finalize 前后 Agent 裁决内容一致。
- 状态：`success`；严格审计 `pass`；错误 0，警告 0。
- 不确定性：未提供原始数据、统计输出或独立因果识别材料；模型、随机设置、运行耗时未提供/未记录。脚本仅做确定性 lint，语义正确性不由脚本证明。
