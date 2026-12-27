#!/usr/bin/env python3
"""Diagnose defensive syntax and apply only explicit, evidence-backed dispositions.

Standard library only. The scan command never rewrites the draft. The finalize
command applies revision.json decisions, verifies evidence and protected text,
and writes a complete result even when validation fails (status=partial).
"""

from __future__ import annotations

import argparse
from collections import Counter
import difflib
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable


DEFAULT_PATTERNS = Path(__file__).resolve().parents[1] / "references" / "defense_patterns.json"
LOCKED_KEYS = {
    "locked",
    "locked_text",
    "locked_texts",
    "locked_segments",
    "locked_text_segments",
    "locked_verbatim",
    "verbatim_locked_text",
}
STRICT_PROTECTIONS = {
    "non_randomized_design",
    "null_result",
    "future_recommendation",
    "comparison",
    "faithful_translation",
    "causal_boundary",
    "study_scope_limitation",
}
NUMBER_RE = re.compile(r"(?<!\w)[+\-−]?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?(?:\s?%)?")
CLOSERS = "\"'”’）)]}"


class InputError(Exception):
    """Raised for unreadable or malformed required input."""


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise InputError(f"无法读取 UTF-8 文本 {path}: {exc}") from exc


def read_json(path: Path) -> Any:
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise InputError(f"JSON 格式错误 {path}: {exc}") from exc


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            output.append(value)
    return output


def case_identifier(case: dict[str, Any]) -> str:
    value = case.get("case_id", case.get("id", ""))
    return value if isinstance(value, str) else str(value)


def compile_rule(rule: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(rule.get("id"), str) or not isinstance(rule.get("pattern"), str):
        raise InputError("每条规则必须含字符串 id 和 pattern")
    flags = 0
    for name in rule.get("flags", []):
        if name == "IGNORECASE":
            flags |= re.IGNORECASE
        elif name == "MULTILINE":
            flags |= re.MULTILINE
        else:
            raise InputError(f"规则 {rule['id']} 使用不支持的 flag: {name}")
    try:
        compiled = re.compile(rule["pattern"], flags)
    except re.error as exc:
        raise InputError(f"规则 {rule['id']} 正则无效: {exc}") from exc
    result = dict(rule)
    result["compiled"] = compiled
    return result


def load_patterns(path: Path) -> dict[str, list[dict[str, Any]]]:
    raw = read_json(path)
    if not isinstance(raw, dict):
        raise InputError("规则文件顶层必须是对象")
    groups = [
        "universal_rules",
        "denial_rules",
        "hedge_rules",
        "speculation_rules",
        "discourse_rules",
        "protection_rules",
    ]
    compiled: dict[str, list[dict[str, Any]]] = {}
    for group in groups:
        rules = raw.get(group)
        if not isinstance(rules, list):
            raise InputError(f"规则文件缺少数组 {group}")
        compiled[group] = [compile_rule(rule) for rule in rules]
    return compiled


def _trimmed_span(text: str, start: int, end: int) -> tuple[int, int] | None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end) if start < end else None


def split_paragraphs(text: str) -> list[dict[str, Any]]:
    """Split on blank lines while retaining exact document offsets."""
    spans: list[tuple[int, int]] = []
    start = 0
    for match in re.finditer(r"(?:\r?\n)[ \t]*(?:\r?\n)+", text):
        span = _trimmed_span(text, start, match.start())
        if span:
            spans.append(span)
        start = match.end()
    span = _trimmed_span(text, start, len(text))
    if span:
        spans.append(span)
    return [
        {
            "paragraph_id": f"P{index:04d}",
            "text": text[start:end],
            "offsets": {"start": start, "end": end},
        }
        for index, (start, end) in enumerate(spans, 1)
    ]


def sentence_spans(paragraph: str) -> list[tuple[int, int]]:
    """Conservative Chinese/English sentence boundaries, excluding separators.

    Decimal points, common English abbreviations, and lowercase domain-like
    fragments do not end a sentence. No characters are normalized or discarded
    from the draft; whitespace between sentences simply falls outside spans.
    """
    trimmed = _trimmed_span(paragraph, 0, len(paragraph))
    if not trimmed:
        return []
    spans: list[tuple[int, int]] = []
    start = trimmed[0]
    i = start
    while i < len(paragraph):
        char = paragraph[i]
        end: int | None = None
        if char in "。！？!?":
            j = i + 1
            while j < len(paragraph) and paragraph[j] in "。！？!?":
                j += 1
            while j < len(paragraph) and paragraph[j] in CLOSERS:
                j += 1
            end = j
        elif char == ".":
            previous = paragraph[i - 1] if i > 0 else ""
            following = paragraph[i + 1] if i + 1 < len(paragraph) else ""
            prefix = paragraph[max(0, i - 16) : i + 1]
            abbreviation = re.search(
                r"(?:\b(?:e\.g|i\.e|et\s+al|Fig|Eq|Dr|Mr|Ms|Prof|vs|ca))\.$",
                prefix,
                re.IGNORECASE,
            )
            is_decimal = previous.isdigit() and following.isdigit()
            is_domain = following.isalpha() and following.islower()
            if not is_decimal and not is_domain and not abbreviation:
                j = i + 1
                while j < len(paragraph) and paragraph[j] in CLOSERS:
                    j += 1
                if j == len(paragraph) or paragraph[j].isspace():
                    end = j
        if end is not None:
            span = _trimmed_span(paragraph, start, end)
            if span:
                spans.append(span)
            i = end
            while i < len(paragraph) and paragraph[i].isspace():
                i += 1
            start = i
        else:
            i += 1
    span = _trimmed_span(paragraph, start, len(paragraph))
    if span and (not spans or span != spans[-1]):
        spans.append(span)
    return spans


