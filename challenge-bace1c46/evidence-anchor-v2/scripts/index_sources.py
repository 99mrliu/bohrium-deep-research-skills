#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a source-bound, line-level evidence index without network access."""
import argparse
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

TEXT_EXTENSIONS = {".txt", ".text", ".md", ".html", ".htm", ".xml", ".tex", ".csv"}
ORCHESTRATION = {"case.json", "task.md"}
HEADING = re.compile(
    r"^(?:\d+(?:\.\d+)*[.)]?\s+)?"
    r"(abstract|summary|introduction|background|methods?|methodology|"
    r"participants?|materials?|results?|discussion|conclusions?|limitations?|"
    r"references?|supplement(?:ary)?|appendix| declarations|伦理|方法|结果|讨论|结论)"
    r"\b", re.IGNORECASE
)
CONTRACT_KEYS = ("output_contract", "contract", "output_fields", "required_fields")


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return json.load(handle)
    except Exception:
        return None


def recursive_find(obj, keys, depth=16):
    if depth < 0:
        return None, None
    if isinstance(obj, dict):
        for key in keys:
            if key in obj:
                return key, obj[key]
        for value in obj.values():
            key, value_found = recursive_find(value, keys, depth - 1)
            if key is not None:
                return key, value_found
    elif isinstance(obj, list):
        for value in obj:
            key, value_found = recursive_find(value, keys, depth - 1)
            if key is not None:
                return key, value_found
    return None, None


def get_case_id(case):
    if isinstance(case, dict):
        for key in ("case_id", "id", "caseId"):
            value = case.get(key)
            if value is not None and str(value).strip():
                return str(value)
        _, value = recursive_find(case, ("case_id", "caseId"))
        if value is not None and not isinstance(value, (dict, list)):
            return str(value)
    return "unknown_case"


def get_contract_fields(case):
    _, contract = recursive_find(case, CONTRACT_KEYS)
    fields = []
    if isinstance(contract, dict):
        # A wrapper such as {fields: [...]} is also accepted.
        if "fields" in contract and isinstance(contract["fields"], (list, dict)):
            return get_contract_fields({"output_contract": contract["fields"]})
        fields = [str(key) for key in contract]
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    fields.append(str(name))
                else:
                    fields.extend(str(key) for key in item)
    elif isinstance(contract, str):
        fields = [contract]
    return list(dict.fromkeys(fields)), contract


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def clean_markup(text):
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(text)


def normalized_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def scalar_text(value):
    if value is None or isinstance(value, dict):
        return None
    if isinstance(value, list):
        parts = [scalar_text(item) for item in value]
        parts = [part for part in parts if part]
        return " ".join(parts) if parts else None
    text = str(value).strip()
    return text or None


def field_value(record, names):
    for key, value in record.items():
        if normalized_key(key) in names:
            text = scalar_text(value)
            if text:
                return text
    return None


def normalize_identifier(kind, value):
    text = scalar_text(value)
    if not text:
        return None
    text = text.strip()
    if kind == "doi":
        text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text, flags=re.I)
        text = re.sub(r"^doi:\s*", "", text, flags=re.I).rstrip(". ")
    return text.casefold()


def extract_year(record):
    direct = field_value(record, {"year", "pubyear", "publicationyear"})
    if direct:
        match = re.search(r"(?:19|20)\d{2}", direct)
        if match:
            return match.group(0)
    for key, value in record.items():
        if normalized_key(key) in {"published", "issued", "publishedprint", "publishedonline",
                                   "publicationdate", "firstpublicationdate"}:
            if isinstance(value, dict):
                year = extract_year(value)
                if year:
                    return year
            else:
                match = re.search(r"(?:19|20)\d{2}", scalar_text(value) or "")
                if match:
                    return match.group(0)
        if normalized_key(key) == "dateparts":
            match = re.search(r"(?:19|20)\d{2}", scalar_text(value) or "")
            if match:
                return match.group(0)
    return None


