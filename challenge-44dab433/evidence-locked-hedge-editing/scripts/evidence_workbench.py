#!/usr/bin/env python3
"""Prepare an evidence-locked editing workspace and validate its final artifact.

Only the Python standard library is used.  The validator checks provenance and
internal consistency; it does not decide whether an edit is scientifically good.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Tuple


VERSION = "1.0.0"
OUTPUT_NAMES = ("result.json", "revised_discussion.md", "change_log.md")
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+)|(?:\d+)|(?:\.\d+))"
    r"(?:\.\d+)?(?:[eE][+-]?\d+)?%?"
    r"(?![A-Za-z0-9_])"
)


class ContractError(Exception):
    """An input or output contract violation suitable for a concise CLI error."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def nonempty_string(value: Any, label: str) -> str:
    require(isinstance(value, str) and bool(value.strip()), f"{label} 必须是非空字符串")
    return value


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise ContractError(f"缺少文件：{path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContractError(f"无法读取 JSON {path}：{exc}") from exc


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def paths_overlap(first: Path, second: Path) -> bool:
    a = first.resolve()
    b = second.resolve()
    return a == b or a in b.parents or b in a.parents


def check_directory_layout(input_dir: Path, work_dir: Path, output_dir: Path | None = None) -> None:
    require(input_dir.is_dir(), f"输入目录不存在或不是目录：{input_dir}")
    require(not paths_overlap(input_dir, work_dir), "input 与 work 目录不得相同或互相包含")
    if output_dir is not None:
        require(not paths_overlap(input_dir, output_dir), "input 与 output 目录不得相同或互相包含")
        require(not paths_overlap(work_dir, output_dir), "work 与 output 目录不得相同或互相包含")


def collect_inputs(input_dir: Path) -> Tuple[str, List[Dict[str, Any]], Dict[str, str]]:
    """Return case_id, JSON-safe manifest entries, and exact decoded input text."""
    entries: List[Dict[str, Any]] = []
    texts: Dict[str, str] = {}
    paths = sorted(input_dir.rglob("*"), key=lambda p: p.relative_to(input_dir).as_posix())
    for path in paths:
        relative = path.relative_to(input_dir).as_posix()
        require(not path.is_symlink(), f"输入不得是符号链接：{relative}")
        if path.is_dir():
            continue
        require(path.is_file(), f"输入不是普通文件：{relative}")
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise ContractError(f"输入必须是可读 UTF-8 文本：{relative}（{exc}）") from exc
        entries.append({"path": relative, "sha256": sha256_bytes(raw), "bytes": len(raw)})
        texts[relative] = text
    require(bool(entries), f"输入目录没有文本文件：{input_dir}")
    require("case.json" in texts, "输入根目录必须包含 case.json")
    try:
        case = json.loads(texts["case.json"])
    except json.JSONDecodeError as exc:
        raise ContractError(f"case.json 不是合法 JSON：{exc}") from exc
    require(isinstance(case, dict), "case.json 顶层必须是对象")
    case_id = nonempty_string(case.get("case_id"), "case.json 的 case_id")
    return case_id, entries, texts


def longest_backtick_run(text: str) -> int:
    runs = [len(match.group(0)) for match in re.finditer(r"`+", text)]
    return max(runs, default=0)


def source_digest(case_id: str, entries: List[Dict[str, Any]], texts: Dict[str, str]) -> str:
    chunks = [
        "# 完整输入文摘\n",
        f"- case_id：`{case_id}`",
        "- 本文件逐字收录 prepare 时读取的全部输入；文件边界见各节标题。",
        "- 引文验证使用原始文件内容，而不是 Markdown 围栏。\n",
    ]
    for entry in entries:
        relative = entry["path"]
        text = texts[relative]
        fence = "`" * max(3, longest_backtick_run(text) + 1)
        language = "json" if relative.endswith(".json") else "text"
        chunks.extend(
            [
                f"## `{relative}`\n",
                f"- sha256：`{entry['sha256']}`",
                f"- 字节数：{entry['bytes']}\n",
                f"{fence}{language}\n{text}",
                "" if text.endswith("\n") else "\n",
                f"{fence}\n",
            ]
        )
    return "\n".join(chunks)


def contract_prompt(case_id: str, entries: List[Dict[str, Any]]) -> str:
    paths = "\n".join(f"- `{entry['path']}`" for entry in entries)
    return f"""# Agent 工作契约提示

当前 case_id：`{case_id}`。先完整阅读 `source_digest.md`，再识别唯一原稿、研究记录、编辑要求与锁定范围；不要仅凭文件名猜测角色。

## 输入清单

{paths}

## 必须写入的 work/revision.json

- `case_id`：必须为 `{case_id}`。
- `manuscript_path`：相对输入根目录的完整原稿路径，不能是 `case.json`。
- `revised_text`：完整修订讨论正文；未修改时与原稿逐字相同。
- `status`：`complete` 或 `partial`。
- `uncertainties`：字符串数组；`partial` 时不能为空，并说明缺失或未能完成的限制。
- `changes`：主要改动数组。每项含 `before`、`after`、`rationale`、`evidence`；删除时 `after` 为 `""。
- `preservations`：必要信息、真实限制、阴性结果、后续建议、锁定或忠实翻译文本的保留账本。每项含 `kind`、`original_quote`、`revised_quote`、`rationale`、`evidence`。
- `evidence`：对象，含 `source` 与 `quote`。`source` 是输入根目录相对路径，`quote` 是该文件的逐字连续片段；不得引用指定原稿充当研究材料。
- `no_change_rationale`：`changes=[]` 时必填，说明为何原稿已经合适或为何只能保留原文。

`before` 与 `original_quote` 必须逐字存在于原稿；非空 `after` 与所有 `revised_quote` 必须逐字存在于修订正文。修订正文中的每个数值 token 必须也存在于原稿或研究材料。先保存一个可验证的版本，再增量改进；验证失败时不得声称 complete。
"""


def run_prepare(args: argparse.Namespace) -> None:
    input_dir = Path(args.input)
    work_dir = Path(args.work)
    check_directory_layout(input_dir, work_dir)
    case_id, entries, texts = collect_inputs(input_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"case_id": case_id, "files": entries}
    write_json(work_dir / "input_manifest.json", manifest)
    write_text(work_dir / "source_digest.md", source_digest(case_id, entries, texts))
    write_text(work_dir / "agent_contract.md", contract_prompt(case_id, entries))
    print(f"prepare 完成：case_id={case_id}，输入文件={len(entries)}")
    print(f"完整输入文摘：{work_dir / 'source_digest.md'}")
    print(f"Agent 契约提示：{work_dir / 'agent_contract.md'}")


def load_and_check_manifest(input_dir: Path, work_dir: Path) -> Tuple[str, Dict[str, str], str]:
    manifest_path = work_dir / "input_manifest.json"
    manifest = read_json(manifest_path)
    require(isinstance(manifest, dict), "input_manifest.json 顶层必须是对象")
    case_id, entries, texts = collect_inputs(input_dir)
    expected = {"case_id": case_id, "files": entries}
    require(manifest == expected, "输入文件或 manifest 已变化；请重新运行 prepare")
    manifest_hash = sha256_bytes(manifest_path.read_bytes())
    return case_id, texts, manifest_hash


def source_text(texts: Dict[str, str], source: Any, manuscript_path: str, label: str) -> str:
    source_name = nonempty_string(source, f"{label}.source")
    require(not PurePosixPath(source_name).is_absolute(), f"{label}.source 必须是相对路径")
    require(".." not in PurePosixPath(source_name).parts, f"{label}.source 不得包含 '..'")
    require(source_name in texts, f"{label}.source 不在输入 manifest 中：{source_name}")
    require(source_name != manuscript_path, f"{label} 不得把指定原稿当作研究材料依据")
    return texts[source_name]


def check_evidence(value: Any, texts: Dict[str, str], manuscript_path: str, label: str) -> Dict[str, str]:
    require(isinstance(value, dict), f"{label} 必须是含 source/quote 的对象")
    source = nonempty_string(value.get("source"), f"{label}.source")
    quote = nonempty_string(value.get("quote"), f"{label}.quote")
    text = source_text(texts, source, manuscript_path, label)
    require(quote in text, f"{label}.quote 未逐字出现在对应输入 {source} 中")
    return {"source": source, "quote": quote}


def numeric_tokens(text: str) -> List[str]:
    return NUMBER_RE.findall(text)


def validate_revision(
    revision: Any, expected_case_id: str, texts: Dict[str, str]
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]], int]:
    require(isinstance(revision, dict), "revision.json 顶层必须是对象")
    case_id = nonempty_string(revision.get("case_id"), "revision.case_id")
    require(case_id == expected_case_id, f"case_id 不匹配：应为 {expected_case_id}，实际为 {case_id}")

    manuscript_path = nonempty_string(revision.get("manuscript_path"), "revision.manuscript_path")
    pure_path = PurePosixPath(manuscript_path)
    require(not pure_path.is_absolute() and ".." not in pure_path.parts, "manuscript_path 必须是安全的相对路径")
    require(manuscript_path in texts, f"manuscript_path 不在输入 manifest 中：{manuscript_path}")
    require(manuscript_path != "case.json", "manuscript_path 不能是 case.json")
    manuscript = texts[manuscript_path]
    revised = nonempty_string(revision.get("revised_text"), "revision.revised_text")

    status = nonempty_string(revision.get("status"), "revision.status")
    require(status in {"complete", "partial"}, "status 只能是 complete 或 partial")
    uncertainties_raw = revision.get("uncertainties")
    require(isinstance(uncertainties_raw, list), "uncertainties 必须是字符串数组")
    uncertainties = [nonempty_string(item, f"uncertainties[{index}]") for index, item in enumerate(uncertainties_raw)]
    if status == "partial":
        require(bool(uncertainties), "partial 必须提供非空 uncertainties，明确限制")

    changes_raw = revision.get("changes")
    require(isinstance(changes_raw, list), "changes 必须是数组")
    changes: List[Dict[str, Any]] = []
    for index, item in enumerate(changes_raw):
        label = f"changes[{index}]"
        require(isinstance(item, dict), f"{label} 必须是对象")
        before = nonempty_string(item.get("before"), f"{label}.before")
        after = item.get("after")
        require(isinstance(after, str), f"{label}.after 必须是字符串；删除时用空字符串")
        require(before != after, f"{label} 的 before/after 相同，不构成改动")
        rationale = nonempty_string(item.get("rationale"), f"{label}.rationale")
        require(before in manuscript, f"{label}.before 未逐字出现在指定原稿中")
        if after:
            require(after in revised, f"{label}.after 未逐字出现在修订正文中")
        evidence = check_evidence(item.get("evidence"), texts, manuscript_path, f"{label}.evidence")
        changes.append(
            {
                "before": before,
                "after": after,
                "rationale": rationale,
                "evidence": evidence,
            }
        )

    no_change_rationale = revision.get("no_change_rationale")
    if not changes:
        no_change_rationale = nonempty_string(no_change_rationale, "no_change_rationale")
        require(revised == manuscript, "changes=[] 时 revised_text 必须与原稿逐字相同")
    elif no_change_rationale is not None:
        no_change_rationale = nonempty_string(no_change_rationale, "no_change_rationale")

    preservations_raw = revision.get("preservations")
    require(isinstance(preservations_raw, list), "preservations 必须是数组")
    preservations: List[Dict[str, Any]] = []
    for index, item in enumerate(preservations_raw):
        label = f"preservations[{index}]"
        require(isinstance(item, dict), f"{label} 必须是对象")
        kind = nonempty_string(item.get("kind"), f"{label}.kind")
        original_quote = nonempty_string(item.get("original_quote"), f"{label}.original_quote")
        revised_quote = nonempty_string(item.get("revised_quote"), f"{label}.revised_quote")
        rationale = nonempty_string(item.get("rationale"), f"{label}.rationale")
        require(original_quote in manuscript, f"{label}.original_quote 未逐字出现在指定原稿中")
        require(revised_quote in revised, f"{label}.revised_quote 未逐字出现在修订正文中")
        evidence = check_evidence(item.get("evidence"), texts, manuscript_path, f"{label}.evidence")
        preservations.append(
            {
                "kind": kind,
                "original_quote": original_quote,
                "revised_quote": revised_quote,
                "rationale": rationale,
                "evidence": evidence,
            }
        )

    allowed_numeric = set(numeric_tokens(manuscript))
    for source, text in texts.items():
        if source != manuscript_path:
            allowed_numeric.update(numeric_tokens(text))
    revised_numeric = numeric_tokens(revised)
    unknown = sorted({token for token in revised_numeric if token not in allowed_numeric})
    require(not unknown, "修订正文含原稿或研究材料中找不到的数值 token：" + ", ".join(unknown))

    normalized = {
        "case_id": case_id,
        "manuscript_path": manuscript_path,
        "revised_text": revised,
        "status": status,
        "uncertainties": uncertainties,
        "no_change_rationale": no_change_rationale,
    }
    return normalized, changes, preservations, len(revised_numeric)


