#!/usr/bin/env python3
"""Failure-first regressions for provenance-reconcile-r2 (synthetic only)."""
import json
import runpy
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = runpy.run_path(str(ROOT / "scripts" / "reconcile.py"))


def invoke(case, sources):
    temp = tempfile.TemporaryDirectory(prefix="provenance-regression-")
    base = Path(temp.name)
    paths = []
    for name, payload in sources.items():
        path = base / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        paths.append(name)
    case = dict(case)
    case["current_sources"] = paths
    case_path = base / "case.json"
    case_path.write_text(json.dumps(case), encoding="utf-8")
    args = type("Args", (), {"case": str(case_path), "current": None, "previous": None,
                             "output": str(base / "out"), "work": str(base / "work"),
                             "relative_pathaths": False, "relative_paths": True})()
    result = MODULE["run"](args)
    return temp, result


def case(previous=None):
    value = {"case_id": "synthetic-provenance-regression", "window": {
        "start": "2026-12-08T00:00:00Z", "end": "2026-12-16T00:00:00Z"},
        "output_contract": {"required": ["case_id", "status"]}}
    if previous is not None:
        value["previous_snapshot"] = "previous.json"
    return value


def main():
    failures = []
    def check(name, condition, detail):
        if condition:
            print("PASS", name)
        else:
            failures.append(name)
            print("FAIL", name, detail)

    allowed = {".md", ".txt", ".json", ".py", ".csv", ".yaml", ".yml"}
    unsupported = sorted({p.suffix for p in ROOT.rglob("*") if p.is_file() and p.suffix not in allowed})
    check("supported_bundle_extensions", not unsupported, unsupported)

    current = {"message": {"items": [{"DOI": "10.1000/A", "title": ["Synthetic A"],
        "created": {"date-time": "2026-12-10T00:00:00Z"}, "type": "journal-article"}]}}
    temp, result = invoke(case(), {"current.json": current})
    event = result["events"][0]
    check("crossref_pointer", event["evidence"][0]["locator"].endswith("#/message/items/0"), event["evidence"][0]["locator"])
    temp.cleanup()

    current = {"resultList": {"result": [{"id": "A", "title": "Synthetic A",
        "firstIndexDate": "2026-12-10", "pubType": "journal-article"}]}}
    temp, result = invoke(case(), {"current.json": current})
    check("europepmc_pointer", result["events"][0]["evidence"][0]["locator"].endswith("#/resultList/result/0"), result["events"][0]["evidence"][0]["locator"])
    temp.cleanup()

    # Same title/author but explicit conflicting DOIs must remain separate works.
    current = {"items": [
        {"DOI": "10.1000/A", "title": "Same synthetic title", "author": [{"family": "Example"}],
         "indexed_at": "2026-12-10T00:00:00Z"},
        {"DOI": "10.1000/B", "title": "Same synthetic title", "author": [{"family": "Example"}],
         "indexed_at": "2026-12-10T01:00:00Z"}]}
    temp, result = invoke(case(), {"current.json": current})
    check("doi_conflict_not_merged", len(result["events"]) == 2 and result["counts"].get("first_seen_without_baseline", 0) == 2, result["counts"])
    temp.cleanup()

    # An out-of-window v3 must not manufacture an in-window v2 version update.
    previous = {"items": [{"arxiv_id": "arXiv:2412.00001v1", "title": "Synthetic versions",
        "author": [{"family": "Example"}], "version": "v1", "type": "preprint", "is_preprint": True}]}
    current = {"items": [
        {"arxiv_id": "arXiv:2412.00001v2", "title": "Synthetic versions",
         "author": [{"family": "Example"}], "version": "v2", "type": "preprint", "is_preprint": True,
         "indexed_at": "2026-12-10T00:00:00Z"},
        {"arxiv_id": "arXiv:2412.00001v3", "title": "Synthetic versions",
         "author": [{"family": "Example"}], "version": "v3", "type": "preprint", "is_preprint": True,
         "indexed_at": "2026-12-16T00:00:00Z"}]}
    temp = tempfile.TemporaryDirectory(prefix="provenance-prev-")
    base = Path(temp.name)
    (base / "previous.json").write_text(json.dumps(previous), encoding="utf-8")
    case_value = case()
    case_value["previous_snapshot"] = "previous.json"
    case_value["current_sources"] = ["current.json"]
    (base / "current.json").write_text(json.dumps(current), encoding="utf-8")
    (base / "case.json").write_text(json.dumps(case_value), encoding="utf-8")
    args = type("Args", (), {"case": str(base / "case.json"), "current": None, "previous": None,
                             "output": str(base / "out"), "work": str(base / "work"), "relative_paths": True})()
    result = MODULE["run"](args)
    check("outside_version_ignored", result["counts"].get("version_update", 0) == 1 and result["events"][0]["current_versions"] == ["v2"], result["events"][0]["current_versions"])
    temp.cleanup()

    # Explicit retraction and correction retain distinct actionable subtypes.
    current = {"items": [
        {"DOI": "10.1000/R", "title": "Synthetic retracted", "indexed_at": "2026-12-10T00:00:00Z", "retracted": True},
        {"DOI": "10.1000/C", "title": "Synthetic correction", "indexed_at": "2026-12-10T01:00:00Z", "correction": True}]}
    temp, result = invoke(case(), {"current.json": current})
    subtypes = {e["doi"]: e.get("notice_subtype") for e in result["events"]}
    check("notice_subtypes", subtypes == {"10.1000/r": "retraction", "10.1000/c": "correction"}, subtypes)
    temp.cleanup()

    if failures:
        print("EXPECTED_BASELINE_FAILURES=" + ",".join(failures))
        return 1
    print("PASS: all six failure-first provenance regressions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
