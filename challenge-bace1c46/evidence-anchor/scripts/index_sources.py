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
            metadata_files.append({"relpath": relpath, "sha256": digest, "size_bytes": size})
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
    index = {
        "schema_version": "evidence-anchor-index/v1",
        "case_id": case_id,
        "input_dir": input_dir,
        "documents": documents,
        "metadata_files": metadata_files,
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
        "main_results": {"appraisals": [], "candidates": [], "search_trace": {},
                         "omissions": [], "coverage": {}, "overall_risk": "insufficient_evidence"},
        "evidence": {"index": index_path, "records": []},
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
