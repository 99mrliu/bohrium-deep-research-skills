#!/usr/bin/env python3
"""Query-aware offline multi-source identity ledger; standard library only.

This program does not search the network.  It consumes authorized snapshots,
keeps field-level evidence, performs conservative identity clustering and emits
an honest output-contract result.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import html.parser
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
from collections import defaultdict

VERSION = "2.0.0"
IDS = ("doi", "pmid", "pmcid")


def canon(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(value):
    return hashlib.sha256(canon(value).encode()).hexdigest()


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def text(value):
    if value is None or isinstance(value, (dict, list, bool)):
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def norm(value):
    value = unicodedata.normalize("NFKC", text(value)).casefold()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", value)).strip()


def doi(value):
    value = re.sub(r"^(?:doi\s*:?\s*|https?://(?:dx\.)?doi\.org/)", "", text(value), flags=re.I)
    value = value.strip(" <>[]{}()\"'").rstrip(".,;").lower()
    return value if re.fullmatch(r"10\.\d{4,9}/\S+", value) else None


def pmid(value):
    value = re.sub(r"^pmid\s*:?\s*", "", text(value), flags=re.I).strip()
    return value if value.isdigit() else None


def pmcid(value):
    value = text(value).upper()
    return value if re.fullmatch(r"PMC\d+", value) else None


def authors(value):
    if isinstance(value, dict):
        value = value.get("author", [value])
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if isinstance(item, dict):
            given = text(item.get("given") or item.get("firstName"))
            family = text(item.get("family") or item.get("lastName"))
            name = " ".join(x for x in (given, family) if x) or text(item.get("name") or item.get("fullName"))
            result.append({"name": norm(name), "family": norm(family), "given": norm(given)})
        elif text(item):
            result.append({"name": norm(item), "family": "", "given": ""})
    return result


def year(value):
    value = value if isinstance(value, (str, int)) else ""
    found = re.search(r"(?:19|20)\d{2}", text(value))
    return int(found.group()) if found else None


def year_from_parts(value):
    if isinstance(value, dict):
        parts = value.get("date-parts")
        if isinstance(parts, list) and parts and isinstance(parts[0], list):
            return year(parts[0][0])
        return year(value.get("year"))
    return year(value)


class Meta(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = defaultdict(list)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = attrs.get("name") or attrs.get("property")
            if key and attrs.get("content") is not None:
                self.values[key.lower()].append(attrs["content"])


def rows_for(data, source):
    """Yield (raw record, pointer) using only recognizable response shapes."""
    if isinstance(data, list):
        for i, row in enumerate(data):
            yield from rows_for(row, source)
    elif isinstance(data, dict):
        if isinstance(data.get("message"), dict) and isinstance(data["message"].get("items"), list):
            for i, row in enumerate(data["message"]["items"]):
                yield row, f"/message/items/{i}"
        elif isinstance(data.get("resultList"), dict) and isinstance(data["resultList"].get("result"), list):
            for i, row in enumerate(data["resultList"]["result"]):
                yield row, f"/resultList/result/{i}"
        elif any(k in row_keys(data) for k in ("records", "articles", "items")):
            key = next(k for k in ("records", "articles", "items") if isinstance(data.get(k), list))
            for i, row in enumerate(data[key]):
                yield row, f"/{key}/{i}"
        elif any(k in data for k in ("title", "DOI", "doi", "id", "pmid")):
            yield data, ""


def row_keys(data):
    return set(data)


def record_fields(row, source):
    title_value = row.get("title")
    if isinstance(title_value, dict):
        title_value = title_value.get("title")
    title = text(title_value or row.get("citation_title"))
    if isinstance(row.get("title"), list):
        title = text(row["title"][0]) if row["title"] else ""
    journal = text(row.get("container-title") or row.get("journalTitle") or row.get("journal") or row.get("citation_journal_title"))
    if isinstance(journal, list):
        journal = text(journal[0]) if journal else ""
    abstract = text(row.get("abstract") or row.get("abstractText"))
    abstract = re.sub(r"<[^>]+>", " ", abstract)
    return {
        "title": title,
        "title_norm": norm(title),
        "authors": authors(row.get("author") or row.get("authors") or row.get("authorString")),
        "year": year_from_parts(row.get("published-print") or row.get("published-online") or row.get("published") or row.get("issued") or row.get("pubYear") or row.get("year")),
        "journal": journal,
        "doi": doi(row.get("DOI") or row.get("doi") or row.get("citation_doi")),
        "pmid": pmid(row.get("pmid") or (row.get("id") if source == "europepmc" else None) or row.get("citation_pmid")),
        "pmcid": pmcid(row.get("pmcid")),
        "abstract": abstract,
        "publication_type": text(row.get("type") or row.get("pubTypeList") or row.get("publication_type")),
        "raw": row,
    }


def author_score(a, b):
    if not a or not b:
        return None
    scores = []
    for left in a:
        best = 0
        for right in b:
            if left["family"] and right["family"] and left["family"] == right["family"]:
                if left["given"] and right["given"]:
                    score = 1 if left["given"] == right["given"] else (0.9 if left["given"][0] == right["given"][0] else 0.2)
                else:
                    score = 0.75
            else:
                score = difflib.SequenceMatcher(None, left["name"], right["name"]).ratio()
            best = max(best, score)
        scores.append(best)
    return sum(scores) / max(len(a), len(b))


def compare(a, b):
    conflicts = [k for k in IDS if a["ids"][k] and b["ids"][k] and a["ids"][k] != b["ids"][k]]
    exact = [k for k in IDS if a["ids"][k] and a["ids"][k] == b["ids"][k]]
    title = difflib.SequenceMatcher(None, a["fields"]["title_norm"], b["fields"]["title_norm"]).ratio() if a["fields"]["title_norm"] and b["fields"]["title_norm"] else 0
    au = author_score(a["fields"]["authors"], b["fields"]["authors"])
    ay, by = a["fields"]["year"], b["fields"]["year"]
    year_compatible = ay is None or by is None or ay == by
    plausible_same_work = bool(exact) or title >= 0.98 or (title >= 0.80 and au is not None and au >= 0.75 and year_compatible)
    conflicts = conflicts if plausible_same_work else []
    fuzzy = not conflicts and title >= 0.92 and au is not None and au >= 0.75 and year_compatible
    decision = "conflict" if conflicts else ("merge" if exact or fuzzy else "separate")
    return {"left": a["observation_id"], "right": b["observation_id"], "decision": decision,
            "exact_identifiers": exact, "conflicting_identifiers": conflicts,
            "title_similarity": round(title, 6), "author_similarity": None if au is None else round(au, 6),
            "left_year": ay, "right_year": by, "year_compatible": year_compatible,
            "reason": "conflicting_exact_ids" if conflicts else ("shared_exact_id" if exact else ("conservative_fuzzy" if fuzzy else "insufficient_or_conflicting_evidence"))}


def pointer_get(document, pointer):
    if pointer in ("", "/"):
        return document
    current = document
    for token in pointer.lstrip("/").split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        current = current[int(token)] if isinstance(current, list) else current[token]
    return current


def contract_fields(case):
    contract = case.get("output_contract", case.get("outputContract", {}))
    mapping = case.get("contract_map", {})
    if isinstance(contract, dict):
        body = contract.get("fields", contract.get("properties", contract))
        if isinstance(body, dict):
            return [(str(k), v) for k, v in body.items()], mapping
    if isinstance(contract, list):
        return [(text(x) if isinstance(x, str) else text(x.get("name") or x.get("field") or x.get("key")), x) for x in contract], mapping
    return [], mapping


ALIASES = {
    "records": "records.json", "candidates": "records.json", "merged_records": "records.json",
    "candidate_records": "records.json", "publications": "records.json", "results": "records.json",
    "review_queue": "review_queue.json", "conflicts": "conflicts.json", "coverage": "coverage.json",
    "query_ledger": "query_ledger.json", "query_log": "query_ledger.json",
    "sources": "query_ledger.json", "provenance": "records.json", "evidence": "records.json",
    "status": "status", "report": "report.md", "report_markdown": "report.md",
    "limitations": "uncertainty", "omissions": "uncertainty", "notes": "uncertainty",
    "deduplication": "candidates.json", "duplicates": "candidates.json",
    "source_only": "source_only.json", "missing_fields": "coverage.json",
}


def resolve_contract(case, artifacts, status, uncertainty):
    resolutions, result = {}, {}
    fields, mapping = contract_fields(case)
    for name, spec in fields:
        target = mapping.get(name, ALIASES.get(name))
        if isinstance(target, dict):
            target = target.get("artifact") or target.get("file") or target.get("source")
        if isinstance(spec, dict):
            target = spec.get("artifact") or spec.get("file") or target
        if target in artifacts:
            value = artifacts[target]
            state = "resolved"
            reason = "Mapped to generated evidence artifact."
        elif target == "status":
            value, state, reason = status, "resolved", "Derived from actual execution state."
        elif target == "uncertainty":
            value, state, reason = uncertainty, "resolved", "Explicit execution limitations."
        else:
            value, state, reason = None, "unknown", "No explicit contract map or known alias; semantic guessing is not permitted."
        resolutions[name] = {"status": state, "value": value, "reason": reason, "artifact": target}
        result[name] = value
    return resolutions, result


def relevance(fields, criteria):
    # Transparent lexical screening aid, not a scientific relevance verdict.
    include, exclude = [], []
    for group, destination in (("include_any", include), ("exclude_any", exclude)):
        for item in criteria.get(group, []):
            if norm(item) and norm(item) in (norm(fields.get("title")) + " " + norm(fields.get("abstract"))):
                destination.append(item)
    if exclude:
        return "exclude", "Matched explicit exclusion term(s): " + ", ".join(exclude)
    if include:
        return "include_candidate", "Matched inclusion term(s): " + ", ".join(include) + "; requires case-specific review."
    return "pending", "No explicit lexical criterion matched; no relevance claim made."


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    root, work, out = Path(args.input), Path(args.work), Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    case_path = root / "case.json"
    case = json.loads(case_path.read_text(encoding="utf-8"))
    case_id = text(case.get("case_id") or case.get("id")) or "unknown"
    fields, _ = contract_fields(case)
    initial = {"case_id": case_id, "status": "partial", "contract_status": "initialized", "sources": [], "uncertainty": ["Execution initialized; no completion claim."], "change_log": [{"event": "initialized"}], "output_contract": {n: {"status": "unknown", "value": None, "reason": "Not processed."} for n, _ in fields}}
    write(out / "result.json", initial)
    uncertainty, errors, observations, sources = [], [], [], []
    source_files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".html") and p.name not in ("case.json", "contract-map.json", "output_contract.json"))
    source_limit_reached = len(source_files) > 200
    if source_limit_reached:
        uncertainty.append("More than 200 source files; only the lexically first 200 are processed.")
        source_files = source_files[:200]
    for path in source_files:
        rel = path.relative_to(root).as_posix()
        raw_hash = file_sha(path)
        try:
            content = path.read_text(encoding="utf-8-sig")
            if path.suffix.lower() == ".html":
                meta = Meta()
                meta.feed(content)
                rows = [(dict(meta.values), "/html/meta")]
            elif path.suffix.lower() == ".jsonl":
                rows = [(json.loads(line), f"/{i}") for i, line in enumerate(content.splitlines()) if line.strip()]
            else:
                rows = list(rows_for(json.loads(content), path.stem))
            source = text(case.get("source_names", {}).get(rel)) or path.stem.split(".")[0]
            source_entry = {"source": source, "path": rel, "sha256": raw_hash, "observations": len(rows), "status": "ok", "queries": []}
            sources.append(source_entry)
            for row, pointer in rows:
                normalized = record_fields(row, source)
                oid = sha({"source": source, "path": rel, "hash": raw_hash, "pointer": pointer, "row": row})[:20]
                query_context = {"query_id": text(row.get("query_id") or case.get("query_id")), "request": row.get("request", {}), "pointer": pointer}
                if query_context not in source_entry["queries"]:
                    source_entry["queries"].append(query_context)
                observations.append({"observation_id": oid, "source": source, "path": rel, "file_sha256": raw_hash,
                                     "pointer": pointer, "query_id": query_context["query_id"],
                                     "request": row.get("request", {}), "fields": normalized,
                                     "ids": {k: normalized[k] for k in IDS}})
        except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
            errors.append({"path": rel, "error": str(exc)})
            sources.append({"source": path.stem, "path": rel, "sha256": raw_hash, "status": "error", "error": str(exc)})
    comparisons = []
    fuzzy_omitted = len(observations) > 400
    if fuzzy_omitted:
        uncertainty.append("More than 400 observations: fuzzy candidate generation omitted to bound runtime; exact identifiers still processed.")
        buckets = defaultdict(list)
        for obs in observations:
            for key, value in obs["ids"].items():
                if value:
                    buckets[(key, value)].append(obs)
        seen_pairs = set()
        for bucket in buckets.values():
            for i, left in enumerate(bucket):
                for right in bucket[i + 1:]:
                    key = tuple(sorted((left["observation_id"], right["observation_id"])))
                    if key not in seen_pairs:
                        comparisons.append(compare(left, right))
                        seen_pairs.add(key)
    else:
        for i, left in enumerate(observations):
            for right in observations[i + 1:]:
                comparisons.append(compare(left, right))
    parent = list(range(len(observations)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # Sorting makes clustering independent of filesystem order. Guard all members
    # against conflicting identifiers and weak transitive links.
    index = {o["observation_id"]: i for i, o in enumerate(observations)}
    pair_lookup = {frozenset((p["left"], p["right"])): p for p in comparisons}
    parent = list(range(len(observations)))
    for pair in sorted((p for p in comparisons if p["decision"] == "merge"), key=lambda p: (p["left"], p["right"])):
        a, b = find(index[pair["left"]]), find(index[pair["right"]])
        if a == b:
            continue
        members = [k for k in range(len(parent)) if find(k) in (a, b)]
        allowed = True
        for x in members:
            for y in members:
                if x < y:
                    p = pair_lookup.get(frozenset((observations[x]["observation_id"], observations[y]["observation_id"])))
                    if p is None or p["decision"] == "conflict" or (p["decision"] != "merge" and p["title_similarity"] < 0.92):
                        allowed = False
        if allowed:
            parent[b] = a
    clusters = defaultdict(list)
    for i, obs in enumerate(observations):
        clusters[find(i)].append(obs)
    priority = case.get("field_priority", {})
    records, reviews = [], []
    criteria = case.get("screening_criteria", {})
    for members in clusters.values():
        merged = {"record_id": sha([m["observation_id"] for m in members])[:20], "observation_ids": [m["observation_id"] for m in members], "sources": sorted({m["source"] for m in members}), "fields": {}, "provenance": {}}
        for key in ("title", "authors", "year", "journal", "doi", "pmid", "pmcid", "abstract", "publication_type"):
            vals = []
            for member in members:
                value = member["fields"][key]
                if value not in ([], "", None):
                    vals.append((member, value))
            if not vals:
                merged["fields"][key] = None
                continue
            chosen_member, chosen = sorted(vals, key=lambda mv: (-int(priority.get(mv[0]["source"], 0)), mv[0]["observation_id"]))[0]
            merged["fields"][key] = chosen
            merged["provenance"][key] = [{"observation_id": m["observation_id"], "source": m["source"], "path": m["path"], "pointer": m["pointer"], "value": v} for m, v in vals]
        disagreements = [k for k in ("title", "year", "journal") if len({canon(m["fields"][k]) for m in members if m["fields"][k] not in ("", None, [])}) > 1]
        if disagreements:
            reviews.append({"record_id": merged["record_id"], "type": "field_disagreement", "detail": "Selected display value is not a factual adjudication; alternatives retained."})
        merged["screening"] = dict(zip(("decision", "reason"), relevance(merged["fields"], criteria)))
        records.append(merged)
    records.sort(key=lambda r: r["record_id"])
    for pair in comparisons:
        if pair["decision"] == "conflict":
            reviews.append({"type": "identifier_conflict", **pair})
    required = case.get("required_sources", [])
    seen = {s["source"] for s in sources if s["status"] == "ok"}
    coverage = {"scope": "provided_snapshots_only", "required_sources": required, "observed_sources": sorted(seen), "missing_sources": sorted(set(required) - seen), "sources": sources,
                "fields": {k: sum(r["fields"].get(k) not in (None, "", []) for r in records) for k in ("title", "authors", "year", "journal", "doi", "pmid", "pmcid", "abstract")}}
    uncertainty.extend(["Coverage is limited to provided snapshots; no remote or global recall claim.", "Lexical screening candidates require case-specific review; selected field values are not conflict adjudications."])
    if errors:
        uncertainty.append(f"{len(errors)} source file(s) failed; see sources[].error.")
    if coverage["missing_sources"]:
        uncertainty.append("Required sources missing: " + ", ".join(coverage["missing_sources"]))
    if reviews:
        uncertainty.append(f"{len(reviews)} review item(s) remain open.")
    unknown = [n for n, _ in fields if n not in ALIASES and n not in case.get("contract_map", {})]
    if unknown:
        uncertainty.append("Unmapped output-contract fields: " + ", ".join(unknown))
    status = "partial" if errors or reviews or coverage["missing_sources"] or unknown or fuzzy_omitted else "complete"
    source_only = [r["record_id"] for r in records if len(r["sources"]) == 1]
    artifacts = {"records.json": records, "candidates.json": comparisons, "conflicts.json": [p for p in comparisons if p["decision"] == "conflict"], "review_queue.json": reviews, "coverage.json": coverage, "source_only.json": source_only, "query_ledger.json": sources, "report.md": "# Synthetic/local identity audit\n\nGenerated by identity_ledger.py; inspect JSON for exact evidence.\n"}
    for name, value in artifacts.items():
        if name.endswith(".json"):
            write(out / name, value)
        else:
            (out / name).write_text(value, encoding="utf-8")
    write(work / "observation_index.json", observations)
    resolutions, top = resolve_contract(case, artifacts, status, uncertainty)
    if source_limit_reached:
        uncertainty.append("Source-file limit reached; omitted files are unknown, not empty.")
        status = "partial"
        resolutions, top = resolve_contract(case, artifacts, status, uncertainty)
    result = {"case_id": case_id, "status": status, "contract_status": "complete" if not unknown else "partial", "sources": sources, "uncertainty": uncertainty,
              "change_log": [{"event": "run_completed", "records": len(records), "observations": len(observations)}], "output_contract": resolutions, **top}
    write(out / "result.json", result)
    print(json.dumps({"status": status, "observations": len(observations), "records": len(records), "reviews": len(reviews)}))
    return 0 if status == "complete" else 2


if __name__ == "__main__":
    sys.exit(main())