def extract_authors(record):
    for key, value in record.items():
        if normalized_key(key) == "authorstring":
            text = scalar_text(value)
            return [text] if text else []
        if normalized_key(key) in {"author", "authors"}:
            if isinstance(value, list):
                authors = []
                for item in value:
                    if isinstance(item, dict):
                        literal = field_value(item, {"name", "literal", "fullname"})
                        if not literal:
                            given = field_value(item, {"given", "firstname"}) or ""
                            family = field_value(item, {"family", "lastname"}) or ""
                            literal = (given + " " + family).strip()
                        if literal:
                            authors.append(literal)
                    else:
                        text = scalar_text(item)
                        if text:
                            authors.append(text)
                return authors
            text = scalar_text(value)
            return [text] if text else []
    return []


def walk_json(value, path=""):
    yield value, path
    if isinstance(value, dict):
        for key, child in value.items():
            token = str(key).replace("~", "~0").replace("/", "~1")
            for item in walk_json(child, path + "/" + token):
                yield item
    elif isinstance(value, list):
        for number, child in enumerate(value):
            for item in walk_json(child, path + "/" + str(number)):
                yield item


def import_fields(record):
    state = {}
    for key, value in record.items():
        if "import" in normalized_key(key) and not isinstance(value, (dict, list)):
            state[str(key)] = value
    return state


def build_search_ledger(payloads):
    records = []
    queries = []
    reference_edges = []
    import_states = []
    for relpath, payload in payloads:
        for value, path in walk_json(payload):
            if not isinstance(value, dict):
                continue
            json_path = "#" + (path or "/")
            for key, child in value.items():
                if normalized_key(key) in {"query", "querystring", "searchquery"}:
                    query = scalar_text(child)
                    if query:
                        token = str(key).replace("~", "~0").replace("/", "~1")
                        queries.append({"file": relpath, "json_path": "#" + path + "/" + token,
                                        "query": query})
            state = import_fields(value)
            if state:
                import_states.append({"file": relpath, "json_path": json_path,
                                      "record_id": field_value(value, {"id", "doi", "pmid", "pmcid"}),
                                      "state": state})
            source = field_value(value, {"source", "from"})
            target = field_value(value, {"target", "to"})
            if source and target and re.search(r"reference|citation|graph|edge", path, re.I):
                reference_edges.append({"file": relpath, "json_path": json_path,
                                        "source": source, "target": target})
            title = field_value(value, {"title", "articletitle", "papertitle"})
            if not title:
                continue
            doi = normalize_identifier("doi", field_value(value, {"doi"}))
            pmid = normalize_identifier("pmid", field_value(value, {"pmid"}))
            pmcid = normalize_identifier("pmcid", field_value(value, {"pmcid"}))
            year = extract_year(value)
            authors = extract_authors(value)
            journal = field_value(value, {"containertitle", "journaltitle", "journal"})
            looks_like_result = re.search(r"/(?:items?|results?|records?|documents?|nodes?)(?:/|$)", path, re.I)
            if not (doi or pmid or pmcid or year or authors or journal or looks_like_result):
                continue
            source_id = field_value(value, {"id", "doi", "pmid", "pmcid"})
            records.append({
                "file": relpath, "json_path": json_path, "record_id": source_id,
                "title": title, "authors": authors, "year": year, "doi": doi,
                "pmid": pmid, "pmcid": pmcid, "journal": journal, "import_state": state,
                "identity_keys": sorted(filter(None, ["doi:" + doi if doi else None,
                                                       "pmid:" + pmid if pmid else None,
                                                       "pmcid:" + pmcid if pmcid else None])),
            })
    groups = []
    for record in records:
        title_key = re.sub(r"\W+", "", unicodedata.normalize("NFKC", record["title"]).casefold())
        title_year = title_key + "|" + (record["year"] or "")
        identities = set(record["identity_keys"])
        matches = []
        for number, group in enumerate(groups):
            strong_match = bool(identities and identities & group["identities"])
            title_match = bool(record["year"] and title_year in group["title_years"])
            if strong_match or title_match:
                matches.append(number)
        if not matches:
            groups.append({"records": [record], "identities": identities, "title_years": {title_year}})
            continue
        target = groups[matches[0]]
        for number in reversed(matches[1:]):
            merged = groups.pop(number)
            target["records"].extend(merged["records"])
            target["identities"].update(merged["identities"])
            target["title_years"].update(merged["title_years"])
        target["records"].append(record)
        target["identities"].update(identities)
        target["title_years"].add(title_year)
    candidates = []
    for number, group in enumerate(groups, 1):
        members = group["records"]
        candidate = {"candidate_id": "cand%03d" % number, "decision": "unscreened",
                     "relevance": None, "exclusion_reason": None}
        conflicts = {}
        for field in ("title", "authors", "year", "doi", "pmid", "pmcid", "journal"):
            values = []
            for member in members:
                value = member.get(field)
                if value in (None, [], ""):
                    continue
                fingerprint = json.dumps(value, ensure_ascii=False, sort_keys=True).casefold()
                if all(json.dumps(old, ensure_ascii=False, sort_keys=True).casefold() != fingerprint
                       for old in values):
                    values.append(value)
            if values:
                candidate[field] = values[0]
            if len(values) > 1:
                conflicts[field] = values
        candidate["metadata_conflicts"] = conflicts
        candidate["source_records"] = [{
            "file": member["file"], "json_path": member["json_path"],
            "record_id": member["record_id"], "import_state": member["import_state"],
        } for member in members]
        candidate["source"] = members[0]["file"] + members[0]["json_path"]
        candidates.append(candidate)
    return {"schema_version": "evidence-anchor-search-ledger/v1",
            "scope": "actual offline JSON only; no live coverage claim",
            "candidates": candidates, "queries": queries,
            "reference_edges": reference_edges, "import_states": import_states}


