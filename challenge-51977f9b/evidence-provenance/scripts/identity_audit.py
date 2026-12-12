#!/usr/bin/env python3
"""题录身份审计：DOI 规范化、冲突检测，禁止模糊题名自动合并。"""

import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlsplit

from common import ToolError, load_json, write_json

DOI_PATTERN = re.compile(r"^10\.\d{4,9}/\S+$", re.IGNORECASE)
COMPARE_FIELDS = ("title", "year", "journal", "authors", "publication_type")


def normalize_doi(value):
    if value is None or value == "":
        return None, None
    if not isinstance(value, str):
        return None, "DOI 必须是字符串或 null"
    text = unicodedata.normalize("NFKC", value).strip()
    text = re.sub(r"^doi\s*:\s*", "", text, flags=re.IGNORECASE)
    if re.match(r"^https?://", text, flags=re.IGNORECASE):
        parsed = urlsplit(text)
        host = parsed.netloc.lower()
        if host not in {"doi.org", "dx.doi.org", "www.doi.org"}:
            return None, f"无法识别的 DOI URL 主机: {host}"
        text = unquote(parsed.path).lstrip("/")
    text = unquote(text).strip().rstrip(".,;")
    text = re.sub(r"^doi\s*:\s*", "", text, flags=re.IGNORECASE)
    text = text.lower()
    if not DOI_PATTERN.match(text):
        return None, f"DOI 格式无效: {value!r}"
    if any(ch.isspace() for ch in text):
        return None, f"DOI 含空白字符: {value!r}"
    return text, None


def normalize_title(value):
    if not isinstance(value, str) or not value.strip():
        return ""
    text = unicodedata.normalize("NFKC", value).casefold()
    # 仅统一空白、大小写与标点；不计算相似度，也不据此合并不同 DOI。
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text).split())


def comparable(field, value):
    if value is None or value == "" or value == []:
        return None
    if field == "title":
        return normalize_title(value)
    if field in {"journal", "publication_type"}:
        return " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split())
    if field == "year":
        return str(value).strip()
    if field == "authors":
        if isinstance(value, list):
            return [normalize_title(str(item)) for item in value]
        return normalize_title(str(value))
    return value


def audit_records(payload):
    records = payload.get("records") if isinstance(payload, dict) else payload
    if not isinstance(records, list) or not records:
        raise ToolError("题录输入必须是非空数组，或含非空 records 数组的对象")

    checks = []
    audited = []
    errors = []
    seen_ids = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ToolError(f"records[{index}] 必须是对象")
        record_id = record.get("record_id", f"R{index + 1}")
        if not isinstance(record_id, str) or not record_id.strip():
            raise ToolError(f"records[{index}].record_id 必须是非空字符串")
        record_id = record_id.strip()
        if record_id in seen_ids:
            raise ToolError(f"record_id 重复: {record_id}")
        seen_ids.add(record_id)
        title_key = normalize_title(record.get("title"))
        if not title_key:
            errors.append({"record_id": record_id, "error": "title 缺失或为空"})
        doi, doi_error = normalize_doi(record.get("doi"))
        if doi_error:
            errors.append({"record_id": record_id, "error": doi_error})
        audited.append({
            "record_id": record_id,
            "source_database": record.get("source_database"),
            "original_doi": record.get("doi"),
            "normalized_doi": doi,
            "title": record.get("title"),
            "normalized_title": title_key,
            "identity_status": "incomplete" if not doi else "clear",
            "canonical_work_id": f"doi:{doi}" if doi else None,
            "provided_metadata": {key: record.get(key) for key in COMPARE_FIELDS if key in record},
        })

    conflicts = []
    by_doi = defaultdict(list)
    by_title = defaultdict(list)
    for record in audited:
        if record["normalized_doi"]:
            by_doi[record["normalized_doi"]].append(record)
        if record["normalized_title"]:
            by_title[record["normalized_title"]].append(record)

    for doi, group in sorted(by_doi.items()):
        if len(group) < 2:
            continue
        ids = [item["record_id"] for item in group]
        differences = {}
        for field in COMPARE_FIELDS:
            observed = defaultdict(list)
            for item in group:
                value = comparable(field, item["provided_metadata"].get(field))
                if value is not None:
                    observed[json.dumps(value, ensure_ascii=False, sort_keys=True)].append(item["record_id"])
            if len(observed) > 1:
                differences[field] = [
                    {"value": json.loads(value), "record_ids": record_ids}
                    for value, record_ids in observed.items()
                ]
        if differences:
            conflicts.append({
                "conflict_id": f"DOI-{len(conflicts) + 1}",
                "type": "same_doi_metadata_conflict",
                "normalized_doi": doi,
                "record_ids": ids,
                "differences": differences,
                "resolution": "manual_review_required; 不得自动选择或拼接元数据",
            })
        else:
            checks.append({
                "id": f"same-doi-{len(checks) + 1}", "ok": True,
                "message": "同 DOI 题录的已提供比较字段一致；仅为身份聚类，不替代原文核验",
                "record_ids": ids, "normalized_doi": doi,
            })

    for title, group in sorted(by_title.items()):
        if len(group) < 2:
            continue
        distinct_dois = sorted({item["normalized_doi"] for item in group if item["normalized_doi"]})
        has_missing = any(not item["normalized_doi"] for item in group)
        if len(distinct_dois) > 1 or (has_missing and distinct_dois) or (has_missing and len(group) > 1):
            conflicts.append({
                "conflict_id": f"TITLE-{len(conflicts) + 1}",
                "type": "same_title_different_or_missing_doi",
                "normalized_title": title,
                "record_ids": [item["record_id"] for item in group],
                "distinct_dois": distinct_dois,
                "has_missing_doi": has_missing,
                "resolution": "candidate_conflict_only; 不得仅凭题名自动合并，须查出版社或原文",
            })

    conflicted_ids = {rid for conflict in conflicts for rid in conflict["record_ids"]}
    errored_ids = {item["record_id"] for item in errors}
    for record in audited:
        if record["record_id"] in errored_ids:
            record["identity_status"] = "invalid"
        elif record["record_id"] in conflicted_ids:
            record["identity_status"] = "metadata_conflict"

    ok = not errors and not conflicts
    return {
        "schema_version": "1.0",
        "tool": "identity_audit.py",
        "ok": ok,
        "merge_policy": {
            "fuzzy_title_auto_merge": False,
            "same_title_auto_merge": False,
            "same_doi_action": "仅比较已提供字段；冲突时保留全部候选并人工核验",
            "missing_metadata": "未知，不视为一致，也不擅自补全",
        },
        "summary": {
            "input_records": len(records),
            "same_doi_groups": sum(1 for group in by_doi.values() if len(group) > 1),
            "conflicts": len(conflicts),
            "errors": len(errors),
            "incomplete_identity_records": sum(1 for item in audited if item["identity_status"] == "incomplete"),
        },
        "records": audited,
        "conflicts": conflicts,
        "errors": errors,
        "checks": checks,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", required=True, help="题录 JSON：数组或 {records: [...]}")
    parser.add_argument("--output", required=True, help="审计报告 JSON 输出路径")
    args = parser.parse_args(argv)
    try:
        report = audit_records(load_json(args.records, "题录"))
        write_json(args.output, report)
        print(json.dumps({"ok": report["ok"], "output": str(Path(args.output)), "summary": report["summary"]}, ensure_ascii=False))
        return 0 if report["ok"] else 2
    except ToolError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