def markdown_quote(text: str) -> str:
    return "> " + text.replace("\n", "\n> ")


def render_change_log(
    normalized: Dict[str, Any], changes: List[Dict[str, Any]], preservations: List[Dict[str, Any]]
) -> str:
    lines = [
        "# 主要改动与材料依据",
        "",
        f"- case_id：`{normalized['case_id']}`",
        f"- 原稿：`{normalized['manuscript_path']}`",
        f"- 状态：`{normalized['status']}`",
        "",
        "## 主要改动",
        "",
    ]
    if not changes:
        lines.extend(["未作改动。", "", normalized["no_change_rationale"], ""])
    for index, change in enumerate(changes, start=1):
        evidence = change["evidence"]
        lines.extend(
            [
                f"### 改动 {index}",
                "",
                "**原文**",
                "",
                markdown_quote(change["before"]),
                "",
                "**修订后**",
                "",
                markdown_quote(change["after"]) if change["after"] else "（删除，无替换文本）",
                "",
                f"**理由**：{change['rationale']}",
                "",
                f"**材料依据**：`{evidence['source']}`",
                "",
                markdown_quote(evidence["quote"]),
                "",
            ]
        )
    lines.extend(["## 必要信息与边界保留账本", ""])
    if not preservations:
        lines.extend(["未登记保留项。", ""])
    for index, item in enumerate(preservations, start=1):
        evidence = item["evidence"]
        lines.extend(
            [
                f"### 保留 {index}：{item['kind']}",
                "",
                "**原稿定位**",
                "",
                markdown_quote(item["original_quote"]),
                "",
                "**修订稿定位**",
                "",
                markdown_quote(item["revised_quote"]),
                "",
                f"**保留理由**：{item['rationale']}",
                "",
                f"**材料依据**：`{evidence['source']}`",
                "",
                markdown_quote(evidence["quote"]),
                "",
            ]
        )
    lines.extend(["## 不确定性", ""])
    if normalized["uncertainties"]:
        lines.extend(f"- {item}" for item in normalized["uncertainties"])
    else:
        lines.append("- 无由 Agent 声明的未决限制。")
    lines.append("")
    return "\n".join(lines)