def extract_text(path):
    suffix = os.path.splitext(path)[1].lower()
    if suffix == ".pdf":
        executable = shutil.which("pdftotext")
        if not executable:
            return None, "pdftotext unavailable; PDF text layer not extracted"
        try:
            proc = subprocess.run(
                [executable, "-layout", path, "-"],
                capture_output=True, timeout=90, check=False,
            )
            if proc.returncode != 0:
                return None, "pdftotext exited with code %s" % proc.returncode
            text = proc.stdout.decode("utf-8", errors="replace")
            if not text.strip():
                return None, "empty PDF text layer (scanned or unreadable PDF)"
            return text, ""
        except Exception as exc:
            return None, "PDF extraction failed: %s" % type(exc).__name__
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read(5_000_000)
        if suffix in {".html", ".htm", ".xml"}:
            text = clean_markup(text)
        return (text, "") if text.strip() else (None, "empty text file")
    except Exception as exc:
        return None, "text read failed: %s" % type(exc).__name__


def iter_files(root):
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for filename in sorted(filenames):
            if filename.startswith("."):
                continue
            path = os.path.join(directory, filename)
            if os.path.isfile(path) and not os.path.islink(path):
                yield path


def make_passages(source_id, text):
    passages = []
    pages = text.split("\f")
    for page_number, page in enumerate(pages, 1):
        section = "unlabeled"
        for line_number, raw_line in enumerate(page.splitlines(), 1):
            line = raw_line.strip()
            if not line:
                continue
            heading = HEADING.match(line)
            if heading and len(line) < 240:
                section = line[:240]
            passages.append({
                "passage_id": "%s:p%03d:l%04d" % (source_id, page_number, line_number),
                "source_id": source_id,
                "page": page_number,
                "line": line_number,
                "section": section,
                "text": line,
            })
    return passages


