# 合成示例与真实运行记录

> **合成示例 / SYNTHETIC ONLY**：`input/` 与 `malformed-input/` 中所有论文、作者、DOI/PMID、出版商、计数、日期和查询均为虚构。`.invalid` URL 不用于访问。这些文件只验证程序行为，不是组织方正式案例、白皮书或预生成答案。

## 文件

- `input/case.json`：合成 case 和含三个附加字段的 output_contract。
- `input/contract-map.json`：把附加字段映射到真实输出。
- `input/sources.json`：三个来源的 query/request context。
- `input/snapshots/crossref.json`：`wrapper.response` 包住的 Crossref-shaped JSON。
- `input/snapshots/europepmc.json`：原始 EuropePMC-shaped JSON。
- `input/snapshots/publisher.html`：citation meta HTML。
- `run/work/import_state.json`：真实增量状态。
- `run/output/`：真实脚本输出，不是手写示意答案；含 `reference_graph.json` 的有向合成引用断言主例。
- `malformed-input/`：一个有效标准化 observations wrapper 和一个故意截断的 Crossref JSON。
- `malformed-run/`：可恢复失败路径的真实状态和输出，含空边的 `reference_graph.json` 负例。

## 主示例：连续运行

从 Skill 根目录：

```bash
python3 scripts/source_trust_audit.py \
  --input examples/input --work examples/run/work --output examples/run/output
printf 'exit=%s\n' "$?"

python3 scripts/source_trust_audit.py \
  --input examples/input --work examples/run/work --output examples/run/output
printf 'exit=%s\n' "$?"
```

两次都应为退出码 2，因为有两项真实生成的开放复核，而不是解析失败：

1. 同题同作者同年，但一边为 preprint、一边为 journal article，保持两个 record；
2. 同题但 DOI 不同，禁止自动合并，保持两个 record。

首次（空 work state）预期 8 observations、6 records、5 identity candidate pairs、2 open reviews；三条关于 `10.9999/synthetic.alpha` 的观察合并，两条 citation count（4 和 7）分别保留。Crossref、EuropePMC 和 publisher 合成输入共生成 4 条 reference assertion edges：3 条按明确 DOI/PMID 链接已知 record，1 个未提供 target 保留 unresolved 节点；它们不证明真实引用状态。撤稿没有断言的 record 为 `unknown`。第二次 6 records 和 3 sources 全部 unchanged，added/changed 均为空。主例共有 12 个输出文件。

可把第二次输出保存为哈希清单，再运行第三次并比较，验证连续相同运行字节级幂等：

```bash
python3 - <<'PY'
from pathlib import Path
import hashlib, json, subprocess
root = Path.cwd()
out = root / 'examples/run/output'
def hashes():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out.iterdir()) if p.is_file()}
before = hashes()
cmd = ['python3', str(root/'scripts/source_trust_audit.py'),
       '--input', str(root/'examples/input'), '--work', str(root/'examples/run/work'),
       '--output', str(out)]
run = subprocess.run(cmd, check=False)
after = hashes()
assert run.returncode == 2, run.returncode
assert before == after, 'same-input run changed an output artifact'
print(json.dumps({'exit_code': run.returncode, 'byte_identical': True,
                  'files_compared': len(after)}, sort_keys=True))
PY
```

## 可恢复 malformed input

```bash
python3 scripts/source_trust_audit.py \
  --input examples/malformed-input \
  --work examples/malformed-run/work \
  --output examples/malformed-run/output
printf 'exit=%s\n' "$?"
```

预期退出码 2：`synthetic_broken_crossref` 有 `malformed_source_record`，但 `synthetic_valid_observations` 仍产生 1 observation 和 1 record。result 明确 partial，contract 的 `result_list` 已映射，坏来源没有被静默省略。

## 已保留的验证摘要

`run/verification.json` 记录主示例第一次、第二次及第三次相同输入检查；`malformed-run/verification.json` 记录恢复路径。摘要是本地合成行为证据，不含虚构 benchmark 分数。

重新运行时，input root 内的 source path 和 artifact 引用保持相对路径，不嵌入 Skill 所在机器目录；外部运行时来源才明确保留 input root 外路径并标 `path_scope=external_to_input_root`。因此相同输入与持久状态可跨目录做字节级复核。