def all_sentences(text: str) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for paragraph in split_paragraphs(text):
        p_start = paragraph["offsets"]["start"]
        local_text = paragraph["text"]
        for start, end in sentence_spans(local_text):
            output.append(
                {
                    "sentence_id": f"S{len(output) + 1:04d}",
                    "paragraph_id": paragraph["paragraph_id"],
                    "text": local_text[start:end],
                    "offsets": {"start": p_start + start, "end": p_start + end},
                }
            )
    return output


def signal(rule: dict[str, Any], match: re.Match[str], sentence: dict[str, Any]) -> dict[str, Any]:
    base = sentence["offsets"]["start"]
    return {
        "rule_id": rule["id"],
        "text": match.group(0),
        "offsets": {"start": base + match.start(), "end": base + match.end()},
    }


def sentence_protections(
    sentence: dict[str, Any], rules: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for rule in rules:
        for match in rule["compiled"].finditer(sentence["text"]):
            hits.append(
                {
                    "kind": rule["kind"],
                    "rule_id": rule["id"],
                    "text": match.group(0),
                    "offsets": {
                        "start": sentence["offsets"]["start"] + match.start(),
                        "end": sentence["offsets"]["start"] + match.end(),
                    },
                    "risk": rule.get("risk", "受保护科学内容"),
                }
            )
    return hits


def locked_values(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, list):
        output: list[str] = []
        for item in value:
            output.extend(locked_values(item))
        return output
    if isinstance(value, dict):
        for key in ("text", "quote", "value", "content"):
            if isinstance(value.get(key), str):
                return [value[key]] if value[key] else []
        output = []
        for item in value.values():
            output.extend(locked_values(item))
        return output
    return []


def extract_locked_text(case: Any) -> list[str]:
    output: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                normalized = str(key).lower().replace("-", "_")
                if normalized in LOCKED_KEYS:
                    output.extend(locked_values(item))
                else:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(case)
    return unique(output)


def occurrences(text: str, needle: str) -> list[tuple[int, int]]:
    if not needle:
        return []
    return [(match.start(), match.end()) for match in re.finditer(re.escape(needle), text)]


def scan_document(
    case: dict[str, Any], draft_text: str, patterns: dict[str, list[dict[str, Any]]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    paragraphs = split_paragraphs(draft_text)
    sentences = all_sentences(draft_text)
    by_paragraph: dict[str, list[str]] = {p["paragraph_id"]: [] for p in paragraphs}
    for sentence in sentences:
        sentence["protections"] = sentence_protections(sentence, patterns["protection_rules"])
        by_paragraph[sentence["paragraph_id"]].append(sentence["sentence_id"])
    for paragraph in paragraphs:
        paragraph["sentence_ids"] = by_paragraph[paragraph["paragraph_id"]]

    locked = extract_locked_text(case)
    locked_spans = [span for value in locked for span in occurrences(draft_text, value)]
    candidates: list[dict[str, Any]] = []

    def register(
        category: str,
        selected: list[dict[str, Any]],
        risk: str,
        checks: list[str],
        signals: list[dict[str, Any]],
    ) -> None:
        start = selected[0]["offsets"]["start"]
        end = selected[-1]["offsets"]["end"]
        protected = [hit for sentence in selected for hit in sentence.get("protections", [])]
        locked_overlap = any(start < lock_end and end > lock_start for lock_start, lock_end in locked_spans)
        observation = {
            "category": category,
            "signals": signals,
            "risk": risk,
        }
        for existing in candidates:
            old_start = existing["offsets"]["start"]
            old_end = existing["offsets"]["end"]
            if start < old_end and end > old_start:
                # Candidates cover whole sentences. Merge overlapping signals so
                # revision.json never needs contradictory edits to the same text.
                existing["secondary_observations"].append(observation)
                existing["required_material_checks"] = unique(
                    existing["required_material_checks"] + checks
                )
                existing["protected_context"] = existing["protected_context"] + [
                    hit for hit in protected if hit not in existing["protected_context"]
                ]
                existing["locked_overlap"] = existing["locked_overlap"] or locked_overlap
                return
        candidates.append(
            {
                "candidate_id": "",
                "category": category,
                "original": draft_text[start:end],
                "paragraph_id": selected[0]["paragraph_id"],
                "paragraph_ids": unique(s["paragraph_id"] for s in selected),
                "sentence_ids": [s["sentence_id"] for s in selected],
                "offsets": {"start": start, "end": end},
                "risk": risk,
                "required_material_checks": unique(checks),
                "protected_context": protected,
                "locked_overlap": locked_overlap,
                "deletion_recommended": False,
                "signals": signals,
                "secondary_observations": [],
            }
        )

    universal_spans: set[tuple[int, int]] = set()
    for index, sentence in enumerate(sentences):
        universal_hits = [
            signal(rule, match, sentence)
            for rule in patterns["universal_rules"]
            for match in rule["compiled"].finditer(sentence["text"])
        ]
        if not universal_hits:
            continue
        denial_here = [
            signal(rule, match, sentence)
            for rule in patterns["denial_rules"]
            for match in rule["compiled"].finditer(sentence["text"])
        ]
        paired = False
        if denial_here:
            selected = [sentence]
            span = (sentence["offsets"]["start"], sentence["offsets"]["end"])
            if span not in universal_spans:
                universal_spans.add(span)
                register(
                    "universal_then_denial",
                    selected,
                    "同句全称或普遍强主张与否认共现，可能构成先扩大再撤回的稻草人式防御；语序不限，且可能包含真实边界。",
                    unique(
                        ["核查强主张与否认是否分别有材料依据；保留真实科学边界。"]
                        + [rule.get("material_check", "") for rule in patterns["universal_rules"] + patterns["denial_rules"]]
                    ),
                    universal_hits + denial_here,
                )
            paired = True
        if not paired and index + 1 < len(sentences):
            next_sentence = sentences[index + 1]
            denial_next = [
                signal(rule, match, next_sentence)
                for rule in patterns["denial_rules"]
                for match in rule["compiled"].finditer(next_sentence["text"])
            ]
            if denial_next:
                span = (sentence["offsets"]["start"], next_sentence["offsets"]["end"])
                if span not in universal_spans:
                    universal_spans.add(span)
                    register(
                        "universal_then_denial",
                        [sentence, next_sentence],
                        "相邻句先扩大为全称或普遍强主张再否认，可能是可压缩的稻草人结构；不得据此自动删除。",
                        unique(
                            ["核对比较对象、真实适用范围与编辑要求；若是否认真实限制，应保留实质。"]
                            + [rule.get("material_check", "") for rule in patterns["universal_rules"] + patterns["denial_rules"]]
                        ),
                        universal_hits + denial_next,
                    )

    for sentence in sentences:
        speculation_hits = [
            signal(rule, match, sentence)
            for rule in patterns["speculation_rules"]
            for match in rule["compiled"].finditer(sentence["text"])
        ]
        if speculation_hits:
            register(
                "unsupported_speculation",
                [sentence],
                "存在机制、原因或解释性推测信号；是否有据只能由材料判定。",
                unique(
                    ["寻找直接材料支持；区分无据疑虑、有依据解释和后续研究假设。"]
                    + [rule.get("material_check", "") for rule in patterns["speculation_rules"]]
                ),
                speculation_hits,
            )

        hedge_hits = [
            signal(rule, match, sentence)
            for rule in patterns["hedge_rules"]
            for match in rule["compiled"].finditer(sentence["text"])
        ]
        if len(hedge_hits) >= 2:
            register(
                "hedge_stacking",
                [sentence],
                f"同句出现 {len(hedge_hits)} 个 hedge 信号，可能叠用；真实校准、阴性结果、非随机限制及未来建议仍须保留。",
                unique(
                    ["逐项说明每个 hedge 的科学含义，结合材料决定 retain/rewrite/delete。"]
                    + [rule.get("material_check", "") for rule in patterns["hedge_rules"]]
                ),
                hedge_hits,
            )

    discourse_counts: dict[str, int] = {}
    discourse_matches: dict[str, list[tuple[dict[str, Any], re.Match[str]]]] = {}
    for rule in patterns["discourse_rules"]:
        matches = [
            (sentence, match)
            for sentence in sentences
            for match in rule["compiled"].finditer(sentence["text"])
        ]
        discourse_matches[rule["id"]] = matches
        discourse_counts[rule["id"]] = len(matches)
    for sentence in sentences:
        qualifying: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        for rule in patterns["discourse_rules"]:
            hits = [
                signal(rule, match, sentence)
                for matched_sentence, match in discourse_matches[rule["id"]]
                if matched_sentence["sentence_id"] == sentence["sentence_id"]
            ]
            minimum = int(rule.get("min_occurrences", 1))
            if hits and discourse_counts[rule["id"]] >= minimum:
                qualifying.append((rule, hits))
        if qualifying:
            category = (
                "repetitive_concession_or_meta"
                if any(rule.get("category") == "repetitive_concession_or_meta" for rule, _ in qualifying)
                else "empty_meta_discourse"
            )
            register(
                category,
                [sentence],
                "空泛元话语或重复退让信号；只允许逐处结合材料处置，不能全局替换。",
                unique(
                    ["检查该处的衔接作用、真实限制、锁定文本和全篇重复情况。"]
                    + [rule.get("material_check", "") for rule, _ in qualifying]
                ),
                [hit for _, hits in qualifying for hit in hits],
            )

    candidates.sort(key=lambda item: (item["offsets"]["start"], item["offsets"]["end"], item["category"]))
    for index, candidate in enumerate(candidates, 1):
        candidate["candidate_id"] = f"C{index:04d}"
    return paragraphs, sentences, candidates


def command_scan(args: argparse.Namespace) -> int:
    try:
        case_path = Path(args.case)
        draft_path = Path(args.draft)
        out_path = Path(args.out)
        case = read_json(case_path)
        if not isinstance(case, dict):
            raise InputError("case.json 顶层必须是对象")
        if not case_identifier(case):
            raise InputError("case.json 缺少非空 case_id")
        draft_text = read_text(draft_path)
        patterns = load_patterns(Path(args.patterns))
        paragraphs, sentences, candidates = scan_document(case, draft_text, patterns)
        result = {
            "schema_version": 1,
            "case_id": case_identifier(case),
            "draft": str(draft_path),
            "draft_sha256": sha256(draft_text),
            "patterns": str(Path(args.patterns)),
            "paragraphs": paragraphs,
            "sentences": sentences,
            "candidates": candidates,
            "candidate_count": len(candidates),
            "locked_text": extract_locked_text(case),
            "notice": "候选不是删除建议；Agent 必须逐项回查材料并作 retain/rewrite/delete 处置。",
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(out_path, result)
    except (InputError, OSError) as exc:
        print(f"scan 失败：{exc}", file=sys.stderr)
        return 2
    print(f"scan 完成：{len(candidates)} 个候选，输出 {out_path}")
    return 0


def source_documents(case_path: Path, draft_path: Path, case_text: str, draft_text: str) -> dict[str, str]:
    sources: dict[str, str] = {}

    def add(aliases: Iterable[str], text: str) -> None:
        for alias in aliases:
            if alias:
                sources.setdefault(alias, text)
                sources.setdefault(alias.replace("\\", "/"), text)

    add(["case", "case.json", str(case_path), case_path.name], case_text)
    add(["draft", str(draft_path), draft_path.name], draft_text)
    materials_dir = draft_path.parent
    try:
        relative_draft = draft_path.relative_to(materials_dir.parent).as_posix()
        add([relative_draft], draft_text)
    except ValueError:
        pass
    if materials_dir.is_dir():
        for path in sorted(materials_dir.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            relative = path.relative_to(materials_dir).as_posix()
            add(
                [str(path), path.name, relative, f"materials/{relative}", (Path(materials_dir.name) / relative).as_posix()],
                text,
            )
    return sources


def markdown_verbatim(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    fence = "````"
    while fence in text:
        fence += "`"
    return f"{fence}text\n{text}\n{fence}"


def is_draft_reference(source: str, draft_path: Path) -> bool:
    """Identify aliases that cite the draft rather than independent material."""
    normalized = source.replace("\\", "/")
    aliases = {"draft", str(draft_path).replace("\\", "/"), draft_path.name}
    try:
        aliases.add(draft_path.relative_to(draft_path.parent.parent).as_posix())
    except ValueError:
        pass
    return normalized in aliases


def apply_patches(draft_text: str, patches: list[dict[str, Any]]) -> str:
    output: list[str] = []
    cursor = 0
    for patch in sorted(patches, key=lambda item: item["start"]):
        output.append(draft_text[cursor : patch["start"]])
        output.append(patch["after"])
        cursor = patch["end"]
    output.append(draft_text[cursor:])
    return "".join(output)


def collapse_deleted_paragraph_gaps(text: str) -> str:
    """Remove empty paragraphs left by an audited whole-paragraph deletion."""
    return re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", text)


def validate_revision(
    case: dict[str, Any],
    case_path: Path,
    draft_path: Path,
    draft_text: str,
    scan: dict[str, Any],
    revision: dict[str, Any],
    patterns: dict[str, list[dict[str, Any]]],
    case_text: str,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]], list[str], str, list[str]]:
    errors: list[str] = []
    evidence_output: list[dict[str, Any]] = []
    report_decisions: list[dict[str, Any]] = []
    candidates = scan.get("candidates")
    if not isinstance(candidates, list):
        candidates = []
        errors.append("scan.json 的 candidates 不是数组")
    candidate_map = {
        candidate.get("candidate_id"): candidate
        for candidate in candidates
        if isinstance(candidate, dict) and isinstance(candidate.get("candidate_id"), str)
    }
    if len(candidate_map) != len(candidates):
        errors.append("scan.json 存在缺失或重复 candidate_id")
    if scan.get("case_id") != case_identifier(case):
        errors.append("scan.case_id 与 case.case_id 不一致")
    if scan.get("draft_sha256") != sha256(draft_text):
        errors.append("scan.draft_sha256 与当前 draft 不一致")
    revision_case_id = revision.get("case_id")
    if revision_case_id is not None and revision_case_id != case_identifier(case):
        errors.append("revision.case_id 与 case.case_id 不一致")

    sources = source_documents(case_path, draft_path, case_text, draft_text)

    def check_evidence(evidence: Any, id_field: str, identifier: str, label: str) -> list[dict[str, Any]]:
        verified_records: list[dict[str, Any]] = []
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{label} 必须至少提供一条 source+quote 材料依据")
            return verified_records
        for evidence_index, item in enumerate(evidence):
            if not isinstance(item, dict):
                errors.append(f"{label} evidence[{evidence_index}] 不是对象")
                continue
            source = item.get("source")
            quote = item.get("quote")
            if not isinstance(source, str) or not source or not isinstance(quote, str) or not quote:
                errors.append(f"{label} evidence[{evidence_index}] 缺少非空 source 或 quote")
                continue
            if not quote.strip():
                errors.append(f"{label} evidence[{evidence_index}] 的 quote 不能仅为空白")
                continue
            normalized_source = source.replace("\\", "/")
            source_text = sources.get(source, sources.get(normalized_source))
            if source_text is None:
                errors.append(f"{label} 的 evidence source 未登记或不可读：{source}")
                continue
            if quote not in source_text:
                errors.append(f"{label} 的 evidence quote 无法在 source 中逐字回查：{source}")
                continue
            verified = {"source": source, "quote": quote, "verified": True}
            verified_records.append(verified)
            evidence_output.append({id_field: identifier, **verified})
        return verified_records

    decisions = revision.get("decisions")
    if not isinstance(decisions, list):
        errors.append("revision.decisions 必须是数组")
        decisions = []
    decision_map: dict[str, dict[str, Any]] = {}
    for index, record in enumerate(decisions):
        if not isinstance(record, dict):
            errors.append(f"decisions[{index}] 不是对象")
            continue
        candidate_id = record.get("candidate_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            errors.append(f"decisions[{index}] 缺少 candidate_id")
            continue
        if candidate_id in decision_map:
            errors.append(f"候选 {candidate_id} 有重复 decision")
            continue
        decision_map[candidate_id] = record
        if candidate_id not in candidate_map:
            errors.append(f"decision 指向未知候选 {candidate_id}")

    patches: list[dict[str, Any]] = []
    for candidate_id, candidate in candidate_map.items():
        record = decision_map.get(candidate_id)
        if record is None:
            errors.append(f"候选 {candidate_id} 缺少 decision")
            continue
        decision = record.get("decision")
        if decision not in {"retain", "rewrite", "delete"}:
            errors.append(f"候选 {candidate_id} 的 decision 必须为 retain/rewrite/delete")
            continue
        rationale = record.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            errors.append(f"候选 {candidate_id} 缺少非空 rationale（材料判断理由）")
        before = record.get("before")
        original = candidate.get("original")
        offsets = candidate.get("offsets", {})
        start = offsets.get("start")
        end = offsets.get("end")
        if not isinstance(start, int) or not isinstance(end, int) or not (0 <= start <= end <= len(draft_text)):
            errors.append(f"候选 {candidate_id} offsets 无效")
            continue
        if original != draft_text[start:end]:
            errors.append(f"候选 {candidate_id} 的 scan 原文与 draft offsets 不一致")
        if before != original:
            errors.append(f"候选 {candidate_id} 的 before 与 scan.original 不逐字一致")
        after = record.get("after")
        if decision == "retain":
            if after is not None and after != before:
                errors.append(f"候选 {candidate_id} 为 retain 时 after 必须省略或等于 before")
        elif decision == "rewrite":
            if not isinstance(after, str) or not after:
                errors.append(f"候选 {candidate_id} 为 rewrite 时必须提供非空 after")
            elif not after.strip():
                errors.append(f"候选 {candidate_id} 为 rewrite 时 after 不能仅为空白")
            elif after == before:
                errors.append(f"候选 {candidate_id} 为 rewrite 时 after 必须有实际变化")
            else:
                patches.append({"candidate_id": candidate_id, "start": start, "end": end, "after": after})
        else:
            if after not in (None, ""):
                errors.append(f"候选 {candidate_id} 为 delete 时 after 必须省略或为空字符串")
            else:
                patches.append({"candidate_id": candidate_id, "start": start, "end": end, "after": ""})

        verified_records = check_evidence(
            record.get("evidence"), "candidate_id", candidate_id, f"候选 {candidate_id}"
        )
        if decision in {"rewrite", "delete"} and not any(
            not is_draft_reference(item["source"], draft_path) for item in verified_records
        ):
            errors.append(f"候选 {candidate_id} 的 {decision} 必须有研究记录、case 或编辑要求依据，不能只引用原稿自身")
        report_decisions.append(
            {
                "candidate_id": candidate_id,
                "decision": decision,
                "rationale": rationale if isinstance(rationale, str) else "",
                "before": before,
                "after": before if decision == "retain" and after is None else ("" if decision == "delete" and after is None else after),
                "evidence": verified_records,
            }
        )

    additional_changes = revision.get("additional_changes", [])
    if not isinstance(additional_changes, list):
        errors.append("revision.additional_changes 必须是数组；无补充改动时省略或使用空数组")
        additional_changes = []
    for index, record in enumerate(additional_changes, start=1):
        additional_id = f"A{index:04d}"
        label = f"补充改动 {additional_id}"
        if not isinstance(record, dict):
            errors.append(f"additional_changes[{index - 1}] 不是对象")
            continue
        before = record.get("before")
        after = record.get("after")
        rationale = record.get("rationale")
        if not isinstance(before, str) or not before.strip():
            errors.append(f"{label} 缺少非空 before")
            continue
        if not isinstance(after, str):
            errors.append(f"{label} 的 after 必须是字符串；删除时为空字符串")
            continue
        if after and not after.strip():
            errors.append(f"{label} 的 after 不能仅为空白；删除请使用空字符串")
            continue
        if after and (len(split_paragraphs(after)) > 1 or len(all_sentences(after)) > 2):
            errors.append(
                f"{label} 补充改写的 after 跨段或超过两句；补充通道只做局部改写，不得借此扩写正文"
            )
        if before == after or (before.strip() == after.strip() and not after.strip()):
            errors.append(f"{label} 的 before/after 相同，不构成改动")
            continue
        if len(split_paragraphs(before)) > 1 or len(all_sentences(before)) > 2 or before.strip() == draft_text.strip():
            errors.append(f"{label} 的 before 跨段、超过两句或覆盖整篇；补充通道只用于局部冗余防御，不用于全文重写")
            continue
        if not isinstance(rationale, str) or not rationale.strip():
            errors.append(f"{label} 缺少非空 rationale")
        matches = occurrences(draft_text, before)
        occurrence = record.get("occurrence")
        if occurrence is None:
            if len(matches) != 1:
                errors.append(
                    f"{label} 的 before 在原稿中出现 {len(matches)} 次；"
                    "唯一命中时可省略 occurrence，重复文本必须用 1-based occurrence 逐处指定"
                )
                continue
            selected_occurrence = 1
        else:
            if isinstance(occurrence, bool) or not isinstance(occurrence, int) or occurrence < 1:
                errors.append(f"{label} 的 occurrence 必须是从 1 开始的整数")
                continue
            if occurrence > len(matches):
                errors.append(f"{label} 的 occurrence={occurrence} 超出 before 的实际出现次数 {len(matches)}")
                continue
            selected_occurrence = occurrence
        start, end = matches[selected_occurrence - 1]
        if any(
            start < candidate.get("offsets", {}).get("end", -1)
            and end > candidate.get("offsets", {}).get("start", len(draft_text) + 1)
            for candidate in candidate_map.values()
            if isinstance(candidate.get("offsets", {}).get("start"), int)
            and isinstance(candidate.get("offsets", {}).get("end"), int)
        ):
            errors.append(f"{label} 与 scan 候选区间重叠；请改用对应 candidate decision")
            continue
        additional_evidence = record.get("evidence")
        if isinstance(additional_evidence, list):
            for item in additional_evidence:
                if isinstance(item, dict) and isinstance(item.get("source"), str) and is_draft_reference(item["source"], draft_path):
                    errors.append(f"{label} 不得以原稿自身作为科学或编辑依据；请引用研究记录、case 或编辑要求")
        evidence_start = len(evidence_output)
        verified_records = check_evidence(additional_evidence, "additional_change_id", additional_id, label)
        for item in evidence_output[evidence_start:]:
            item["occurrence"] = selected_occurrence
            item["offsets"] = {"start": start, "end": end}
        patches.append({"candidate_id": additional_id, "start": start, "end": end, "after": after})
        report_decisions.append(
            {
                "candidate_id": additional_id,
                "decision": "rewrite" if after else "delete",
                "rationale": rationale if isinstance(rationale, str) else "",
                "before": before,
                "after": after,
                "occurrence": selected_occurrence,
                "offsets": {"start": start, "end": end},
                "evidence": verified_records,
            }
        )

    ordered_patches = sorted(patches, key=lambda item: item["start"])
    for left, right in zip(ordered_patches, ordered_patches[1:]):
        if left["end"] > right["start"]:
            errors.append(f"改写区间重叠：{left['candidate_id']} 与 {right['candidate_id']}")

    no_change = not ordered_patches
    no_change_reason = revision.get("no_change_reason")
    if no_change and (not isinstance(no_change_reason, str) or not no_change_reason.strip()):
        errors.append("所有候选均 retain、没有候选且没有补充改动时，必须提供非空 no_change_reason")

    revised_text = apply_patches(draft_text, ordered_patches) if ordered_patches else draft_text
    original_paragraphs = split_paragraphs(draft_text)
    whole_paragraph_deleted = any(
        patch["after"] == ""
        and any(
            patch["start"] <= paragraph["offsets"]["start"]
            and patch["end"] >= paragraph["offsets"]["end"]
            for paragraph in original_paragraphs
        )
        for patch in ordered_patches
    )
    if whole_paragraph_deleted:
        # A whole-paragraph deletion leaves its two paragraph separators
        # adjacent. Collapse only that audited gap so the generated body
        # matches a supplied revised_text that omits the deleted paragraph.
        revised_text = collapse_deleted_paragraph_gaps(revised_text)
    supplied_revised = revision.get("revised_text")
    if supplied_revised is not None and supplied_revised != revised_text:
        comparable_supplied = (
            collapse_deleted_paragraph_gaps(supplied_revised) if whole_paragraph_deleted else supplied_revised
        )
        if comparable_supplied != revised_text:
            errors.append("revision.revised_text 与按候选及补充改动 after 生成的完整正文不一致")

    preservations = revision.get("preservations", [])
    if not isinstance(preservations, list):
        errors.append("revision.preservations 必须是数组；没有登记项时省略或使用空数组")
        preservations = []
    preservation_records: list[dict[str, Any]] = []
    for index, record in enumerate(preservations, start=1):
        preservation_id = f"P{index:04d}"
        label = f"必要信息保留 {preservation_id}"
        if not isinstance(record, dict):
            errors.append(f"preservations[{index - 1}] 不是对象")
            continue
        original_quote = record.get("original_quote")
        revised_quote = record.get("revised_quote", original_quote)
        rationale = record.get("rationale")
        if not isinstance(original_quote, str) or not original_quote:
            errors.append(f"{label} 缺少非空 original_quote")
            continue
        if not isinstance(revised_quote, str) or revised_quote != original_quote:
            errors.append(f"{label} 的 revised_quote 必须与 original_quote 逐字相同")
            continue
        if original_quote not in draft_text:
            errors.append(f"{label} 的 original_quote 无法在原稿逐字回查")
            continue
        original_count = len(occurrences(draft_text, original_quote))
        revised_count = len(occurrences(revised_text, original_quote))
        if revised_count != original_count:
            errors.append(
                f"{label} 的原句在修订正文中出现次数发生变化（原稿 {original_count} 次，修订 {revised_count} 次）"
            )
        if not isinstance(rationale, str) or not rationale.strip():
            errors.append(f"{label} 缺少非空 rationale")
        verified_records = check_evidence(record.get("evidence"), "preservation_id", preservation_id, label)
        preservation_records.append(
            {
                "preservation_id": preservation_id,
                "original_quote": original_quote,
                "revised_quote": revised_quote,
                "rationale": rationale if isinstance(rationale, str) else "",
                "evidence": verified_records,
            }
        )

    locked_texts = extract_locked_text(case)
    for locked in locked_texts:
        original_spans = occurrences(draft_text, locked)
        if not original_spans:
            errors.append(f"锁定文本在原稿中不存在，无法验证逐字保留：{locked}")
            continue
        for patch in ordered_patches:
            if any(patch["start"] < end and patch["end"] > start for start, end in original_spans):
                errors.append(f"候选 {patch['candidate_id']} 的修改区间触及锁定文本：{locked}")
        if len(occurrences(revised_text, locked)) < len(original_spans):
            errors.append(f"锁定文本在修订正文中缺失或出现次数减少：{locked}")

    if Counter(NUMBER_RE.findall(draft_text)) != Counter(NUMBER_RE.findall(revised_text)):
        errors.append("数值或百分比的多重集合发生变化；数据必须逐字保留，不得借候选处置或补充改动增删数据")

    for sentence in scan.get("sentences", []):
        if not isinstance(sentence, dict):
            continue
        protections = sentence.get("protections", [])
        if not any(hit.get("kind") in STRICT_PROTECTIONS for hit in protections if isinstance(hit, dict)):
            continue
        offsets = sentence.get("offsets", {})
        start, end = offsets.get("start"), offsets.get("end")
        if not isinstance(start, int) or not isinstance(end, int):
            continue
        touched = any(patch["start"] < end and patch["end"] > start for patch in ordered_patches)
        if touched and sentence.get("text") not in revised_text:
            errors.append(
                f"修改触及受保护科学句 {sentence.get('sentence_id')}，但未逐字保留原句；"
                "真实设计限制、阴性结果、比较对象或后续建议不得被改写掉"
            )

    status = revision.get("status", "success")
    if status not in {"success", "partial"}:
        errors.append("revision.status 只能为 success 或 partial")
        status = "partial"
    uncertainties_raw = revision.get("uncertainties", [])
    if not isinstance(uncertainties_raw, list) or any(not isinstance(item, str) or not item.strip() for item in uncertainties_raw):
        errors.append("revision.uncertainties 必须是非空字符串组成的数组（可为空数组）")
        uncertainties: list[str] = []
    else:
        uncertainties = list(uncertainties_raw)
    if uncertainties:
        status = "partial"
    if status == "partial" and not uncertainties:
        errors.append("status=partial 时 uncertainties 必须非空")
    if errors:
        status = "partial"
        uncertainties = unique(uncertainties + [f"验证失败：{error}" for error in errors])
        revised_text = draft_text
    return revised_text, evidence_output, report_decisions, preservation_records, errors, status, uncertainties


def sentence_diff(original: str, revised: str) -> str:
    if original == revised:
        return "无句级差异。"
    original_lines = [sentence["text"] + "\n" for sentence in all_sentences(original)]
    revised_lines = [sentence["text"] + "\n" for sentence in all_sentences(revised)]
    diff = list(
        difflib.unified_diff(
            original_lines,
            revised_lines,
            fromfile="original-sentences",
            tofile="revised-sentences",
            n=len(original_lines) + len(revised_lines),
        )
    )
    return "".join(diff) if diff else "句界发生变化，但逐句文本未形成 unified diff；请核对完整正文。"


def paragraph_integrity_markdown(original: str, revised: str) -> str:
    original_paragraphs = split_paragraphs(original)
    revised_paragraphs = split_paragraphs(revised)
    matcher = difflib.SequenceMatcher(
        a=[item["text"] for item in original_paragraphs],
        b=[item["text"] for item in revised_paragraphs],
        autojunk=False,
    )
    lines = [
        f"- 原稿段落数：{len(original_paragraphs)}；修订稿段落数：{len(revised_paragraphs)}。",
        "- 映射覆盖完整原稿与完整修订稿；发生变化的段落必须能对应到已审计补丁。",
    ]
    unchanged = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                original_item = original_paragraphs[i1 + offset]
                revised_item = revised_paragraphs[j1 + offset]
                lines.append(
                    f"- 原稿 {original_item['paragraph_id']} = 修订稿 {revised_item['paragraph_id']}："
                    f"逐字保留，sha256={sha256(original_item['text'])[:12]}。"
                )
                unchanged += 1
        else:
            original_ids = [item["paragraph_id"] for item in original_paragraphs[i1:i2]]
            revised_ids = [item["paragraph_id"] for item in revised_paragraphs[j1:j2]]
            lines.append(f"- {tag}：原稿 {', '.join(original_ids) or '无'} → 修订稿 {', '.join(revised_ids) or '无'}。")
    lines.insert(1, f"- 逐字保留段落：{unchanged}；其余对齐区块已逐项列出。")
    return "\n".join(lines)


def diagnostic_markdown(
    case_id: str,
    status: str,
    candidates: list[dict[str, Any]],
    decisions: list[dict[str, Any]],
    preservations: list[dict[str, Any]],
    original: str,
    revised: str,
    errors: list[str],
    uncertainties: list[str],
) -> str:
    decision_map = {record.get("candidate_id"): record for record in decisions}
    lines = [
        "# 防御性表达逐候选诊断报告",
        "",
        f"- case_id：{case_id}",
        f"- status：{status}",
        f"- 候选数：{len(candidates)}",
        "- 原则：扫描命中不等于删除建议；以下处置来自 revision.json，证据 quote 已作逐字回查。",
        "",
        "## 逐候选处置",
        "",
    ]
    if not candidates:
        lines.extend(["无诊断候选。", ""])
    for candidate in candidates:
        candidate_id = candidate.get("candidate_id", "未知")
        record = decision_map.get(candidate_id)
        lines.extend(
            [
                f"### {candidate_id} · {candidate.get('category', '未知类别')}",
                "",
                f"- 定位：段落 {', '.join(candidate.get('paragraph_ids', []))}；句 {', '.join(candidate.get('sentence_ids', []))}；offsets {candidate.get('offsets')}",
                f"- 风险：{candidate.get('risk', '未提供')}",
                f"- locked_overlap：{candidate.get('locked_overlap', False)}",
                f"- 所需材料核查：{'；'.join(candidate.get('required_material_checks', []))}",
                "- 原文：",
                markdown_verbatim(candidate.get("original", "")),
            ]
        )
        secondary = candidate.get("secondary_observations", [])
        if secondary:
            lines.append("- 同区间次级诊断：" + "、".join(item.get("category", "未知") for item in secondary))
        protected = candidate.get("protected_context", [])
        if protected:
            lines.append("- 受保护上下文：" + "、".join(unique(hit.get("kind", "") for hit in protected)))
        if record is None:
            lines.extend(["- 处置：缺失", ""])
            continue
        lines.extend(
            [
                f"- 处置：{record.get('decision')}",
                f"- 材料判断：{record.get('rationale')}",
                "- before：",
                markdown_verbatim(record.get("before", "")),
                "- after：",
                markdown_verbatim(record.get("after", "")),
                "- 已回查证据：",
            ]
        )
        if record.get("evidence"):
            for item in record["evidence"]:
                lines.append(f"  - source：{item['source']}；quote：{item['quote']}")
        else:
            lines.append("  - 无已验证证据")
        lines.append("")
    supplemental = [record for record in decisions if str(record.get("candidate_id", "")).startswith("A")]
    if supplemental:
        lines.extend(["## 未命中候选的补充改动", ""])
    for record in supplemental:
        lines.extend(
            [
                f"### {record['candidate_id']}",
                "",
                f"- 定位：occurrence={record.get('occurrence')}；offsets={record.get('offsets')}",
                f"- 处置：{record.get('decision')}",
                f"- 材料判断：{record.get('rationale')}",
                "- before：",
                markdown_verbatim(record.get("before", "")),
                "- after：",
                markdown_verbatim(record.get("after", "")),
                "- 已回查证据：",
            ]
        )
        for item in record.get("evidence", []):
            lines.append(f"  - source：{item['source']}；quote：{item['quote']}")
        lines.append("")
    lines.extend(["## 必要信息保留账本", ""])
    if not preservations:
        lines.extend(["本次未登记额外保留项；仍须结合候选保护和完整正文复核判断。", ""])
    for record in preservations:
        lines.extend(
            [
                f"### {record['preservation_id']}",
                "",
                f"- 理由：{record['rationale']}",
                "- 原文与修订稿逐字保留：",
                markdown_verbatim(record["original_quote"]),
                "- 已回查证据：",
            ]
        )
        for item in record.get("evidence", []):
            lines.append(f"  - source：{item['source']}；quote：{item['quote']}")
        lines.append("")
    lines.extend(["## 完整正文逐段映射", "", paragraph_integrity_markdown(original, revised), ""])
    lines.extend(["## 句级 diff", "", markdown_verbatim(sentence_diff(original, revised)), ""])
    lines.extend(["## 验证失败与不确定性", ""])
    if errors:
        lines.extend([f"- 验证失败：{error}" for error in errors])
    if uncertainties:
        lines.extend([f"- 不确定性：{item}" for item in uncertainties])
    if not errors and not uncertainties:
        lines.append("无。")
    lines.append("")
    return "\n".join(lines)


def write_final_outputs(
    output_dir: Path,
    case_id: str,
    result_text: str,
    evidence: list[dict[str, Any]],
    status: str,
    uncertainties: list[str],
    report: str,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    result = {
        "case_id": case_id,
        "result": {"text": result_text},
        "evidence": evidence,
        "status": status,
        "uncertainties": uncertainties,
    }
    write_json(output_dir / "result.json", result)
    (output_dir / "revised_discussion.md").write_text(result_text, encoding="utf-8")
    (output_dir / "diagnostic_report.md").write_text(report, encoding="utf-8")


def command_finalize(args: argparse.Namespace) -> int:
    output_dir = Path(args.output)
    case_id = ""
    draft_text = ""
    scan: dict[str, Any] = {}
    revision: dict[str, Any] = {}
    evidence: list[dict[str, Any]] = []
    decisions: list[dict[str, Any]] = []
    preservations: list[dict[str, Any]] = []
    errors: list[str] = []
    uncertainties: list[str] = []
    status = "partial"
    result_text = draft_text
    try:
        case_path = Path(args.case)
        draft_path = Path(args.draft)
        case_text = read_text(case_path)
        try:
            case = json.loads(case_text)
        except json.JSONDecodeError as exc:
            raise InputError(f"JSON 格式错误 {case_path}: {exc}") from exc
        if not isinstance(case, dict):
            raise InputError("case.json 顶层必须是对象")
        case_id = case_identifier(case)
        if not case_id:
            raise InputError("case.json 缺少非空 case_id")
        draft_text = read_text(draft_path)
        result_text = draft_text
        scan_value = read_json(Path(args.scan))
        revision_value = read_json(Path(args.revision))
        if not isinstance(scan_value, dict) or not isinstance(revision_value, dict):
            raise InputError("scan.json 与 revision.json 顶层必须是对象")
        scan = scan_value
        revision = revision_value
        patterns = load_patterns(Path(args.patterns))
        result_text, evidence, decisions, preservations, errors, status, uncertainties = validate_revision(
            case,
            case_path,
            draft_path,
            draft_text,
            scan,
            revision,
            patterns,
            case_text,
        )
    except (InputError, OSError) as exc:
        errors = [str(exc)]
        uncertainties = [f"验证失败：{exc}"]
        status = "partial"
        result_text = draft_text

    candidates = scan.get("candidates", []) if isinstance(scan.get("candidates", []), list) else []
    report = diagnostic_markdown(
        case_id,
        status,
        candidates,
        decisions,
        preservations,
        draft_text,
        result_text,
        errors,
        uncertainties,
    )
    try:
        write_final_outputs(
            output_dir,
            case_id,
            result_text,
            evidence,
            status,
            uncertainties,
            report,
        )
    except OSError as exc:
        print(f"finalize 无法写出结果：{exc}", file=sys.stderr)
        return 2
    if errors:
        print(f"finalize 验证失败（已输出 status=partial）：{len(errors)} 项", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 2
    print(f"finalize 完成：status={status}，输出 {output_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="防御性句法诊断与人工候选处置；扫描绝不自动改写，finalize 验证失败返回非零。",
        epilog=(
            "示例：python3 defense_diagnostics.py scan --case /input/case.json "
            "--draft /input/materials/discussion.md --out /app/work/scan.json；随后用 finalize "
            "--case ... --draft ... --scan ... --revision /app/work/revision.json --output /app/output"
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    scan_parser = subparsers.add_parser("scan", help="保留 offsets 的中英文分句并生成候选，不改写")
    scan_parser.add_argument("--case", required=True, help="完整 case.json")
    scan_parser.add_argument("--draft", required=True, help="识别出的完整原稿 UTF-8 文本")
    scan_parser.add_argument("--out", required=True, help="scan.json 输出路径")
    scan_parser.add_argument("--patterns", default=str(DEFAULT_PATTERNS), help="外部防御句法规则 JSON")
    scan_parser.set_defaults(func=command_scan)

    finalize_parser = subparsers.add_parser("finalize", help="逐项验证 revision，输出完整正文与诊断报告")
    finalize_parser.add_argument("--case", required=True, help="完整 case.json")
    finalize_parser.add_argument("--draft", required=True, help="完整原稿 UTF-8 文本")
    finalize_parser.add_argument("--scan", required=True, help="scan 生成的 scan.json")
    finalize_parser.add_argument("--revision", required=True, help="Agent 填写的逐候选 revision.json")
    finalize_parser.add_argument("--output", required=True, help="结果目录")
    finalize_parser.add_argument("--patterns", default=str(DEFAULT_PATTERNS), help="外部防御句法规则 JSON")
    finalize_parser.set_defaults(func=command_finalize)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
