---
name: patent-evidence-audit
description: 用于专利或技术文献检索中需要核验号码角色、同族关系、法律状态、权利要求版本和候选相关性的任务；尤其适合同时提供专利记录、USPTO 影印件、论文或网页检索结果，并要求逐条回查原文、访问许可、查询日期与筛选依据的场景。不用于专利撰写、侵权/FTO 判断、单纯日期换算或不需来源核验的一般文献问答。
---

# 专利证据审计

## 目标与边界

把检索结论组织为可回查的**声明—证据—来源**关系。重心是来源真实性及字段口径，而不是结果数量。每项结论只能声明其证据实际支持的范围：观察到的关联不等于完整专利族，登记事件不等于当前法律状态，权利要求文本相同也不等于法律保护范围等同。

本技能不绕过登录、验证码、付费墙或许可限制，不展示受限库原文，不作侵权、自由实施或专利价值结论。专利号码规范化只证明格式和角色判断，不证明号码真实存在。

## 运行契约

1. 阅读真实 `/input/case.json`、`/input/task.md` 和全部材料。不得按文件名猜测内容，不使用预写正式答案。
2. 在 `/app/work` 保存中间记录，在 `/app/output` 保存最终结果。最终必须有 `/app/output/result.json`，逐字保留 `case_id`，镜像原 `output_contract` 的全部字段，并含 `status`、`sources`、`uncertainty`、`change_records`。未知字段按其 schema 留空，同时说明原因；不得删除不认识的字段。
3. 可用状态只有 `ok`、`partial`、`failed`。权限不足、接口失败、原文不可读、必要字段缺失或证据冲突均写入 `uncertainty`；仍有可用结果时用 `partial`，不要补造事实。
4. 在 900 秒预算内先保存骨架，再逐轮完成号码定位、主题检索、原文核验和结果审计。每次实质修改追加 `change_records`，记录时间、变更和原因。
5. 脚本位置以本技能目录为基准，不能假定当前工作目录。下文将技能目录记为 `$SKILL`；评测安装位置通常为 `/skills/weekly-skill`。

## 有序执行流程

### 1. 建立骨架与来源清单

```bash
python3 "$SKILL/scripts/audit_case.py" init \
  --case /input/case.json --input-root /input \
  --work /app/work --output /app/output
```

该命令递归登记输入文件的相对路径、字节数和 SHA-256，生成 `/app/work/audit_record.json` 模板及诚实的 `partial` 骨架。随后把实际检索和核验写入工作记录；不要改动输入文件。

### 2. 界定问题与检索面

从案例抽取：目标号码及其角色、技术问题、必要/排除概念、司法辖区、时间边界、文献类型、要求的权利要求版本和输出字段。建立概念表：概念、同义词、分类号（IPC/CPC）、申请人/发明人、引证关系及选择理由。主题检索至少考虑两条互补路径：

- 关键词路径：保留精确检索式、字段、过滤条件和数据库；
- 分类或引证路径：仅在分类号/引证有来源支持时使用，不能由关键词命中反推分类号。

专利与非专利文献分别选库和记录元数据。查询无命中也是结果，但不证明文献不存在。每条候选无论纳入或排除都保留 `candidate_id`、相关性理由和筛选决定；零命中、漏检风险和未查范围进入遗漏说明。

### 3. 构造并确定性执行检索

先把任务拆成 `coverage_requirements`，再写 `query_spec.json`。号码、专利主题、非专利主题、分类号、引证和法律状态分别建立覆盖义务；每条查询保存数据库/材料名、版本、日期、字段、过滤条件、准确检索式和覆盖边界。至少使用关键词与分类/引证中的一条互补路径，不能把主题词直接丢进通用搜索后结束。

```bash
python3 "$SKILL/scripts/search_engine.py" run \
  --spec /app/work/query_spec.json --input-root /input \
  --work /app/work --output /app/work/search_results.json
python3 "$SKILL/scripts/search_engine.py" merge \
  --spec /app/work/query_spec.json --input-root /input \
  --work /app/work --record /app/work/audit_record.json
```

`run` 只在获准文本上确定性执行；`merge` 把真实命中写入工作记录，并保留既有外部查询、人工证据和按稳定文档 ID 保存的筛选/排序。规格与完整协议见 `references/retrieval-protocol.md`。不提供记录范围时逐文本文件检索；多文档文件必须给真实字符范围。PDF 先提取到 `/app/work/extracted/`，OCR 保留页边界，不能把跨页字符拼成无边界引文。

脚本按规范公开号/授权号、DOI、非专利精确规范标题、来源范围依次去重，保存合并依据、来源以及标题、文献类型和元数据冲突；不会按相似标题、共同关键词或引证自动合并专利族。每个命中生成查询→候选→证据→SHA-256→字符区间的双向回链。关键词/号码命中只产生待复核候选，Agent 必须按案例标准填写纳入/排除理由；排除项也保留。`coverage_matrix` 和 `omissions` 展示必需覆盖、零命中、失败查询、待定候选、未查来源及下一步。重复 `merge` 会保留人工筛选，合并不同规格的覆盖定义，并在候选/证据 ID 与既有外部记录冲突时确定性重映射；red 记录在执行检索前直接拒绝。

### 4. 规范号码而不混用角色

