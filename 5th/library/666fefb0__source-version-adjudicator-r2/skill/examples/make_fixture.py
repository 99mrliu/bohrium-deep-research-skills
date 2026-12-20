#!/usr/bin/env python3
"""Create a wholly synthetic source/version adjudication fixture."""
import copy
import hashlib
import json
from pathlib import Path
import sys


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: make_fixture.py TEMP_ROOT")
    root = Path(sys.argv[1]).resolve()
    input_dir = root / "input"
    library = input_dir / "library"
    library.mkdir(parents=True, exist_ok=True)
    published = (
        "Evidence Matters\n"
        "Authors: A. Synthetic Example\n"
        "DOI: 10.5555/666fefb0\n"
        "Published year: 2026\n"
        "This synthetic article reports methods and results.\n"
    )
    draft = "Evidence Matters\nDraft preprint. No DOI is stated here.\n"
    admin = (
        "Administrative note (not publisher truth): draft.txt is the preprint of published.txt.\n"
        "Administrative note: library/published.txt was published in 2025.\n"
    )
    (library / "published.txt").write_text(published, encoding="utf-8")
    (library / "draft.txt").write_text(draft, encoding="utf-8")
    (library / "draft-copy.txt").write_text(draft, encoding="utf-8")
    (library / "admin_notes.txt").write_text(admin, encoding="utf-8")
    case = {
        "case_id": "synthetic-666fefb0",
        "output_contract": {
            "type": "object",
            "required_fields": ["documents", "query_answers"],
            "properties": {
                "documents": {"type": "array"},
                "query_answers": {"type": "object"},
                "synthetic": {"type": "boolean"},
            },
        },
        "custom_required_fields": ["synthetic"],
        "queries": [{"id": "q1", "question": "What DOI is printed in the published source?"}],
    }
    write_json(input_dir / "case.json", case)
    (input_dir / "task.md").write_text(
        "Synthetic task: answer q1 from the published source; index that source; "
        "adjudicate draft/preprint and byte-duplicate relations; surface the year conflict; "
        "recover published.txt and organize draft-copy.txt under output. Do not infer publication from filenames.\n",
        encoding="utf-8",
    )
    draft_hash = hashlib.sha256(draft.encode("utf-8")).hexdigest()
    published_hash = hashlib.sha256(published.encode("utf-8")).hexdigest()
    decisions = {
        "output": {
            "documents": [{
                "path": "library/published.txt",
                "canonical_name": "Evidence Matters",
                "doi": "10.5555/666fefb0",
                "year": "2026",
            }],
            "query_answers": {"q1": "10.5555/666fefb0"},
            "synthetic": True,
        },
        "evidence": [
            {"field": "/documents/0/path", "value": "library/published.txt", "status": "administrative_assertion", "source_path": "library/admin_notes.txt", "locator": "line 2", "quote": "Administrative note: library/published.txt was published in 2025."},
            {"field": "/documents/0/canonical_name", "value": "Evidence Matters", "status": "observed_content", "source_path": "library/published.txt", "locator": "line 1", "quote": "Evidence Matters"},
            {"field": "/documents/0/doi", "value": "10.5555/666fefb0", "status": "observed_content", "source_path": "library/published.txt", "locator": "line 3", "quote": "DOI: 10.5555/666fefb0"},
            {"field": "/documents/0/year", "value": "2026", "status": "observed_content", "source_path": "library/published.txt", "locator": "line 4", "quote": "Published year: 2026"},
            {"field": "/query_answers/q1", "value": "10.5555/666fefb0", "status": "observed_content", "source_path": "library/published.txt", "locator": "document", "quote": "DOI: 10.5555/666fefb0"},
            {"field": "/synthetic", "value": True, "status": "inference", "source_path": "task.md", "locator": "line 1", "quote": "Synthetic task", "rationale": "The fixture task explicitly identifies itself as synthetic."},
        ],
        "observations": [
            {"document_path": "library/published.txt", "field": "year", "value": "2026", "status": "observed_content", "source_path": "library/published.txt", "locator": "line 4", "quote": "Published year: 2026"},
            {"document_path": "library/published.txt", "field": "year", "value": "2025", "status": "administrative_assertion", "source_path": "library/admin_notes.txt", "locator": "line 2", "quote": "Administrative note: library/published.txt was published in 2025."},
            {"document_path": "library/published.txt", "field": "doi", "value": "10.5555/666fefb0", "status": "observed_content", "source_path": "library/published.txt", "locator": "line 3", "quote": "DOI: 10.5555/666fefb0"},
        ],
        "relations": [
            {
                "source_path": "library/draft.txt", "target_path": "library/published.txt", "relation": "preprint_of",
                "status": "administrative_assertion",
                "evidence": [{"source_path": "library/admin_notes.txt", "locator": "line 1", "quote": "Administrative note (not publisher truth): draft.txt is the preprint of published.txt."}],
            },
            {
                "source_path": "library/draft-copy.txt", "target_path": "library/draft.txt", "relation": "duplicate_of",
                "status": "inference", "rationale": "The two inspected files are byte-identical; this says nothing about publication version.",
                "evidence": [{"source_path": "library/draft-copy.txt", "locator": "file-metadata sha256", "quote": draft_hash}],
            },
        ],
        "contradictions": [{
            "document_path": "library/published.txt", "field": "year", "values": ["2025", "2026"],
            "summary": "The source prints 2026; an administrative note asserts 2025. The conflict remains visible.",
        }],
        "operations": [
            {"op": "recover_file", "source_path": "library/published.txt", "expected_sha256": published_hash, "destination": "recovered/published.txt"},
            {"op": "organize_copy", "source_path": "library/draft-copy.txt", "expected_sha256": draft_hash, "destination": "organized/draft-copy.txt"},
            {"op": "write_json", "destination": "index.json", "value": {"synthetic": True, "recovered": ["recovered/published.txt"], "organized": ["organized/draft-copy.txt"]}},
        ],
    }
    write_json(root / "decisions.json", decisions)
    bad = copy.deepcopy(decisions)
    bad["output"]["documents"][0]["doi"] = "10.5555/unsupported"
    bad["evidence"][2]["value"] = "10.5555/unsupported"
    write_json(root / "bad_decisions.json", bad)
    print(json.dumps({"fixture": str(root), "synthetic": True, "draft_sha256": draft_hash}, ensure_ascii=False))


if __name__ == "__main__":
    main()
