---
name: editorial-verdict-sentinel
description: 对科研写作脚本候选逐项作“应保留/应修改”语境裁决，以删除损失和形式无关缺陷双向反证控制严重误伤，保护学术功能并限定最小编辑边界；读取正式 input.json 与 DOCX，不提供改写稿。
---

# Editorial Verdict Sentinel

## 何时使用

当输入提供完整原稿、候选锚点、候选清单、作者范围或锁定要求，需要判断“形式被圈出”是否等于“实质应修改”时使用。目标是逐项下游语义裁决与边界审计，不是重新扫描全文，也不是生成更不像 AI 的文本。

不处理补写或替换原句、扩大候选范围、作者锁定范围外编辑、用脚本自动判定语义正误。DOCX 是正式输入的一部分，不是拒绝执行的理由；只有穷尽下述可用读取方式仍无法取得原文或候选映射时，才输出诚实 partial/failure。

## 必读资源与职责

- `references/decision_protocol.md`：唯一裁决流程。先分离形式触发和实质问题，再做功能测试与双向反证；完整执行比较、编号、强调、连接、因果、管理、伦理及严重误伤闸门。
- `references/io_schema.md`：规范化输入、手工/Agent 裁决、partial、审计、原输出契约继承和最终结果字段。
- `scripts/verdict_audit.py`：Python 3 标准库 lint。检查覆盖、ID、中文二元 verdict、必要字段、逐字证据、条件保护字段、改写迹象、锁定、范围及额外契约值，并警告空泛理由。它不作语义判断。
- `examples/`：合成端到端样例，只说明格式与命令，不是 P01 或固定案例答案。
- `tests/mutation_selftest.py`：内存负向变异检查。
- `tests/contract_selftest.py`：最终字段、中文 verdict、无完整输入回抄、额外契约保留和 scaffold partial 断言。

## 运行契约

评测器把本包挂载为 `/skills/weekly-skill`，入口为本文件。实际运行遵循以下路径：

- `/input/input.json`：正式逐案说明、候选清单、DOCX 定位、作者范围、锁定要求和可能的 `output_contract`。
- `/input` 中的 DOCX：必须读取的完整原稿与高亮候选材料。
- `/app/work/normalized_case.json`：Agent 读取上述正式输入后生成的规范化案例；之后所有脚本命令的 `--input` 都使用它。
- `/app/work`：可写中间目录，保存读取记录、脚手架、Agent 裁决和审计报告。
- `/app/output/result.json`：唯一最终机器结果。scaffold 先写诚实 partial，只有严格成功才覆盖。
- `/skills/weekly-skill`：Skill 只读资源；从该位置调用脚本和读取协议，不修改挂载资源。

最终五基础外层字段为 `case_id`、`result`、`evidence`、`status`、`uncertainties`，主结果列表为 `result.judgments`。不固定增加其他顶层字段，不完整回抄输入；只记录源文件哈希、定位、候选数等元数据。原案额外 required paths 按 IO 契约保留。

## 第一步：读取正式 input.json + DOCX 并规范化

### 优先使用 Harness 文档工具

1. 读取 `/input/input.json`，记录实际 DOCX 路径、`case_id`、候选 ID/文本/形式触发、作者范围、锁定、研究设计说明、原 `output_contract.required_fields`。
2. 调用 Harness 已提供的文档读取、DOCX 预览/转换、高亮或批注工具，取得全篇段落、黄色高亮及其定位。不同环境工具名不固定，应先查看当前可用工具，不得假定只有某一种。
3. 将每个输入候选映射到完整段落：生成 `source_documents[].sections[]`，以 `source_id + locator` 定位；`candidate.text` 和 `anchor.quote` 必须逐字存在于该段。保留输入候选顺序、ID 和触发，不重新扫描扩列。
4. 依实际文件计算 `input_json_metadata` 和源 DOCX 的 SHA-256。携带原 `output_contract` 与 `contract_values`；若原契约含额外 required paths，为每项准备最终值，不能静默丢弃。
5. 写出 `/app/work/normalized_case.json`，结构见 `references/io_schema.md`。工具若只给纯文本而没有高亮，继续使用 XML 回退读取高亮，不得猜测候选映射。

### 无直接文档工具时的标准库回退

以下命令不是独立抽取器，也不是语义裁决器；它只读取 `word/document.xml` 的段落和高亮，生成待 Agent 核对映射的 `/app/work/normalized_case.json`。在正式 Harness 中执行：