```bash
python3 "$SKILL/scripts/patent_number.py" "US 2024/0123456 A1" --role publication
python3 "$SKILL/scripts/patent_number.py" "US 12/345,678" --role application
```

对输入逐个保存 `raw`、`normalized`、`role`、`jurisdiction`、`kind_code` 和警告。公开号、申请号、授权号、优先权号分别建字段；角色不明时为 `unknown`。不要用字符串相似或共同关键词合并专利族。

### 5. 抽取带来源跨度的证据

在 `evidence` 中逐条记录：证据 ID、输入相对路径、原文件 SHA-256、逐字引文、字符区间或页码、字段名、来源角色、查询/取得日期、版本、访问级别和提取方式。引文须能在指定文本或提取文本中逐字复核。

- PDF 先用环境提供的 PDF 文本工具；无文本层时再渲染/OCR，并把页级提取文本存到 `/app/work/extracted/`。页码与字符区间必须相对该提取文件，原 PDF 的 SHA-256 仍指向原件。
- OCR 是提取假设，不是原件事实。保留原始字符和页边界；WO 合并 OCR 不得跨页拼成无边界段落。无法可靠辨认时保留空字段和限制，不猜字。
- `green` 可按许可展示，`yellow` 只展示许可允许的字段并说明限制，`red` 不保存原始响应或引文，只记录拒绝/权限事件。不得把受限内容复制到输出。

### 6. 分别核验族、状态和权利要求

**专利族**：每个成员和每条关系均引用证据，标出 `simple`、`extended`、`observed_link` 或 `unknown` 的判定口径。只有观察到链接时，`completeness` 必须为 `observed_only`；优先权重合可作为线索，但不能自动证明扩展族完整。

**法律状态**：保存司法辖区、事件/状态、事件生效日、查询基准日 `as_of`、登记来源和证据 ID。没有当前官方登记证据时使用 `status="unknown"`，并说明“当前官方法律状态未核验”；旧转载、聚合页和推算期限不能升级为当前状态。不同辖区不得相互推断。

**权利要求**：按公开、授权、补正或其他实际版本分别保存，记录版本标签、权利要求编号、页码/跨度和引文。只比较实际可见文本；`scope_relation` 只能是 `same_text`、`different_text`、`unknown`。禁止输出“保护范围相同/覆盖某产品”等未获支持的结论。

### 7. 生成并审计结果

工作记录结构见 `references/record-schema.md`，字段口径见 `references/evidence-rules.md`。完成后运行：

```bash
python3 "$SKILL/scripts/audit_case.py" finalize \
  --case /input/case.json --input-root /input \
  --work /app/work --output /app/output
```

脚本会校验来源哈希、引文及字符区间、证据引用、访问限制、族/状态/权利要求护栏，并把实际记录映射到原输出契约。查询与证据的回链不能被“已有候选链接”绕过；`resolved` 遗漏必须列出至少一个实际成功执行的后续查询，必需覆盖仍有开放遗漏时保持 `partial`。返回码：`0` 为 `ok`，`1` 为已生成 `partial`，`2` 为输入或用法错误。即使返回 `1`，也应保留并检查已生成结果，不要删除已完成部分。

## 结果解释与异常处理

- `ok`：在本案声明范围内完成，且所有自动审计通过；不表示穷尽了全球专利或非专利文献。
- `partial`：具名列出未完成的查询、缺失字段、权限、冲突及人工复核项。官方当前状态未知可以保留 `unknown`，但若案例明确要求且未核验，整体应为 `partial`。
- `failed`：无法读取案例或不能形成任何契约有效的结果；仍尽量保留错误说明和已登记来源。
- 空结果：保留检索式、数据库、日期、过滤条件和覆盖限制，不用无关结果填充。
- 元数据冲突：保留不同来源值及各自证据，不静默覆盖，不根据“看起来更官方”之外的理由取舍。
- 接口限流/鉴权失败：记录精确端点或数据库、时间、错误类别和降级路径；不反复绕过限制。

## 合成示例与自查

`examples/synthetic/` 中所有专利、论文、号码和结论均为**合成示例**，不对应真实文献，也不是平台正式案例。运行：

```bash
cd "$SKILL"
python3 -B scripts/audit_case.py init \
  --case examples/synthetic/case.json --input-root examples/synthetic \
  --work examples/synthetic/work --output examples/synthetic/output
python3 -B scripts/audit_case.py finalize \
  --case examples/synthetic/case.json --input-root examples/synthetic \
  --work examples/synthetic/work --output examples/synthetic/output
python3 -B scripts/patent_number.py --self-test
python3 -B tests/test_retrieval.py
```

目检 `examples/synthetic/output/result.json` 与 `examples/synthetic/work/search_results.json`：7 条互补查询、4 条纳入/排除候选、2 个跨来源同号去重组、15 条证据；候选的纳入/排除理由是否有证据，查询与证据是否双向回链，法律状态是否保持 `unknown`，同族是否标为 `observed_only`，权利要求是否仅作版本级文本比较。`examples/synthetic/work/search_results_second.json` 是第二次独立运行产物，应与首个检索产物逐字节相同。12 项测试另覆盖查询证据回链绕过、遗漏假关闭、合并 ID 冲突、去重元数据冲突和 red 来源隔离的失败复现。示例的 `audit_record.json` 已填写；真实运行时须替换模板中的空记录，不能复用示例内容。
