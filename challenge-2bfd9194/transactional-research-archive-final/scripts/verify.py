#!/usr/bin/env python3
"""Independent standard-library verifier for transactional archive outputs."""

import argparse
import hashlib
import json
import os
import re
import sys
import zipfile

CHUNK = 1024 * 1024
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))  # Independent script/resource anchor.
CORE = {"case_id", "status", "sources", "uncertainties", "change_records",
        "failures_and_recovery", "contract_fields", "artifacts", "archive",
        "version_relations", "exact_aliases", "output_contract", "metadata", "retrieval", "relations"}


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return default


def load_jsonl(path):
    records = []
    with open(path, "r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if line.strip():
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError("manifest line {} is not an object".format(number))
                records.append(value)
    return records


def digest_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def decode_text_bytes(payload):
    for bom, encoding in ((b"\xff\xfe\x00\x00", "utf-32"), (b"\x00\x00\xfe\xff", "utf-32"),
                          (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"),
                          (b"\xef\xbb\xbf", "utf-8-sig")):
        if payload.startswith(bom):
            return payload.decode(encoding)
    return payload.decode("utf-8")


def safe_member(name):
    if not isinstance(name, str) or not name or "\x00" in name or "\\" in name:
        return False
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return False
    return all(part not in ("", ".", "..") for part in name.split("/"))


def atomic_report(path, value):
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, path)


def field_name(text, fallback):
    text = str(text).strip()
    ticked = re.findall(r"`([^`]+)`", text)
    if ticked:
        text = ticked[0]
    text = re.sub(r"^[-*+\d.\s]+", "", text).split(":", 1)[0].strip()
    return (text or fallback)[:160]


def contract_paths(node, path="output_contract", fallback="contract", out=None):
    if out is None:
        out = []
    if isinstance(node, dict):
        for special in ("output_contract", "fields", "properties"):
            if special in node and isinstance(node[special], (dict, list)):
                return contract_paths(node[special], path + "." + special, fallback, out)
        if "name" in node and isinstance(node["name"], str) and len(node) <= 8:
            out.append((node["name"], path))
            return out
        if not node:
            out.append((fallback, path))
            return out
        for key, value in node.items():
            if isinstance(value, dict) and any(k in value for k in ("fields", "properties", "output_contract")):
                contract_paths(value, path + "." + str(key), str(key), out)
            elif isinstance(value, dict) and not any(k in value for k in ("name", "value", "description", "type", "required")):
                contract_paths(value, path + "." + str(key), str(key), out)
            else:
                out.append((str(key), path + "." + str(key)))
        return out
    if isinstance(node, list):
        if not node:
            out.append((fallback, path))
        for index, value in enumerate(node):
            item_path = "{}[{}]".format(path, index)
            if isinstance(value, str):
                out.append((field_name(value, fallback + "_" + str(index)), item_path))
            elif isinstance(value, dict) and isinstance(value.get("name"), str):
                out.append((value["name"], item_path))
            else:
                contract_paths(value, item_path, fallback + "_" + str(index), out)
        return out
    out.append((field_name(node, fallback), path))
    return out


def verify(output_root, input_root=None):
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    required = ["manifest.jsonl", "transaction_plan.json", "operations.jsonl", "issues.json",
                "RESTORE.md", "HANDOFF.md", "audit.json", "result.json", "archive_contents.json", "QA_LOG.json",
                "metadata_ledger.jsonl", "relations.json", "search_index.jsonl"]
    for name in required:
        check("required_file:" + name, os.path.isfile(os.path.join(output_root, name)))
    try:
        records = load_jsonl(os.path.join(output_root, "manifest.jsonl"))
        check("manifest_parse", True, "{} records".format(len(records)))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        check("manifest_parse", False, str(exc))
        return {"status": "fail", "checks": checks}
    result = load_json(os.path.join(output_root, "result.json"), {})
    audit = load_json(os.path.join(output_root, "audit.json"), {})
    issues = load_json(os.path.join(output_root, "issues.json"), [])
    try:
        operations = load_jsonl(os.path.join(output_root, "operations.jsonl"))
        check("operations_parse", True, "{} operations".format(len(operations)))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        operations = []
        check("operations_parse", False, str(exc))
    try:
        metadata_ledger = load_jsonl(os.path.join(output_root, "metadata_ledger.jsonl"))
        check("metadata_ledger_parse", True, "{} assertions".format(len(metadata_ledger)))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        metadata_ledger = []
        check("metadata_ledger_parse", False, str(exc))
    try:
        search_index = load_jsonl(os.path.join(output_root, "search_index.jsonl"))
        check("search_index_parse", True, "{} entries".format(len(search_index)))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        search_index = []
        check("search_index_parse", False, str(exc))
    relations_document = load_json(os.path.join(output_root, "relations.json"), {})
    check("relations_parse", isinstance(relations_document, dict) and isinstance(relations_document.get("validation"), dict))

    material = [r for r in records if r.get("role") == "material" and r.get("kind") == "file"]
    hashed = [r for r in material if r.get("sha256")]
    source_paths = [r.get("source_path") for r in material]
    archive_paths = [r.get("archive_path") for r in material if r.get("status") == "verified"]
    check("manifest_source_paths_unique", len(source_paths) == len(set(source_paths)))
    check("verified_archive_paths_unique", len(archive_paths) == len(set(archive_paths)))
    check("all_hashed_sources_archived", all(r.get("status") == "verified" and r.get("archive_path") for r in hashed),
          "{} hashed / {} material".format(len(hashed), len(material)))
    by_source = {r.get("source_path"): r for r in records}
    for record in hashed:
        archive_path = record.get("archive_path")
        if not archive_path:
            continue
        path = os.path.join(output_root, archive_path.replace("/", os.sep))
        try:
            actual = digest_file(path)
            check("archive_hash:" + record["source_path"],
                  actual == record["sha256"] and os.path.getsize(path) == record.get("size"),
                  actual)
        except OSError as exc:
            check("archive_hash:" + record["source_path"], False, str(exc))
    for record in material:
        if record.get("exact_alias"):
            canonical = by_source.get(record.get("exact_alias_of"))
            check("exact_alias:" + record["source_path"],
                  bool(canonical and canonical.get("sha256") == record.get("sha256")))
        for relation in record.get("superseded_by", []):
            check("version_locator:" + record["source_path"],
                  bool(relation.get("evidence_source") and relation.get("locator") and relation.get("verbatim")
                       and relation.get("new_source_path") in by_source))

    for assertion in metadata_ledger:
        target = by_source.get(assertion.get("target_source_path"))
        source = by_source.get(assertion.get("source_path"))
        check("metadata_assertion:" + str(len(checks)),
              bool(target and target.get("kind") == "file" and target.get("sha256")
                   and source and source.get("kind") == "file" and assertion.get("field")
                   and assertion.get("locator") and assertion.get("match_basis") and "value" in assertion))
    assertions_by_field = {}
    for assertion in metadata_ledger:
        assertions_by_field.setdefault((assertion.get("target_source_path"), assertion.get("field")), []).append(assertion)
    for record in material:
        for field, item in record.get("metadata", {}).items():
            assertions = assertions_by_field.get((record.get("source_path"), field), [])
            distinct = {json.dumps(assertion.get("value"), ensure_ascii=False, sort_keys=True) for assertion in assertions}
            if item.get("conflict"):
                check("metadata_conflict:" + record["source_path"] + ":" + field,
                      item.get("value") is None and len(distinct) > 1 and len(assertions) == len(item.get("assertions", [])))
            else:
                check("metadata_value:" + record["source_path"] + ":" + field,
                      bool(assertions and any(assertion.get("value") == item.get("value")
                                              and assertion.get("source_path") == item.get("source")
                                              and assertion.get("locator") == item.get("locator") for assertion in assertions)))

    if isinstance(relations_document, dict):
        check("relations_alias_snapshot", relations_document.get("exact_alias_groups") == result.get("exact_aliases"))
        explicit_doc = relations_document.get("explicit_versions", [])
        explicit_result = [item for item in result.get("version_relations", []) if item.get("status") == "explicit"]
        check("relations_explicit_snapshot", explicit_doc == explicit_result)
        adjacency = {}
        for edge in explicit_doc:
            adjacency.setdefault(edge.get("old_source_path"), set()).add(edge.get("new_source_path"))
        cyclic = False
        for start in list(adjacency):
            stack = list(adjacency.get(start, ()))
            visited = set()
            while stack:
                node = stack.pop()
                if node == start:
                    cyclic = True
                    break
                if node not in visited:
                    visited.add(node)
                    stack.extend(adjacency.get(node, ()))
            if cyclic:
                break
        validation = relations_document.get("validation", {})
        check("relations_validation_consistent",
              validation.get("ok") is (not cyclic and not relations_document.get("unresolved_versions")
                                       and not relations_document.get("invalid_versions")))
        check("relations_cycle_flags",
              (cyclic == (validation.get("cycle_edge_count", 0) > 0))
              and (any(bool(edge.get("in_cycle")) for edge in explicit_doc) if cyclic
                   else not any(bool(edge.get("in_cycle")) for edge in explicit_doc)))

    index_by_source = {}
    for entry in search_index:
        index_by_source.setdefault(entry.get("source_path"), []).append(entry)
        source = by_source.get(entry.get("source_path"))
        check("search_index_identity:" + str(len(checks)),
              bool(source and source.get("sha256") == entry.get("sha256")
                   and source.get("archive_path") == entry.get("archive_path")))
    for record in material:
        state = record.get("search_index")
        entries = index_by_source.get(record.get("source_path"), [])
        if not state:
            check("search_index_state:" + record["source_path"], False, "manifest has no index state")
            continue
        if not state.get("indexed"):
            check("search_index_state:" + record["source_path"],
                  bool(entries) and all(not entry.get("indexed") and entry.get("reason") for entry in entries))
            continue
        archived_lines = None
        try:
            with open(os.path.join(output_root, record["archive_path"].replace("/", os.sep)), "rb") as handle:
                archived_lines = decode_text_bytes(handle.read()).splitlines()
        except (OSError, UnicodeError) as exc:
            check("search_index_archive_read:" + record["source_path"], False, str(exc))
        indexed_entries = [entry for entry in entries if entry.get("indexed")]
        check("search_index_coverage:" + record["source_path"],
              len(indexed_entries) == state.get("lines") and archived_lines is not None)
        for entry in indexed_entries:
            number = entry.get("line")
            expected_locator = "input://{}#line={}".format(record["source_path"], number)
            check("search_index_line:" + record["source_path"] + ":" + str(number),
                  isinstance(number, int) and 1 <= number <= len(archived_lines or [])
                  and entry.get("locator") == expected_locator
                  and entry.get("text") == archived_lines[number - 1])

    package_relative = result.get("artifacts", {}).get("handoff_zip") or "handoff.zip"
    package_path = os.path.join(output_root, package_relative.replace("/", os.sep))
    envelope_path = os.path.join(output_root, "archive_contents.json")
    try:
        envelope_bytes = open(envelope_path, "rb").read()
        envelope = json.loads(envelope_bytes.decode("utf-8"))
        expected = {item["path"]: item for item in envelope["members"]}
        check("archive_contents_parse", True)
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
        envelope_bytes, expected = b"", {}
        check("archive_contents_parse", False, str(exc))
    zip_names = []
    try:
        with zipfile.ZipFile(package_path, "r") as archive:
            zip_names = archive.namelist()
            check("zip_members_unique", len(zip_names) == len(set(zip_names)))
            check("zip_member_paths_safe", all(safe_member(name) for name in zip_names))
            check("zip_exact_member_set", set(zip_names) == set(expected) | {"archive_contents.json"})
            check("zip_required_recovery_members",
                  {"manifest.jsonl", "RESTORE.md", "HANDOFF.md", "archive_contents.json",
                   "transaction_plan.json", "issues.json", "metadata_ledger.jsonl",
                   "relations.json", "search_index.jsonl"}.issubset(zip_names))
            for portable_name in ("transaction_plan.json", "issues.json",
                                  "metadata_ledger.jsonl", "relations.json", "search_index.jsonl"):
                try:
                    with open(os.path.join(output_root, portable_name), "rb") as external:
                        check("zip_portable_evidence_identity:" + portable_name,
                              archive.read(portable_name) == external.read())
                except (OSError, KeyError) as exc:
                    check("zip_portable_evidence_identity:" + portable_name, False, str(exc))
            for name in zip_names:
                digest = hashlib.sha256()
                size = 0
                try:
                    with archive.open(name, "r") as member:
                        while True:
                            block = member.read(CHUNK)
                            if not block:
                                break
                            digest.update(block)
                            size += len(block)
                    if name == "archive_contents.json":
                        with archive.open(name, "r") as member:
                            check("zip_external_envelope_identity", member.read() == envelope_bytes)
                    elif name in expected:
                        check("zip_crc_decompressed_hash:" + name,
                              digest.hexdigest() == expected[name]["sha256"] and size == expected[name]["size"])
                    else:
                        check("zip_member_listed:" + name, False)
                except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
                    check("zip_crc_read:" + name, False, str(exc))
        check("handoff_package_readable", True, package_relative)
    except (OSError, zipfile.BadZipFile) as exc:
        check("handoff_package_readable", False, str(exc))
    expected_archives = {r["archive_path"] for r in hashed if r.get("status") == "verified" and r.get("archive_path")}
    check("zip_source_archive_one_to_one", expected_archives.issubset(set(zip_names)),
          "{} expected archive members".format(len(expected_archives)))
    for record in hashed:
        name = record.get("archive_path")
        if name in expected:
            check("zip_manifest_hash:" + record["source_path"], expected[name]["sha256"] == record["sha256"])
    try:
        package_info = result.get("archive", {}).get("package", {})
        check("result_package_hash", digest_file(package_path) == package_info.get("sha256"))
    except OSError as exc:
        check("result_package_hash", False, str(exc))

    for name in ("case_id", "status", "sources", "uncertainties", "change_records", "failures_and_recovery", "contract_fields"):
        check("result_core:" + name, name in result)
    for key, filename in (("metadata_ledger", "metadata_ledger.jsonl"),
                          ("relations", "relations.json"), ("search_index", "search_index.jsonl")):
        check("result_artifact:" + key, result.get("artifacts", {}).get(key) == filename)
    check("result_relations_snapshot", result.get("relations") == relations_document)
    check("result_metadata_count", result.get("metadata", {}).get("assertion_count") == len(metadata_ledger))
    check("result_retrieval_index", result.get("retrieval", {}).get("index") == "search_index.jsonl")
    check("result_status_allowed", result.get("status") in ("complete", "partial", "blocked"))
    mapping = result.get("contract_fields", {})
    check("contract_mapping_object", isinstance(mapping, dict))
    if isinstance(mapping, dict):
        for path, item in mapping.items():
            key = item.get("result_key")
            if key is None:
                protected = item.get("original_name") in CORE
                issue_recorded = any(issue.get("code") == "contract_core_name_collision" and issue.get("source_path") == path for issue in issues)
                check("contract_core_protected:" + path, protected and issue_recorded and item.get("original_name") not in result)
            else:
                mirrored = result.get(key)
                check("contract_direct_mirror:" + path,
                      isinstance(mirrored, dict) and mirrored.get("value") == item.get("value")
                      and mirrored.get("contract_path") == path)
            if item.get("value") is None:
                check("contract_unknown_reason:" + path, bool(item.get("reason")))
    if input_root:
        case = load_json(os.path.join(input_root, "case.json"), {})
        if "output_contract" in case:
            check("result_output_contract_snapshot", result.get("output_contract") == case.get("output_contract"))
            try:
                expected_pairs = contract_paths(case.get("output_contract"))
                expected_paths = {path for _, path in expected_pairs}
                check("contract_every_original_path", set(mapping) == expected_paths,
                      "expected {} paths, found {}".format(len(expected_paths), len(mapping)))
                for name, path in expected_pairs:
                    if name in CORE:
                        check("contract_reserved_mapping:" + path, mapping.get(path, {}).get("result_key") is None)
            except Exception as exc:
                check("contract_recollect", False, str(exc))

    rerun = audit.get("rerun", {})
    if rerun.get("previous_manifest_present"):
        check("rerun_converged", rerun.get("converged") is True)
        check("rerun_no_new_source_commits", all(op.get("status") == "already_committed_identical" for op in operations))
        package_operation = result.get("archive", {}).get("package", {}).get("operation")
        check("rerun_package_identical", package_operation == "already_committed_identical")
    failures = [item for item in checks if not item["ok"]]
    if result.get("status") == "complete" and failures:
        check("complete_claim_rejected", False, "A complete result has verification failures")
    if any(issue.get("severity") == "error" for issue in issues):
        check("recorded_errors_not_complete", result.get("status") in ("partial", "blocked"))
    if not package_path or not os.path.isfile(package_path):
        check("package_failure_means_not_complete", result.get("status") != "complete")
    return {
        "status": "pass" if not any(not item["ok"] for item in checks) else "fail",
        "output_root": output_root, "package": package_relative,
        "summary": {"checks": len(checks), "failed": sum(not item["ok"] for item in checks),
                    "manifest_records": len(records), "material_files": len(material), "zip_members": len(zip_names)},
        "checks": checks,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--input", default=None, help="Optional original input root for output_contract recomputation")
    parser.add_argument("--report", default=None)
    args = parser.parse_args(argv)
    output_root = os.path.abspath(args.output)
    report = verify(output_root, os.path.abspath(args.input) if args.input else None)
    report_path = args.report or os.path.join(output_root, "verification.json")
    if report["status"] == "fail":
        # External verification is a completion gate, not merely a console warning.
        result_path = os.path.join(output_root, "result.json")
        result = load_json(result_path, {})
        if result:
            result["status"] = "partial"
            failed_names = [item["check"] for item in report.get("checks", []) if not item.get("ok")]
            recovery = {"severity": "error", "code": "external_verification_failed",
                        "source_path": "verification.json", "detail": "; ".join(failed_names),
                        "recovery": "Repair the identified archive/package/contract failure, rerun archive.py, and verify again."}
            result.setdefault("failures_and_recovery", []).append(recovery)
            atomic_report(result_path, result)
            issues_path = os.path.join(output_root, "issues.json")
            issues = load_json(issues_path, [])
            if isinstance(issues, list) and not any(item.get("code") == "external_verification_failed" for item in issues):
                issues.append(recovery)
                atomic_report(issues_path, issues)
            report["result_status_after_verification"] = "partial"
    try:
        atomic_report(report_path, report)
    except OSError as exc:
        print(json.dumps({"status": "fail", "report_write_error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps({"status": report["status"], "summary": report.get("summary", {}),
                      "report": report_path}, ensure_ascii=False, sort_keys=True))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