```bash
python3 -B - <<'PY'
import hashlib, json, zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

root = Path('/input')
input_path = root / 'input.json'
raw = json.loads(input_path.read_text(encoding='utf-8'))
docx_paths = sorted(p for p in root.rglob('*.docx') if p.is_file())
if not docx_paths:
    raise SystemExit('未找到 input.json 所述 DOCX；继续检查挂载与权限后再判定失败')
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
documents, highlight_notes = [], []
for doc_index, path in enumerate(docx_paths, 1):
    source_id = f'manuscript_{doc_index}'
    with zipfile.ZipFile(path) as archive:
        xml = archive.read('word/document.xml')
    tree = ET.fromstring(xml)
    body = tree.find(f'.//{W}body')
    if body is None:
        raise ValueError(f'{path}: word/document.xml 没有正文 body')
    sections = []
    for p_index, paragraph in enumerate(body.iter(f'{W}p'), 1):
        pieces, highlighted = [], []
        for node in paragraph.iter():
            if node.tag == f'{W}t':
                pieces.append(node.text or '')
            elif node.tag == f'{W}tab':
                pieces.append('\t')
            elif node.tag in (f'{W}br', f'{W}cr'):
                pieces.append('\n')
        text = ''.join(pieces)
        locator = f'word/document.xml/body/p[{p_index}]'
        if text:
            sections.append({'locator': locator, 'text': text})
        for run in paragraph.iter(f'{W}r'):
            mark = run.find(f'./{W}rPr/{W}highlight')
            value = mark.get(f'{W}val') if mark is not None else None
            run_text = ''.join(node.text or '' for node in run.iter(f'{W}t'))
            if value and value.lower() != 'none' and run_text:
                highlighted.append({'color': value, 'text': run_text})
        if highlighted:
            highlight_notes.append({
                'source_id': source_id, 'locator': locator,
                'paragraph_text': text, 'highlighted_runs': highlighted,
            })
    documents.append({
        'source_id': source_id, 'path': str(path), 'sha256': sha(path),
        'sections': sections,
    })
normalized = {
    'case_id': raw.get('case_id'),
    'synthetic': bool(raw.get('synthetic', False)),
    'run_label': raw.get('run_label', 'CASE'),
    'input_json_metadata': {'path': str(input_path), 'sha256': sha(input_path)},
    'source_documents': documents,
    'candidates': raw.get('candidates', []),
    'editorial_scope': raw.get('editorial_scope', {
        'candidate_ids_only': True, 'locked_ranges': []
    }),
    'output_contract': raw.get('output_contract', {}),
    'contract_values': raw.get('contract_values', {}),
    'uncertainties': raw.get('uncertainties', []),
    'reading_notes': {'highlighted_paragraphs': highlight_notes},
}
out = Path('/app/work/normalized_case.json')
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(normalized, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(f'wrote {out}; DOCX={len(docx_paths)}; highlighted_paragraphs={len(highlight_notes)}')
PY
```

回退代码给出读取底座后，Agent 仍须逐个对照 `/input/input.json`：把候选 `source_id/locator/quote` 改成实际 XML 定位，按 `reading_notes` 复核黄色高亮，补齐必要触发、锁定和契约值。若原输入的候选清单嵌套在其他键中，应按实际结构映射，不得把空列表当作“无候选”。运行脚本前用下一步 scaffold/audit 检查规范化是否完整；错误须回到读取与映射阶段修正，不能伪造引文。

## 第二步：先落诚实 partial

```bash
python3 -B /skills/weekly-skill/scripts/verdict_audit.py scaffold \
  --input /app/work/normalized_case.json \
  --output /app/work/judgments.partial.json \
  --result-output /app/output/result.json

python3 -B /skills/weekly-skill/scripts/verdict_audit.py audit \
  --input /app/work/normalized_case.json \
  --judgments /app/work/judgments.partial.json \
  --output /app/work/partial.audit.json --allow-partial
```

`/app/output/result.json` 此时明确为 `status.state=partial`，每项 verdict 为 null；这不是完成结果。只有此工作阶段允许 null。脚手架不预填任何语义判断。

## 第三步：逐项下游裁决与双向反证

1. 阅读候选句、相邻上下文及必要的远端方法/结果/局限。形式触发不得直接变成理由；禁止空泛复述“自然”“模板化”“符合学术规范”。
2. 每项 `verdict` 只能严格为中文 `应保留` 或 `应修改`，并填写 `candidate_id`、`observed_feature`、`contextual_function`、`evidence`、`handling_direction`。
3. `应保留`：写明删除或弱化后具体失去的术语边界、条件、否定、方法顺序、测量互证、证据限制、结论边界或章节功能。
4. `应修改`：写明即使排除风格触发仍成立的实质缺陷；另写只清理什么、不可损失什么。不要输出替换句。
5. 两者都不能默认。功能不明时回看上下文，而非按触发类型投票。不确定性单列，不构成第三 verdict。
6. `scope_candidate_ids` 只能含当前 ID；锁定候选只能 `应保留` 且明确不作编辑。复核是否误伤定义、条件、否定、方法步骤、互证、证据和结论边界，也复核是否误保留无信息包装。

## 第四步：严格审计与最终化

```bash
python3 -B /skills/weekly-skill/scripts/verdict_audit.py audit \
  --input /app/work/normalized_case.json \
  --judgments /app/work/judgments.json \
  --output /app/work/audit.json

python3 -B /skills/weekly-skill/scripts/verdict_audit.py finalize \
  --input /app/work/normalized_case.json \
  --judgments /app/work/judgments.json \
  --audit-output /app/work/audit.json \
  --output /app/output/result.json
```

`finalize` 会重新严格审计，不信任先前报告。只有无错误且原案额外 required paths 的值齐全才覆盖 partial。警告必须交由 Agent 复核，lint 通过不等于语义正确。最终 `evidence` 仅保留哈希、定位、候选数和审计定位等元数据。

## 完成与异常

- 完成：候选覆盖率和中文二元完整率均为 100%，证据可逐字回查，保护字段与处理边界齐全，额外原契约字段无缺失，严格审计无错误，最终结果写出。
- 部分完成：只有 partial 允许空 verdict；状态与不确定性必须明确未完成事项，不得宣称成功。
- 失败：穷尽 Harness 文档工具、XML 回退、挂载/权限检查后仍不可读，或候选映射冲突、严格审计有错。保留审计报告和非零退出码，在 `status`/`uncertainties` 记录原因；不得仅凭“输入是 DOCX”停止。
- 若连规范化输入也无法形成，应写五基础字段的 failure 结果：`result.judgments=[]`，说明尝试过的读取方式、具体错误和缺失范围；不要编造裁决、哈希或引文。
- 模型、随机设置、运行耗时及平台限制若未提供，应写“未提供/未记录”，不得虚构。脚本不需要网络，也不访问凭据。
