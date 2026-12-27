#!/usr/bin/env python3
"""Standard-library end-to-end regression tests for the synthetic skill example."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile


SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
EXAMPLE = SKILL / "examples"
RESULTS = []


def run(name, command, expected=0, cwd=None):
    completed = subprocess.run(command, cwd=cwd, text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError("{} exited {} not {}\nstdout={}\nstderr={}".format(
            name, completed.returncode, expected, completed.stdout, completed.stderr))
    return completed


def archive(name, input_root, work, output, expected=0):
    return run(name, [sys.executable, str(SCRIPTS / "archive.py"), "--input", str(input_root),
                      "--work", str(work), "--output", str(output)], expected)


def verify(name, input_root, output, expected=0):
    return run(name, [sys.executable, str(SCRIPTS / "verify.py"), "--input", str(input_root),
                      "--output", str(output)], expected)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def write_case(root, case_id="synthetic-regression", contract=None):
    root.mkdir(parents=True, exist_ok=True)
    (root / "case.json").write_text(json.dumps({
        "case_id": case_id,
        "output_contract": contract if contract is not None else {"manifest": {"description": "manifest path"}},
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (root / "task.md").write_text("# Synthetic regression\n\nArchive and verify all materials.\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def record(name, **evidence):
    RESULTS.append({"test": name, "status": "pass", **evidence})


def test_main(base):
    input_root = EXAMPLE / "synthetic-input"
    work = base / "main-work"
    output = base / "main-output"
    work.mkdir(parents=True)
    shutil.copy2(EXAMPLE / "synthetic-agent_updates.json", work / "agent_updates.json")
    archive("main-first", input_root, work, output)
    first_verify = verify("main-verify-first", input_root, output)
    first_zip = digest(output / "handoff.zip")
    search = run("main-search", [sys.executable, str(SCRIPTS / "search.py"),
                                 "--index", str(output / "search_index.jsonl"), "--query", "逐字节相同"])
    search_doc = json.loads(search.stdout)
    assert search_doc["match_count"] == 2
    assert all("line" in match and match["line"] == 2 for match in search_doc["matches"])
    archive("main-second", input_root, work, output)
    second_verify = verify("main-verify-second", input_root, output)
    assert digest(output / "handoff.zip") == first_zip
    result = load(output / "result.json")
    assert result["status"] == "complete"
    assert result["archive"]["package"]["operation"] == "already_committed_identical"
    assert result["metadata"]["assertion_count"] == 9
    assert result["relations"]["validation"]["explicit_edge_count"] == 1
    assert result["retrieval"]["indexed_files"] == 7
    with zipfile.ZipFile(output / "handoff.zip") as package:
        assert package.testzip() is None
        assert len(package.namelist()) == 16
    clean = []
    for label in ("clean-a", "clean-b"):
        clean_work = base / (label + "-work")
        clean_output = base / (label + "-output")
        clean_work.mkdir()
        shutil.copy2(EXAMPLE / "synthetic-agent_updates.json", clean_work / "agent_updates.json")
        archive(label, input_root, clean_work, clean_output)
        clean.append(digest(clean_output / "handoff.zip"))
    assert clean == [first_zip, first_zip]
    record("main_rerun_clean_determinism", zip_sha256=first_zip,
           first_checks=json.loads(first_verify.stdout)["summary"]["checks"],
           second_checks=json.loads(second_verify.stdout)["summary"]["checks"],
           search_matches=search_doc["match_count"], zip_members=16)


def test_metadata_conflict(base):
    root = base / "conflict-input"
    write_case(root, "conflict")
    (root / "a.txt").write_text("alpha\n", encoding="utf-8")
    (root / "one.csv").write_text("path,project\na.txt,P1\n", encoding="utf-8")
    (root / "two.csv").write_text("path,project\na.txt,P2\n", encoding="utf-8")
    work, output = base / "conflict-work", base / "conflict-output"
    archive("metadata-conflict", root, work, output, expected=1)
    verify("metadata-conflict-verify", root, output)
    result = load(output / "result.json")
    assert result["status"] == "partial"
    assert any(issue["code"] == "metadata_value_conflict" for issue in result["failures_and_recovery"])
    manifest = load_jsonl(output / "manifest.jsonl")
    material = next(item for item in manifest if item["source_path"] == "a.txt")
    assert material["metadata"]["project"]["value"] is None
    assert material["metadata"]["project"]["conflict"] is True
    assert len(load_jsonl(output / "metadata_ledger.jsonl")) == 2
    record("metadata_conflict_preserved", assertions=2, status=result["status"])


def test_version_cycle(base):
    root = base / "cycle-input"
    write_case(root, "cycle")
    (root / "a.txt").write_text("old\n", encoding="utf-8")
    (root / "b.txt").write_text("new\n", encoding="utf-8")
    (root / "notes.md").write_text(
        "subject: a.txt\nsupersedes: b.txt\n\nsubject: b.txt\nsupersedes: a.txt\n", encoding="utf-8")
    work, output = base / "cycle-work", base / "cycle-output"
    archive("version-cycle", root, work, output, expected=1)
    verify("version-cycle-verify", root, output)
    result = load(output / "result.json")
    relations = load(output / "relations.json")
    assert result["status"] == "partial"
    assert any(issue["code"] == "version_relation_cycle" for issue in result["failures_and_recovery"])
    assert relations["validation"]["cycle_edge_count"] == 2
    assert all(edge["in_cycle"] for edge in relations["explicit_versions"])
    record("version_cycle_detected", cycle_edges=2, status=result["status"])


def test_sidecar_relative_utf16(base):
    root = base / "utf16-input"
    write_case(root, "utf16")
    (root / "docs").mkdir()
    unicode_name = "温度α & #1.txt"
    (root / "docs" / unicode_name).write_text("NEEDLE alpha\nsecond line\n", encoding="utf-16")
    (root / "docs" / "meta.csv").write_text("path,project\n{},P-UTF16\n".format(unicode_name), encoding="utf-8")
    work, output = base / "utf16-work", base / "utf16-output"
    archive("utf16-sidecar", root, work, output)
    verify("utf16-sidecar-verify", root, output)
    manifest = load_jsonl(output / "manifest.jsonl")
    material = next(item for item in manifest if item["source_path"] == "docs/" + unicode_name)
    assert material["metadata"]["project"]["match_basis"] == "sidecar_relative"
    search = run("utf16-search", [sys.executable, str(SCRIPTS / "search.py"),
                                  "--index", str(output / "search_index.jsonl"), "--query", "needle"])
    assert json.loads(search.stdout)["match_count"] == 1
    record("sidecar_relative_utf16_unicode_index", match_basis="sidecar_relative", matches=1,
           unicode_filename=unicode_name)


def test_missing_and_corrupt(base):
    input_root = EXAMPLE / "synthetic-input"
    work, output = base / "edge-work", base / "edge-output"
    work.mkdir()
    shutil.copy2(EXAMPLE / "synthetic-agent_updates.json", work / "agent_updates.json")
    shutil.copy2(EXAMPLE / "synthetic-edge-task_policy.json", work / "task_policy.json")
    archive("missing-source", input_root, work, output, expected=1)
    verify("missing-source-verify", input_root, output)
    result = load(output / "result.json")
    assert result["status"] == "partial"
    assert any(issue["code"] == "required_source_missing" for issue in result["failures_and_recovery"])

    corrupt = base / "corrupt-output"
    shutil.copytree(output, corrupt)
    package = corrupt / "handoff.zip"
    package.write_bytes(package.read_bytes()[:200])
    verify("corrupt-zip", input_root, corrupt, expected=1)
    corrupt_result = load(corrupt / "result.json")
    assert corrupt_result["status"] == "partial"
    assert any(issue["code"] == "external_verification_failed" for issue in corrupt_result["failures_and_recovery"])
    record("missing_source_and_corrupt_zip", missing_status=result["status"],
           corrupt_status=corrupt_result["status"])


def test_independent_restore(base):
    source = base / "main-output"
    restore_dir = base / "restore-only"
    restore_dir.mkdir()
    shutil.copy2(source / "handoff.zip", restore_dir / "handoff.zip")
    text = (source / "RESTORE.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)\n```", text, re.S)
    assert blocks
    (restore_dir / "restore_check.py").write_text(blocks[0] + "\n", encoding="utf-8")
    run("independent-restore", [sys.executable, "restore_check.py"], cwd=restore_dir)
    assert (restore_dir / "restored" / "archive").is_dir()
    record("independent_restore_without_skill", restored=True)


def main():
    with tempfile.TemporaryDirectory(prefix="2bfd9194-regression-") as temporary:
        base = Path(temporary)
        test_main(base)
        test_metadata_conflict(base)
        test_version_cycle(base)
        test_sidecar_relative_utf16(base)
        test_missing_and_corrupt(base)
        test_independent_restore(base)
    print(json.dumps({"status": "pass", "tests": RESULTS}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
