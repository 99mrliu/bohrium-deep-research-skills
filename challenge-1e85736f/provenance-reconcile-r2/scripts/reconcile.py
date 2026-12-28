#!/usr/bin/env python3
"""Deterministic, source-bound incremental literature reconciliation.

Only Python's standard library is used. Input records may be normalized JSON,
Crossref-like responses, or EuropePMC-like responses. No network or push is done.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

DOI_RE = re.compile(r"10\.\d{4,9}/\S+", re.I)
ARXIV_RE = re.compile(r"(?:arxiv:)?(\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(v\d+)?", re.I)


def load_json(path: Path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def dump_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first(mapping, *keys, default=None):
    for key in keys:
        value = mapping.get(key)
        if value not in (None, "", []):
            return value
    return default


def nested_date(value):
    if isinstance(value, dict):
        if value.get("date-parts"):
            parts = value["date-parts"][0]
            return "-".join([str(parts[0])] + [str(part).zfill(2) for part in parts[1:]])
        value = first(value, "date-time", "dateTime", "date", "value")
        if isinstance(value, dict) and value.get("date-parts"):
            parts = value["date-parts"][0]
            return "-".join([str(parts[0])] + [str(part).zfill(2) for part in parts[1:]])
    if isinstance(value, list) and value and isinstance(value[0], list):
        parts = value[0]
        return "-".join([str(parts[0])] + [str(part).zfill(2) for part in parts[1:]])
    return value


def parse_time(value, field, uncertainty):
    raw = nested_date(value)
    if raw in (None, ""):
        return None
    text = str(raw).strip()
    try:
        if re.fullmatch(r"\d{4}", text):
            parsed = datetime(int(text), 1, 1, tzinfo=timezone.utc)
        elif re.fullmatch(r"\d{4}-\d{1,2}", text):
            year, month = map(int, text.split("-"))
            parsed = datetime(year, month, 1, tzinfo=timezone.utc)
        elif re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", text):
            parsed = datetime.fromisoformat(text).replace(tzinfo=timezone.utc)
        else:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                uncertainty.append(f"Naive timestamp rejected for {field}: {text}; supply an explicit timezone.")
                return None
            parsed = parsed.astimezone(timezone.utc)
        return parsed.isoformat().replace("+00:00", "Z")
    except (ValueError, TypeError):
        uncertainty.append(f"Unparseable timestamp for {field}: {text}")
        return None


def normalize_doi(value):
    if not value:
        return None
    text = str(value).strip().lower()
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text)
    text = re.sub(r"^doi:\s*", "", text)
    match = DOI_RE.search(text)
    return match.group(0).rstrip(".,;)])") if match else None


def normalize_arxiv(value):
    if not value:
        return None, None
    match = ARXIV_RE.search(str(value).strip())
    if not match:
        return None, None
    base = match.group(1).lower()
    version = match.group(2)
    return base, version


def normalize_title(value):
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return "".join(char for char in text if char.isalnum())


def title_text(value):
    if isinstance(value, list):
        return str(value[0]) if value else ""
    return str(value or "")


def journal_text(value):
    if isinstance(value, list):
        return str(value[0]) if value else None
    return str(value) if value not in (None, "") else None


def extract_record_entries(payload, prefix=""):
    """Extract records with RFC 6901 pointers into the original response."""
    if isinstance(payload, list):
        return [(item, f"{prefix}/{index}") for index, item in enumerate(payload) if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    if isinstance(payload.get("message"), dict):
        return extract_record_entries(payload["message"], prefix + "/message")
    for key in ("items", "records", "results", "documents", "candidates", "new_items"):
        if isinstance(payload.get(key), list):
            return [(item, f"{prefix}/{key}/{index}") for index, item in enumerate(payload[key]) if isinstance(item, dict)]
    if isinstance(payload.get("resultList"), dict) and isinstance(payload["resultList"].get("result"), list):
        return [(item, f"{prefix}/resultList/result/{index}") for index, item in enumerate(payload["resultList"]["result"]) if isinstance(item, dict)]
    if isinstance(payload.get("data"), (list, dict)) and not payload.get("title"):
        return extract_record_entries(payload["data"], prefix + "/data")
    return [(payload, prefix or "/")] if first(payload, "title", "DOI", "doi", "arxiv_id") else []


def extract_records(payload):
    return [item for item, _pointer in extract_record_entries(payload)]


def authors_of(raw):
    authors = raw.get("author") or raw.get("authors") or []
    names = []
    if isinstance(authors, list):
        for author in authors:
            if isinstance(author, dict):
                name = " ".join(str(author.get(key, "")).strip() for key in ("given", "family")).strip()
                name = name or str(first(author, "name", "literal", default=""))
            else:
                name = str(author)
            if name.strip():
                names.append(name.strip())
    if not names and raw.get("authorString"):
        names = [part.strip() for part in str(raw["authorString"]).split(",") if part.strip()]
    return names


def normalize_record(raw, source_name, pointer, previous, uncertainty):
    journal = raw.get("journalInfo") if isinstance(raw.get("journalInfo"), dict) else {}
    doi = normalize_doi(first(raw, "doi", "DOI", "published_doi"))
    arxiv_value = first(raw, "arxiv_id", "arxiv", "archive_id")
    arxiv_base, arxiv_version = normalize_arxiv(arxiv_value)
    if not arxiv_base and doi and "arxiv" in doi.lower():
        arxiv_base, arxiv_version = normalize_arxiv(doi)
    title = title_text(raw.get("title"))
    authors = authors_of(raw)
    indexed_raw = first(raw, "indexed_at", "source_indexed_at", "firstIndexDate", "imported_at", "indexed", "created")
    published_raw = first(raw, "published_at", "publication_date", "firstPublicationDate", "published", "published_online", "issued")
    if not published_raw:
        published_raw = first(journal, "printPublicationDate", "electronicPublicationDate")
    indexed_at = parse_time(indexed_raw, "indexed_at", uncertainty)
    published_at = parse_time(published_raw, "published_at", uncertainty)
    version = first(raw, "version", "version_number", default=arxiv_version)
    if version is not None:
        version = str(version)
    source_id = first(raw, "id", "uid", "pmid", "pmcid", "source_id")
    ids = {"doi": doi, "arxiv": arxiv_base, "source_id": str(source_id) if source_id else None}
    relations = first(raw, "relation", "relations", "update-to", "update_to", default={})
    status_text = " ".join(str(first(raw, key, default="")) for key in ("status", "update_type", "pubType", "type")).lower()
    flagged = any(raw.get(key) is True for key in ("retracted", "retraction", "correction", "withdrawn"))
    is_notice = flagged or any(term in status_text for term in ("retract", "withdraw", "correct", "errat", "corrigend"))
    if any(raw.get(key) is True for key in ("retracted", "retraction", "withdrawn")) or any(term in status_text for term in ("retract", "withdraw")):
        notice_subtype = "retraction"
    elif raw.get("correction") is True or any(term in status_text for term in ("correct", "errat", "corrigend")):
        notice_subtype = "correction"
    else:
        notice_subtype = None
    record_type = str(first(raw, "type", "pubType", "record_type", default="")).lower()
    is_preprint = bool(raw.get("is_preprint")) or "preprint" in record_type or bool(arxiv_base and not raw.get("published_doi") and not any(term in record_type for term in ("journal", "article", "paper")))
    return {
        "title": title,
        "title_key": normalize_title(title),
        "authors": authors,
        "first_author_key": normalize_title(authors[0]) if authors else "",
        "ids": ids,
        "doi": doi,
        "arxiv": arxiv_base,
        "version": version,
        "indexed_at": indexed_at,
        "published_at": published_at,
        "journal": journal_text(first(raw, "journal", "container-title", default=journal.get("journal", {}).get("title") if isinstance(journal.get("journal"), dict) else None)),
        "url": first(raw, "url", "URL", "resource_url"),
        "source": source_name,
        "source_locator": pointer,
        "previous": previous,
        "is_notice": is_notice,
        "notice_subtype": notice_subtype,
        "is_preprint": is_preprint,
        "relations": relations,
    }


def version_relation_dois(value, context=""):
    """Return DOI aliases only for preprint/published-version relations.

    Ordinary correction/update-to relations are evidence, not identity equivalence.
    """
    found = set()
    if isinstance(value, dict):
        relation_kind = str(value.get("type", value.get("relation_type", ""))).lower()
        if any(term in relation_kind for term in ("preprint", "published-version", "published_version", "has-published", "is-version-of")):
            for key, item in value.items():
                if key.lower() in {"doi", "id", "target", "url"}:
                    doi = normalize_doi(item)
                    if doi:
                        found.add(doi)
        for key, item in value.items():
            branch = f"{context}:{key}".lower()
            if key.lower() in {"doi", "id", "target", "url"} and any(term in branch for term in ("preprint", "published-version", "published_version", "has-published", "is-version-of")):
                doi = normalize_doi(item)
                if doi:
                    found.add(doi)
            else:
                found.update(version_relation_dois(item, branch))
    elif isinstance(value, list):
        for item in value:
            found.update(version_relation_dois(item, context))
    return found


def identity_keys(record):
    keys = []
    if record["doi"]:
        keys.append("doi:" + record["doi"])
    for related_doi in version_relation_dois(record.get("relations", {})):
        keys.append("doi:" + related_doi)
    if record["arxiv"]:
        keys.append("arxiv:" + record["arxiv"])
    if record["ids"]["source_id"]:
        keys.append("source:" + record["source"] + ":" + record["ids"]["source_id"])
    if record["title_key"] and record["first_author_key"]:
        keys.append("title-author:" + record["title_key"] + ":" + record["first_author_key"])
    return keys


class UnionFind:
    def __init__(self, size):
        self.parent = list(range(size))

    def find(self, item):
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, left, right):
        left, right = self.find(left), self.find(right)
        if left != right:
            self.parent[right] = left


def contract_fields(contract):
    fields = []
    if isinstance(contract, list):
        fields = [item if isinstance(item, str) else item.get("name") for item in contract if isinstance(item, (str, dict))]
    elif isinstance(contract, dict):
        if isinstance(contract.get("required"), list):
            fields.extend(item for item in contract["required"] if isinstance(item, str))
        if isinstance(contract.get("properties"), dict):
            fields.extend(contract["properties"])
        if isinstance(contract.get("fields"), list):
            fields.extend(item if isinstance(item, str) else item.get("name") for item in contract["fields"] if isinstance(item, (str, dict)))
        if not fields:
            fields.extend(key for key in contract if not key.startswith("$"))
    return list(dict.fromkeys(field for field in fields if field))


def apply_contract(result, contract, uncertainty):
    aliases = {
        "query": "subscription", "search": "search_log", "search_records": "search_log",
        "results": "events", "literature": "events", "new_items": "new_publications",
        "updates": "version_updates", "alerts": "notifications", "reminders": "notifications",
        "evidence": "replay", "provenance": "replay", "limitations": "uncertainty",
        "changes": "change_records", "metrics": "counts", "output_files": "artifacts",
    }
    for field in contract_fields(contract):
        if field in result:
            continue
        lowered = field.lower()
        target = aliases.get(lowered)
        if target is None:
            for key, value in aliases.items():
                if key in lowered:
                    target = value
                    break
        if target in result:
            result[field] = result[target]
        elif "case" in lowered and "id" in lowered:
            result[field] = result["case_id"]
        elif "window" in lowered or "interval" in lowered:
            result[field] = result["window"]
        elif "source" in lowered:
            result[field] = result["sources"]
        elif "status" in lowered:
            result[field] = result["status"]
        elif lowered.endswith("s"):
            result[field] = []
            uncertainty.append(f"Contract field '{field}' has no source-bound value; returned an empty list.")
        else:
            result[field] = None
            uncertainty.append(f"Contract field '{field}' has no source-bound value; returned null.")


def version_rank(value):
    match = re.search(r"(\d+)", str(value or ""))
    return (int(match.group(1)) if match else -1, str(value or ""))


def run(args):
    case_path = Path(args.case).resolve()
    output = Path(args.output).resolve()
    work = Path(args.work).resolve() if args.work else output
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    case = load_json(case_path)
    def display_path(path):
        if args.relative_paths:
            try:
                return str(path.relative_to(case_path.parent))
            except ValueError:
                return str(path)
        return str(path)
    case_id = str(first(case, "case_id", "id", default=case_path.parent.name))
    uncertainty = []
    change_records = []
    subscription = first(case, "subscription", "query", "search_scope", default={})
    window_spec = first(case, "window", "time_window", default={})
    start = parse_time(first(window_spec, "start", "from", "window_start"), "window.start", uncertainty)
    end = parse_time(first(window_spec, "end", "to", "window_end"), "window.end", uncertainty)
    if not start or not end or start >= end:
        raise ValueError("A valid timezone-aware, half-open window with start < end is required.")
    window = {"start": start, "end": end, "timezone": "UTC", "semantics": "[start, end) by source indexing/import time, not publication time"}
    scaffold = {"case_id": case_id, "status": "partial", "window": window, "events": [], "sources": [], "uncertainty": ["Run has not completed."], "change_records": []}
    apply_contract(scaffold, case.get("output_contract", {}), scaffold["uncertainty"])
    dump_json(output / "result.json", scaffold)

    base = case_path.parent
    previous_value = args.previous or first(case, "previous_snapshot", "baseline_snapshot", "prior_snapshot")
    current_value = args.current or first(case, "current_sources", "source_files", "current_snapshot")
    if isinstance(previous_value, dict):
        previous_value = first(previous_value, "path", "file")
    previous_paths = [Path(previous_value)] if previous_value else []
    if isinstance(current_value, (str, Path)):
        current_paths = [current_value]
    elif isinstance(current_value, list):
        current_paths = [first(item, "path", "file") if isinstance(item, dict) else item for item in current_value]
    else:
        current_paths = []
    previous_paths = [(base / path).resolve() if not Path(path).is_absolute() else Path(path).resolve() for path in previous_paths if path]
    current_paths = [(base / path).resolve() if not Path(path).is_absolute() else Path(path).resolve() for path in current_paths if path]
    if not current_paths:
        raise ValueError("No current source response was declared; refusing to invent an empty successful search.")

    records = []
    source_records = []
    source_failures = []
    for role, paths in (("previous", previous_paths), ("current", current_paths)):
        for path in paths:
            source_name = f"{role}:{path.name}"
            try:
                payload = load_json(path)
                record_entries = extract_record_entries(payload)
                for raw, pointer in record_entries:
                    records.append(normalize_record(raw, source_name, f"{display_path(path)}#{pointer}", role == "previous", uncertainty))
                source_records.append({"role": role, "path": display_path(path), "sha256": sha256(path), "record_count": len(record_entries), "status": "read"})
            except (OSError, json.JSONDecodeError) as exc:
                source_failures.append(f"{source_name}: {exc}")
                source_records.append({"role": role, "path": display_path(path), "status": "failed", "error": str(exc)})
    uncertainty.extend(source_failures)
    if not previous_paths:
        uncertainty.append("No previous snapshot was supplied; first-seen records are not asserted to be globally new.")
    baseline_available = bool(previous_paths) and not any(item["role"] == "previous" and item["status"] == "failed" for item in source_records)

    union = UnionFind(len(records))
    key_owner = {}
    weak_keys = []
    for index, record in enumerate(records):
        for key in identity_keys(record):
            if key.startswith("title-author:"):
                weak_keys.append((index, key))
                continue
            if key in key_owner:
                union.union(index, key_owner[key])
            else:
                key_owner[key] = index
    root_dois = {}
    for index, record in enumerate(records):
        root_dois.setdefault(union.find(index), set())
        if record["doi"]:
            root_dois[union.find(index)].add(record["doi"])
    weak_owner = {}
    for index, key in weak_keys:
        if key not in weak_owner:
            weak_owner[key] = index
            continue
        left, right = union.find(index), union.find(weak_owner[key])
        if left == right:
            continue
        left_dois, right_dois = root_dois.get(left, set()), root_dois.get(right, set())
        if left_dois and right_dois and left_dois.isdisjoint(right_dois):
            continue
        union.union(left, right)
        root_dois[left] = left_dois | right_dois
    groups = defaultdict(list)
    for index in range(len(records)):
        groups[union.find(index)].append(index)

    events, excluded, notifications, merges = [], [], [], []
    for members in groups.values():
        current = [records[index] for index in members if not records[index]["previous"]]
        previous = [records[index] for index in members if records[index]["previous"]]
        if not current:
            continue
        inside = [record for record in current if record["indexed_at"] and start <= record["indexed_at"] < end]
        missing_time = [record for record in current if not record["indexed_at"]]
        outside = [record for record in current if record["indexed_at"] and not (start <= record["indexed_at"] < end)]
        cluster_id_source = next((record["doi"] for record in current if record["doi"]), None) or next((record["arxiv"] for record in current if record["arxiv"]), None) or hashlib.sha256((current[0]["title_key"] or current[0]["source_locator"]).encode()).hexdigest()[:16]
        cluster_id = "work:" + cluster_id_source
        evidence = [{"source": record["source"], "locator": record["source_locator"], "ids": record["ids"], "indexed_at": record["indexed_at"], "published_at": record["published_at"], "version": record["version"]} for record in current + previous]
        if outside:
            excluded.extend({"cluster_id": cluster_id, "reason": "outside_window", "indexed_at": record["indexed_at"], "source_locator": record["source_locator"]} for record in outside)
        if missing_time and not inside:
            events.append({"cluster_id": cluster_id, "event_type": "needs_review", "title": current[0]["title"], "doi": current[0]["doi"], "arxiv": current[0]["arxiv"], "identity_keys": sorted({key for record in current + previous for key in identity_keys(record)}), "reason": "missing_or_naive_indexing_time", "evidence": evidence, "notification": False})
            uncertainty.append(f"{cluster_id}: indexing time is missing or invalid; increment status is undetermined.")
            continue
        if not inside:
            continue
        if missing_time:
            uncertainty.append(f"{cluster_id}: some same-work source records lack valid indexing time; the event uses only records with valid in-window evidence.")
        representative = sorted(inside, key=lambda record: (version_rank(record["version"]), record["indexed_at"], record["doi"] or ""))[-1]
        previous_versions = sorted({record["version"] for record in previous if record["version"]})
        current_versions = sorted({record["version"] for record in inside if record["version"]})
        if any(record["is_notice"] for record in inside):
            event_type = "retraction_or_correction"
        elif previous and any(record["is_preprint"] for record in previous) and any(not record["is_preprint"] for record in inside):
            event_type = "preprint_to_published"
        elif previous and current_versions and previous_versions and current_versions != previous_versions:
            event_type = "version_update"
        elif previous:
            event_type = "duplicate_noise"
        elif baseline_available:
            event_type = "new_publication"
        else:
            event_type = "first_seen_without_baseline"
        if event_type == "preprint_to_published":
            representative = sorted((record for record in inside if not record["is_preprint"]), key=lambda record: (version_rank(record["version"]), record["indexed_at"], record["doi"] or ""))[-1]
        late = bool(representative["published_at"] and representative["published_at"] < start)
        conflicts = {}
        for field in ("title", "published_at", "journal"):
            if field == "title":
                distinct = {}
                for record in inside:
                    if record[field]:
                        distinct.setdefault(normalize_title(record[field]), record[field])
                values = list(distinct.values())
            else:
                values = sorted({json.dumps(record[field], ensure_ascii=False, sort_keys=True) for record in inside if record[field]})
                values = [json.loads(value) for value in values]
            if len(values) > 1:
                conflicts[field] = values
                uncertainty.append(f"{cluster_id}: conflicting current-source metadata for {field}; values retained, not silently selected.")
        notice_subtype = next((record["notice_subtype"] for record in inside if record["is_notice"]), None)
        event = {
            "cluster_id": cluster_id,
            "event_type": event_type,
            "title": representative["title"],
            "doi": representative["doi"],
            "arxiv": representative["arxiv"],
            "authors": representative["authors"],
            "journal": representative["journal"],
            "version": representative["version"],
            "indexed_at": representative["indexed_at"],
            "published_at": representative["published_at"],
            "late_indexing_of_older_publication": late,
            "baseline_matched": bool(previous),
            "identity_keys": sorted({key for record in current + previous for key in identity_keys(record)}),
            "source_count_current": len(current),
            "previous_versions": previous_versions,
            "current_versions": current_versions,
            "metadata_conflicts": conflicts,
            "evidence": evidence,
            "notification": event_type in {"new_publication", "preprint_to_published", "version_update", "retraction_or_correction"},
            "notice_subtype": notice_subtype,
            "priority": "critical" if event_type == "retraction_or_correction" and notice_subtype == "retraction" else "high" if event_type == "retraction_or_correction" else "normal",
        }
        events.append(event)
        if len(current) > 1 or previous:
            merges.append({"cluster_id": cluster_id, "current_records": len(current), "previous_records": len(previous), "identity_keys": event["identity_keys"], "decision": event_type})
        if event["notification"]:
            canonical = json.dumps({"case_id": case_id, "cluster_id": cluster_id, "event_type": event_type, "version": representative["version"], "window": window}, sort_keys=True)
            notifications.append({"notification_id": "n:" + hashlib.sha256(canonical.encode()).hexdigest()[:24], "cluster_id": cluster_id, "event_type": event_type, "state": "prepared_not_sent", "deduplication_basis": canonical})

    order = {"retraction_or_correction": 0, "preprint_to_published": 1, "new_publication": 2, "version_update": 3, "first_seen_without_baseline": 4, "duplicate_noise": 5, "needs_review": 6}
    events.sort(key=lambda event: (order.get(event["event_type"], 99), event.get("indexed_at") or "", event["cluster_id"]))
    counts = defaultdict(int)
    for event in events:
        counts[event["event_type"]] += 1
    counts.update({"source_records_current": sum(not record["previous"] for record in records), "outside_window": len(excluded), "notifications_prepared": len(notifications), "sources_failed": len(source_failures), "current_records_collapsed": sum(max(0, item["current_records"] - 1) for item in merges)})
    if any(event["event_type"] in {"needs_review", "first_seen_without_baseline"} for event in events):
        uncertainty.append("At least one record lacks a defensible baseline increment classification.")
    if case.get("requires_external_delivery"):
        uncertainty.append("External delivery was requested but this offline reconciler only prepared notifications; nothing was sent.")
    status = "partial" if uncertainty else "complete"
    artifacts = ["result.json", "audit.json", "digest.md", "normalized_current.json"]
    result = {
        "case_id": case_id,
        "subscription": subscription,
        "window": window,
        "search_log": list(case.get("search_log", [])) + [{"operation": "read_declared_source_responses", "network_search_performed": bool(case.get("network_search_performed", False)), "source_files": source_records}],
        "events": events,
        "new_publications": [event for event in events if event["event_type"] == "new_publication"],
        "version_updates": [event for event in events if event["event_type"] in {"version_update", "preprint_to_published", "retraction_or_correction"}],
        "excluded": excluded,
        "notifications": notifications,
        "delivery": {"mode": "local_files_only", "sent": False, "idempotency": "notification_id hashes case/window/work/event/version"},
        "counts": dict(sorted(counts.items())),
        "status": status,
        "sources": source_records,
        "uncertainty": list(dict.fromkeys(uncertainty)),
        "change_records": {"cluster_decisions": merges, "normalization": ["DOI lowercase without resolver prefix", "arXiv base identifier separated from version", "NFKC/casefold/alphanumeric title + first author"]},
        "replay": {"command": "python3 scripts/reconcile.py --case /input/case.json --output /app/output --work /app/work", "window": window, "input_case": {"path": display_path(case_path), "sha256": sha256(case_path)}, "source_files": source_records, "algorithm_version": "provenance-reconciler-2.0"},
        "artifacts": artifacts,
    }
    apply_contract(result, case.get("output_contract", {}), result["uncertainty"])
    result["status"] = "partial" if result["uncertainty"] else result["status"]
    dump_json(output / "result.json", result)
    dump_json(work / "run_state.json", {"case_id": case_id, "window": window, "counts": result["counts"], "status": result["status"]})
    normalized = [{key: value for key, value in record.items() if key not in {"previous", "relations"}} for record in records if not record["previous"]]
    dump_json(output / "normalized_current.json", normalized)
    dump_json(output / "audit.json", {"case_id": case_id, "window": window, "records": events})
    lines = [f"# 合成或实际输入的增量追踪结果：{case_id}", "", f"窗口：`{start}` ≤ 入库时间 < `{end}`（UTC）。", "", f"状态：**{result['status']}**。本地生成提醒 {len(notifications)} 条；未执行外部投递。", ""]
    if not events:
        lines.append("声明来源成功读取且窗口内没有可判定事件；这不等于全球无新文献。")
    for event in events:
        lines.extend([f"## {event['event_type']}：{event.get('title') or event['cluster_id']}", "", f"- 入库时间：{event.get('indexed_at') or '缺失'}；发表时间：{event.get('published_at') or '缺失'}；版本：{event.get('version') or '未提供'}。", f"- 身份键：`{', '.join(event.get('identity_keys', []))}`。", f"- 证据定位：" + "; ".join(item["locator"] for item in event.get("evidence", [])), ""])
    if result["uncertainty"]:
        lines.extend(["## 不确定性与未完成项", ""] + [f"- {item}" for item in result["uncertainty"]])
    (output / "digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--previous", help="Override the previous normalized snapshot JSON path")
    parser.add_argument("--current", action="append", help="Override current source JSON; repeatable")
    parser.add_argument("--output", required=True)
    parser.add_argument("--work")
    parser.add_argument("--relative-paths", action="store_true", help="Render evidence paths relative to the case directory for portable examples")
    args = parser.parse_args()
    try:
        result = run(args)
    except Exception as exc:
        print(f"reconcile failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "counts": result["counts"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