def write_json(path, value):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)
    input_dir = os.path.abspath(args.input_dir)
    workdir = os.path.abspath(args.workdir)
    output_dir = os.path.abspath(args.output_dir)
    if not os.path.isdir(input_dir):
        sys.stderr.write("ERROR: input directory does not exist: %s\n" % input_dir)
        return 1
    os.makedirs(workdir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)
    case = load_json(args.case)
    if case is None:
        sys.stderr.write("ERROR: case JSON is missing or unreadable: %s\n" % args.case)
        return 1
    case_id = get_case_id(case)
    fields, contract = get_contract_fields(case)
    documents = []
    metadata_files = []
    search_payloads = []
    passages = []
    uncertainties = []
    text_dir = os.path.join(workdir, "text")
    os.makedirs(text_dir, exist_ok=True)
    source_number = 0
    for path in iter_files(input_dir):
        relpath = os.path.relpath(path, input_dir)
        if os.path.basename(path) in ORCHESTRATION:
            continue
        suffix = os.path.splitext(path)[1].lower()
        try:
            digest = sha256(path)
            size = os.path.getsize(path)
        except OSError as exc:
            uncertainties.append("无法读取文件 %s: %s" % (relpath, type(exc).__name__))
            continue
        if suffix == ".json":
            metadata_entry = {"relpath": relpath, "sha256": digest, "size_bytes": size}
            payload = load_json(path)
            if payload is None:
                metadata_entry["note"] = "JSON missing or unreadable; no records harvested"
                uncertainties.append("无法解析检索/元数据 JSON %s" % relpath)
            else:
                search_payloads.append((relpath, payload))
            metadata_files.append(metadata_entry)
            continue
        if suffix != ".pdf" and suffix not in TEXT_EXTENSIONS:
            metadata_files.append({"relpath": relpath, "sha256": digest, "size_bytes": size,
                                   "note": "unsupported document extension; retained as input only"})
            continue
        source_number += 1
        source_id = "src%02d" % source_number
        text, note = extract_text(path)
        document = {
            "source_id": source_id, "relpath": relpath, "kind": suffix.lstrip("."),
            "sha256": digest, "size_bytes": size, "text_path": None,
            "page_count": 0, "passage_count": 0,
            "status": "indexed" if text is not None else "unreadable", "note": note,
        }
        if text is None:
            uncertainties.append("%s 无法建立证据索引：%s" % (relpath, note))
        else:
            text_path = os.path.join(text_dir, source_id + ".txt")
            with open(text_path, "w", encoding="utf-8") as handle:
                handle.write(text)
            document["text_path"] = text_path
            document["page_count"] = len(text.split("\f"))
            source_passages = make_passages(source_id, text)
            document["passage_count"] = len(source_passages)
            passages.extend(source_passages)
        documents.append(document)
    if not documents:
        uncertainties.append("输入目录没有可建立文本索引的论文或文档")
    if not fields:
        uncertainties.append("案例未声明可识别的 output_contract 字段")
    search_ledger = build_search_ledger(search_payloads)
    index = {
        "schema_version": "evidence-anchor-index/v2",
        "case_id": case_id,
        "input_dir": input_dir,
        "documents": documents,
        "metadata_files": metadata_files,
        "search_ledger": search_ledger,
        "passages": passages,
        "contract_fields": fields,
        "contract_definition": contract,
        "uncertainties": uncertainties,
        "network_access": "none",
    }
    index_path = os.path.join(workdir, "evidence_index.json")
    write_json(index_path, index)
    skeleton = {
        "case_id": case_id,
        "status": "in_progress" if documents else "partial",
        "output_contract": {field: None for field in fields},
        "main_results": {"appraisals": [], "candidates": search_ledger["candidates"],
                         "search_trace": {"queries": search_ledger["queries"], "screening": [],
                                          "reference_tracking": [], "iterations": []},
                         "omissions": [], "coverage": {}, "overall_risk": "insufficient_evidence"},
        "evidence": {"index": index_path, "records": [], "search_ledger": search_ledger},
        "uncertainties": uncertainties + (["评价尚未执行"] if documents else []),
        "change_records": [{"step": "index_sources", "action": "indexed actual local input",
                            "document_count": len(documents), "passage_count": len(passages)}],
    }
    write_json(os.path.join(output_dir, "result.json"), skeleton)
    print("evidence index written: %s (%d documents, %d passages)" %
          (index_path, len(documents), len(passages)))
    print("skeleton result written: %s" % os.path.join(output_dir, "result.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
