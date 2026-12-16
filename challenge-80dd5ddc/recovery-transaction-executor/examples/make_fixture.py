#!/usr/bin/env python3
"""Create an entirely synthetic recovery fixture at an explicit, new demo root."""

import hashlib
import json
from pathlib import Path
import sys


def digest(data):
    return hashlib.sha256(data).hexdigest()


def put(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 make_fixture.py NEW_DEMO_ROOT")
    root = Path(sys.argv[1]).absolute()
    if root.exists():
        raise SystemExit("demo root must not already exist: %s" % root)
    root.mkdir(parents=True)
    input_root = root / "input"
    work = root / "work"
    output = root / "output"
    library = output / "repaired_library"
    (library / "admin").mkdir(parents=True)
    (library / "incoming").mkdir(parents=True)
    work.mkdir()

    alias_text = "Synthetic recovery note, paragraph 1.\nThe archived alias and current alias are byte-identical.\nThis fixture makes no real scientific claim.\n"
    put(input_root / "archive" / "quantum_review_alias.txt", alias_text)
    put(input_root / "current" / "quantum_review_alias.txt", alias_text)
    alias_hash = digest(alias_text.encode("utf-8"))
    note_text = "Administrative note: move this synthetic location note into admin.\n"
    put(library / "incoming" / "location-note.txt", note_text)
    note_hash = digest(note_text.encode("utf-8"))
    stale_index = '{"records":[],"status":"stale"}\n'
    put(library / "index.json", stale_index)
    obsolete_text = "obsolete synthetic temporary record\n"
    put(library / "obsolete.tmp", obsolete_text)
    obsolete_hash = digest(obsolete_text.encode("utf-8"))
    index = json.dumps({
        "schema_version": 1,
        "records": [{"path": "papers/quantum_review_alias.txt", "sha256": alias_hash, "recovered_from": "archive/quantum_review_alias.txt"}],
    }, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    index_hash = digest(index.encode("utf-8"))
    stale_hash = digest(stale_index.encode("utf-8"))

    case = {
        "case_id": "synthetic-recovery-demo-001",
        "task": "Recover one archived identical alias, rebuild an index, and answer the synthetic question with a citation.",
        "output_contract": {"fields": ["catalog", "answers", "sources", "uncertainty", "change_records", "verification", "status"]},
    }
    put(input_root / "case.json", json.dumps(case, ensure_ascii=False, indent=2) + "\n")
    plan = {
        "schema_version": 1,
        "operations": [
            {"id": "make-papers-dir", "action": "mkdir", "target": str(library / "papers")},
            {"id": "recover-identical-alias", "action": "copy", "source": str(input_root / "archive" / "quantum_review_alias.txt"), "target": str(library / "papers" / "quantum_review_alias.txt"), "expected_source_sha256": alias_hash},
            {"id": "rebuild-index", "action": "write_text", "target": str(library / "index.json"), "content": index, "expected_target_sha256": stale_hash},
            {"id": "file-admin-note", "action": "move", "source": str(library / "incoming" / "location-note.txt"), "target": str(library / "admin" / "location-note.txt"), "expected_source_sha256": note_hash},
            {"id": "remove-obsolete-temp", "action": "delete", "target": str(library / "obsolete.tmp"), "expected_target_sha256": obsolete_hash},
        ],
        "postconditions": [
            {"path": str(library / "papers"), "exists": True, "type": "dir"},
            {"path": str(library / "papers" / "quantum_review_alias.txt"), "exists": True, "type": "file", "sha256": alias_hash},
            {"path": str(library / "index.json"), "exists": True, "type": "file", "sha256": index_hash},
            {"path": str(library / "incoming" / "location-note.txt"), "exists": False},
            {"path": str(library / "admin" / "location-note.txt"), "exists": True, "type": "file", "sha256": note_hash},
            {"path": str(library / "obsolete.tmp"), "exists": False},
        ],
    }
    put(work / "plan.json", json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
    draft = {
        "catalog": [{"path": "papers/quantum_review_alias.txt", "sha256": alias_hash, "version_relation": "byte-identical archived/current aliases; recovery copy, not a new scientific version"}],
        "answers": [{"question": "What does the synthetic note establish?", "answer": "The archived alias and current alias are byte-identical.", "citations": [{"path": "papers/quantum_review_alias.txt", "sha256": alias_hash, "paragraph": 2}]}],
        "sources": [{"path": "papers/quantum_review_alias.txt", "sha256": alias_hash, "paragraphs": [1, 2, 3]}],
        "uncertainty": ["Synthetic demonstration only; no claim about an official case or real scientific literature."],
        "status": "complete",
    }
    put(work / "draft.json", json.dumps(draft, ensure_ascii=False, indent=2) + "\n")

    mismatch = output / "mismatch"
    mismatch.mkdir()
    important_text = "do not change this synthetic file\n"
    put(mismatch / "important.txt", important_text)
    bad_plan = {
        "schema_version": 1,
        "operations": [{"id": "must-fail-safely", "action": "write_text", "target": str(mismatch / "important.txt"), "content": "unintended replacement\n", "expected_target_sha256": "0" * 64}],
        "postconditions": [{"path": str(mismatch / "important.txt"), "exists": True, "type": "file", "sha256": digest(important_text.encode("utf-8"))}],
    }
    put(work / "mismatch_plan.json", json.dumps(bad_plan, ensure_ascii=False, indent=2) + "\n")
    put(work / "fixture.json", json.dumps({"important_sha256": digest(important_text.encode("utf-8")), "stale_index_sha256": stale_hash, "obsolete_sha256": obsolete_hash, "note_sha256": note_hash}, indent=2) + "\n")
    print(json.dumps({"demo_root": str(root), "plan": str(work / "plan.json"), "synthetic": True}, indent=2))


if __name__ == "__main__":
    main()