def run_finalize(args: argparse.Namespace) -> None:
    input_dir = Path(args.input)
    work_dir = Path(args.work)
    output_dir = Path(args.output)
    check_directory_layout(input_dir, work_dir, output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    # A failed revalidation must not leave a stale artifact that looks complete.
    for name in OUTPUT_NAMES:
        candidate = output_dir / name
        if candidate.is_file() or candidate.is_symlink():
            candidate.unlink()

    case_id, texts, manifest_hash = load_and_check_manifest(input_dir, work_dir)
    revision_path = work_dir / "revision.json"
    revision = read_json(revision_path)
    revision_hash = sha256_bytes(revision_path.read_bytes())
    normalized, changes, preservations, numeric_count = validate_revision(revision, case_id, texts)

    evidence: List[Dict[str, Any]] = []
    for index, change in enumerate(changes):
        evidence.append(
            {
                "type": "change",
                "index": index,
                "before": change["before"],
                "after": change["after"],
                "rationale": change["rationale"],
                **change["evidence"],
            }
        )
    for index, item in enumerate(preservations):
        evidence.append(
            {
                "type": "preservation",
                "index": index,
                "kind": item["kind"],
                "original_quote": item["original_quote"],
                "revised_quote": item["revised_quote"],
                "rationale": item["rationale"],
                **item["evidence"],
            }
        )

    result: Dict[str, Any] = {
        "case_id": case_id,
        "result": {"text": normalized["revised_text"]},
        "evidence": evidence,
        "status": normalized["status"],
        "uncertainties": normalized["uncertainties"],
        "audit": {
            "validator": f"evidence_workbench.py {VERSION}",
            "manuscript_path": normalized["manuscript_path"],
            "input_manifest_sha256": manifest_hash,
            "revision_sha256": revision_hash,
            "change_count": len(changes),
            "preservation_count": len(preservations),
            "numeric_tokens_checked": numeric_count,
        },
    }
    if normalized["no_change_rationale"] is not None:
        result["no_change_rationale"] = normalized["no_change_rationale"]

    write_text(output_dir / "revised_discussion.md", normalized["revised_text"].rstrip() + "\n")
    write_text(output_dir / "change_log.md", render_change_log(normalized, changes, preservations))
    write_json(output_dir / "result.json", result)
    print(
        f"finalize 完成：case_id={case_id}，status={normalized['status']}，"
        f"改动={len(changes)}，保留项={len(preservations)}，数值检查={numeric_count}"
    )
    print(f"结果：{output_dir / 'result.json'}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="证据账本式科研讨论改稿：prepare 生成完整输入材料，finalize 守门并生成交付文件。"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare = subparsers.add_parser("prepare", help="递归读取输入并生成 manifest、完整文摘和 Agent 契约提示")
    prepare.add_argument("--input", required=True, help="包含 case.json 与 materials/ 的输入目录")
    prepare.add_argument("--work", required=True, help="可写工作目录")
    prepare.set_defaults(function=run_prepare)

    finalize = subparsers.add_parser("finalize", help="验证 work/revision.json 并生成最终输出")
    finalize.add_argument("--input", required=True, help="与 prepare 相同的输入目录")
    finalize.add_argument("--work", required=True, help="含 manifest 与 Agent revision.json 的工作目录")
    finalize.add_argument("--output", required=True, help="最终输出目录")
    finalize.set_defaults(function=run_finalize)
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.function(args)
    except ContractError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"ERROR: 文件操作失败：{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
